# Lab — External MCP agents (Claude Desktop / Cursor) (10 min)

> Connect outside-Databricks tools to the same MCP server we deployed in lab 3. This is the proof that Intel can build once, consume everywhere.

## What we show

1. Claude Desktop calling the MCP server
2. Cursor calling the same MCP server
3. (Optional) A standalone Python agent (no IDE) calling the MCP server

All four (AI Playground, Claude Desktop, Cursor, custom Python) hit the *same* HTTPS endpoint. UC enforces who can call what.

## Step 1 — Get a Databricks PAT

```bash
databricks configure --host https://<workspace>.cloud.databricks.com
```

Or generate one manually in User Settings → Access Tokens.

> In production use OAuth, not PAT — but for cross-tool experimentation a short-lived PAT is fine.

## Step 2 — Claude Desktop config

Open `~/Library/Application Support/Claude/claude_desktop_config.json` (Mac) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows). Add:

```json
{
  "mcpServers": {
    "intel-corp-planning": {
      "url": "https://intel-mcp-server-<workspace>.cloud.databricksapps.com/mcp/",
      "headers": {
        "Authorization": "Bearer <DATABRICKS_TOKEN>"
      }
    }
  }
}
```

Restart Claude Desktop. The corp planning tools should appear under the wrench/tool icon.

Test: *"Using the intel-corp-planning tools, what is total unfulfilled DCAI demand?"*

## Step 3 — Cursor config

In Cursor: `Settings → Features → MCP Servers → Add`. Same URL + Authorization header format.

Test the same prompt in Cursor's chat. Both should produce the same answer with the same SQL.

## Step 4 — Standalone Python agent (optional)

For Intel teams that want to embed this in their own tool:

```python
# pip install fastmcp anthropic
import anthropic, os
from fastmcp.client import Client

mcp_url = "https://intel-mcp-server-<workspace>.cloud.databricksapps.com/mcp/"
token   = os.environ["DATABRICKS_TOKEN"]

with Client(mcp_url, headers={"Authorization": f"Bearer {token}"}) as mcp:
    tools = mcp.list_tools()
    anthropic_tools = [
        {"name": t.name, "description": t.description,
         "input_schema": t.inputSchema} for t in tools]

    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-opus-4-7",
        max_tokens=2048,
        tools=anthropic_tools,
        messages=[{"role":"user",
                   "content":"Show capacity utilization for DCAI next quarter."}],
    )

    for block in msg.content:
        if block.type == "tool_use":
            result = mcp.call_tool(block.name, block.input)
            print(result)
```

## Step 5 — Show the audit trail

Open `system.access.audit` and run:

```sql
SELECT event_time, user_identity.email, action_name, request_params
FROM   system.access.audit
WHERE  service_name IN ('genie','unityCatalog')
  AND  event_time >= NOW() - INTERVAL 30 MINUTE
ORDER  BY event_time DESC
LIMIT  20;
```

Show each external-agent call landed in audit with the user's email — proof that OAuth passthrough is working and that Intel keeps full lineage even when the tool is called from outside Databricks.

## Talk-track close

> *"You can build once on Databricks and consume everywhere. The semantic layer + verified queries + Genie space lives once in UC. The MCP server makes it consumable from any agent — AI Playground today, Claude Desktop tomorrow, your own Slack bot the day after. The audit + governance story stays the same in every case because UC is the identity layer."*

Bridge to closing 30 minutes (next-steps + recommendations): collect the
volunteers' real-world questions and offer to repeat this exact loop on
their data, post-workshop.
