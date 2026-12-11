Write a pull request description for the change below. Return only the description, in Markdown.

Change summary from the engineer:
- moved session token storage from in-memory map to Redis so tokens survive pod restarts
- added TTL of 24h, configurable via SESSION_TTL env var
- old in-memory store kept behind feature flag USE_LOCAL_SESSIONS for local dev
- load test: p99 login latency went from 120ms to 135ms, 5k rps, 10 min run
- need to provision Redis in staging before merge, ticket OPS-412
