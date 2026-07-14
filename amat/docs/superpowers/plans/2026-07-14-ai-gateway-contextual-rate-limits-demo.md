# AI Gateway Contextual Rate-Limit Demo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build one Databricks notebook that proves AI Gateway rate limits are contextual — the same shared endpoint enforces a different call limit depending on which of two simulated "teams" (service principals) is calling.

**Architecture:** A single notebook (`notebooks/ai_gateway_contextual_rate_limits_demo.py`, Databricks source format) builds up in cells: create two service principals, deploy one pay-per-token serving endpoint with AI Gateway enabled, grant both SPs `CAN_QUERY`, patch the AI Gateway config with per-service-principal rate limits, then run two load loops (one per SP) and print a comparison table. All Databricks calls use the `databricks-sdk` `WorkspaceClient`; the notebook's own identity creates/configures resources, and two secondary M2M-authenticated `WorkspaceClient` instances (one per SP) make the demo calls.

**Tech Stack:** `databricks-sdk` (Python), run inside a Databricks notebook against a live workspace with Unity Catalog + AI Gateway enabled.

## Global Constraints

- Requires a Databricks workspace with Unity Catalog enabled and AI Gateway available (per spec's Architecture section).
- Requires permission to create service principals and serving endpoints in the target workspace (per spec's Architecture section — flag to the user if `PermissionDenied` occurs when creating SPs, since that needs workspace/account admin).
- Model backing the endpoint: `databricks-meta-llama-3-1-8b-instruct` (lightweight FM API pay-per-token model — per spec's Architecture section).
- Rate limits per spec's Architecture section: `sp-team-finance` = 5 calls/min, `sp-team-eng` = 20 calls/min, default `USER` fallback = 10 calls/min.
- Per spec's Scope section: no per-team guardrails — only per-principal rate limits are in scope.
- All SDK field/method names below were verified directly against the installed `databricks-sdk` package via `inspect.signature`/`dataclasses.fields` on 2026-07-14 — use exactly as written, do not substitute alternate field names (e.g. NOT `requests_per_minute`, which does not exist on `AiGatewayRateLimit`).

---

### Task 1: Create the two simulated-team service principals

**Files:**
- Create: `notebooks/ai_gateway_contextual_rate_limits_demo.py`

**Interfaces:**
- Produces: `sp_finance: ServicePrincipal`, `sp_eng: ServicePrincipal` (each has `.id` and `.application_id`); `finance_secret: str`, `eng_secret: str` (OAuth client secrets); `w: WorkspaceClient` (the primary/admin client used for all setup).

- [ ] **Step 1: Write the notebook file with the setup cell**

```python
# Databricks notebook source
# MAGIC %md
# MAGIC # AI Gateway Contextual Rate-Limit Demo
# MAGIC
# MAGIC Demonstrates that Databricks Unity AI Gateway enforces **different rate
# MAGIC limits depending on who is calling** a shared model serving endpoint —
# MAGIC no custom routing code required. Two service principals simulate two
# MAGIC teams with different call budgets.

# COMMAND ----------

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.iam import ServicePrincipal
from databricks.sdk.errors.platform import TooManyRequests

w = WorkspaceClient()

FINANCE_SP_NAME = "demo-team-finance"
ENG_SP_NAME = "demo-team-eng"
ENDPOINT_NAME = "amat-ai-gateway-contextual-demo"
MODEL_NAME = "databricks-meta-llama-3-1-8b-instruct"


def get_or_create_service_principal(display_name: str) -> ServicePrincipal:
    existing = list(w.service_principals.list(filter=f'displayName eq "{display_name}"'))
    if existing:
        return existing[0]
    return w.service_principals.create(display_name=display_name)


sp_finance = get_or_create_service_principal(FINANCE_SP_NAME)
sp_eng = get_or_create_service_principal(ENG_SP_NAME)

finance_secret = w.service_principal_secrets.create(service_principal_id=sp_finance.id).secret
eng_secret = w.service_principal_secrets.create(service_principal_id=sp_eng.id).secret

print(f"sp_finance: id={sp_finance.id} application_id={sp_finance.application_id}")
print(f"sp_eng: id={sp_eng.id} application_id={sp_eng.application_id}")
```

**Note:** `service_principal_secrets.create` issues a brand-new secret every call — since
`get_or_create_service_principal` is idempotent but secret creation is not, re-running
this cell rotates both secrets. That's fine for a demo notebook (later cells always use
the freshly created secret), but don't call this cell a second time mid-demo without
re-running the cells that depend on `finance_secret`/`eng_secret`.

- [ ] **Step 2: Run against a live workspace and verify**

Run the cell above inside an actual Databricks notebook (upload via the workspace files
API/CLI, or paste into a notebook UI, then execute). Expected output:

```
sp_finance: id=<numeric id> application_id=<uuid>
sp_eng: id=<numeric id> application_id=<uuid>
```

If this fails with a permission error, the caller's Databricks identity lacks rights to
create service principals — needs workspace or account admin.

- [ ] **Step 3: Commit**

```bash
git add notebooks/ai_gateway_contextual_rate_limits_demo.py
git commit -m "Add service principal setup cell for AI Gateway demo"
```

---

### Task 2: Deploy the AI Gateway–enabled serving endpoint

**Files:**
- Modify: `notebooks/ai_gateway_contextual_rate_limits_demo.py` (append a cell)

**Interfaces:**
- Consumes: `w: WorkspaceClient`, `ENDPOINT_NAME: str`, `MODEL_NAME: str` (from Task 1).
- Produces: a deployed, `READY` serving endpoint named `ENDPOINT_NAME` with AI Gateway enabled (no custom rate limits yet — those come in Task 4).

- [ ] **Step 1: Append the endpoint-deployment cell**

```python
# COMMAND ----------

from databricks.sdk.service.serving import (
    EndpointCoreConfigInput,
    ServedEntityInput,
    AiGatewayConfig,
    AiGatewayUsageTrackingConfig,
)
from databricks.sdk.errors import ResourceDoesNotExist

try:
    w.serving_endpoints.get(ENDPOINT_NAME)
    print(f"Endpoint {ENDPOINT_NAME} already exists, skipping creation")
except ResourceDoesNotExist:
    w.serving_endpoints.create(
        name=ENDPOINT_NAME,
        config=EndpointCoreConfigInput(
            name=ENDPOINT_NAME,
            served_entities=[
                ServedEntityInput(
                    entity_name=MODEL_NAME,
                    entity_version="1",
                    scale_to_zero_enabled=True,
                )
            ],
        ),
        ai_gateway=AiGatewayConfig(
            usage_tracking_config=AiGatewayUsageTrackingConfig(enabled=True)
        ),
    ).result()
    print(f"Endpoint {ENDPOINT_NAME} created and ready")
```

- [ ] **Step 2: Run against a live workspace and verify**

Execute the cell. Expected output is one of the two print statements above, with no
exception. Endpoint creation with `.result()` blocks until the endpoint reaches `READY`
(can take several minutes on first creation).

Confirm directly:
```python
print(w.serving_endpoints.get(ENDPOINT_NAME).state.ready)
```
Expected: `EndpointStateReady.READY`

- [ ] **Step 3: Commit**

```bash
git add notebooks/ai_gateway_contextual_rate_limits_demo.py
git commit -m "Add AI Gateway endpoint deployment cell for demo"
```

---

### Task 3: Grant both service principals CAN_QUERY on the endpoint

**Files:**
- Modify: `notebooks/ai_gateway_contextual_rate_limits_demo.py` (append a cell)

**Interfaces:**
- Consumes: `w`, `sp_finance`, `sp_eng`, `ENDPOINT_NAME` (from Tasks 1–2).
- Produces: both SPs have `CAN_QUERY` permission on the endpoint.

- [ ] **Step 1: Append the permissions cell**

```python
# COMMAND ----------

from databricks.sdk.service.serving import (
    ServingEndpointAccessControlRequest,
    ServingEndpointPermissionLevel,
)

endpoint_id = w.serving_endpoints.get(ENDPOINT_NAME).id

w.serving_endpoints.set_permissions(
    serving_endpoint_id=endpoint_id,
    access_control_list=[
        ServingEndpointAccessControlRequest(
            service_principal_name=sp_finance.application_id,
            permission_level=ServingEndpointPermissionLevel.CAN_QUERY,
        ),
        ServingEndpointAccessControlRequest(
            service_principal_name=sp_eng.application_id,
            permission_level=ServingEndpointPermissionLevel.CAN_QUERY,
        ),
    ],
)
print("Granted CAN_QUERY to both service principals")
```

- [ ] **Step 2: Run against a live workspace and verify**

Execute the cell — expect the print statement with no exception. Verify by listing
permissions:
```python
levels = w.serving_endpoints.get_permission_levels(endpoint_id)
print(levels)
```
Expected: both service principal application IDs appear with `CAN_QUERY`.

- [ ] **Step 3: Commit**

```bash
git add notebooks/ai_gateway_contextual_rate_limits_demo.py
git commit -m "Grant service principals query access to demo endpoint"
```

---

### Task 4: Configure the contextual (per-principal) rate limits

**Files:**
- Modify: `notebooks/ai_gateway_contextual_rate_limits_demo.py` (append a cell)

**Interfaces:**
- Consumes: `w`, `sp_finance`, `sp_eng`, `ENDPOINT_NAME` (from Tasks 1–3).
- Produces: the endpoint's AI Gateway config has three `rate_limits` entries: 5 calls/min
  for `sp_finance`, 20 calls/min for `sp_eng`, 10 calls/min default for any other `USER`.

- [ ] **Step 1: Append the rate-limit configuration cell**

```python
# COMMAND ----------

from databricks.sdk.service.serving import (
    AiGatewayRateLimit,
    AiGatewayRateLimitKey,
    AiGatewayRateLimitRenewalPeriod,
)

FINANCE_CALLS_PER_MINUTE = 5
ENG_CALLS_PER_MINUTE = 20
DEFAULT_USER_CALLS_PER_MINUTE = 10

w.serving_endpoints.put_ai_gateway(
    name=ENDPOINT_NAME,
    rate_limits=[
        AiGatewayRateLimit(
            key=AiGatewayRateLimitKey.SERVICE_PRINCIPAL,
            principal=sp_finance.application_id,
            calls=FINANCE_CALLS_PER_MINUTE,
            renewal_period=AiGatewayRateLimitRenewalPeriod.MINUTE,
        ),
        AiGatewayRateLimit(
            key=AiGatewayRateLimitKey.SERVICE_PRINCIPAL,
            principal=sp_eng.application_id,
            calls=ENG_CALLS_PER_MINUTE,
            renewal_period=AiGatewayRateLimitRenewalPeriod.MINUTE,
        ),
        AiGatewayRateLimit(
            key=AiGatewayRateLimitKey.USER,
            calls=DEFAULT_USER_CALLS_PER_MINUTE,
            renewal_period=AiGatewayRateLimitRenewalPeriod.MINUTE,
        ),
    ],
)
print("Contextual rate limits applied: finance=5/min, eng=20/min, default user=10/min")
```

- [ ] **Step 2: Run against a live workspace and verify**

Execute the cell — expect the print statement with no exception. Verify by reading the
config back:
```python
gw = w.serving_endpoints.get(ENDPOINT_NAME).ai_gateway
print(gw.rate_limits)
```
Expected: a list of 3 `AiGatewayRateLimit` entries matching the values set above.

- [ ] **Step 3: Commit**

```bash
git add notebooks/ai_gateway_contextual_rate_limits_demo.py
git commit -m "Apply per-service-principal contextual rate limits"
```

---

### Task 5: Demonstrate the contextual limits with two load loops + summary table

**Files:**
- Modify: `notebooks/ai_gateway_contextual_rate_limits_demo.py` (append cells)

**Interfaces:**
- Consumes: `w` (for `w.config.host`), `sp_finance`, `sp_eng`, `finance_secret`,
  `eng_secret`, `ENDPOINT_NAME`, `TooManyRequests` (from Tasks 1–4).
- Produces: printed per-team call counts, and a summary table contrasting the two teams.

- [ ] **Step 1: Append the SP-scoped query helper and load-loop cell**

```python
# COMMAND ----------

from databricks.sdk.service.serving import ChatMessage, ChatMessageRole

host = w.config.host


def client_for(application_id: str, secret: str) -> WorkspaceClient:
    return WorkspaceClient(host=host, client_id=application_id, client_secret=secret)


def run_load(client: WorkspaceClient, label: str, num_calls: int) -> dict:
    allowed = 0
    throttled = 0
    for i in range(num_calls):
        try:
            client.serving_endpoints.query(
                name=ENDPOINT_NAME,
                messages=[ChatMessage(role=ChatMessageRole.USER, content="Say hi in 3 words.")],
                max_tokens=10,
            )
            allowed += 1
        except TooManyRequests:
            throttled += 1
    print(f"{label}: {allowed} allowed, {throttled} throttled (429) out of {num_calls}")
    return {"team": label, "attempted": num_calls, "allowed": allowed, "throttled": throttled}


finance_client = client_for(sp_finance.application_id, finance_secret)
eng_client = client_for(sp_eng.application_id, eng_secret)

NUM_CALLS = 15

finance_result = run_load(finance_client, "team-finance (limit 5/min)", NUM_CALLS)
eng_result = run_load(eng_client, "team-eng (limit 20/min)", NUM_CALLS)
```

- [ ] **Step 2: Append the summary-table cell**

```python
# COMMAND ----------

print(f"{'Team':<28}{'Attempted':<12}{'Allowed':<10}{'Throttled (429)':<16}")
for r in (finance_result, eng_result):
    print(f"{r['team']:<28}{r['attempted']:<12}{r['allowed']:<10}{r['throttled']:<16}")
```

- [ ] **Step 3: Run against a live workspace and verify**

Execute both cells in order immediately after Task 4's cell (so the rate-limit window is
fresh). Expected behavior: `team-finance` shows `throttled > 0` (since 15 attempted > 5/min
limit), `team-eng` shows `throttled == 0` (since 15 attempted < 20/min limit). This
allowed/throttled contrast is the demo's payoff — the same endpoint, same code path,
different outcome purely based on caller identity.

- [ ] **Step 4: Commit**

```bash
git add notebooks/ai_gateway_contextual_rate_limits_demo.py
git commit -m "Add load-loop demo and summary table for contextual rate limits"
```

---

### Task 6: Add opt-in cleanup cell

**Files:**
- Modify: `notebooks/ai_gateway_contextual_rate_limits_demo.py` (append final cell)

**Interfaces:**
- Consumes: `w`, `sp_finance`, `sp_eng`, `ENDPOINT_NAME` (from Tasks 1–2).
- Produces: no runtime effect by default (cell is commented out); when uncommented and
  run, deletes the demo endpoint and both service principals.

- [ ] **Step 1: Append the cleanup cell, commented out by default**

```python
# COMMAND ----------

# MAGIC %md
# MAGIC ## Cleanup (opt-in)
# MAGIC Uncomment and run the cell below to tear down the demo endpoint and service
# MAGIC principals once you're done presenting.

# COMMAND ----------

# w.serving_endpoints.delete(ENDPOINT_NAME)
# w.service_principals.delete(sp_finance.id)
# w.service_principals.delete(sp_eng.id)
# print("Demo resources deleted")
```

- [ ] **Step 2: Verify the file is syntactically valid Python**

Run: `python3 -m py_compile notebooks/ai_gateway_contextual_rate_limits_demo.py`
Expected: no output, exit code 0 (the `# Databricks notebook source` / `# MAGIC` /
`# COMMAND ----------` lines are plain comments, so the file is valid Python whether run
locally or as a Databricks notebook).

- [ ] **Step 3: Commit**

```bash
git add notebooks/ai_gateway_contextual_rate_limits_demo.py
git commit -m "Add opt-in cleanup cell to AI Gateway demo notebook"
```
