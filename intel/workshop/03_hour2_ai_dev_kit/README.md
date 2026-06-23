# Hour 2 — AI Dev Kit + Agents + MCP (in VS Code)

**Owner:** Ram (CP supports — driving from the Databricks side and screen-share when Intel volunteers)
**Time:** 13:30–14:30 (60 min)
**Audience:** Same Intel team. Goal is they leave with a working pattern for "I prompted my IDE and got a Genie space + agent + MCP server."

## Story arc

1. **Set up AI Dev Kit + skills in VS Code** (~10 min)
2. **Use a single prompt** to recreate the Genie space from hour 1 — show prompt → tools → space (~10 min)
3. **Wrap it as a Knowledge-augmented Supervisor** — Genie + KA + (optional) Vector Search under one supervisor agent (~15 min)
4. **Custom MCP server** bundling Genie + UC Functions, deployed as a Databricks App (~15 min)
5. **External MCP agent** — connect the same MCP server from Claude Desktop and Cursor (~10 min)

## Files in this directory

| File | What it does |
|---|---|
| `00_setup_ai_dev_kit.md` | Pre-work + setup — VS Code, skills install, auth, sanity check |
| `01_prompt_recipes.md` | Tested prompt templates — Genie / KA / Supervisor / MCP |
| `02_supervisor_lab.md` | Step-by-step supervisor build using prompts only |
| `03_mcp_server_lab.md` | Custom MCP server lab — bundles Genie + UC funcs (reuses `intel/intel_mcp_demo` work) |
| `04_external_mcp_lab.md` | Connect from Claude Desktop / Cursor / external client |
| `05_business_user_takehome.md` | What the workshop attendees can replay solo on their own data |

## Stretch goal (if Intel allows real data)

Volunteer screen-shares and we walk them through:
1. `databricks-genie` skill prompt to create a space against *their* tables
2. Run the benchmark harness from hour 1 against it
3. Wrap it in a Supervisor and ship as MCP — all from the IDE

If real data is off-limits, fall back to extending the synthetic corp-planning Genie space.
