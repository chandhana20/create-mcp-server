# Databricks notebook source
# MAGIC %md
# MAGIC # 07 — Publish to Databricks One
# MAGIC
# MAGIC **Goal:** Make both Genie spaces and the Supervisor available to business users via **Databricks One** — the curated, business-user surface that ships chat, dashboards, and apps without exposing the full workspace.
# MAGIC
# MAGIC **What this notebook covers**
# MAGIC 1. Confirm Databricks One is enabled (it is, per workshop pre-check).
# MAGIC 2. Tile the two Genie spaces and the Supervisor.
# MAGIC 3. Set up groups + entitlements so end-users land directly into chat.
# MAGIC 4. Validate the Databricks One UX from a "business user" perspective.
# MAGIC
# MAGIC **References**
# MAGIC - [Databricks One overview](https://docs.databricks.com/aws/en/databricks-one/index.html)
# MAGIC - [Add resources to Databricks One](https://docs.databricks.com/aws/en/databricks-one/resources)

# COMMAND ----------

# MAGIC %pip install --quiet databricks-sdk==0.41.0
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("supply_space_id", "")
dbutils.widgets.text("demand_space_id", "")
dbutils.widgets.text("supervisor_endpoint_name", "")
dbutils.widgets.text("business_users_group", "corp-planning-users")

SUPPLY_SPACE_ID = (dbutils.widgets.get("supply_space_id")
                   or dbutils.jobs.taskValues.get(taskKey="genie_supply", key="supply_space_id", default=None))
DEMAND_SPACE_ID = (dbutils.widgets.get("demand_space_id")
                   or dbutils.jobs.taskValues.get(taskKey="genie_demand", key="demand_space_id", default=None))
SUPERVISOR_ENDPOINT = (dbutils.widgets.get("supervisor_endpoint_name")
                       or dbutils.jobs.taskValues.get(taskKey="supervisor", key="supervisor_endpoint_name", default=None))
BUSINESS_USERS_GROUP = dbutils.widgets.get("business_users_group")

assert SUPPLY_SPACE_ID and DEMAND_SPACE_ID, "Run notebooks 02 + 03 first."

