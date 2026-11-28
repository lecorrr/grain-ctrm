# Changelog

## 0.1.0 (2026-11-28)

First version.

- Contracts with tolerance and incoterms, from draft to completed or cancelled; credit
  limit checked on confirmation under a row lock.
- Weighbridge deliveries within the tolerance, one per ticket.
- Daily forward prices from a synthetic source or CSV files; forward curve endpoint.
- Open positions and mark-to-market per commodity and delivery month, end-of-day snapshots
  and history, counterparty exposure.
- Celery beat: close of day (price import, then snapshot) and a nightly check of delivered
  quantities.
- Session sign-in with CSRF, Traders and Risk managers roles, book-level access.
- Angular app: position ladder, contract list and detail, deliveries, new contracts.
- Demo data, a 300,000-contract volume dataset and a benchmark with saved query plans.
- Docker Compose with nginx, Prometheus and Grafana; GitHub Actions running every check,
  the Playwright tests on dev servers and on the built images, audits and a secret scan.
