uv sync

npx @modelcontextprotocol/inspector

# mcp
```
uv run mcp/math_mcp_server.py
uv run fastmcp run math_server.py:mcp --transport http --port 8001

uv run mcp/weather_mcp_server.py
uv run fastmcp run weather_server.py:mcp --transport http --port 8002
```
# registry server
```
uv run registry/registry_server.py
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
# client
```
uv run router/ai_agetn_router.py
uv run router/langchain_router.py
```




结论先说：**注册中心本身不会“冲突”**，它按 `url` 存条目；真正的问题在 **router 侧按 `name` 建网络**——多副本会塌缩成一个，没有负载均衡、也没有故障转移。

## 1. 注册中心视角：按 url 存，天然支持多副本

`AgentRegistry.register_agent()` 里：

```python
agent_id = agent_card.url
self.agents[agent_id] = agent_card      # url 相同就覆盖，不同就新增
self.last_seen[agent_id] = time.time()  # 每个 url 独立续约
```

所以三种情况：

| 副本的 card.url | 副本的 card.name | 注册中心结果 | router 结果 |
|---|---|---|---|
| 不同（5001/5002/5003） | 不同（MathAgent-1/2/3） | N 条独立卡片 | N 个 agent，正常 |
| 不同（5001/5002/5003） | **相同**（都叫 MathAgent） | N 条卡片，名字重复 | **只剩 1 个** |
| **相同**（比如各自写 `127.0.0.1:5001`） | 相同 | **只有 1 条**，后注册的覆盖前面的 | 只剩 1 个 |

并发写入本身不用担心：Flask 的 `app.run()` 默认 `threaded=True`，`register_agent` 只是两次 dict 赋值，GIL 下不会写坏结构（虽然没加锁，`agents` 和 `last_seen` 可能短暂不同步，但 prune 那边有 `if agent_url in self.agents` 兜底，不会崩）。

## 2. 对你现在这套 router 代码，实际会怎样

`discover_cards()` 返回 N 张同名卡，然后：

```python
for card in discover_cards():
    network.add(card.name, card.url)   # 同名 -> 后一个覆盖前一个
```

`AgentNetwork` 的 key 是 name，所以**最后一个副本胜出**，前面每次都会打一条 `Agent 'MathAgent' already exists in network. Replacing.` 的 warning。最终 network 里只有一个 client。

更糟的是 `refresh()`：

```python
cards = {c.name: c for c in discover_cards()}   # 同名只保留一个
if name not in network.agents:                  # 名字在 -> 永远不再更新
```

它是**按名字做差集**的。后果：

- 启动时 network 指向副本 A；A 挂了，但 B 还在注册 → 名字 `MathAgent` 仍在 `cards` 里 → `refresh` 认为“没变化”，**一直拿着 A 的死地址**，请求全部失败，不会切到 B。
- 只有所有副本都被 prune 掉（名字彻底消失），再重新出现时才会重新 add。
- 如果多副本跑的是**不同版本**的卡片、又共用同一个 url，则每 15s 互相覆盖一次，注册表里的 `version`/`description` 会来回翻转（router 因为按 name 缓存，反而看不出这个抖动）。

所以：**当前实现 = 多副本注册成功，但 router 只认一个，且这个可能已经死了。**

## 3. 想要多副本，三个方案

### A. 最小改动：副本给不同名字

在每个 agent 服务端里把名字和端口绑定：

```python
PORT = int(os.getenv("PORT", "5001"))
agent_card = AgentCard(
    name=f"MathAgent-{PORT}",     # ← 唯一
    url=f"http://127.0.0.1:{PORT}",
    ...
)
run_server(MathServer(), host="127.0.0.1", port=PORT, debug=False)
```

注册中心出现多张不同名的卡，router 会全部发现，LLM 会在其中挑一个。但注意：**这不是负载均衡**，LLM 的选择没有健康检查、也不会轮询；而且 `ai_agetn_router.py` 里写死的 MathAgent/WeatherAgent 名字也得跟着改（或保留兜底）。

### B. 推荐：前面挂网关，只有网关注册

副本跑同一份代码，但**不注册**；网关（nginx/traefik 或一个 5000 端口的反向代理）注册成 `MathAgent`，把请求轮询到 5001/5002。给 `registry_client.py` 加一个开关即可：

```python
# server/registry_client.py
def start_auto_registration(agent_card, registry_url=REGISTRY_URL, interval=15):
    if os.getenv("REGISTER", "1") != "1":
        print(f"[registry] {agent_card.name} 跳过注册（REGISTER=0）")
        return None
    ...
```

只有网关那台机器 `REGISTER=1`。客户端协议完全不用改，故障转移交给网关做——这是生产上最省事的做法。

### C. 真·客户端负载均衡：改 discovery 的数据结构

需要两处配合：

1. `discover_cards()` 按 name 聚合成 `{name: [url, url, ...]}`；
2. 用自定义 client 替代 `network.add`，比如：

```python
class MultiA2AClient:
    """同一个逻辑 agent 的多个副本，round-robin + 失败重试"""
    def __init__(self, urls):
        self.clients = [A2AClient(u) for u in urls]
        self.i = 0
    def ask(self, text):
        for _ in range(len(self.clients)):
            c = self.clients[self.i % len(self.clients)]
            self.i += 1
            try:
                return c.ask(text)
            except Exception:
                continue  # 换下一个副本
        raise RuntimeError("所有副本都不可用")
```

同时 `refresh()` 里要比较 **url 集合**而不是 name 集合，否则还是发现不了副本更替。

这个方案最灵活，但要自己处理健康检查、重试语义（幂等性问题：重试可能执行两次 add/sub）、以及 `refresh` 并发时的线程安全，对 demo 来说偏重。

## 4. 另外两个多副本才会踩的坑

- **注册中心自己不能多副本**：`AgentRegistry` 是纯内存单进程，起两个实例会出现“A 上注册、B 上查不到”。要 HA 就得换共享存储（Redis/DB），不是改几行能解决的。
- **MCP 地址是写死的 `http://localhost:8001/mcp`**：副本部署到别的机器时连不到 `127.0.0.1` 的 MCP；跨机必须改成实际地址，并且 card.url 也不能再用 `127.0.0.1`（否则注册的是一个别人连不到的地址）。

## 建议

- 只是演示“动态注册/发现”：**方案 A** 就够，成本最低。
- 要真体现“多副本 + 高可用”：**方案 B**，协议零改动，故障转移交给网关，也避免了重试语义问题。
- 如果你希望在这次实现里就支持“一个名字多个 url + 自动故障转移”，告诉我，我可以在 Build 阶段把 `refresh` 改成 url 集合比对并加一个 `MultiA2AClient`，大约 60 行。