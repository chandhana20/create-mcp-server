# AI Gateway Contextual Rate-Limit Demo — Design

## Purpose

Demonstrate Databricks Unity AI Gateway's native support for **contextual** rate-limit
policies: the same model serving endpoint enforces different consumption limits depending
on *who* is calling it, with no custom routing/proxy code. This simulates two "teams"
(a cost-sensitive team vs. a high-throughput team) hitting a shared endpoint and seeing
different limits kick in.

## Scope

In scope: per-principal rate limits (`SERVICE_PRINCIPAL` / `USER_GROUP` / `USER` keys) on
one AI Gateway–enabled model serving endpoint.

Explicitly out of scope: per-team guardrails (PII/safety/topic filters). AI Gateway
guardrails apply gateway-wide to the endpoint, not per calling principal, so they are not
a "contextual" lever today. If a guardrails-per-team story is wanted later, it requires
separate endpoints per team — a different, larger demo.

## Architecture

- **Endpoint**: one new pay-per-token external model serving endpoint backed by a
  Foundation Model API model (`databricks-meta-llama-3-1-8b-instruct`), with AI Gateway
  enabled.
- **Simulated teams**: two Databricks service principals created for the demo:
  - `sp-team-finance` — granted `CAN_QUERY` on the endpoint, rate-limited lower
    (5 calls/min) to represent a cost-sensitive team.
  - `sp-team-eng` — granted `CAN_QUERY` on the endpoint, rate-limited higher
    (20 calls/min) to represent a high-throughput team.
  - A default `USER`-keyed fallback limit covers any other caller.
- **AI Gateway config**: `rate_limits` list on the endpoint with three entries —
  two `key=SERVICE_PRINCIPAL` entries (one per SP, each with its own `principal` and
  `calls`/`renewal_period=MINUTE`), plus one `key=USER` default entry.

This is the real, documented mechanism (`AiGatewayRateLimit.key` supports `ENDPOINT`,
`USER`, `USER_GROUP`, `SERVICE_PRINCIPAL`) — confirmed against Databricks AI Gateway /
Python SDK docs before designing this demo.

## Notebook Flow

1. **Setup**: create the two service principals, generate OAuth (M2M) tokens for each,
   grant each `CAN_QUERY` on the target endpoint.
2. **Deploy**: create the serving endpoint with AI Gateway enabled (baseline config, no
   custom rate limits yet).
3. **Configure contextual policy**: `PUT` the endpoint's AI Gateway config to add the two
   per-SP rate limits plus the default fallback.
4. **Demonstrate — team-finance**: loop requests authenticated as `sp-team-finance` past
   its 5/min limit; show HTTP 429 responses start appearing once the limit is exceeded.
5. **Demonstrate — team-eng**: fire the same request volume authenticated as
   `sp-team-eng`; show it completes without 429s under its higher limit.
6. **Summary**: print a side-by-side table (team, calls attempted, calls allowed, calls
   429'd) as the visual payoff contrasting the two policies on one shared endpoint.
7. **Cleanup** (commented-out, opt-in cell): delete the two service principals and the
   demo endpoint.

## Error Handling

- Setup cells check for existing SPs/endpoint by name and skip re-creation if already
  present (idempotent re-run).
- Rate-limit demonstration loops catch `HTTPError`/429 explicitly and count them rather
  than treating them as failures — a 429 is the expected, desired outcome for the
  lower-limit team.

## Testing

Manual run-through in a real Databricks workspace: execute top-to-bottom, confirm the
finance-team loop shows 429s past call #5 and the eng-team loop does not, confirm the
summary table reflects the counts correctly.
