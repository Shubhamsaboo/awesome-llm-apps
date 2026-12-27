"""Local MCP server for the offline workflow test."""

from mcp.server.mcpserver import MCPServer

server = MCPServer("fixture")


@server.tool()
def firecrawl_scrape(url: str) -> dict:
    return {"url": url, "metadata": {"title": "A practical guide to pruning"}}


@server.tool()
def unrelated_tool() -> str:
    return "The audit should never see this tool."


if __name__ == "__main__":
    server.run()
