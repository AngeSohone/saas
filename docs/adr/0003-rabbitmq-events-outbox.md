# 0003. RabbitMQ domain events with transactional outbox, inbox and CloudEvents

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Services must react to each other's changes (supply received → campaign, sale completed → stock, return → refund) reliably, without distributed transactions. RabbitMQ is the chosen broker.

## Decision

- Topic exchange `gnango.events`; routing key `<context>.<aggregate>.<event>.v<major>`; one quorum queue per consuming service; retry queues with TTL + DLQ.
- **Transactional outbox** in each producer DB, relayed with publisher confirms; **inbox** dedup table in each consumer; handlers idempotent. Delivery is at-least-once.
- CloudEvents 1.0 JSON envelope with `shop_id` and `traceparent` extensions; JSON Schema per event in `contracts/events/`, AsyncAPI documentation, consumer/producer contract tests in CI.
- Choreography by default; a process manager in sales-service for return → refund. Scheduled work via Kubernetes CronJobs publishing commands.

## Consequences

- Positive: no lost events when the broker is down (outbox), safe redelivery, traceable flows, independent consumers.
- Negative: extra tables and relay process per service; eventual consistency; schema governance needed. Provided once in `gnango-messaging`.
