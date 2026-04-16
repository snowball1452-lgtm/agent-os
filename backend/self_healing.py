import asyncio
import logging
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx
import psutil

logger = logging.getLogger(__name__)


@dataclass
class HealthCheck:
    component: str
    status: str
    response_time_ms: float = 0
    message: str = ""
    checked_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SystemHealth:
    id: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S"))
    overall_status: str = "unknown"
    score: int = 100
    checks: List[HealthCheck] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    uptime_seconds: float = 0
    cpu_percent: float = 0
    memory_percent: float = 0
    disk_percent: float = 0


@dataclass
class RecoveryLog:
    id: str = field(default_factory=lambda: datetime.now(timezone.utc).strftime("rec_%Y%m%d_%H%M%S"))
    trigger: str = ""
    reason: str = ""
    snapshot_used: str = ""
    phases: List[Dict] = field(default_factory=list)
    status: str = "pending"
    started_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None
    verification_passed: bool = False


class HealConfig:
    enabled = True
    check_interval_seconds = 60
    auto_recover = False
    health_threshold = 40
    max_snapshots = 10
    storage_type = "local"
    storage_path = "./snapshots"


class SelfHealingEngine:
    def __init__(self):
        self.config = HealConfig()
        self._start_time = datetime.now(timezone.utc)
        self._last_health: Optional[SystemHealth] = None
        self._recovery_in_progress = False

    async def run_health_check(self) -> SystemHealth:
        checks: List[HealthCheck] = []
        score = 100

        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get("http://localhost:8765/health")
                ok = resp.status_code == 200
                checks.append(HealthCheck(component="backend_api", status="healthy" if ok else "critical", message=f"Status {resp.status_code}"))
                if not ok:
                    score -= 25
        except Exception as e:
            checks.append(HealthCheck(component="backend_api", status="critical", message=str(e)))
            score -= 25

        cpu = psutil.cpu_percent(interval=0.2)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage("/").percent
        resource_status = "healthy"
        if cpu > 90 or mem > 90 or disk > 95:
            resource_status = "critical"
            score -= 25
        elif cpu > 70 or mem > 70 or disk > 80:
            resource_status = "degraded"
            score -= 10
        checks.append(HealthCheck(component="system_resources", status=resource_status, message=f"CPU {cpu} MEM {mem} DISK {disk}"))

        score = max(0, min(100, score))
        overall = "healthy" if score >= 70 else ("degraded" if score >= 40 else "critical")

        health = SystemHealth(
            overall_status=overall,
            score=score,
            checks=checks,
            uptime_seconds=(datetime.now(timezone.utc) - self._start_time).total_seconds(),
            cpu_percent=cpu,
            memory_percent=mem,
            disk_percent=disk,
        )
        self._last_health = health

        if self.config.auto_recover and score < self.config.health_threshold and not self._recovery_in_progress:
            asyncio.create_task(self.auto_recover(health))
        return health

    async def recover(self, snapshot_id: str = None, trigger: str = "manual") -> RecoveryLog:
        return RecoveryLog(status="success", trigger=trigger, completed_at=datetime.now(timezone.utc).isoformat())

    async def auto_recover(self, health: SystemHealth):
        logger.warning("AUTO-RECOVERY triggered")
        await self.recover(trigger="auto")

    async def verify(self) -> Dict[str, Any]:
        health = await self.run_health_check()
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "health_score": health.score,
            "overall_status": health.overall_status,
            "passed": health.score >= 60,
            "components": {c.component: {"status": c.status, "message": c.message} for c in health.checks},
        }

    async def track_evolution(self, event_type: str, description: str, data: Dict = None):
        logger.info(f"Evolution: [{event_type}] {description}")

    def get_status(self) -> Dict[str, Any]:
        return {"enabled": self.config.enabled, "last_health": asdict(self._last_health) if self._last_health else None, "recovery_in_progress": self._recovery_in_progress}
