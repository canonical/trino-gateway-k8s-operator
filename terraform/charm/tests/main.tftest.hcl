# Copyright 2026 Canonical Ltd.
# See LICENSE file for licensing details.

# tests/setup creates one ephemeral K8s model shared by every plan-only run below.
run "setup" {
  module {
    source = "./tests/setup"
  }
}

run "basic_deploy" {
  command = plan

  variables {
    model_uuid = run.setup.model_uuid
    channel    = "latest/edge"
    # renovate: depName="trino-gateway-k8s"
    revision = 1
  }

  assert {
    condition     = output.application.name == "trino-gateway-k8s"
    error_message = "default app_name did not match expected trino-gateway-k8s"
  }

  assert {
    condition     = length(output.offers) == 0
    error_message = "no offers should be created when offered_endpoints is empty"
  }

  assert {
    condition     = keys(output.provides) == ["grafana_dashboard", "metrics_endpoint", "trino_catalog", "trino_gateway_integration"]
    error_message = "Trino Gateway should provide the trino_catalog, trino_gateway_integration, metrics_endpoint and grafana_dashboard endpoints"
  }

  assert {
    condition     = output.provides.trino_catalog.endpoint == "trino-catalog" && output.provides.trino_catalog.name == "trino-gateway-k8s"
    error_message = "trino_catalog provider did not reference the application endpoint"
  }

  assert {
    condition     = output.provides.trino_gateway_integration.endpoint == "trino-gateway-integration" && output.provides.trino_gateway_integration.name == "trino-gateway-k8s"
    error_message = "trino_gateway_integration provider did not reference the application endpoint"
  }

  assert {
    condition     = output.provides.metrics_endpoint.endpoint == "metrics-endpoint" && output.provides.metrics_endpoint.name == "trino-gateway-k8s"
    error_message = "metrics_endpoint provider did not reference the application endpoint"
  }

  assert {
    condition     = output.provides.grafana_dashboard.endpoint == "grafana-dashboard" && output.provides.grafana_dashboard.name == "trino-gateway-k8s"
    error_message = "grafana_dashboard provider did not reference the application endpoint"
  }
}

run "offered_endpoints" {
  command = plan

  variables {
    model_uuid        = run.setup.model_uuid
    offered_endpoints = ["trino-catalog", "trino-gateway-integration"]
  }

  assert {
    condition     = keys(output.offers) == ["trino-catalog", "trino-gateway-integration"]
    error_message = "an offer should be created for each offered endpoint"
  }
}

run "postgresql_requirement" {
  command = plan

  variables {
    model_uuid = run.setup.model_uuid
  }

  assert {
    condition     = keys(output.requires) == ["backend_trino_catalog", "ingress", "logging", "oauth", "postgresql"]
    error_message = "Trino Gateway should only require the postgresql, backend_trino_catalog, ingress, oauth and logging endpoints"
  }

  assert {
    condition     = output.requires.oauth.endpoint == "oauth" && output.requires.oauth.name == "trino-gateway-k8s"
    error_message = "oauth requirement did not reference the application endpoint"
  }

  assert {
    condition     = output.requires.ingress.endpoint == "ingress" && output.requires.ingress.name == "trino-gateway-k8s"
    error_message = "ingress requirement did not reference the application endpoint"
  }

  assert {
    condition     = output.requires.backend_trino_catalog.endpoint == "backend-trino-catalog" && output.requires.backend_trino_catalog.name == "trino-gateway-k8s"
    error_message = "backend_trino_catalog requirement did not reference the application endpoint"
  }

  assert {
    condition     = output.requires.postgresql.endpoint == "postgresql" && output.requires.postgresql.name == "trino-gateway-k8s"
    error_message = "postgresql requirement did not reference the application endpoint"
  }

  assert {
    condition     = output.requires.logging.endpoint == "logging" && output.requires.logging.name == "trino-gateway-k8s"
    error_message = "logging requirement did not reference the application endpoint"
  }
}

run "resources_default" {
  command = plan

  variables {
    model_uuid = run.setup.model_uuid
  }

  assert {
    condition     = length(output.application.resources) == 0
    error_message = "empty resources should use resources bundled with the charm revision"
  }
}

run "resources_override" {
  command = plan

  variables {
    model_uuid = run.setup.model_uuid
    resources  = { "trino-gateway-image" = "docker.io/example/trino-gateway-image:test" }
  }

  assert {
    condition     = output.application.resources["trino-gateway-image"] == "docker.io/example/trino-gateway-image:test"
    error_message = "resource override was not forwarded to the application"
  }
}

run "invalid_offered_endpoint" {
  command = plan

  variables {
    model_uuid        = run.setup.model_uuid
    offered_endpoints = ["not-a-real-endpoint"]
  }

  expect_failures = [var.offered_endpoints]
}
