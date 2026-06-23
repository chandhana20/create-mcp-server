# Lab — Custom MCP server that bundles Genie + UC functions (15 min)

> Builds directly on the Mar 18th MCP demo (`intel/intel_mcp_demo*`). We're reusing the same pattern but pointing it at the corp planning Genie space.

## What we build

A Databricks App that exposes:

- `ask_corp_planning_genie` — the Genie space we built in hour 1, as an MCP tool
- `get_yield_lot_detail(lot_id)` — UC function for drill-down
- `get_unfulfilled_orders_for_customer(customer_id)` — UC function for drill-down
- `whoami()` — proves OAuth passthrough

Anything that speaks MCP (AI Playground, Claude Desktop, Cursor, custom Python agent) can call these tools.

## Step 0 — UC functions we'll wrap

Drop these into a SQL warehouse first (one-time setup):

```sql
USE workshop.corp_planning;

CREATE OR REPLACE FUNCTION get_yield_lot_detail(lot_id_in STRING)
RETURNS TABLE
RETURN
SELECT y.lot_id, y.lot_close_date, p.product_family, y.fab_id,
       y.wafers_in, y.die_pass, y.yield_pct, y.forecast_yield_pct,
       (y.yield_pct - y.forecast_yield_pct) AS variance_pp,
       y.bin_a_units, y.bin_b_units, y.bin_c_units
FROM   workshop.corp_planning.fact_yield y
JOIN   workshop.corp_planning.dim_product p USING (product_id)
WHERE  y.lot_id = lot_id_in;

CREATE OR REPLACE FUNCTION get_unfulfilled_orders_for_customer(customer_id_in STRING)
RETURNS TABLE
RETURN
SELECT o.order_id, o.order_date, o.target_quarter, p.product_family,
       o.ordered_units, o.fulfilled_units,
       (o.ordered_units - o.fulfilled_units) AS unfulfilled_units,
       o.order_status, o.revenue_usd
FROM   workshop.corp_planning.fact_orders o
JOIN   workshop.corp_planning.dim_product p USING (product_id)
WHERE  o.customer_id = customer_id_in
  AND  o.fulfilled_units < o.ordered_units
ORDER  BY o.order_date DESC;
```

## Step 1 — Run Recipe 4

Paste **Recipe 4** from `01_prompt_recipes.md` into Claude Code. Confirm
when prompted.

The skill will:
1. Scaffold a FastMCP project under `./intel-mcp-server/`
2. Generate `mcp_tools.yaml` with the 3 tools above
3. Add OAuth passthrough middleware (`x-forwarded-access-token`)
4. Deploy via `WorkspaceClient.apps.deploy_and_wait()`

Expected output: an MCP endpoint URL like
`https://intel-mcp-server-<workspace>.cloud.databricksapps.com/mcp/`.

## Step 2 — Test from AI Playground

1. Open AI Playground in the workshop workspace
2. Tools → Add Tool → MCP Server → paste the endpoint URL
3. Ask: *"Which customer segment has the most unfulfilled DCAI demand?"*
   - Watch the agent pick `ask_corp_planning_genie`
4. Ask: *"Show me the yield breakdown for lot LOT-0001234"*
   - Watch the agent pick `get_yield_lot_detail`
5. Ask: *"Who am I?"*
   - Watch `whoami` fire and show your identity (proves OAuth passthrough)

## Step 3 — Show the YAML for Intel

The "money shot" for Intel's tool-grouping concern is the YAML:

```yaml
tools:
  - name: ask_corp_planning_genie
    type: GENIE
    identifier: <space_id>
    description: ...

  - name: get_yield_lot_detail
    type: UC_FUNCTION
    identifier: workshop.corp_planning.get_yield_lot_detail
    description: ...

  - name: get_unfulfilled_orders_for_customer
    type: UC_FUNCTION
    identifier: workshop.corp_planning.get_unfulfilled_orders_for_customer
    description: ...
```

8–12 lines per tool. Add another tool? Add another block, redeploy.

## Step 4 — Add a non-SQL tool

This is where we beat Snowflake's MCP server. Add a Python tool the LLM can call directly:

```python
@mcp.tool()
def project_demand_with_growth(bu: str, growth_pct: float) -> dict:
    """Project demand for a BU under a growth scenario, useful for what-if planning."""
    sql = f"""
      WITH base AS (
        SELECT target_quarter, SUM(forecast_units) AS units
        FROM   workshop.corp_planning.mv_demand
        WHERE  bu_code = '{bu}'
        GROUP  BY target_quarter
      )
      SELECT target_quarter, units, units * (1 + {growth_pct}/100.0) AS projected
      FROM   base
      ORDER  BY target_quarter
    """
    return run_sql(sql)
```

Now the agent can answer *"if DCAI demand grows 20% next quarter, what's the projected unit count?"* via a Python tool that combines warehouse SQL + a parameter.

## Talk-track callouts

- **Tool grouping** — one MCP server, multiple typed tools. Snowflake's MCP can't do non-SQL.
- **Governance** — every tool is a UC object. `GRANT EXECUTE` on the function = `GRANT USE` on the tool.
- **Auth** — OAuth passthrough means user identity flows. Genie queries run as the calling user, with their UC permissions.
- **Cross-workspace** — the MCP endpoint is HTTPS. UC handles ACLs across workspaces. No "deploy in 200 workspaces" requirement.
