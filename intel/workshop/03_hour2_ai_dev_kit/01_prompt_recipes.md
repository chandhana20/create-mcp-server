# Prompt recipes — the 5 prompts that recreate hour 1 (and more)

> Drop these into Claude Code / Cursor / GitHub Copilot agent mode in VS Code. Each prompt assumes the AI Dev Kit skills are loaded.

## Recipe 1 — Create the Genie space from scratch

```
Using the databricks-genie skill:

1. Inspect the schema of every table under workshop.corp_planning
2. Create a Genie space called "intel-corp-planning" with all 10 tables.
3. Use this description for the space:

   Intel corporate planning - supply, demand, yield/binning, capacity by BU.
   - dim_business_unit, dim_product, dim_customer, dim_fab, dim_quarter
   - fact_demand_forecast (rolling forecast)
   - fact_orders (committed demand; ordered_units - fulfilled_units = unfulfilled)
   - fact_supply_plan (planned wafer starts / die / units by fab)
   - fact_yield (per-lot yield + bin distribution + forecast values)
   - fact_capacity (capacity vs loaded by BU/fab/quarter)

4. Add these 3 sample questions:
   - Which product families are experiencing the largest yield variance from forecast?
   - Which customer segments and product families have the highest unfulfilled demand?
   - What is the demand trend by BU for the next 4 quarters, and how does that compare to capacity loading?

5. Print the space URL.
```

## Recipe 2 — Add the semantic layer

```
Using the databricks-genie skill, do all of the following on the
intel-corp-planning Genie space:

1. Verify these UC metric views exist (create them if missing):
   workshop.corp_planning.mv_orders, mv_yield, mv_demand, mv_capacity.
   Use the YAML from this repo at workshop/02_hour1_programmatic_genie/02_metric_views.sql
   as the source of truth.

2. Add 6 verified parametric queries from
   workshop/02_hour1_programmatic_genie/03_parametric_sample_queries.py
   as certified queries on the space.

3. Set the space instructions to the combined text from
   workshop/02_hour1_programmatic_genie/04_instructions.py.

4. Run the 3 anchor benchmark questions (in step 4 of recipe 1) once each
   and print the SQL Genie produced.
```

## Recipe 3 — Build a Supervisor that uses the Genie space

```
Using the agent-bricks skill, create a Multi-Agent Supervisor named
"intel-corp-planning-supervisor" with three agents:

Agent 1 - Corp Planning Genie:
  type: genie_space
  identifier: <space_id of intel-corp-planning>
  description: "Use for ANY question that requires a SQL answer over Intel
  corp planning data: yield variance, unfulfilled demand, capacity loading,
  forecast vs orders. Always prefer this for numerical questions."

Agent 2 - Knowledge Assistant (if available):
  type: knowledge_assistant
  identifier: <tile_id of any KA over Intel SOP/policy docs>
  description: "Use for questions about supply chain processes, escalation
  paths, planning policy. Not for numerical answers."

Agent 3 - General SQL fallback:
  type: uc_function
  identifier: workshop.corp_planning.run_sql
  description: "Last resort - executes arbitrary SQL when Genie can't answer."

The supervisor's instructions:
"You are an Intel corp planning assistant. For any quantitative question
prefer Agent 1. For policy/SOP questions prefer Agent 2. Use Agent 3 only
when both fail. Always cite the agent that produced the number."

After creation, deploy the supervisor as a serving endpoint and print the
endpoint URL.
```

## Recipe 4 — Wrap as a Custom MCP server (Databricks App)

```
Using the databricks-app-python skill:

1. Scaffold a FastMCP-based MCP server in ./intel-mcp-server using the
   Databricks Apps Python template.

2. Write mcp_tools.yaml with these tools:
   - name: ask_corp_planning_genie
     type: GENIE
     identifier: <space_id>
     description: "Ask Intel corp planning data questions in natural language"

   - name: get_yield_lot_detail
     type: UC_FUNCTION
     identifier: workshop.corp_planning.get_yield_lot_detail
     description: "Get yield + bin breakdown for a specific lot_id"

   - name: get_unfulfilled_orders_for_customer
     type: UC_FUNCTION
     identifier: workshop.corp_planning.get_unfulfilled_orders_for_customer
     description: "Get all unfulfilled orders for a given customer_id"

3. Add OAuth passthrough for user identity (x-forwarded-access-token).
4. Deploy with w.apps.deploy_and_wait().
5. Print the MCP endpoint URL.
```

## Recipe 5 — Connect the MCP server to Claude Desktop

```
Generate a Claude Desktop config snippet for ~/Library/Application
Support/Claude/claude_desktop_config.json that connects to the MCP server
at <endpoint_url>. Use a Databricks PAT for auth (read from $DATABRICKS_TOKEN).

Validate the snippet by sending a tools/list request and printing the
discovered tools.
```

## Recipe 6 — (stretch) Run the benchmark from inside the IDE

```
Using mlflow-evaluation skill:

1. Open workshop/02_hour1_programmatic_genie/05_benchmark_eval.py
2. Run it against intel-corp-planning, log to MLflow experiment
   "/Shared/intel-genie-benchmark", run name "from-ide-{today}".
3. Print accuracy + metric_view_usage from the run.
4. If accuracy < 0.7, list the failed questions and propose 2 verified
   queries that would close the biggest gaps.
```

---

## Why prompt recipes matter for Intel

Every Intel team owns a different Genie space. The recipes above are the
"Dockerfiles" for those spaces — the same prompt produces the same space
across teams. Treat them as artifacts to check into your repos. When the
prompt is the unit of reproducibility, anyone with VS Code + skills can
rebuild a space from scratch in minutes.
