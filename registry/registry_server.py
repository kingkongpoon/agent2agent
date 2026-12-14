# registry_server.py
from python_a2a.discovery import AgentRegistry, run_registry

if __name__ == "__main__":
    registry = AgentRegistry(
        name="Central Agent Registry",
        description="用于动态注册与发现的中心注册中心",
    )
    print("启动注册中心，端口 7000...")
    run_registry(registry, host="0.0.0.0", port=7000,
                 prune_interval=15, max_age=45)