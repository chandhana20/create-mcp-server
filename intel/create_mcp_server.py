# Databricks notebook source
# MAGIC %md
# MAGIC # CREATE MCP SERVER - Databricks Custom MCP
# MAGIC
# MAGIC This notebook provides a **Snowflake-like `CREATE MCP SERVER` experience** on Databricks.
# MAGIC
# MAGIC Define your MCP server using a simple YAML specification, and this notebook will:
# MAGIC 1. Parse the YAML spec
# MAGIC 2. Generate the full Custom MCP server project (tools.py, app.py, main.py, utils.py, configs)
# MAGIC 3. Deploy it as a Databricks App
# MAGIC
# MAGIC ### Supported Tool Types
# MAGIC | Type | Description | Identifier |
# MAGIC |------|-------------|------------|
# MAGIC | `GENIE` | Query a Genie Space via natural language | Genie Space ID |
# MAGIC | `UC_FUNCTION` | Call a Unity Catalog function | `catalog.schema.function_name` |
# MAGIC
# MAGIC ### Syntax (inspired by Snowflake CREATE MCP SERVER)
# MAGIC ```yaml
# MAGIC mcp_server:
# MAGIC   name: "my-mcp-server"
# MAGIC   tools:
# MAGIC     - name: "ask_sales_genie"
# MAGIC       type: GENIE
# MAGIC       description: "Ask questions about sales data"
# MAGIC       identifier: "<genie_space_id>"
# MAGIC     - name: "classify_text"
# MAGIC       type: UC_FUNCTION
# MAGIC       description: "Classify text into categories"
# MAGIC       identifier: "catalog.schema.classify_text"
# MAGIC ```

# COMMAND ----------

# MAGIC %pip install pyyaml
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import yaml
import os
import textwrap

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 1: Define Your MCP Server Specification
# MAGIC
# MAGIC Edit the YAML below to configure your MCP server with the tools you need.

# COMMAND ----------

MCP_SERVER_SPEC = """
mcp_server:
  name: "my-custom-mcp-server"
  tools:
    - name: "ask_genie"
      type: GENIE
      description: "Ask questions to a Genie Space using natural language. Returns SQL results and narrative answers."
      identifier: "<YOUR_GENIE_SPACE_ID>"

    - name: "run_uc_function"
      type: UC_FUNCTION
      description: "Execute a Unity Catalog function with the provided arguments."
      identifier: "catalog.schema.my_function"
      parameters:
        - name: "input_text"
          type: "string"
          description: "The text input for the function"
"""

spec = yaml.safe_load(MCP_SERVER_SPEC)
server_name = spec["mcp_server"]["name"]
tools = spec["mcp_server"]["tools"]

print(f"Server: {server_name}")
print(f"Tools:  {len(tools)}")
for t in tools:
    print(f"  - {t['name']} ({t['type']}): {t['description'][:60]}...")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 2: YAML Parser & Code Generator
# MAGIC
# MAGIC The `MCPServerGenerator` class parses the YAML spec and generates the full project.

# COMMAND ----------

