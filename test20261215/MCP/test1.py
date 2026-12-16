from mcp.server.mcpserver import MCPServer


mcp_server = MCPServer(name="test1")



@mcp_server.tool()
def add(a: int, b: int) -> int:
    "做加法"
    return a + b


@mcp_server.tool()
def subtract(a: int, b: int) -> int:
    "做减法"
    return a - b


if __name__ == "__main__":
    mcp_server.run(transport="sse", host="0.0.0.0", port=8000)