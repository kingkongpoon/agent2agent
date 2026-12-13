from python_a2a import AIAgentRouter,AgentNetwork
from python_a2a import OpenAIA2AClient
import os

network = AgentNetwork(name="MyNetwork")


network.add("MathAgent","http://127.0.0.1:5001")
network.add("WeatherAgent","http://127.0.0.1:5002")



os.environ["OPENAI_BASE_URL"] = "https://ws-ysvo4o86e684xta8.cn-beijing.maas.aliyuncs.com/compatible-mode/v1" 
# OpenAIA2AClient 只认默认的 OPENAI_BASE_URL ，没有传参方式
llm_client = OpenAIA2AClient(
    api_key="",
    model="qwen4-35b-a3b",
    temperature=0.1,
)

question = "查询广州天气"

router = AIAgentRouter(llm_client=llm_client, agent_network=network)
name, conf = router.route_query(question)
print(f"路由结果: Agent={name}, 置信度={conf}")

client = network.get_agent(name)
print("回答:", client.ask(question))





# python router/ai_agetn_router.py





# ## 核心：`AIAgentRouter` 只接受"有 `send_message` 的对象"

# `AIAgentRouter` 内部只做一件事：

# ```python
# response = self.llm.send_message(message)   # router.py 第 202 行
# ```

# 所以你不需要把 `ChatOpenAI` 换掉，**只要包一层，让 `send_message` 存在**。改动集中在两处：构造 router 时传适配器；调用时"先路由、再手动调用"。

# ## 完整改法（直接替换 `router/ai_agetn_router.py`）

# ```python
# from python_a2a import (
#     AIAgentRouter,
#     AgentNetwork,
#     Message,
#     MessageRole,
#     TextContent,
# )
# from langchain_openai import ChatOpenAI


# BASE_URL = "https://ws-ysvo4o86e684xta8.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
# API_KEY = "sk-ws-..."
# MODEL = "qwen4-35b-a3b"


# # ---------- 1. 适配层：让 ChatOpenAI 满足 AIAgentRouter 的接口 ----------
# class LangChainLLMClient:
#     """AIAgentRouter 只要求有 send_message(Message) -> Message"""

#     def __init__(self, llm: ChatOpenAI):
#         self.llm = llm

#     def send_message(self, message: Message) -> Message:
#         text = getattr(message.content, "text", str(message.content))
#         reply = self.llm.invoke(text)

#         content = reply.content
#         if isinstance(content, list):          # 兼容内容块形式
#             content = "".join(
#                 part.get("text", "") if isinstance(part, dict) else str(part)
#                 for part in content
#             )

#         return Message(
#             content=TextContent(text=str(content)),
#             role=MessageRole.AGENT,
#         )


# # ---------- 2. 网络 ----------
# network = AgentNetwork(name="MyNetwork")
# network.add("MathAgent", "http://127.0.0.1:5001")
# network.add("WeatherAgent", "http://127.0.0.1:5002")

# print("已加入网络:", list(network.agents))


# # ---------- 3. Router ----------
# llm = ChatOpenAI(
#     model=MODEL,
#     base_url=BASE_URL,
#     api_key=API_KEY,
#     temperature=0.1,
# )

# router = AIAgentRouter(
#     llm_client=LangChainLLMClient(llm),   # ← 关键
#     agent_network=network,
# )


# # ---------- 4. 路由 + 调用（AIAgentRouter 不负责执行） ----------
# def route_and_call(query: str) -> str:
#     name, conf = router.route_query(query, use_cache=False)   # 测试时关缓存
#     print(f"路由结果: Agent={name}, 置信度={conf}")

#     if conf < 0.5:
#         print("⚠️ 走了关键词兜底，LLM 路由没有生效")

#     if not name or not network.has_agent(name):
#         raise RuntimeError(f"网络里没有这个 agent: {name!r}")

#     client = network.get_agent(name)
#     return client.ask(query)


