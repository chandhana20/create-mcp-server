# Databricks notebook source
# MAGIC %md
# MAGIC # Intel Workshop — Build a Genie, Tune It, Supervise It, Ship an App
# MAGIC
# MAGIC **2 hrs.** You will: build 1 Genie space from a prompt → tune it with evals (40%→90%) →
# MAGIC put a Supervisor (MAS) over it + the Supply Chain golden space → query it from a Streamlit app.
# MAGIC
# MAGIC Pick **Sales** or **Finance** at the top. Everything is parameterized — swap the catalog/schema for this workspace.

# COMMAND ----------

# MAGIC %md ## 0 · Setup (1 min)

# COMMAND ----------

dbutils.widgets.text("catalog", "serverless_pjv2uu_catalog", "Catalog")
dbutils.widgets.text("schema", "intel_workshop", "Schema")
dbutils.widgets.dropdown("domain", "sales", ["sales", "finance"], "Your domain")
dbutils.widgets.text("warehouse_id", "", "SQL Warehouse ID")
dbutils.widgets.text("golden_space_id", "", "Supply Chain golden space ID")
dbutils.widgets.text("my_space_id", "", "Your space ID (fill after Block 3)")
dbutils.widgets.text("supervisor_endpoint", "", "Supervisor endpoint (fill after Block 5)")

CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
DOMAIN = dbutils.widgets.get("domain")
FQ = f"{CATALOG}.{SCHEMA}"
print(f"Working in {FQ} as domain={DOMAIN}")

# COMMAND ----------

# MAGIC %pip install -U databricks-sdk openai mlflow
# MAGIC %restart_python

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1 · Orient (10 min)
# MAGIC Open the **Schema Map** dashboard first. Key dims that trip people up on synthetic data:
# MAGIC **BU = CCG / DCAI / NEX**, segments, sites; monthly grain; span **2024-01 → 2026-03**.
# MAGIC Seeded storyline: DCAI demand spike → capacity overload → backlog; CCG yield dip (Core Ultra 9 285) → margin miss.

# COMMAND ----------

SALES_VIEWS = ["mv_sales", "mv_demand_forecast", "mv_channel"]
FINANCE_VIEWS = ["mv_pnl", "mv_plan_variance", "mv_cost_variance", "mv_opex"]
MY_VIEWS = SALES_VIEWS if DOMAIN == "sales" else FINANCE_VIEWS

