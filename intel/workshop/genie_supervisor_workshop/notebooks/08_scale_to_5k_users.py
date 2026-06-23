# Databricks notebook source
# MAGIC %md
# MAGIC # 08 — Scaling Genie to 5k+ users (rollout playbook)
# MAGIC
# MAGIC **Goal:** Translate the workshop's two-Genie + supervisor pattern into a production rollout for 5,000+ users. This notebook is mostly **decisions and code snippets** — not a runnable end-to-end pipeline — because the right answer depends on the customer's IdP, network, and BU rollout plan.
# MAGIC
# MAGIC **What you'll leave with**
# MAGIC 1. An **identity model** (groups, entitlements, ACLs) keyed to BU.
# MAGIC 2. A **compute model** (warehouse sizing per concurrent chat).
# MAGIC 3. **Quota math** (Conversation API + endpoint TPS) and how to file for headroom.
# MAGIC 4. **Persistence** (where chat history lives if you need it).
# MAGIC 5. **Monitoring & cost** queries off `system.*`.
# MAGIC 6. A **GenieOps rollout pattern** (champions, certified-question lifecycle, review cadence).

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Identity model — groups, entitlements, ACLs
# MAGIC
# MAGIC ### Group structure
# MAGIC
# MAGIC | Group | Members | What they can do |
# MAGIC |---|---|---|
# MAGIC | `genie-corp-planning-readers` | All 5k users | Ask questions in Genie; see Databricks One home |
# MAGIC | `genie-corp-planning-editors` | ~30 BU SMEs | Edit instructions, sample queries, knowledge store entries |
# MAGIC | `genie-corp-planning-admins` | ~5 platform leads | Manage spaces, warehouses, MAS endpoints |
# MAGIC | `databricks-one-business-users` | Same as readers | Workspace-level entitlement that flips them onto the Databricks One UI |
# MAGIC
# MAGIC ### Sync from the customer IdP
# MAGIC
# MAGIC Use **SCIM** from Entra ID / Okta. Map an existing IdP group (e.g. `Corp Planning Users`) → workspace `genie-corp-planning-readers`. Genie/MAS ACLs follow the group, so adding a new user to the IdP propagates within ~10 min.
# MAGIC
# MAGIC ### Per-BU partitioning (recommended)
# MAGIC
# MAGIC One supervisor + 2 Genies for *all* 5k users is easier to operate but less personalized. The realistic large-enterprise pattern at scale is **one supervisor per BU**, sharing the underlying Genies:
# MAGIC
# MAGIC | Tier | Pattern |
# MAGIC |---|---|
# MAGIC | Cross-BU corp planning | One supervisor + Supply Genie + Demand Genie (this workshop) |
# MAGIC | BU-specific | A second supervisor per BU that adds a BU-tuned KA + the same 2 Genies, with BU filters baked into instructions |
# MAGIC
# MAGIC Reusing the same two Genies keeps semantic-layer drift to a minimum.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Compute model — warehouse sizing per concurrent chat
# MAGIC
# MAGIC ### How Genie consumes compute
# MAGIC
# MAGIC Each Genie question issues **one SQL statement** to the bound warehouse. Latency = (LLM SQL gen ≈ 2–4 s) + (warehouse exec ≈ 0.5–10 s on this dataset shape).
# MAGIC
# MAGIC ### Sizing heuristic (back-of-envelope for Corp Planning)
# MAGIC
# MAGIC - Active users at any moment ≈ **5–8% of named users**. For 5,000 users → ~250–400 active concurrents at peak.
# MAGIC - Average inter-question gap per active user ≈ 60s.
# MAGIC - **Peak QPS ≈ active / 60** → 4–7 QPS sustained, 10–15 QPS bursty.
# MAGIC - Avg statement runtime on metric views over this dataset: ≈ 1.5 s.
# MAGIC - **Peak concurrent statements ≈ QPS × runtime** → 6–25 concurrent at burst.
# MAGIC
# MAGIC ### Warehouse choice
# MAGIC
# MAGIC | Option | When |
# MAGIC |---|---|
# MAGIC | **Pro Serverless, Medium, multi-cluster 1–4** | Default. Scale-up on burst, auto-stop 10m. |
# MAGIC | **Pro Serverless, Large, multi-cluster 1–6** | Heavy fan-out (TPCH-class joins, large fact scans). |
# MAGIC | **Dedicated warehouse per BU** | Only if a BU drives >40% of total chats AND wants its own cost line. |
# MAGIC
# MAGIC ### Code: create the corp-planning warehouse via SDK

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import EndpointInfoWarehouseType, CreateWarehouseRequestWarehouseType

w = WorkspaceClient()

WAREHOUSE_NAME = "corp-planning-genie"

