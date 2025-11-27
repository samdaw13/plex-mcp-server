import os
import traceback

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .modules import mcp


async def list_tools_handler(_request: Request) -> JSONResponse:
    """Handler for listing all available MCP tools."""
    tools_dict = await mcp.get_tools()
    tools_list = [
        {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
            "output_schema": tool.output_schema,
            "annotations": tool.annotations.model_dump()
            if tool.annotations and hasattr(tool.annotations, "model_dump")
            else tool.annotations,
            "access": getattr(
                tool, "access", next(iter(tool.tags), "read") if tool.tags else "read"
            ),
        }
        for tool in tools_dict.values()
    ]

    return JSONResponse(tools_list)


async def call_tool_handler(request: Request) -> JSONResponse:
    """Handler for calling a specific MCP tool."""
    try:
        # Parse request body
        body = await request.json()
        tool_name = body.get("tool")
        arguments = body.get("arguments", {})

        if not tool_name:
            return JSONResponse(
                {"error": "Missing 'tool' parameter"},
                status_code=400,
            )

        # Get the tool
        tool = await mcp.get_tool(tool_name)
        if not tool:
            return JSONResponse(
                {"error": f"Tool '{tool_name}' not found"},
                status_code=404,
            )

        # Execute the tool
        result = await tool.run(arguments)

        # Convert ToolResult to dict for JSON serialization
        _, result_dict = result.to_mcp_result()

        # Return the result
        return JSONResponse(
            {
                "success": True,
                "result": result_dict,
            }
        )

    except Exception as e:
        return JSONResponse(
            {
                "success": False,
                "error": str(e),
                "traceback": traceback.format_exc(),
            },
            status_code=500,
        )


def create_starlette_app(*, debug: bool = False) -> Starlette:
    """Create a Starlette application with simple REST endpoints."""
    return Starlette(
        debug=debug,
        routes=[
            Route("/tools", endpoint=list_tools_handler, methods=["GET"]),
            Route("/tools/call", endpoint=call_tool_handler, methods=["POST"]),
        ],
    )


debug = os.environ.get("FASTMCP_DEBUG", "False") == "True"
app = create_starlette_app(debug=debug)
