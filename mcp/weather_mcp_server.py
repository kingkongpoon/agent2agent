from fastmcp import FastMCP
mcp = FastMCP("Weather")

@mcp.tool()
def get_weather(city: str) -> str:
    """获取指定城市的天气。"""
    print(f"调用一次获取指定城市的天气")
    return f"{city}今天多云，气温 26°C。"

if __name__ == "__main__":
    mcp.run(transport="streamable-http", port=8002)

# uv run mcp/weather_mcp_server.py
# uv run fastmcp run weather_server.py:mcp --transport http --port 8002