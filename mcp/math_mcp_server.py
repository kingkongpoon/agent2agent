from fastmcp import FastMCP
mcp = FastMCP("Math")

@mcp.tool()
def sub(a: int, b: int) -> int:
    """计算两个数字之差。"""
    print(f"调用一次减法")
    return a - b

if __name__ == "__main__":
    mcp.run(transport="streamable-http", port=8001)

# uv run mcp/math_mcp_server.py
# uv run fastmcp run math_server.py:mcp --transport http --port 8001