def ensure_warehouse(name: str):
    for wh in w.warehouses.list():
        if wh.name == name:
            print(f"Warehouse exists: {name} ({wh.id})")
            return wh
    wh = w.warehouses.create(
        name=name,
        cluster_size="Medium",
        min_num_clusters=1,
        max_num_clusters=4,
        auto_stop_mins=10,
        enable_serverless_compute=True,
        warehouse_type=CreateWarehouseRequestWarehouseType.PRO,
    ).result()
    print(f"Warehouse created: {name} ({wh.id})")
    return wh

# Uncomment to create:
# wh = ensure_warehouse(WAREHOUSE_NAME)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. API quotas — Conversation API + Supervisor endpoint
# MAGIC
# MAGIC ### Conversation API
# MAGIC
# MAGIC | Limit | Default | Comment |
# MAGIC |---|---|---|
# MAGIC | Queries per minute, per workspace | ~5 QPM (free tier baseline) | **Insufficient for 5k users.** File a request to raise. |
# MAGIC | Result rows | 5,000 per response | Enough for analytical UX; truncate larger queries client-side. |
# MAGIC | Polling | Use exponential backoff (1s → 2s → 4s → max 8s) | Avoid hammering `/messages/{id}`. |
# MAGIC
# MAGIC **Action item:** open a Databricks support ticket pre-rollout asking for **300+ QPM** on the Conversation API for the target workspace, citing the named-user count.
# MAGIC
# MAGIC ### Supervisor endpoint
# MAGIC
# MAGIC | Knob | Recommendation |
# MAGIC |---|---|
# MAGIC | Provisioned throughput | Start with auto-scaling; convert to provisioned only if p95 latency > 5 s. |
# MAGIC | Min replicas | 1 (cold-start ok for Corp Planning's inter-meeting traffic shape). |
# MAGIC | Scale-to-zero | OFF for prod (avoid 30s wake on the first morning question of the day). |
# MAGIC
# MAGIC ### Client-side patterns
# MAGIC
# MAGIC ```python
# MAGIC import time, random
# MAGIC def with_backoff(fn, max_attempts=6):
# MAGIC     for attempt in range(max_attempts):
# MAGIC         try:
# MAGIC             return fn()
# MAGIC         except Exception as e:
# MAGIC             if "429" not in str(e) and "rate" not in str(e).lower():
# MAGIC                 raise
# MAGIC             time.sleep(min(2 ** attempt, 8) + random.random())
# MAGIC     raise RuntimeError("rate-limited")
# MAGIC ```

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Persistence — where chat history lives
# MAGIC
# MAGIC | Need | Where |
# MAGIC |---|---|
# MAGIC | "Show my last 10 questions" | Genie has built-in 30-day history per user — usually enough. |
# MAGIC | Long-term, queryable user-history (BI on usage) | Stream via system.access tables OR mirror to **Lakebase** Postgres for sub-second user lookups. |
# MAGIC | Archive of every (question, sql, result) for compliance | Bronze table populated by a daily Lakeflow job that reads from system.access + the supervisor endpoint logs. |
# MAGIC
# MAGIC ### Lakebase pattern (sketch)
# MAGIC
# MAGIC ```python
# MAGIC # 1. Provision a Lakebase Postgres instance for "chat history".
# MAGIC # 2. Create table chat_history(user_id, ts, question, supervisor_tile, latency_ms, ok bool).
# MAGIC # 3. Subscribe to the supervisor endpoint inference table (auto-created by Mosaic AI).
# MAGIC # 4. Daily Lakeflow MERGE pushes the last 24h of inference rows into Lakebase.
# MAGIC ```
# MAGIC See the `databricks-lakebase-provisioned` skill for the full pattern.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Monitoring + cost — system tables
# MAGIC
# MAGIC ### Genie-side QPS + latency

# COMMAND ----------