from databricks.sdk import WorkspaceClient
w = WorkspaceClient()
host = w.config.host
print(f"Workspace: {host}")
print(f"Supply space: {host}/genie/rooms/{SUPPLY_SPACE_ID}")
print(f"Demand space: {host}/genie/rooms/{DEMAND_SPACE_ID}")
if SUPERVISOR_ENDPOINT:
    print(f"Supervisor:   {host}/ml/endpoints/{SUPERVISOR_ENDPOINT}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. The Databricks One mental model
# MAGIC
# MAGIC | Surface | Audience | What's shown |
# MAGIC |---|---|---|
# MAGIC | **Workspace** | Engineers, analysts, SAs | Full tree: notebooks, jobs, catalog, MLflow, etc. |
# MAGIC | **Databricks One** | Business users | A curated home: pinned dashboards, Genie spaces, AI/BI apps. No code editor, no catalog browser. |
# MAGIC
# MAGIC Users in the *business users* group log in and land directly on the Databricks One home. They never see a notebook. For a customer rolling Genie out to thousands of planners and analysts, this is the entry point.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Create the business-user group
# MAGIC
# MAGIC In real deployment this group is sync'd from the customer's IdP (Entra ID / Okta) → workspace via SCIM. For the workshop we ensure the group exists locally.

# COMMAND ----------

def ensure_group(name: str) -> str | None:
    """Workspace admin is required to CREATE groups. If we lack admin, the group is expected
    to be sync'd from the customer IdP (Entra ID / Okta) via SCIM. Look it up; warn if missing.
    """
    for g in w.groups.list():
        if g.display_name == name:
            print(f"Group exists: {name} ({g.id})")
            return g.id
    try:
        g = w.groups.create(display_name=name)
        print(f"Group created: {name} ({g.id})")
        return g.id
    except Exception as e:
        msg = str(e)
        if "403" in msg or "admin" in msg.lower() or "permission" in msg.lower():
            print(
                f"WARN: Group '{name}' does not exist and current user lacks admin to create it.\n"
                "      In production, this group syncs from the customer IdP via SCIM.\n"
                "      Skipping group/ACL steps; the rest of this notebook is UI guidance."
            )
            return None
        raise

group_id = ensure_group(BUSINESS_USERS_GROUP)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Grant the group access to the two Genie spaces
# MAGIC
# MAGIC Genie space ACLs are managed via the Permissions API.

# COMMAND ----------

def grant_genie_can_view(space_id: str, group_name: str):
    body = {
        "access_control_list": [
            {"group_name": group_name, "permission_level": "CAN_RUN"}
        ]
    }
    try:
        w.api_client.do("PATCH", f"/api/2.0/permissions/genie/{space_id}", body=body)
        print(f"Granted CAN_RUN on space {space_id} to group {group_name}")
    except Exception as e:
        print(f"WARN: could not grant on space {space_id}: {e}")

if group_id:
    grant_genie_can_view(SUPPLY_SPACE_ID, BUSINESS_USERS_GROUP)
    grant_genie_can_view(DEMAND_SPACE_ID, BUSINESS_USERS_GROUP)
else:
    print("Skipping ACL grants — group not available.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Grant the group access to the supervisor endpoint

# COMMAND ----------

if SUPERVISOR_ENDPOINT and group_id:
    body = {
        "access_control_list": [
            {"group_name": BUSINESS_USERS_GROUP, "permission_level": "CAN_QUERY"},
        ]
    }
    try:
        ep_id = w.serving_endpoints.get(SUPERVISOR_ENDPOINT).id
        w.api_client.do("PATCH", f"/api/2.0/permissions/serving-endpoints/{ep_id}", body=body)
        print(f"Granted CAN_QUERY on endpoint {SUPERVISOR_ENDPOINT} to group {BUSINESS_USERS_GROUP}")
    except Exception as e:
        print(f"(Skipped endpoint perms — {e})")
elif not SUPERVISOR_ENDPOINT:
    print("supervisor_endpoint_name not set; run notebook 06 first.")
else:
    print("Skipping endpoint perms — group not available.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Pin tiles on Databricks One
# MAGIC
# MAGIC Databricks One uses **catalog tiles** — Genie spaces, dashboards, and apps that admins pin on the Databricks One home page. Pinning is a workspace admin action via the UI today (no public REST API at the time of writing).
# MAGIC
# MAGIC ### Pin steps for this workshop
# MAGIC
# MAGIC 1. Go to **Databricks One** as a workspace admin: `{host}/databricks-one/admin/resources`
# MAGIC 2. **+ Add resource** → **Genie space** → pick `Corp Planning - Supply` → set "Show in Databricks One" = **ON**.
# MAGIC 3. Repeat for `Corp Planning - Demand`.
# MAGIC 4. **+ Add resource** → **Mosaic AI Agent** → pick `corp-planning-supervisor` (the supervisor endpoint).
# MAGIC 5. Optionally pin one or two AI/BI dashboards (Yield Performance, Demand Fulfillment) for at-a-glance views.
# MAGIC 6. Visibility → **{BUSINESS_USERS_GROUP}** → save.
# MAGIC
# MAGIC ### What the user sees
# MAGIC
# MAGIC When a member of `{BUSINESS_USERS_GROUP}` logs in:
# MAGIC - They land on `{host}/databricks-one/home`.
# MAGIC - They see three tiles: **Supply**, **Demand**, **Supervisor** (chat-first).
# MAGIC - Clicking **Supervisor** opens a chat where any of the 15 benchmark questions work.
# MAGIC - They never see Catalog, Workspace, or Workflows.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Optional: companion AI/BI dashboard
# MAGIC
# MAGIC A useful Databricks One pattern: ship a small AI/BI dashboard that uses the same metric views, so users have a *visual* version of the conversational space. Two-tile dashboard pattern:
# MAGIC
# MAGIC ```sql
# MAGIC -- Tile 1: yield variance leaderboard
# MAGIC SELECT `Product Family`, MEASURE(`Yield Variance Pct`) AS variance
# MAGIC FROM main.intel_corp_planning_chp.mv_yield_performance
# MAGIC WHERE `Year` = '2025'
# MAGIC GROUP BY ALL
# MAGIC ORDER BY variance ASC
# MAGIC LIMIT 10;
# MAGIC
# MAGIC -- Tile 2: unfulfilled demand by segment
# MAGIC SELECT `Customer Segment`, MEASURE(`Unfulfilled Units`) AS unfulfilled
# MAGIC FROM main.intel_corp_planning_chp.mv_demand_fulfillment
# MAGIC GROUP BY ALL
# MAGIC ORDER BY unfulfilled DESC;
# MAGIC ```
# MAGIC
# MAGIC Build the dashboard in `Databricks SQL → Dashboards → New`, then pin it the same way the Genie spaces are pinned.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 7. Validate as a business user
# MAGIC
# MAGIC Open `{host}/databricks-one/home` in an **incognito window** and log in as a member of `{BUSINESS_USERS_GROUP}`. Confirm:
# MAGIC
# MAGIC - The Databricks One home shows the three tiles.
# MAGIC - Clicking the Supply tile opens Genie, the user can ask questions, the warehouse is auto-attached.
# MAGIC - The Supervisor tile opens chat — try the 3-step cross-domain question from notebook 06.
# MAGIC - Catalog Explorer, Workspace, Jobs are NOT in the left rail.

# COMMAND ----------

# MAGIC %md
# MAGIC ✅ **Done.** Business users now have a single, branded surface for Corp Planning Q&A. Notebook **08** covers what it takes to scale this to 5k+ users.