for v in MY_VIEWS:
    print(f"\n=== {FQ}.{v} ===")
    display(spark.sql(f"DESCRIBE {FQ}.{v}"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2 · Tour the golden space (10 min)
# MAGIC Open the **Supply Chain (golden)** Genie space (`golden_space_id`). Read its **instructions**,
# MAGIC **example SQL**, **column comments**, and **benchmarks** — this is the template your build should match.
# MAGIC Facilitator demo: run a benchmark → hit an "extra rows" failure → add an answer-shape instruction → re-run → pass.

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3 · Build v1 with Genie Code (25 min)
# MAGIC In the **Genie Code** chat, paste the prompt for your domain (swap `<CATALOG>.<SCHEMA>` first).
# MAGIC Then paste the resulting **space ID** into the `my_space_id` widget and run the verify cell below.
# MAGIC
# MAGIC ### Sales & Marketing — build v1
# MAGIC ```
# MAGIC Create a Genie space titled "Intel Workshop - Sales & Marketing (my build)" for Intel Products demand & bookings analytics.
# MAGIC
# MAGIC Ground it ONLY on these governed metric views (no bronze/fact tables; query measures with MEASURE()):
# MAGIC - <CATALOG>.<SCHEMA>.mv_sales
# MAGIC - <CATALOG>.<SCHEMA>.mv_demand_forecast
# MAGIC - <CATALOG>.<SCHEMA>.mv_channel
# MAGIC Use each view's existing Unity Catalog column comments as the field descriptions. For exact measure/dimension names, read the Schema Map / data dictionary for this schema.
# MAGIC
# MAGIC Instructions to include:
# MAGIC - Serves Intel Products across BUs CCG / DCAI / NEX, segments (Client OEM, Server OEM, Hyperscaler, Distribution, Comms) and regions. Monthly grain via period_month; data spans 2024-01 to 2026-03; report the most recent period unless asked.
# MAGIC - All sources are metric views - always use MEASURE(<measure>) and GROUP BY the dimensions; never SUM()/AVG() a measure yourself, and never wrap a dimension in MEASURE().
# MAGIC - Answer shape: for singular/superlative questions (which, the most/highest/lowest, top) return exactly ONE row (LIMIT 1) and only the column(s) asked; for by-month/by-BU/by-segment questions return one row per group; keep outputs minimal.
# MAGIC - Definitions: unfulfilled demand = ordered - shipped; ASP = realized average selling price; forecast bias = (forecast - actual)/actual; weeks of inventory = channel inventory / avg weekly sell-through.
# MAGIC
# MAGIC Add these as example question -> SQL pairs:
# MAGIC - Which segments/products have the highest unfulfilled demand?
# MAGIC - What are the demand signals for the next 2-4 quarters? (forecast vs actual + bias by product)
# MAGIC - Where is channel inventory building? (weeks-of-inventory by distributor/product)
# MAGIC - Book-to-bill by BU for the latest quarter
# MAGIC
# MAGIC Sample (starter) questions for the UI: the four above, phrased for one click.
# MAGIC
# MAGIC When built, run it against my benchmark questions and report the accuracy.
# MAGIC ```
# MAGIC
# MAGIC ### Finance — build v1
# MAGIC ```
# MAGIC Create a Genie space titled "Intel Workshop - Finance (my build)" for Intel Products P&L & corp-planning analytics.
# MAGIC
# MAGIC Ground it ONLY on these governed metric views (no bronze/fact tables; query measures with MEASURE()):
# MAGIC - <CATALOG>.<SCHEMA>.mv_pnl
# MAGIC - <CATALOG>.<SCHEMA>.mv_plan_variance
# MAGIC - <CATALOG>.<SCHEMA>.mv_cost_variance
# MAGIC - <CATALOG>.<SCHEMA>.mv_opex
# MAGIC Use each view's existing Unity Catalog column comments as the field descriptions. For exact measure/dimension names, read the Schema Map / data dictionary for this schema.
# MAGIC
# MAGIC Instructions to include:
# MAGIC - Serves Intel Products across BUs CCG / DCAI / NEX, products and regions. Monthly grain via period_month; data spans 2024-01 to 2026-03; report the most recent period unless asked.
# MAGIC - All sources are metric views - always use MEASURE(<measure>) and GROUP BY the dimensions; never SUM()/AVG() a measure yourself, and never wrap a dimension in MEASURE().
# MAGIC - Answer shape: for singular/superlative questions (which, the most/highest/lowest, top) return exactly ONE row (LIMIT 1) and only the column(s) asked; for by-month/by-BU/by-product questions return one row per group; keep outputs minimal.
# MAGIC - Definitions: gross margin % = gross margin / revenue; plan-vs-actual variance = actual - plan (and as % of plan); cost/PPV variance = (actual unit cost - standard) * units; opex vs budget = actual - budget.
# MAGIC
# MAGIC Add these as example question -> SQL pairs:
# MAGIC - Which BUs/products are missing gross-margin plan?
# MAGIC - What is the cost variance on the new client node (Core Ultra 9 285)?
# MAGIC - Revenue variance vs plan by quarter
# MAGIC - Opex vs budget by function for the latest quarter
# MAGIC
# MAGIC Sample (starter) questions for the UI: the four above, phrased for one click.
# MAGIC
# MAGIC When built, run it against my benchmark questions and report the accuracy.
# MAGIC ```

# COMMAND ----------

# Verify your new space answers via the Genie Conversation API
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()
MY_SPACE = dbutils.widgets.get("my_space_id")

def ask_genie(space_id, question):
    msg = w.genie.start_conversation_and_wait(space_id, question)
    out = []
    for a in (msg.attachments or []):
        if a.text:
            out.append(a.text.content)
        if a.query:
            out.append(f"SQL:\n{a.query.query}")
    return "\n".join(out) or "(no attachment returned)"

if MY_SPACE:
    q = "Which segments/products have the highest unfulfilled demand?" if DOMAIN == "sales" \
        else "Which BUs/products are missing gross-margin plan?"
    print(ask_genie(MY_SPACE, q))
else:
    print("Set my_space_id widget after building in Genie Code.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4 · Baseline + tune with evals (20 min)
# MAGIC **Primary path — Genie Workbench:** open Workbench → select your space → run **IQ scan** + **benchmark pass**.
# MAGIC Record your starting accuracy (your "40%"). Read the judge's failure reasons, then paste the **Tune prompt**
# MAGIC into Genie Code, apply fixes, re-run. Repeat until it plateaus.
# MAGIC
# MAGIC ### Tune prompt (Genie Code)
# MAGIC ```
# MAGIC Benchmark scored N%. For each FAILED question, show me Genie's generated SQL vs the ground-truth result and the judge's reason code. Then propose instruction/example fixes - especially:
# MAGIC - Answer shape (too many rows / extra columns -> add a LIMIT 1 / named-column instruction or example).
# MAGIC - Which metric view to use (wrong/empty result -> steer to the right view; for cross-subject, never join metric views - use a conformed *_overview view).
# MAGIC Apply the fixes and re-run the benchmark; report the new accuracy. Repeat until accuracy plateaus.
# MAGIC ```
# MAGIC
# MAGIC **3 levers:** (1) answer-shape → `LIMIT 1` + named column; (2) cross-subject → one `*_overview` view, never join metric views; (3) grain → raw path when a view can't serve it.

# COMMAND ----------

# Fallback harness (use if Genie Workbench is unreachable): ask each benchmark Q, judge with ai_query.
SEED_GROUND_TRUTH = {
    "sales": [
        "Which segments/products have the highest unfulfilled demand?",
        "Where is channel inventory building?",
        "Book-to-bill by BU for the latest quarter",
    ],
    "finance": [
        "Which BUs/products are missing gross-margin plan?",
        "Revenue variance vs plan by quarter",
        "Opex vs budget by function for the latest quarter",
    ],
}

if MY_SPACE:
    for q in SEED_GROUND_TRUTH[DOMAIN]:
        print(f"\nQ: {q}\n{ask_genie(MY_SPACE, q)}")
else:
    print("Set my_space_id to run the fallback harness.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5 · Supervisor — AgentBricks MAS (25 min)
# MAGIC Create a **Multi-Agent Supervisor** over **2 genies**: your space + the Supply Chain golden.
# MAGIC In **Agents → Multi-Agent Supervisor**, add both spaces and paste the routing instructions below.
# MAGIC When it deploys, copy the **serving endpoint name** into the `supervisor_endpoint` widget.
# MAGIC
# MAGIC ### Routing instructions
# MAGIC ```
# MAGIC You coordinate Genie spaces for Intel Products corp planning. Route each question to the space whose
# MAGIC domain matches; decompose cross-domain questions and combine the answers; respect each space's UC permissions.
# MAGIC - yield / binning / capacity / backlog -> Supply Chain
# MAGIC - margin / plan-vs-actual / cost variance / opex -> Finance
# MAGIC - ASP / bookings / unfulfilled demand / channel inventory -> Sales
# MAGIC - "connect the DCAI demand spike to the gross-margin miss" -> decompose across spaces, combine.
# MAGIC ```
# MAGIC
# MAGIC > Facilitators can pre-create the MAS programmatically; pattern ref:
# MAGIC > `RamVegiraju/databricks-samples/.../AgentBricks/ManagedSupervisor`.

# COMMAND ----------

# Query the supervisor endpoint — the cross-domain storyline question
ENDPOINT = dbutils.widgets.get("supervisor_endpoint")
if ENDPOINT:
    resp = w.serving_endpoints.query(
        name=ENDPOINT,
        messages=[{"role": "user",
                   "content": "Connect the DCAI demand spike to the gross-margin miss. "
                              "Where are we capacity-constrained and what's the margin impact?"}],
    )
    print(resp.choices[0].message.content if resp.choices else resp.as_dict())
else:
    print("Set supervisor_endpoint after the MAS deploys.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6 · Ship the app (App + share-out, see app/ folder)
# MAGIC Deploy the Streamlit chat app that talks to your supervisor endpoint:
# MAGIC ```
# MAGIC databricks apps deploy intel-workshop-app --source-code-path <workspace path to app/>
# MAGIC ```
# MAGIC Set the app's `SUPERVISOR_ENDPOINT` env var to your endpoint name (see `app/app.yaml`).
# MAGIC **Share-out:** report your before→after accuracy and the one tuning change that moved it most.
