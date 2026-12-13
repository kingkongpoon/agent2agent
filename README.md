uv sync

npx @modelcontextprotocol/inspector

# mcp
```
uv run mcp/math_mcp_server.py
uv run fastmcp run math_server.py:mcp --transport http --port 8001

uv run mcp/weather_mcp_server.py
uv run fastmcp run weather_server.py:mcp --transport http --port 8002
```
# agent
```
uv run server/math_agent_server.py
uv run server/weather_agent_server.py
```
# router
```
python router/ai_agetn_router.py
python router/langchain_router.py
```