class MCPServerGenerator:
    """Parses a YAML MCP server spec and generates a Databricks Custom MCP server project."""

    def __init__(self, spec: dict):
        self.spec = spec["mcp_server"]
        self.server_name = self.spec["name"]
        self.tools = self.spec["tools"]

    def generate_tools_py(self) -> str:
        """Generate tools.py with tool functions from the YAML spec."""
        tool_functions = []

        for tool in self.tools:
            tool_type = tool["type"].upper()
            if tool_type == "GENIE":
                tool_functions.append(self._gen_genie_tool(tool))
            elif tool_type == "UC_FUNCTION":
                tool_functions.append(self._gen_uc_function_tool(tool))
            else:
                raise ValueError(f"Unsupported tool type: {tool_type}. Use GENIE or UC_FUNCTION.")

        tools_code = textwrap.dedent('''\
            """MCP tool definitions - auto-generated from YAML specification."""

            import json
            import logging
            import time
            from typing import Any, Dict, List, Optional

            from server.utils import get_user_authenticated_workspace_client

            logger = logging.getLogger(__name__)


            def load_tools(mcp_server):
                """Register all MCP tools with the server."""

                @mcp_server.tool
                def health() -> dict:
                    """Check the health of the MCP server and Databricks connection."""
                    return {
                        "status": "healthy",
                        "message": f"MCP Server is running.",
                    }

            {tool_functions}
        ''')

        return tools_code.format(
            tool_functions=textwrap.indent("\n\n".join(tool_functions), "    ")
        )

    def _gen_genie_tool(self, tool: dict) -> str:
        """Generate a Genie Space tool function."""
        name = tool["name"]
        desc = tool["description"]
        space_id = tool["identifier"]

        return textwrap.dedent(f'''\
            @mcp_server.tool
            def {name}(question: str) -> dict:
                """
                {desc}

                Args:
                    question: Natural language question to ask the Genie Space.

                Returns:
                    dict with query result including SQL, columns, and data rows.
                """
                space_id = "{space_id}"
                try:
                    w = get_user_authenticated_workspace_client()

                    # Start a new conversation
                    conversation = w.genie.start_conversation(
                        space_id=space_id,
                        content=question,
                    )
                    conversation_id = conversation.conversation_id
                    message_id = conversation.message_id

                    # Poll until the query result is ready
                    result = None
                    for _ in range(60):
                        msg = w.genie.get_message(
                            space_id=space_id,
                            conversation_id=conversation_id,
                            message_id=message_id,
                        )
                        if msg.status and msg.status.value in ("COMPLETED", "FAILED"):
                            break
                        time.sleep(2)

                    if msg.status and msg.status.value == "FAILED":
                        return {{"error": "Genie query failed", "status": msg.status.value}}

                    # Extract attachments
                    attachments = msg.attachments or []
                    results = []
                    for att in attachments:
                        if att.query and att.query.query:
                            query_result = {{"sql": att.query.query}}
                            # Try to get the query result
                            if att.query.query_result_id:
                                try:
                                    qr = w.genie.get_message_query_result(
                                        space_id=space_id,
                                        conversation_id=conversation_id,
                                        message_id=message_id,
                                    )
                                    if qr.statement_response:
                                        sr = qr.statement_response
                                        columns = []
                                        if sr.manifest and sr.manifest.schema and sr.manifest.schema.columns:
                                            columns = [c.name for c in sr.manifest.schema.columns]
                                        rows = []
                                        if sr.result and sr.result.data_array:
                                            rows = sr.result.data_array
                                        query_result["columns"] = columns
                                        query_result["data"] = rows[:100]  # Limit rows
                                except Exception as e:
                                    query_result["result_error"] = str(e)
                            results.append(query_result)
                        if att.text and att.text.content:
                            results.append({{"narrative": att.text.content}})

                    return {{
                        "space_id": space_id,
                        "conversation_id": conversation_id,
                        "question": question,
                        "results": results,
                    }}
                except Exception as e:
                    logger.error(f"Genie tool error: {{e}}")
                    return {{"error": str(e), "question": question}}''')

    def _gen_uc_function_tool(self, tool: dict) -> str:
        """Generate a Unity Catalog function tool."""
        name = tool["name"]
        desc = tool["description"]
        identifier = tool["identifier"]
        params = tool.get("parameters", [])

        # Build function signature
        if params:
            param_args = ", ".join(
                f'{p["name"]}: str = ""' for p in params
            )
            param_desc_lines = "\n".join(
                f'                    {p["name"]}: {p.get("description", p["name"])}'
                for p in params
            )
            params_dict = ", ".join(
                f'"{p["name"]}": {p["name"]}' for p in params
            )
        else:
            param_args = '**kwargs: str'
            param_desc_lines = '                    **kwargs: Function arguments as keyword args.'
            params_dict = '**kwargs'

        return textwrap.dedent(f'''\
            @mcp_server.tool
            def {name}({param_args}) -> dict:
                """
                {desc}

                Executes Unity Catalog function: {identifier}

                Args:
            {param_desc_lines}

                Returns:
                    dict with the function execution result.
                """
                function_name = "{identifier}"
                try:
                    w = get_user_authenticated_workspace_client()

                    # Build parameter map
                    params = {{{params_dict}}}
                    # Filter empty params
                    params = {{k: v for k, v in params.items() if v}}

                    # Format as SQL function call
                    parts = function_name.split(".")
                    if len(parts) != 3:
                        return {{"error": f"Invalid function identifier: {{function_name}}. Expected catalog.schema.function"}}

                    # Build SQL to execute the function
                    if params:
                        args_sql = ", ".join(
                            f"'{{v}}'" if isinstance(v, str) else str(v)
                            for v in params.values()
                        )
                        sql = f"SELECT {{function_name}}({{args_sql}}) AS result"
                    else:
                        sql = f"SELECT {{function_name}}() AS result"

                    # Execute via Statement Execution API
                    from databricks.sdk.service.sql import StatementState

                    warehouse_id = None
                    warehouses = list(w.warehouses.list())
                    for wh in warehouses:
                        if wh.state and wh.state.value == "RUNNING":
                            warehouse_id = wh.id
                            break
                    if not warehouse_id and warehouses:
                        warehouse_id = warehouses[0].id

                    if not warehouse_id:
                        return {{"error": "No SQL warehouse available to execute UC function"}}

                    stmt = w.statement_execution.execute_statement(
                        warehouse_id=warehouse_id,
                        statement=sql,
                        wait_timeout="30s",
                    )

                    if stmt.status and stmt.status.state == StatementState.SUCCEEDED:
                        columns = []
                        rows = []
                        if stmt.manifest and stmt.manifest.schema and stmt.manifest.schema.columns:
                            columns = [c.name for c in stmt.manifest.schema.columns]
                        if stmt.result and stmt.result.data_array:
                            rows = stmt.result.data_array
                        return {{
                            "function": function_name,
                            "sql": sql,
                            "columns": columns,
                            "data": rows,
                        }}
                    else:
                        error_msg = ""
                        if stmt.status and stmt.status.error:
                            error_msg = str(stmt.status.error)
                        return {{"error": f"Function execution failed: {{error_msg}}", "sql": sql}}

                except Exception as e:
                    logger.error(f"UC function error: {{e}}")
                    return {{"error": str(e), "function": function_name}}''')

    def generate_app_py(self) -> str:
        """Generate app.py with FastAPI + FastMCP setup."""
        return textwrap.dedent(f'''\
            """FastAPI + FastMCP application for {self.server_name}."""

            from pathlib import Path

            from fastapi import FastAPI, Request
            from fastmcp import FastMCP

            from .tools import load_tools
            from .utils import header_store

            mcp_server = FastMCP(name="{self.server_name}")

            # Load tools from YAML-generated definitions
            load_tools(mcp_server)

            # Convert to streamable HTTP app
            mcp_app = mcp_server.http_app()

            app = FastAPI(
                title="{self.server_name}",
                description="Custom MCP Server generated from YAML specification",
                version="0.1.0",
                lifespan=mcp_app.lifespan,
            )


            @app.get("/", include_in_schema=False)
            async def serve_index():
                return {{"message": "{self.server_name} is running", "status": "healthy"}}


            combined_app = FastAPI(
                title="{self.server_name}",
                routes=[*mcp_app.routes, *app.routes],
                lifespan=mcp_app.lifespan,
            )


            @combined_app.middleware("http")
            async def capture_headers(request: Request, call_next):
                header_store.set(dict(request.headers))
                return await call_next(request)
        ''')

    def generate_main_py(self) -> str:
        """Generate main.py entry point."""
        return textwrap.dedent('''\
            """Entry point for the MCP server."""

            import argparse
            import uvicorn


            def main():
                parser = argparse.ArgumentParser(description="Start the MCP server")
                parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
                args = parser.parse_args()
                uvicorn.run("server.app:combined_app", host="0.0.0.0", port=args.port)
        ''')

    def generate_utils_py(self) -> str:
        """Generate utils.py with Databricks auth helpers."""
        return textwrap.dedent('''\
            """Databricks authentication utilities."""

            import contextvars
            import os

            from databricks.sdk import WorkspaceClient

            header_store = contextvars.ContextVar("header_store")


            def get_workspace_client():
                return WorkspaceClient()


            def get_user_authenticated_workspace_client():
                is_databricks_app = "DATABRICKS_APP_NAME" in os.environ
                if not is_databricks_app:
                    return WorkspaceClient()

                headers = header_store.get({})
                token = headers.get("x-forwarded-access-token")
                if not token:
                    raise ValueError(
                        "Authentication token not found in request headers (x-forwarded-access-token)."
                    )
                return WorkspaceClient(token=token, auth_type="pat")
        ''')

    def generate_pyproject_toml(self) -> str:
        """Generate pyproject.toml."""
        return textwrap.dedent(f'''\
            [project]
            name = "{self.server_name}"
            version = "0.1.0"
            description = "Custom MCP Server generated from YAML specification"
            requires-python = ">=3.11"
            dependencies = [
                "fastapi>=0.115.12",
                "mcp[cli]>=1.14.0",
                "uvicorn>=0.34.2",
                "databricks-sdk>=0.60.0",
                "pydantic>=2",
                "fastmcp>=2.12.5",
            ]

            [project.scripts]
            custom-mcp-server = "server.main:main"

            [build-system]
            requires = ["hatchling"]
            build-backend = "hatchling.build"

            [tool.hatch.build.targets.wheel]
            packages = ["server"]
        ''')

    def generate_app_yaml(self) -> str:
        """Generate app.yaml for Databricks Apps."""
        return 'command: ["uv", "run", "custom-mcp-server"]\n'

    def generate_requirements_txt(self) -> str:
        """Generate requirements.txt."""
        return "uv\n"

    def generate_init_py(self) -> str:
        return ""

    def get_all_files(self) -> dict:
        """Return all generated files as {path: content}."""
        return {
            "server/__init__.py": self.generate_init_py(),
            "server/tools.py": self.generate_tools_py(),
            "server/app.py": self.generate_app_py(),
            "server/main.py": self.generate_main_py(),
            "server/utils.py": self.generate_utils_py(),
            "pyproject.toml": self.generate_pyproject_toml(),
            "app.yaml": self.generate_app_yaml(),
            "requirements.txt": self.generate_requirements_txt(),
        }

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 3: Generate the MCP Server Project

