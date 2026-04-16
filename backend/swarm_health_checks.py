# swarm_health_checks.py
# Additional health checks for NATS, workers, Ollama, and sovereign memory
# Call add_swarm_checks(engine, memory, nats_url, ollama_url) after engine init

import httpx
from self_healing import HealthCheck


async def check_nats(nats_url: str = "nats://localhost:4222") -> HealthCheck:
    """Check NATS connectivity by attempting a connection."""
    try:
        import nats as nats_client

        nc = await nats_client.connect(nats_url, connect_timeout=5)
        # Quick pub/sub round-trip
        inbox = nc.new_inbox()
        sub = await nc.subscribe(inbox)
        await nc.publish(inbox, b"ping")
        await sub.next_msg(timeout=3)
        await nc.close()
        return HealthCheck(component="nats", status="healthy", message="Pub/sub round-trip OK")
    except Exception as e:
        return HealthCheck(component="nats", status="critical", message=f"NATS unreachable: {e}")


async def check_ollama(ollama_url: str = "https://api.ollama.com") -> HealthCheck:
    """Check Ollama cloud endpoint responsiveness."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(f"{ollama_url}/api/tags")
            if resp.status_code == 200:
                return HealthCheck(component="ollama", status="healthy", message="Ollama responding")
            return HealthCheck(component="ollama", status="degraded", message=f"Status {resp.status_code}")
    except Exception as e:
        return HealthCheck(component="ollama", status="critical", message=f"Ollama unreachable: {e}")


async def check_sovereign_memory(memory) -> HealthCheck:
    """Verify sovereign memory forest integrity."""
    try:
        result = memory.verify_all()
        if result["forest_clean"]:
            return HealthCheck(
                component="sovereign_memory",
                status="healthy",
                message=f"{result['total_memories']} memories, forest clean",
                details=result,
            )
        return HealthCheck(
            component="sovereign_memory",
            status="critical",
            message=f"{result['corrupted']} corrupted memories detected",
            details=result,
        )
    except Exception as e:
        return HealthCheck(component="sovereign_memory", status="unknown", message=str(e))


async def check_face_websocket(ws_connections: dict) -> HealthCheck:
    """Check if the face (phone) is connected via WebSocket."""
    active = sum(1 for ws in ws_connections.values() if ws and not ws.closed)
    if active > 0:
        return HealthCheck(component="face", status="healthy", message=f"{active} face(s) connected")
    return HealthCheck(component="face", status="degraded", message="No face connected")


def add_swarm_checks(
    engine,
    memory=None,
    nats_url="nats://localhost:4222",
    ollama_url="https://api.ollama.com",
    ws_connections=None,
):
    """Monkey-patch the engine's run_health_check to include swarm checks."""
    original_check = engine.run_health_check

    async def extended_health_check(self_engine=engine):
        health = await original_check()

        # Add swarm-specific checks
        extra_checks = [await check_nats(nats_url), await check_ollama(ollama_url)]
        if memory:
            extra_checks.append(await check_sovereign_memory(memory))
        if ws_connections is not None:
            extra_checks.append(await check_face_websocket(ws_connections))

        for check in extra_checks:
            health.checks.append(check)
            if check.status == "critical":
                health.score = max(0, health.score - 20)
            elif check.status == "degraded":
                health.score = max(0, health.score - 5)

        health.score = max(0, min(100, health.score))
        health.overall_status = "healthy" if health.score >= 70 else ("degraded" if health.score >= 40 else "critical")
        engine._last_health = health
        return health

    engine.run_health_check = extended_health_check
