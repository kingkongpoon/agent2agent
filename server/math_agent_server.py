import asyncio
import threading

from langchain.agents import create_agent
from langchain.mcp import MCPAdapter
from langchain_openai import ChatOpenAI
from langchain.tools import tool
from python_a2a import (
    A2AServer, run_server, AgentCard, AgentSkill, TaskState, TaskStatus
)
from registry_client import start_auto_registration


# uv run server/math_agent_server.py
# ---------------- 1. 本地工具 ----------------
@tool
def add(a: int, b: int) -> int:
    """计算两个整数之和"""
    print("调用了一次加法")
    return a + b

# ---------------- 2. LLM ----------------
llm = ChatOpenAI(
    model="qwen4-35b-a3b",
    base_url="https://ws-ysvo4o86e684xta8.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    api_key="",
    temperature=0,
)

# ---------------- 3. MCP 配置 ----------------
MCP_CONFIG = {
    "mcpServers": {
        "math": {"url": "http://localhost:8001/mcp"}
    }
}

# ---------------- 4. 常驻事件循环 ----------------
_loop = asyncio.new_event_loop()
threading.Thread(
    target=lambda: (asyncio.set_event_loop(_loop), _loop.run_forever()),
    daemon=True,
).start()

def run_async(coro):
    """在常驻 loop 里跑协程，并同步等结果"""
    return asyncio.run_coroutine_threadsafe(coro, _loop).result()

# ---------------- 5. 构建 agent（只建一次） ----------------
async def _build_agent():
    async with MCPAdapter(MCP_CONFIG) as adapter:
        mcp_tools = await adapter.list_tools()
        print("MCP 工具：", [t.name for t in mcp_tools])
        # 本地 tool + MCP tool 一起注册
        return create_agent(llm, [add] + mcp_tools)

agent = run_async(_build_agent())

# ---------------- 6. AgentCard ----------------
math_skill = AgentSkill(
    name="add",
    description="计算两个整数之和",
    tags=["math", "addition"],
    examples=["1 + 2 等于几"],
    input_modes=["text/plain"],
    output_modes=["text/plain"],
)

agent_card = AgentCard(
    name="MathAgent",
    description="计算用户输入的数据",
    url="http://127.0.0.1:5001",
    version="1.0.0",
    skills=[math_skill],
    capabilities={"streaming": True},
)

# ---------------- 7. Server ----------------
class MathServer(A2AServer):
    def __init__(self):
        super().__init__(agent_card=agent_card)

    def handle_task(self, task):
        msg = task.message or {}
        text = (msg.get("content") or {}).get("text", "")
        print(f"进入 MathServer ==== handle_task {task}")
        try:
            # 注意是 ainvoke，且在常驻 loop 里执行
            print(f"开始调用 math agent {text}")
            result = run_async(agent.ainvoke({
                "messages": [
                    {"role": "user", "content": f"请使用工具回答：{text}"}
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
    run_server(MathServer(), host="127.0.0.1", port=5001, debug=False)
