# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

"""The scrape job published to Prometheus over the `metrics-endpoint` relation."""

from typing import Any

import constants

# The gateway writes the backend name into the names of its per-backend metrics, as in
# `..._ClusterStats_cluster_id_trino_b1_TrinoStatusHealthy`. Backend names come from Juju
# application names, which are lowercase, and the measurement after them starts with a capital,
# so the backend name is the longest lowercase run before the first `_<capital>`.
_PER_BACKEND_METRIC_PATTERNS = (
    r"(.+_ClusterStats)_cluster_id_([a-z0-9_]+)_([A-Z].*)",
    r"(.+_ClusterMetricsStats)_name_([a-z0-9_]+)_([A-Z].*)",
)


def scrape_jobs() -> list[dict[str, Any]]:
    """Build the scrape job for the gateway's OpenMetrics endpoint.

    Returns:
        One job that scrapes every unit on the HTTP port, and moves the backend name out of
        per-backend metric names into a `backend` label.
    """
    relabel_configs = []
    for pattern in _PER_BACKEND_METRIC_PATTERNS:
        relabel_configs += [
            {
                "source_labels": ["__name__"],
                "regex": pattern,
                "target_label": "backend",
                "replacement": "$2",
            },
            {
                "source_labels": ["__name__"],
                "regex": pattern,
                "target_label": "__name__",
                "replacement": "${1}_${3}",
            },
        ]
    return [
        {
            "metrics_path": "/metrics",
            # The library replaces `*` with the address of each unit.
            "static_configs": [{"targets": [f"*:{constants.HTTP_PORT}"]}],
            "metric_relabel_configs": relabel_configs,
        }
    ]
