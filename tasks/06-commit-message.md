Write a git commit message for the diff summary below. Return only the commit message.

Diff summary:
- retry.go: exponential backoff now caps at 30s instead of growing unbounded; jitter added (+/-20%)
- retry_test.go: new tests for cap and jitter bounds
- reason: during the 2026-12-02 outage clients backed off to 17 min, slowing recovery