# if __name__ == "__main__":
#     for q in ["1-2等于多少", "北京今天天气怎么样"]:
#         print(f"\n问题: {q}")
#         try:
#             print("回答:", route_and_call(q))
#         except Exception as e:
#             print(f"失败: {type(e).__name__}: {e}")
# ```

# 改完后预期：

# ```
# 路由结果: Agent=MathAgent, 置信度=0.9
# 回答: 1 - 2 = -1

# 路由结果: Agent=WeatherAgent, 置信度=0.9
# 回答: ...
# ```

# `0.9` 才是 LLM 真正选了；还是 `0.1` 说明适配层里 `llm.invoke` 抛错了（比如 key/model/base_url 不对）。

# ## 官方做法：用 `OpenAIA2AClient`

# 如果你想完全用 python_a2a 的东西、不写适配器，也可以。但注意 `OpenAIA2AClient` 的构造参数里**没有 base_url**：

# ```python
# from python_a2a import OpenAIA2AClient

# llm_client = OpenAIA2AClient(
#     api_key=API_KEY,
#     model=MODEL,
#     temperature=0.1,
# )
# ```

# 自定义 endpoint 只能靠环境变量，而且必须在**构造客户端之前**设置：

# ```python
# import os
# os.environ["OPENAI_BASE_URL"] = BASE_URL   # 内部 OpenAI(api_key=...) 会读它

# llm_client = OpenAIA2AClient(api_key=API_KEY, model=MODEL, temperature=0.1)
# router = AIAgentRouter(llm_client=llm_client, agent_network=network)
# ```

# 两个注意点：

# - `OPENAI_BASE_URL` 是进程级的，同进程里所有 openai SDK 客户端都会跟着变。
# - 它依赖 openai SDK 的隐式推断，不如适配器显式可控，所以我更推荐上面那种写法。

# ## 三个必须知道的限制

# ### 1. `AIAgentRouter` 只有 `route_query`，没有 `route_and_call`

# 翻遍 `router.py` 只有 `route_query` / `_fallback_routing` / `_parse_agent_selection`。所以"调用"这一步必须自己写，也就是：

# ```python
# name, conf = router.route_query(query)
# answer = network.get_agent(name).ask(query)
# ```

# 你想封装得干净一点，可以继承它：

# ```python
# class MyRouter(AIAgentRouter):
#     def route_and_call(self, query: str):
#         name, conf = self.route_query(query, use_cache=False)
#         return self.agent_network.get_agent(name).ask(query), name, conf
# ```

# ### 2. 异常永远被吞掉

# `route_query` 把整个 LLM 调用包在 `except Exception` 里，失败就静默兜底。所以调试阶段建议单独验证一次模型调用，看到真实错误：

# ```python
# from python_a2a import Message, MessageRole, TextContent

# msg = Message(content=TextContent(text="ping，只回复 OK"), role=MessageRole.USER)
# print(router.llm.send_message(msg))
# ```

# ### 3. 兜底逻辑对中文几乎无效

# `_fallback_routing` 用空格切描述再匹配，中文描述切不开，tags 又是英文，所以基本都会落到"第一个 agent + 0.1"。这正是你之前看到 `MathAgent` 的原因——不是路由对了，是它排在第一个。

# ## 验证顺序

# 1. 5001 / 5002 必须在线（我刚才看都在监听；8002 没起，但路由不依赖它）。
# 2. 跑 `uv run router/ai_agetn_router.py`，确认两件事：
#    - `置信度=0.9`
#    - 问天气时优先选 `WeatherAgent`，不是永远 `MathAgent`
# 3. 如果还是 0.1，用上面的 `send_message` 单独调用看报错，常见是模型名 `qwen4-35b-a3b` 不存在或 key 过期。

# 我在 Plan 模式不能改文件。切到 Build agent 后，我可以直接把这版写进 `router/ai_agetn_router.py`，跑两轮验证 `置信度=0.9` 且两个 agent 都能被正确选中。需要我顺便把「路由失败时打印真实异常」也加上吗？