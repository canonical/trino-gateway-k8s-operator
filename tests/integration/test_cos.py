# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""The gateway related to a minimal COS: Prometheus, Loki and Grafana."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from base64 import b64encode
from collections.abc import Callable
from typing import Any

import jubilant
import pytest
from conftest import DeployTrino
from helpers import APP, UNIT, gateway_request, relate_upstream

POSTGRESQL = "postgresql-k8s"
PROMETHEUS = "prometheus-k8s"
LOKI = "loki-k8s"
GRAFANA = "grafana-k8s"
COS_CHANNEL = "dev/edge"
# A dash in the name shows the gateway's name cleanup in the `backend` label.
TRINO = "trino-b1"
BACKEND_LABEL = "trino_b1"
RELATIONS = (
    (f"{APP}:metrics-endpoint", f"{PROMETHEUS}:metrics-endpoint"),
    (f"{APP}:logging", f"{LOKI}:logging"),
    (f"{APP}:grafana-dashboard", f"{GRAFANA}:grafana-dashboard"),
)


def _wait_for(check: Callable[[], Any], timeout: float = 600) -> Any:
    """Poll until `check` returns a truthy value, and return it."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = check()
        except (urllib.error.URLError, ConnectionError):
            result = None
        if result:
            return result
        time.sleep(15)
    raise AssertionError(f"condition not met within {timeout}s")


def _get(juju: jubilant.Juju, app: str, port: int, path: str, **headers: str) -> Any:
    address = juju.status().apps[app].units[f"{app}/0"].address
    request = urllib.request.Request(f"http://{address}:{port}{path}", headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        return json.loads(response.read())


def _prometheus_query(juju: jubilant.Juju, query: str) -> list[dict]:
    path = "/api/v1/query?" + urllib.parse.urlencode({"query": query})
    return _get(juju, PROMETHEUS, 9090, path)["data"]["result"]


def _gateway_start_time(juju: jubilant.Juju) -> str:
    """Read the gateway's start time from its metrics, which changes when it restarts."""
    for line in gateway_request(juju, "/metrics").decode().splitlines():
        if line.startswith("io_airlift_node_name_NodeInfo_StartTime "):
            return line.split()[1]
    raise AssertionError("the gateway reports no start time")


@pytest.mark.incremental
class TestCos:
    start_time: str

    def test_deploy(
        self,
        charm_path: str,
        resource_images: dict[str, str],
        deploy_trino: DeployTrino,
        juju: jubilant.Juju,
    ):
        """The gateway with a Trino backend, and Prometheus, Loki and Grafana, deploy."""
        juju.model_config({"update-status-hook-interval": "30s"})
        juju.deploy(charm_path, app=APP, resources=resource_images)
        juju.deploy(POSTGRESQL, channel="14/stable", trust=True, config={"profile": "testing"})
        deploy_trino(juju, TRINO)
        for cos_app in (PROMETHEUS, LOKI, GRAFANA):
            juju.deploy(cos_app, channel=COS_CHANNEL, trust=True)
        juju.integrate(APP, POSTGRESQL)
        relate_upstream(juju, APP, TRINO)
        juju.wait(
            lambda s: jubilant.all_active(s, APP, POSTGRESQL, TRINO, PROMETHEUS, LOKI, GRAFANA),
            error=lambda s: jubilant.any_error(s, APP, POSTGRESQL, TRINO),
            timeout=30 * 60,
        )
        _wait_for(lambda: "TrinoStatusHealthy" in gateway_request(juju, "/metrics").decode())
        TestCos.start_time = _gateway_start_time(juju)

    def test_relate_cos(self, juju: jubilant.Juju):
        for gateway_endpoint, cos_endpoint in RELATIONS:
            juju.integrate(gateway_endpoint, cos_endpoint)
        juju.wait(
            lambda s: jubilant.all_active(s, APP, PROMETHEUS, LOKI, GRAFANA),
            error=lambda s: jubilant.any_error(s, APP),
            timeout=15 * 60,
        )

    def test_every_unit_is_an_up_scrape_target(self, juju: jubilant.Juju):
        def gateway_targets() -> list[dict]:
            targets = _get(juju, PROMETHEUS, 9090, "/api/v1/targets")["data"]["activeTargets"]
            found = [t for t in targets if t["labels"].get("juju_application") == APP]
            return found if found and all(t["health"] == "up" for t in found) else []

        targets = _wait_for(gateway_targets)

        assert {t["labels"]["juju_unit"] for t in targets} == {UNIT}
        assert {t["labels"]["juju_model"] for t in targets} == {juju.model}

    def test_backend_names_are_labels_not_metric_names(self, juju: jubilant.Juju):
        topology = f'juju_application="{APP}"'
        cluster_stats = _wait_for(
            lambda: _prometheus_query(
                juju, f'{{__name__=~".+_ClusterStats_TrinoStatusHealthy",{topology}}}'
            )
        )
        metrics_stats = _wait_for(
            lambda: _prometheus_query(
                juju, f'{{__name__=~".+_ClusterMetricsStats_ActivationStatus",{topology}}}'
            )
        )
        leftover = _prometheus_query(
            juju, f'{{__name__=~".*({BACKEND_LABEL}|_cluster_id_|ClusterMetricsStats_name_).*"}}'
        )

        assert {r["metric"]["backend"] for r in cluster_stats + metrics_stats} == {BACKEND_LABEL}
        assert leftover == []

    def test_jvm_metrics_are_stored(self, juju: jubilant.Juju):
        heap = _wait_for(
            lambda: _prometheus_query(
                juju,
                f'JMX_java_lang_TYPE_Memory_ATTRIBUTE_HeapMemoryUsage_used{{juju_application="{APP}"}}',
            )
        )

        assert float(heap[0]["value"][1]) > 0

    def test_logs_arrive_in_loki(self, juju: jubilant.Juju):
        query = urllib.parse.urlencode({"query": f'{{juju_application="{APP}"}}', "limit": "10"})

        streams = _wait_for(
            lambda: _get(juju, LOKI, 3100, f"/loki/api/v1/query_range?{query}")["data"]["result"]
        )

        assert {s["stream"]["juju_unit"] for s in streams} == {UNIT}

    def test_dashboard_is_registered(self, juju: jubilant.Juju):
        password = juju.run(f"{GRAFANA}/0", "get-admin-password").results["admin-password"]
        auth = "Basic " + b64encode(f"admin:{password}".encode()).decode()

        dashboards = _wait_for(
            lambda: _get(
                juju, GRAFANA, 3000, "/api/search?query=Trino%20Gateway", Authorization=auth
            )
        )

        assert [d["title"] for d in dashboards] == ["Trino Gateway"]

    def test_removing_cos_keeps_the_gateway_running(self, juju: jubilant.Juju):
        for gateway_endpoint, cos_endpoint in RELATIONS:
            juju.remove_relation(gateway_endpoint, cos_endpoint)
        juju.wait(
            lambda s: (
                jubilant.all_active(s, APP)
                and not s.apps[APP].relations.keys()
                & {"metrics-endpoint", "logging", "grafana-dashboard"}
            ),
            error=lambda s: jubilant.any_error(s, APP),
            timeout=10 * 60,
        )

        assert _gateway_start_time(juju) == TestCos.start_time
