from python_a2a import AIAgentRouter,AgentNetwork
from langchain_openai import ChatOpenAI
from python_a2a import Message, MessageRole, TextContent


network = AgentNetwork(name="MyNetwork")


# python router/langchain_router.py

network.add("MathAgent","http://127.0.0.1:5001")
network.add("WeatherAgent","http://127.0.0.1:5002")

# 直接原因：ChatOpenAI 根本没有被调用，AIAgentRouter 在它身上踩了异常，然后静默降级
# 为什么“连上了 ChatOpenAI”却没用
# AIAgentRouter 对 llm_client 的要求不是“任意大模型”，而是 A2A 客户端协议。它内部是这么用的（router.py:196-203）：
class ChatModelClient:
    def __init__(self, llm):
        self.llm = llm

    def send_message(self, message: Message) -> Message:
        text = getattr(message.content, "text", str(message.content))
        reply = self.llm.invoke(text)
        content = reply.content
        if isinstance(content, list):
            content = "".join(
                p.get("text", "") if isinstance(p, dict) else str(p) for p in content
            )
        return Message(content=TextContent(text=str(content)), role=MessageRole.AGENT)



llm = ChatOpenAI(
    base_url="https://ws-ysvo4o86e684xta8.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
    model="qwen4-35b-a3b",
    api_key="",
    temperature=0.1
)

question = "查询广州天气"

router = AIAgentRouter(llm_client=ChatModelClient(llm), agent_network=network)
# router = AIAgentRouter(llm_client=llm, agent_network=network)
name, conf = router.route_query(question)
print(f"路由结果: Agent={name}, 置信度={conf}")

client = network.get_agent(name)
print("回答:", client.ask(question))


## 直接原因：`ChatOpenAI` 根本没有被调用，`AIAgentRouter` 在它身上踩了异常，然后静默降级

# 我直接跑了你的 `router/langchain_router.py`，输出是：

# ```
# 路由结果: Agent=MathAgent, 置信度=0.1
# 回答: 抱歉，我无法为您查询广州的天气…
#     我只支持数学计算工具 add / sub
# ```

# 问的是天气，却选了 MathAgent —— 这就是你说的“没选对”。

# ### 为什么“连上了 ChatOpenAI”却没用

# `AIAgentRouter` 对 `llm_client` 的要求不是“任意大模型”，而是 A2A 客户端协议。它内部是这么用的（`router.py:196-203`）：

# ```python
# message = Message(content=TextContent(text=prompt), role=MessageRole.USER)
# response = self.llm.send_message(message)          # ← 只认这个
# agent_name = self._parse_agent_selection(response.content.text)
# ```

# 而 `ChatOpenAI` 的接口是：

# ```python
# llm.invoke("文本")      # ✅
# llm.send_message(...)   # ❌ 不存在
# ```

# 我验证过：`hasattr(llm, "send_message") -> False`。

# 所以流程实际是：

# ```
# route_query()
#   → self.llm.send_message(message)
#   → AttributeError: 'ChatOpenAI' object has no attribute 'send_message'
#   → except Exception:            # router.py:212，异常不打日志
#         return self._fallback_routing(query)
# ```

# **你的 key、model、base_url 完全没问题——因为请求根本没发出去。** 那行日志里的 "detected system proxy configuration" 只是构造 ChatOpenAI 时打的，不代表调用成功。

# ### 为什么兜底会选到 MathAgent

# `_fallback_routing` 是用空格切分描述再匹配：

# ```python
# any(keyword in query_lower for keyword in info['description'].lower().split())
# ```

# - “查询天气” / “计算用户输入的数据” 都是中文，没有空格，切出来是整句，永远匹配不上；
# - tags 是英文 `math`/`weather`，不在中文问题里；
# - 所有 agent 得分都是 0 → `best_match is None` → **取第一个 agent**。

# 而 `network.add("MathAgent", ...)` 在最前面，所以永远返回 `MathAgent`。问天气、问股票、问任何东西，结果都是它。

# ### 证据：置信度 0.1

# - 走 LLM 正常路由：`0.9`（硬编码）
# - 走关键词兜底：`0.1`（或 0）

# 对比你自己的另一个文件 `ai_agetn_router.py`（用的是 `OpenAIA2AClient`），我跑出来是：

# ```
# 查询广州天气 -> ('WeatherAgent', 0.9)
# ```

# 同一个问题、同一个模型，只是客户端换了，结果就对了。

# ## 怎么改（两种，任选）

# ### 方案 A：直接换成 `OpenAIA2AClient`（最省事，你已经验证可用）

# 把 `langchain_router.py` 里的 ChatOpenAI 换掉即可：

# ```python
# import os
# from python_a2a import AIAgentRouter, AgentNetwork, OpenAIA2AClient

# network = AgentNetwork(name="MyNetwork")
# network.add("MathAgent", "http://127.0.0.1:5001")
# network.add("WeatherAgent", "http://127.0.0.1:5002")

# os.environ["OPENAI_BASE_URL"] = "https://ws-.../compatible-mode/v1"

# llm_client = OpenAIA2AClient(
#     api_key="sk-ws-...",
#     model="qwen4-35b-a3b",
#     temperature=0.1,
# )

# router = AIAgentRouter(llm_client=llm_client, agent_network=network)

# question = "查询广州天气"
# name, conf = router.route_query(question, use_cache=False)
# print(f"路由结果: Agent={name}, 置信度={conf}")

# print("回答:", network.get_agent(name).ask(question))
# ```

# `AIAgentRouter` 只认 `BaseA2AClient`，`OpenAIA2AClient` 就是它的标准实现。

# ### 方案 B：保留 ChatOpenAI，加一个 10 行的适配器

# ```python
# from python_a2a import Message, MessageRole, TextContent

# class ChatModelClient:
#     def __init__(self, llm):
#         self.llm = llm

#     def send_message(self, message: Message) -> Message:
#         text = getattr(message.content, "text", str(message.content))
#         reply = self.llm.invoke(text)
#         content = reply.content
#         if isinstance(content, list):
#             content = "".join(
#                 p.get("text", "") if isinstance(p, dict) else str(p) for p in content
#             )
#         return Message(content=TextContent(text=str(content)), role=MessageRole.AGENT)

# router = AIAgentRouter(llm_client=ChatModelClient(llm), agent_network=network)
# ```

# `route_query` 不检查类型，只要求对象有 `send_message`，所以鸭子类型就够。

# ## 验证标准

# 跑完看两点：

# 1. `置信度=0.9`（不是 0.1），`Agent=WeatherAgent`
# 2. 最终回答是「广州今天多云，气温 26°C」而不是「我只支持数学计算」

# 如果改完还是 0.1，说明 `send_message` 里真的报错了（模型名/key/网络），而不是接口问题。单独测一下就能看到真实异常：

# ```python
# from python_a2a import Message, MessageRole, TextContent
# print(llm_client.send_message(Message(
#     content=TextContent(text="只回复 OK"), role=MessageRole.USER
# )))
# ```

# ## 额外提醒

# 你的 api_key 现在是**明文写在源码里**的，而且项目还没提交过（`git log` 显示没有任何 commit）。建议在第一次 commit 前改成环境变量，并把 `.env` 加进 `.gitignore`，否则 key 会永久留在 git 历史里。

# 我在 Plan 模式不能改文件。切到 Build agent 后，我可以直接把 `langchain_router.py` 按方案 A 或 B 改好，并跑一遍确认 `WeatherAgent / 0.9`。你倾向保留 ChatOpenAI（方案 B）还是统一用 `OpenAIA2AClient`（方案 A）？