# Daily Genie chats per space (last 14 days). Requires system.access enabled.
display(spark.sql("""
SELECT
  DATE(event_time)                                       AS day,
  request_params['space_id']                             AS space_id,
  COUNT(*)                                               AS chats,
  AVG(response_status_code = '200')                      AS success_rate
FROM system.access.audit
WHERE service_name = 'genie'
  AND action_name IN ('startConversation', 'createMessage')
  AND event_time > current_date() - INTERVAL 14 DAYS
GROUP BY ALL
ORDER BY day DESC, chats DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Warehouse spend attributable to Genie

# COMMAND ----------

display(spark.sql("""
WITH genie_warehouse AS (
  SELECT id FROM (VALUES ('REPLACE_WITH_WAREHOUSE_ID')) AS t(id)
)
SELECT
  DATE(usage_start_time)                                 AS day,
  SUM(usage_quantity * list_prices.pricing.default)      AS dbu_spend_usd
FROM system.billing.usage u
LEFT JOIN system.billing.list_prices list_prices
  USING (sku_name, cloud, currency_code, usage_unit)
WHERE u.usage_metadata.warehouse_id IN (SELECT id FROM genie_warehouse)
  AND u.usage_start_time > current_date() - INTERVAL 30 DAYS
GROUP BY ALL
ORDER BY day DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Supervisor endpoint usage

# COMMAND ----------

# Inference table is auto-created at `<endpoint_name>_payload` in the workspace catalog when payload logging is on.
display(spark.sql("""
SELECT DATE(timestamp_ms / 1000) AS day,
       COUNT(*) AS calls,
       AVG(latency_ms) AS avg_latency_ms,
       APPROX_PERCENTILE(latency_ms, 0.95) AS p95_latency_ms
FROM main.default.corp_planning_supervisor_payload  -- adjust to your endpoint payload table
WHERE timestamp_ms > unix_millis(current_date() - INTERVAL 14 DAYS)
GROUP BY ALL
ORDER BY day DESC
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Built-in Genie monitoring tab
# MAGIC
# MAGIC Open the space → **Monitor** tab. It surfaces:
# MAGIC - Most-asked questions
# MAGIC - Failed responses (great signal for adding sample queries)
# MAGIC - User satisfaction thumbs
# MAGIC
# MAGIC Review weekly with the BU SME who owns the space.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Cost guardrails
# MAGIC
# MAGIC | Lever | Effect |
# MAGIC |---|---|
# MAGIC | Genie space-level **query timeout** (default 60s) | Caps runaway joins. |
# MAGIC | Warehouse **auto-stop 10m** | Most idle savings. |
# MAGIC | **Materialize** the metric views | Reduces per-query CPU. See `materialization` block in YAML reference. |
# MAGIC | **Budget alert** on the Genie warehouse via system.billing | Alert before invoice pain. |

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. GenieOps rollout pattern (the human side)
# MAGIC
# MAGIC **Phase the rollout, don't big-bang.**
# MAGIC
# MAGIC | Phase | Weeks | Audience | Goal |
# MAGIC |---|---|---|---|
# MAGIC | 0. Pilot | 1–2 | 25–50 power users from one BU | Validate accuracy, capture top-100 real questions |
# MAGIC | 1. BU lead | 3–6 | One full BU (~500 users) | Stress-test warehouse, fix top-3 wrong-answer patterns |
# MAGIC | 2. Multi-BU | 7–10 | 2–3 BUs (~1,500 users) | Stress IdP/SCIM, monitor cost per chat |
# MAGIC | 3. Org-wide | 11+ | 5,000 users | Full GA |
# MAGIC
# MAGIC **Champion model.** Designate one **SME** per Genie space + 1 **GenieOps lead** overall. SMEs review the Monitor tab weekly and add at least 1 new sample query per failure cluster.
# MAGIC
# MAGIC **Certified-question lifecycle.**
# MAGIC ```
# MAGIC user asks → fails → SME reviews → SME drafts SQL → certifies as sample query → re-test → ship
# MAGIC ```
# MAGIC Target: **<5 days** from new failure pattern to certified sample query.
# MAGIC
# MAGIC **Cadence.**
# MAGIC - Weekly: SME review of Monitor tab + benchmark notebook 04 against current spaces.
# MAGIC - Monthly: GenieOps lead presents accuracy + cost trend to BU stakeholders.
# MAGIC - Quarterly: Re-baseline benchmark (notebook 04) and decide whether to split spaces (more domains) or merge (consolidation).

# COMMAND ----------

# MAGIC %md
# MAGIC ## 8. The customer-specific asks list
# MAGIC
# MAGIC Things to confirm with the customer's infrastructure / IT team before GA:
# MAGIC
# MAGIC - [ ] SCIM source group: `Corp Planning Users` (or BU-specific) → workspace
# MAGIC - [ ] Network: Conversation API + serving endpoints reachable from the customer's browsers (PrivateLink if required)
# MAGIC - [ ] Conversation API quota raise filed
# MAGIC - [ ] Workspace token TTLs reviewed (impacts Databricks One session length)
# MAGIC - [ ] Cost center / billing tag set on the Genie warehouse
# MAGIC - [ ] PII review on the bound tables (none expected for Corp Planning, but document the decision)
# MAGIC - [ ] BU SMEs identified (one per Genie + supervisor)
# MAGIC - [ ] Pilot list (25–50 power users) confirmed

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** This is the operating playbook the customer can lift into their internal rollout doc. Next: notebook **09** — Genie Workbench (live demo).