# COMMAND ----------

generator = MCPServerGenerator(spec)
files = generator.get_all_files()

print("Generated project files:")
for path in sorted(files.keys()):
    print(f"  {path}")

# COMMAND ----------

# MAGIC %md
# MAGIC ### Preview: tools.py (auto-generated)

# COMMAND ----------

print(files["server/tools.py"])

# COMMAND ----------

# MAGIC %md
# MAGIC ### Preview: app.py

# COMMAND ----------

print(files["server/app.py"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 4: Write Project to Workspace
# MAGIC
# MAGIC This writes all generated files to your Databricks workspace under `/Workspace/Users/<you>/<server_name>/`.

# COMMAND ----------

import os

username = dbutils.notebook.entry_point.getDbutils().notebook().getContext().userName().get()
base_path = f"/Workspace/Users/{username}/{server_name}"

print(f"Writing project to: {base_path}")

for file_path, content in files.items():
    full_path = f"{base_path}/{file_path}"
    dir_path = "/".join(full_path.split("/")[:-1])

    # Create directory structure
    dbutils.fs.mkdirs(dir_path.replace("/Workspace", "dbfs:/Workspace"))

    # Write file
    with open(full_path, "w") as f:
        f.write(content)
    print(f"  Wrote: {full_path}")

print(f"\nProject written to {base_path}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 5: Deploy as Databricks App
# MAGIC
# MAGIC Run the cell below to create and deploy the MCP server app.
# MAGIC
# MAGIC After deployment, add it as an MCP tool in **AI Playground** to test.

# COMMAND ----------

from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

# Create the app (idempotent - updates if exists)
try:
    app = w.apps.create_and_wait(
        name=server_name,
        description=f"Custom MCP Server - {server_name}",
    )
    print(f"App created: {app.name}")
except Exception as e:
    if "already exists" in str(e).lower():
        print(f"App '{server_name}' already exists, will redeploy.")
    else:
        raise e

# Deploy from workspace files
source_code_path = f"/Workspace/Users/{username}/{server_name}"
try:
    deployment = w.apps.deploy_and_wait(
        app_name=server_name,
        source_code_path=source_code_path,
    )
    print(f"Deployed: {deployment.status}")
except Exception as e:
    print(f"Deployment error: {e}")
    print(f"\nYou can also deploy via CLI:")
    print(f"  databricks apps deploy {server_name} --source-code-path {source_code_path}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Step 6: Verify Deployment

# COMMAND ----------

try:
    app_info = w.apps.get(name=server_name)
    print(f"App Name:   {app_info.name}")
    print(f"App URL:    {app_info.url}")
    print(f"Status:     {app_info.compute_status}")
    print(f"\nMCP Endpoint: {app_info.url}mcp/")
    print(f"\nTo test in AI Playground:")
    print(f"  1. Go to AI Playground")
    print(f"  2. Click 'Tools' -> 'Add Tool' -> 'MCP Server'")
    print(f"  3. Enter the MCP endpoint URL above")
except Exception as e:
    print(f"Could not get app info: {e}")

# COMMAND ----------

# MAGIC %md
# MAGIC ---
# MAGIC ## Appendix: Add More Tools Dynamically
# MAGIC
# MAGIC You can append new tools by updating the YAML and re-running. The generator will
# MAGIC regenerate `tools.py` with all tools from the spec.
# MAGIC
# MAGIC ### Example: Adding a second Genie Space and another UC function
# MAGIC
# MAGIC ```yaml
# MAGIC mcp_server:
# MAGIC   name: "my-custom-mcp-server"
# MAGIC   tools:
# MAGIC     - name: "ask_sales_genie"
# MAGIC       type: GENIE
# MAGIC       description: "Ask sales questions via natural language"
# MAGIC       identifier: "01JXXXXXXXXXXXXXXXXX"
# MAGIC
# MAGIC     - name: "ask_support_genie"
# MAGIC       type: GENIE
# MAGIC       description: "Ask support ticket questions via natural language"
# MAGIC       identifier: "01JYYYYYYYYYYYYYYYY"
# MAGIC
# MAGIC     - name: "classify_text"
# MAGIC       type: UC_FUNCTION
# MAGIC       description: "Classify text into predefined categories"
# MAGIC       identifier: "main.ml_functions.classify_text"
# MAGIC       parameters:
# MAGIC         - name: "text"
# MAGIC           type: "string"
# MAGIC           description: "The text to classify"
# MAGIC
# MAGIC     - name: "get_customer_score"
# MAGIC       type: UC_FUNCTION
# MAGIC       description: "Get the propensity score for a customer"
# MAGIC       identifier: "main.scoring.get_customer_score"
# MAGIC       parameters:
# MAGIC         - name: "customer_id"
# MAGIC           type: "string"
# MAGIC           description: "The customer ID to look up"
# MAGIC ```
