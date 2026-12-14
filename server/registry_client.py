import threading
import time

from python_a2a.discovery import DiscoveryClient

REGISTRY_URL = "http://127.0.0.1:7000"


def start_auto_registration(agent_card, registry_url: str = REGISTRY_URL,
                            interval: int = 15):
    """后台线程定期注册/续约；重复 register = 心跳，中心重启后也会自动补注册。"""
    client = DiscoveryClient(agent_card)
    client.add_registry(registry_url)

    def loop():
        last_ok = None
        while True:
            results = client.register()
            ok = bool(results) and all(r.get("success") for r in results)
            if ok != last_ok:          # 只在状态变化时打印，避免刷屏
                if ok:
                    print(f"[registry] {agent_card.name} 已注册到 {registry_url}")
                else:
                    print(f"[registry] {agent_card.name} 注册失败: {results}")
                last_ok = ok
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True,
                     name=f"register-{agent_card.name}").start()
    return client