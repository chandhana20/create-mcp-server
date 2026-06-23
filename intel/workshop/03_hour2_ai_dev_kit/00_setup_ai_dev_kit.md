# Hour 2 setup — AI Dev Kit + Databricks skills in VS Code

> Pre-work the Intel team should complete before lunch (12:00). If anyone misses it, this is also the first 10 minutes of hour 2.

## Why we use AI Dev Kit

It's a curated set of **Databricks skills** for Claude Code / Cursor / GitHub Copilot in agent mode. Each skill is a markdown file that teaches the IDE assistant Databricks-specific patterns: SDK calls, REST endpoints, best practices, and known gotchas.

Repo: `databricks/ai-dev-kit` ([github](https://github.com/databricks/ai-dev-kit))

For this workshop, the relevant skills are:

| Skill | What it teaches |
|---|---|
| `databricks-genie` | Create + curate Genie spaces, Conversation API |
| `agent-bricks` | Knowledge Assistants, Genie spaces, Multi-Agent Supervisors |
| `databricks-app-python` | Build/deploy Databricks Apps (Streamlit/FastAPI/Dash) |
| `mlflow-evaluation` | Set up evaluation harness, scorers, traces |
| `synthetic-data-generation` | Generate test data fast |
| `databricks-unity-catalog` | UC objects, governance, audit |

## 1. Install

```bash
git clone https://github.com/databricks/ai-dev-kit
cd ai-dev-kit
./databricks-skills/install_skills.sh
```

This creates `.claude/skills/` (or `.cursor/rules/`, depending on IDE) with all skills loaded.

## 2. Configure Databricks auth in VS Code

```bash
databricks auth login --host https://e2-demo-field-eng.cloud.databricks.com
# Pick the workshop profile when prompted
databricks current-user me
# should print your user info
```

If using OAuth/PAT for the SDK, set:

```bash
export DATABRICKS_HOST="https://<workspace>.cloud.databricks.com"
export DATABRICKS_TOKEN="<your-token>"
```

> For Intel: when running on Intel's workspace, swap host + token. The skills are workspace-agnostic.

## 3. Sanity check — talk to the IDE

In Claude Code / Cursor, prompt:

```
What Databricks skills do you have loaded? List them with one-line summaries.
```

You should get the 15-skill list back. If not, the skills directory isn't being picked up — check `.claude/skills/` exists at your project root.

Then prompt:

```
Using databricks-genie, list my Genie spaces and pick the one named
'intel-corp-planning'. Print its space_id and warehouse_id.
```

If that returns the space we built in hour 1, you're ready.

## 4. Required tooling

- VS Code (or Cursor) latest
- `databricks-cli` v0.270+ (`databricks --version`)
- Python 3.11+ with `uv` or pip
- Optional: `bun` for the apps lab

## 5. What "agent mode" means in your IDE

When you prompt with a Databricks task, the IDE assistant:
1. Reads the relevant skill
2. Decides which MCP tool / SDK call to make
3. Asks for confirmation before mutating anything (create_or_update, deploy)
4. Returns the result + the diff

Approve mutating actions explicitly. *Do not* let the agent run destructive commands without review.

## 6. Common setup failures

| Symptom | Fix |
|---|---|
| "No skills loaded" | `.claude/skills/` not at workspace root — re-run `install_skills.sh` from the project dir |
| "Could not authenticate" | Run `databricks auth login` again, pick the right profile |
| "Genie space not found" | Hour 1 didn't run — run `02_hour1_programmatic_genie/01_create_genie_programmatic.py` first |
| "Permission denied creating space" | Need workspace admin grant for Genie space creation; talk to your admin |
