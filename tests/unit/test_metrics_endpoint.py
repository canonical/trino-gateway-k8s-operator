# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""The scrape job the charm publishes over `metrics-endpoint`."""

import json
import re

import pytest
from ops import testing

import constants
from charm import TrinoGatewayK8SOperatorCharm

PREFIX = "io_trino_gateway_ha"


def _published_job() -> dict:
    """Publish the scrape job through the library, as Prometheus reads it."""
    relation = testing.Relation(constants.METRICS_ENDPOINT_RELATION, remote_app_name="prometheus")
    state = testing.State(
        leader=True,
        relations={relation},
        containers={testing.Container(constants.CONTAINER_NAME, can_connect=True)},
    )
    ctx = testing.Context(TrinoGatewayK8SOperatorCharm)
    out = ctx.run(ctx.on.relation_joined(relation), state)
    (job,) = json.loads(out.get_relation(relation.id).local_app_data["scrape_jobs"])
    return job


def _relabel(name: str, rules: list[dict]) -> dict[str, str]:
    """Apply `metric_relabel_configs` of the `replace` action to a metric, as Prometheus does."""
    labels = {"__name__": name}
    for rule in rules:
        value = ";".join(labels.get(label, "") for label in rule["source_labels"])
        match = re.fullmatch(rule["regex"], value)
        if match:
            # Prometheus writes group references as `$1` or `${1}`; Python as `\g<1>`.
            template = re.sub(r"\$\{?(\d+)\}?", r"\\g<\1>", rule["replacement"])
            labels[rule["target_label"]] = match.expand(template)
    return labels


def test_every_unit_is_scraped_on_the_http_port():
    job = _published_job()

    assert job["metrics_path"] == "/metrics"
    assert job["static_configs"] == [{"targets": ["*:8080"]}]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (
            f"{PREFIX}_router_name_ClusterStats_cluster_id_trino_b1_TrinoStatusHealthy",
            {
                "__name__": f"{PREFIX}_router_name_ClusterStats_TrinoStatusHealthy",
                "backend": "trino_b1",
            },
        ),
        (
            f"{PREFIX}_clustermonitor_type_ClusterMetricsStats_name_trino_b2_ActivationStatus",
            {
                "__name__": f"{PREFIX}_clustermonitor_type_ClusterMetricsStats_ActivationStatus",
                "backend": "trino_b2",
            },
        ),
        (
            # A long application name shortened with a hash, as `backend_name` does.
            f"{PREFIX}_router_name_ClusterStats_cluster_id_my_trino_0a1b2c3d_NumWorkerNodes",
            {
                "__name__": f"{PREFIX}_router_name_ClusterStats_NumWorkerNodes",
                "backend": "my_trino_0a1b2c3d",
            },
        ),
        (
            f"{PREFIX}_handler_name_ProxyHandlerStats_RequestCount",
            {"__name__": f"{PREFIX}_handler_name_ProxyHandlerStats_RequestCount"},
        ),
    ],
)
def test_backend_names_move_from_metric_names_to_a_label(name: str, expected: dict[str, str]):
    rules = _published_job()["metric_relabel_configs"]

    assert _relabel(name, rules) == expected
