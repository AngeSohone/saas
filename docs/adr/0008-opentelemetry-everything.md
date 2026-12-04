# 0008. All logs, traces and metrics through OpenTelemetry to Grafana

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

A request crosses the gateway, several services, RabbitMQ and external APIs. Support must follow one sale end to end. All logs must be sent to Grafana using OpenTelemetry.

## Decision

- Every component emits **traces, metrics and logs with OpenTelemetry**, exported via **OTLP** to the OpenTelemetry Collector, which routes to Tempo (traces), Prometheus/Mimir (metrics) and **Loki (logs)**. No file/stdout scraping agents.
- Python logging goes through the OTel log bridge; each record has `trace_id`, `span_id`, service attributes and `shop_id`; no personal data (collector redaction as safety net).
- W3C trace context propagated from web/mobile through APISIX, services and **RabbitMQ message headers**.
- Tail sampling in the collector (keep all errors and slow traces). Dashboards and alerts as code in `observability/`.

## Consequences

- Positive: one pipeline, full correlation trace ↔ logs ↔ metrics in Grafana, vendor-neutral instrumentation.
- Negative: the collector becomes critical for observability (run as a DaemonSet/gateway pair with buffering); logs are lost from Grafana if a pod dies before export (batch with short flush interval; stdout kept for `kubectl logs`).
