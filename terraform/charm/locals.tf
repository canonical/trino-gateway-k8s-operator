# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

locals {
  # null means no expose block; {} means an empty (expose-all) block.
  expose_blocks = var.expose == null ? [] : [var.expose]

  provided_endpoints = {
    grafana_dashboard         = "grafana-dashboard"
    metrics_endpoint          = "metrics-endpoint"
    trino_catalog             = "trino-catalog"
    trino_gateway_integration = "trino-gateway-integration"
  }
  required_endpoints = {
    backend_trino_catalog = "backend-trino-catalog"
    ingress               = "ingress"
    logging               = "logging"
    oauth                 = "oauth"
    postgresql            = "postgresql"
  }
}
