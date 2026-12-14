import asyncio
import threading

from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_openai import ChatOpenAI
from python_a2a import (
    A2AServer, run_server, AgentCard, AgentSkill, TaskState, TaskStatus
)
from registry_client import start_auto_registration


# uv run server/weather_agent_server.py
# ---------------- 1. LLM ----------------
llm = ChatOpenAI(
    model="qwen4-35b-a3b",
    base_url="https://ws-ysvo4o86e684xta8.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    api_key="",   # 用你现有的 key
    temperature=0,
)

# ---------------- 2. MCP ----------------
MCP_CONFIG = {
    "mcpServers": {
        "weather": {"url": "http://localhost:8002/mcp"}
    }
}

# ---------------- 3. 常驻事件循环 ----------------
_loop = asyncio.new_event_loop()
threading.Thread(
    target=lambda: (asyncio.set_event_loop(_loop), _loop.run_forever()),
    daemon=True,
).start()

def run_async(coro):
    return asyncio.run_coroutine_threadsafe(coro, _loop).result()

# ---------------- 4. 构建 agent（把 MCP 工具注册进去） ----------------
async def _build_agent():
    async with MCPAdapter(MCP_CONFIG) as adapter:
        mcp_tools = await adapter.list_tools()
        print("MCP 工具:", [t.name for t in mcp_tools])   # ['weather_get_weather']
        return create_agent(llm, mcp_tools)

agent = run_async(_build_agent())

# ---------------- 5. AgentCard ----------------
weather_skill = AgentSkill(
    name="SearchWeather",
    description="查询天气",
    tags=["weather"],
    examples=["广州今天天气怎么样"],
    input_modes=["text/plain"],
    output_modes=["text/plain"],
)

agent_card = AgentCard(
    name="WeatherAgent",          # 顺手把拼写改对
    description="查询指定城市的天气",
    url="http://127.0.0.1:5002",
    version="1.0.0",
    skills=[weather_skill],
    capabilities={"streaming": True},
)

# ---------------- 6. Server ----------------
class WeatherServer(A2AServer):
    def __init__(self):
        super().__init__(agent_card=agent_card)

    def handle_task(self, task):
        msg = task.message or {}
        text = (msg.get("content") or {}).get("text", "")
        print(f"进入 WeatherServer ==== handle_task {task}")
        try:
            print(f"开始调用 weather agent {text}")
            result = run_async(agent.ainvoke({
                "messages": [
                    {"role": "user", "content": f"请使用工具查询天气：{text}"}
                ]
            }))
            last = result["messages"][-1]
            answer = getattr(last, "text", None) or str(last.content)
        except Exception as e:
            task.artifacts = [{"parts": [{"type": "text", "text": f"执行失败: {e}"}]}]
            task.status = TaskStatus(state=TaskState.FAILED)
            return task

        task.artifacts = [{"parts": [{"type": "text", "text": answer}]}]
        task.status = TaskStatus(state=TaskState.COMPLETED)
        return task


if __name__ == "__main__":
    print(f"[{agent_card.name}] 创建成功")
    start_auto_registration(agent_card)
    run_server(WeatherServer(), host="127.0.0.1", port=5002, debug=False)
