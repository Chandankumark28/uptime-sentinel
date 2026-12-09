# Testing

## Running

```powershell
# Backend: pytest with coverage (from backend/)
..\.venv\Scripts\python -m pytest --cov=app --cov-report=term-missing

# Frontend: vitest + Testing Library (from frontend/)
npm test
npm run typecheck
```

The backend suite needs **no network** for its core paths:

- Each run uses an isolated temporary SQLite database, log directory and archive directory, set up in `tests/conftest.py`.
- The scheduler and demo seeding are disabled.
- HTTP checks run against `httpx.MockTransport` or local sockets.
- TLS tests start real local TLS servers that present generated certificates (`tests/helpers.py`).

A few tests deliberately exercise real DNS failure (`*.invalid`) and connection timeouts against non-routable addresses.

## What is covered

| Spec edge case | Test(s) |
|---|---|
| Website available | `test_checks::test_available_site_is_up_with_latency`, `test_engine::test_healthy_check_records_result_without_alerts` |
| Website unavailable / HTTP 500 | `test_http_500_is_server_error`, `test_failure_opens_incident_and_critical_alert`, `test_api::test_check_now_down_then_recovery` |
| Request timeout | `test_timeout_is_classified`, `test_real_connection_timeout` |
| DNS failure | `test_dns_failure_is_classified`, `test_real_dns_failure`, `test_ssl::test_inspect_dns_failure` |
| Connection refused | `test_connection_refused`, `test_inspect_connection_refused` |
| Invalid URL | `test_invalid_urls`, `test_api::test_invalid_url_rejected`, Nagios `test_invalid_url_and_arguments_are_unknown` |
| Expected-status mismatch, redirects | `test_expected_status_mismatch_and_match`, `test_redirect_status_counts_as_up` |
| SSL expiring (30/15/7 days) | `test_ssl::test_expiry_thresholds`, `test_engine::test_ssl_expiry_alerts_and_incident` |
| SSL expired | `test_expired_certificate_is_critical`, `test_inspect_expired_certificate_over_tls`, `test_expired_certificate_opens_incident` |
| SSL invalid / self-signed | `test_untrusted_certificate_is_critical`, `test_inspect_self_signed_certificate_over_tls` |
| Latency WARNING/CRITICAL | `test_latency_warning_and_critical_alerts`, `test_website_latency_override`, `test_latency_incident_when_enabled` |
| Duplicate alert prevention | `test_ongoing_failure_does_not_duplicate_alerts_or_incidents` |
| Recovery alert & auto-resolve | `test_recovery_resolves_incident_and_sends_recovery_alert`, `test_new_outage_after_recovery_opens_new_incident` |
| Recovery notifications disabled | `test_recovery_notifications_can_be_disabled` |
| Failure confirmation threshold | `test_failures_before_incident_threshold` |
| Incident lifecycle & invalid transitions | `test_manual_incident_lifecycle`, `test_invalid_incident_transition`, `test_incident_filters` |
| Empty monitoring history | `test_empty_monitoring_history` |
| Duplicate website URL / 404 / validation | `test_duplicate_url_conflict`, `test_not_found`, `test_validation_errors`, `test_unknown_api_route_returns_json_404` |
| Structured JSON logging | `test_json_formatter_includes_event_fields`, `test_every_check_is_logged_with_structured_fields`, `test_log_event_persists`, `test_logs_search_and_export` |
| ELK unavailable | `test_shipper_survives_unavailable_elk`. Delivery to a real TCP listener is covered by `test_shipper_delivers_to_logstash_tcp`. |
| Cloud credentials missing | `test_integrations_report_unconfigured_cloud`, `test_archive_falls_back_to_local_storage`, `test_azure_failure_is_reported_not_faked` |
| Probe / agent authentication | `test_probe_ingest_and_token`, `test_host_agent_report` |
| Database migration | `test_alembic_migration_creates_schema` (upgrade and downgrade), `test_cascade_delete_and_timezones` |
| Settings validation | `test_settings_validation`, `test_settings_roundtrip_and_validation` |
| Nagios plugin exit codes 0/1/2/3 and perfdata | `test_nagios_plugin.py`, including a real subprocess run in `test_cli_process_exit_code` |
| Prometheus metrics | `test_metrics_endpoint` |

Frontend tests (`src/test/*.test.ts(x)`) cover:

- the formatting helpers (latency, percentages, durations, relative time, hosts and query strings);
- status, severity and incident badges (labels, never colour alone) and the heartbeat strip;
- the Overview page against a mocked API, including the error banner when the API is unreachable;
- every sidebar link routing to a real page;
- the add-website form: client-side validation, submission, and surfacing backend errors such as a duplicate URL.

## Last results

- Backend: **100 passed**, 86% line coverage.
- Frontend: **13 passed**; `tsc` clean; production build succeeds.
