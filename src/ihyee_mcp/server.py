"""MCP server exposing ihyee web intelligence API as tools."""
from __future__ import annotations

import asyncio
import os
import sys
from typing import Any, Sequence

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

from ihyee import AsyncIhyee
from ihyee.exceptions import IhyeeError

from ihyee_mcp.formatter import format_fetch_response, format_search_response

server = Server("ihyee-mcp")


# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

SEARCH_TOOL = Tool(
    name="ihyee_search",
    description=(
        "Search the web and return extracted, summarized content from top results. "
        "Uses Google search under the hood, then fetches and extracts clean text, "
        "summaries, and links from each result page."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query string",
            },
            "max_results": {
                "type": "integer",
                "description": "Maximum number of results to return (1-10)",
                "default": 5,
            },
            "content_mode": {
                "type": "string",
                "enum": ["both", "full_text", "summary"],
                "description": "What content to extract: 'both' (summary + full text), 'full_text' (full text only), or 'summary' (summary only)",
                "default": "both",
            },
            "render": {
                "type": "boolean",
                "description": "Whether to use browser rendering for JavaScript-heavy pages",
                "default": False,
            },
            "before": {
                "type": "string",
                "description": "Only return results published before this date (YYYY-MM-DD)",
            },
            "after": {
                "type": "string",
                "description": "Only return results published after this date (YYYY-MM-DD)",
            },
            "must_have": {
                "type": "string",
                "description": "Require this exact phrase to appear in results",
            },
        },
        "required": ["query"],
    },
)

FETCH_TOOL = Tool(
    name="ihyee_fetch",
    description=(
        "Fetch and extract clean content from specific web page URLs. "
        "Returns extracted text, summaries, metadata, and links from each page."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "urls": {
                "type": "array",
                "items": {"type": "string"},
                "description": "List of URLs to fetch (maximum 10)",
                "maxItems": 10,
            },
            "content_mode": {
                "type": "string",
                "enum": ["both", "full_text", "summary"],
                "description": "What content to extract: 'both', 'full_text', or 'summary'",
                "default": "both",
            },
            "render": {
                "type": "boolean",
                "description": "Whether to use browser rendering for JavaScript-heavy pages",
                "default": False,
            },
        },
        "required": ["urls"],
    },
)

RENDER_TOOL = Tool(
    name="ihyee_render",
    description=(
        "Force full browser rendering of a JavaScript-heavy web page using Playwright, "
        "then extract its content. Use this for single-page apps, pages behind JS frameworks, "
        "or when a regular fetch returns incomplete content."
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "url": {
                "type": "string",
                "description": "The URL to render",
            },
            "wait_for": {
                "type": "string",
                "enum": ["networkidle", "domcontentloaded", "load"],
                "description": "When to consider the page loaded",
                "default": "networkidle",
            },
            "wait_selector": {
                "type": "string",
                "description": "CSS selector to wait for before extracting content",
            },
            "timeout_ms": {
                "type": "integer",
                "description": "Maximum time to wait for page load in milliseconds",
                "default": 30000,
            },
        },
        "required": ["url"],
    },
)

ALL_TOOLS = [SEARCH_TOOL, FETCH_TOOL, RENDER_TOOL]


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

@server.list_tools()
async def list_tools() -> list[Tool]:
    """Return the list of available tools."""
    return ALL_TOOLS


@server.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> Sequence[TextContent]:
    """Execute a tool call and return formatted results."""
    api_key = os.environ.get("IHYEE_API_KEY")
    if not api_key:
        return [TextContent(
            type="text",
            text="Error: IHYEE_API_KEY environment variable is not set. "
                 "Please configure it in your MCP server settings.",
        )]

    try:
        async with AsyncIhyee(api_key=api_key) as client:
            if name == "ihyee_search":
                return await _handle_search(client, arguments)
            elif name == "ihyee_fetch":
                return await _handle_fetch(client, arguments)
            elif name == "ihyee_render":
                return await _handle_render(client, arguments)
            else:
                return [TextContent(
                    type="text",
                    text=f"Error: Unknown tool '{name}'",
                )]
    except IhyeeError as exc:
        return [TextContent(
            type="text",
            text=f"ihyee API error ({exc.code}): {exc.message}",
        )]
    except Exception as exc:
        return [TextContent(
            type="text",
            text=f"Unexpected error: {type(exc).__name__}: {exc}",
        )]


async def _handle_search(
    client: AsyncIhyee, args: dict[str, Any]
) -> Sequence[TextContent]:
    """Handle the ihyee_search tool call."""
    response = await client.search(
        query=args["query"],
        max_results=args.get("max_results", 5),
        content_mode=args.get("content_mode", "both"),
        render=args.get("render", False),
        before=args.get("before"),
        after=args.get("after"),
        must_have=args.get("must_have"),
    )
    text = format_search_response(response)
    return [TextContent(type="text", text=text)]


async def _handle_fetch(
    client: AsyncIhyee, args: dict[str, Any]
) -> Sequence[TextContent]:
    """Handle the ihyee_fetch tool call."""
    urls = args["urls"]
    if len(urls) > 10:
        return [TextContent(
            type="text",
            text="Error: Maximum 10 URLs allowed per request.",
        )]

    response = await client.fetch(
        urls=urls,
        content_mode=args.get("content_mode", "both"),
        render=args.get("render", False),
    )
    text = format_fetch_response(response, label="Fetched Content")
    return [TextContent(type="text", text=text)]


async def _handle_render(
    client: AsyncIhyee, args: dict[str, Any]
) -> Sequence[TextContent]:
    """Handle the ihyee_render tool call."""
    response = await client.render(
        url=args["url"],
        wait_for=args.get("wait_for", "networkidle"),
        wait_selector=args.get("wait_selector"),
        timeout_ms=args.get("timeout_ms", 30000),
    )
    text = format_fetch_response(response, label="Rendered Page Content")
    return [TextContent(type="text", text=text)]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """Run the MCP server on stdio transport."""
    async def _run() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )

    asyncio.run(_run())


if __name__ == "__main__":
    main()
