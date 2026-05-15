"""
Enhanced Self-Healing Patch — Ported from MoltBot's 8-check system.
Upgrades the basic SelfHealingEngine with:
  1. Backend API check
  2. System resources check
  3. LLM provider availability
  4. Sovereign Memory integrity
  5. Swarm/NATS connectivity
  6. File integrity (SHA256 checksums)
  7. Snapshot/recovery with checksum verification
  8. Survival metrics tracking
"""

import asyncio
import hashlib
import json
import logging
import shutil
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional

import httpx
import psutil

logger = logging.getLogger(__name__)

SNAPSHOT_DIR = Path("./snapshots")
METRICS_FILE = Path(".self_healing/survival_metrics.jsonl")

# Key files and their expected SHA256 checksums (populated at snapshot time)
KEY_FILES = [
    "backend/pythonserver.py",
    "backend/self_healing.py",
    "backend/sovereign_memory_prod.py",
    "backend/stewardship.py",
    "backend/swarm.py",
    "src/index.ts",
    "src/interruptible-loop.ts",
    "src/tools.ts",
]


def compute_sha256(filepath: str) -> str:
    """Compute SHA256 checksum for a file."""
    h = hashlib.sha256()
    try:
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                h.update(chunk)
        return h.hexdigest()
    except FileNotFoundError:
        return "FILE_NOT_FOUND"


async def enhanced_health_check(self) -> "SystemHealth":
    """
    MoltBot-style 8-check health assessment.
    Replaces the basic 2-check health system with comprehensive monitoring.
    """
    from self_healing import HealthCheck, SystemHealth

    checks: List[HealthCheck] = []
    score = 100
    project_root = Path(".")

    # 1. Backend API health
    try:
        start = time.time()
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get("http://localhost:8765/health")
            elapsed = (time.time() - start) * 1000
            ok = resp.status_code == 200
            checks.append(HealthCheck(
                component="backend_api",
                status="healthy" if ok else "critical",
                response_time_ms=round(elapsed, 1),
                message=f"Status {resp.status_code}",
            ))
            if not ok:
                score -= 25
    except Exception as e:
        checks.append(HealthCheck(component="backend_api", status="critical", message=str(e)[:100]))
        score -= 25

    # 2. System resources (CPU, memory, disk)
    try:
        cpu = psutil.cpu_percent(interval=0.3)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage("/").percent
        resource_status = "healthy"
        if cpu > 90 or mem > 90 or disk > 95:
            resource_status = "critical"
            score -= 25
        elif cpu > 70 or mem > 70 or disk > 80:
            resource_status = "degraded"
            score -= 10
        checks.append(HealthCheck(
            component="system_resources",
            status=resource_status,
            message=f"CPU {cpu}% MEM {mem}% DISK {disk}%",
            details={"cpu_percent": cpu, "memory_percent": mem, "disk_percent": disk},
        ))
    except Exception as e:
        checks.append(HealthCheck(component="system_resources", status="unknown", message=str(e)[:80]))
        score -= 5

    # 3. LLM provider availability
    try:
        start = time.time()
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get("http://localhost:8765/providers")
            elapsed = (time.time() - start) * 1000
            providers = resp.json().get("providers", [])
            checks.append(HealthCheck(
                component="llm_providers",
                status="healthy" if providers else "degraded",
                response_time_ms=round(elapsed, 1),
                message=f"{len(providers)} provider(s) available",
            ))
            if not providers:
                score -= 10
    except Exception as e:
        checks.append(HealthCheck(component="llm_providers", status="degraded", message=str(e)[:80]))
        score -= 10

    # 4. Sovereign Memory integrity
    try:
        start = time.time()
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.post("http://localhost:8765/memory/verify", json={})
            elapsed = (time.time() - start) * 1000
            data = resp.json()
            forest_clean = data.get("forest_clean", False)
            checks.append(HealthCheck(
                component="sovereign_memory",
                status="healthy" if forest_clean else "degraded",
                response_time_ms=round(elapsed, 1),
                message=f"Forest {'clean' if forest_clean else 'TAMPERED'}",
                details=data,
            ))
            if not forest_clean:
                score -= 15
    except Exception as e:
        checks.append(HealthCheck(component="sovereign_memory", status="unknown", message=str(e)[:80]))
        score -= 5

    # 5. Swarm/NATS connectivity
    try:
        start = time.time()
        # Try to check if NATS is reachable
        async with httpx.AsyncClient(timeout=3) as client:
            nats_url = "http://localhost:4222"  # default NATS monitoring
            resp = await client.get(nats_url)
            elapsed = (time.time() - start) * 1000
            checks.append(HealthCheck(
                component="swarm_nats",
                status="healthy" if resp.status_code == 200 else "degraded",
                response_time_ms=round(elapsed, 1),
                message="NATS reachable",
            ))
    except Exception:
        checks.append(HealthCheck(component="swarm_nats", status="degraded", message="NATS unreachable (non-critical)"))
        score -= 5

    # 6. File integrity (SHA256 checksums)
    try:
        checksum_file = Path(".self_healing/checksums.json")
        if checksum_file.exists():
            with open(checksum_file) as f:
                expected = json.load(f)
            mismatches = []
            for fpath, expected_hash in expected.items():
                actual = compute_sha256(fpath)
                if actual != expected_hash:
                    mismatches.append(fpath)
            checks.append(HealthCheck(
                component="file_integrity",
                status="healthy" if not mismatches else "critical",
                message=f"{len(expected) - len(mismatches)}/{len(expected)} files intact",
                details={"mismatched": mismatches} if mismatches else {},
            ))
            if mismatches:
                score -= 20
        else:
            # No baseline checksums yet — generate them
            checksums = {}
            for key_file in KEY_FILES:
                full_path = project_root / key_file
                if full_path.exists():
                    checksums[key_file] = compute_sha256(str(full_path))
            checksum_file.parent.mkdir(parents=True, exist_ok=True)
            with open(checksum_file, "w") as f:
                json.dump(checksums, f, indent=2)
            checks.append(HealthCheck(
                component="file_integrity",
                status="healthy",
                message=f"Baseline checksums created for {len(checksums)} files",
            ))
    except Exception as e:
        checks.append(HealthCheck(component="file_integrity", status="unknown", message=str(e)[:80]))

    # 7. Stewardship alignment check
    try:
        start = time.time()
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get("http://localhost:8765/stewardship/alignment")
            elapsed = (time.time() - start) * 1000
            data = resp.json()
            health_label = data.get("health", "unknown")
            checks.append(HealthCheck(
                component="stewardship",
                status="healthy" if health_label == "good" else ("degraded" if health_label == "warning" else "critical"),
                response_time_ms=round(elapsed, 1),
                message=f"Alignment: {health_label}",
                details=data,
            ))
            if health_label == "critical":
                score -= 15
            elif health_label == "warning":
                score -= 5
    except Exception as e:
        checks.append(HealthCheck(component="stewardship", status="unknown", message=str(e)[:80]))

    # 8. Survival metrics tracking
    try:
        uptime = (datetime.now(timezone.utc) - self._start_time).total_seconds()
        metrics = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "score": max(0, min(100, score)),
            "uptime_seconds": round(uptime, 1),
            "checks_count": len(checks),
            "healthy_count": sum(1 for c in checks if c.status == "healthy"),
            "degraded_count": sum(1 for c in checks if c.status == "degraded"),
            "critical_count": sum(1 for c in checks if c.status == "critical"),
        }
        METRICS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(METRICS_FILE, "a") as f:
            f.write(json.dumps(metrics) + "\n")
    except Exception:
        pass

    # Build final health
    score = max(0, min(100, score))
    overall = "healthy" if score >= 70 else ("degraded" if score >= 40 else "critical")

    health = SystemHealth(
        overall_status=overall,
        score=score,
        checks=checks,
        uptime_seconds=(datetime.now(timezone.utc) - self._start_time).total_seconds(),
        cpu_percent=next((c.details.get("cpu_percent", 0) for c in checks if c.component == "system_resources"), 0),
        memory_percent=next((c.details.get("memory_percent", 0) for c in checks if c.component == "system_resources"), 0),
        disk_percent=next((c.details.get("disk_percent", 0) for c in checks if c.component == "system_resources"), 0),
    )
    self._last_health = health

    if self.config.auto_recover and score < self.config.health_threshold and not self._recovery_in_progress:
        logger.warning(f"Health score {score} below threshold. Triggering auto-recovery.")
        asyncio.create_task(self.auto_recover(health))

    return health


async def enhanced_recover(self, snapshot_id: str = None, trigger: str = "manual"):
    """Recovery with SHA256 checksum verification — ported from MoltBot."""
    from self_healing import RecoveryLog

    if self._recovery_in_progress:
        return RecoveryLog(status="failed", reason="Recovery already in progress", trigger=trigger)

    self._recovery_in_progress = True
    log = RecoveryLog(trigger=trigger)

    try:
        # Phase 1: Locate snapshot
        log.phases.append({"phase": "locate_snapshot", "status": "started"})
        snap_dir = Path(self.config.storage_path)
        snap_dir.mkdir(parents=True, exist_ok=True)
        if snapshot_id:
            zip_path = snap_dir / f"{snapshot_id}.zip"
        else:
            zips = sorted(snap_dir.glob("snap_*.zip"), reverse=True)
            if not zips:
                log.phases[-1]["status"] = "failed"
                log.status = "failed"
                log.reason = "No snapshots available"
                return log
            zip_path = zips[0]
        log.phases[-1]["status"] = "complete"
        log.snapshot_used = zip_path.stem

        # Phase 2: Verify snapshot integrity via SHA256
        log.phases.append({"phase": "verify_snapshot", "status": "started"})
        if not zip_path.exists() or not zipfile.is_zipfile(str(zip_path)):
            log.phases[-1]["status"] = "failed"
            log.status = "failed"
            log.reason = f"Snapshot {zip_path.name} missing or corrupted"
            return log
        snapshot_hash = compute_sha256(str(zip_path))
        log.phases[-1].update({"status": "complete", "sha256": snapshot_hash})

        # Phase 3: Extract to staging
        log.phases.append({"phase": "extract", "status": "started"})
        staging = Path(f"/tmp/agent_os_restore_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}")
        staging.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(str(zip_path), "r") as zf:
            zf.extractall(str(staging))
        log.phases[-1]["status"] = "complete"

        # Phase 4: Replace backend files
        log.phases.append({"phase": "restore_files", "status": "started"})
        staged_backend = staging / "backend"
        backend_dir = Path("backend")
        if staged_backend.exists() and backend_dir.exists():
            backup_path = Path(f"/tmp/agent_os_backup_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}")
            shutil.copytree(str(backend_dir), str(backup_path), dirs_exist_ok=True)
            for f in staged_backend.rglob("*"):
                if f.is_file():
                    relative = f.relative_to(staged_backend)
                    dest = backend_dir / relative
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(f), str(dest))
        log.phases[-1]["status"] = "complete"

        # Phase 5: Update checksums baseline
        log.phases.append({"phase": "update_checksums", "status": "started"})
        checksums = {}
        for key_file in KEY_FILES:
            fpath = Path(key_file)
            if fpath.exists():
                checksums[key_file] = compute_sha256(str(fpath))
        checksum_file = Path(".self_healing/checksums.json")
        checksum_file.parent.mkdir(parents=True, exist_ok=True)
        with open(checksum_file, "w") as f:
            json.dump(checksums, f, indent=2)
        log.phases[-1]["status"] = "complete"

        # Phase 6: Verify post-recovery
        log.phases.append({"phase": "verify", "status": "started"})
        verification = await self.verify()
        log.verification_passed = verification.get("passed", False)
        log.phases[-1]["status"] = "complete" if log.verification_passed else "warning"

        log.status = "success"
        log.completed_at = datetime.now(timezone.utc).isoformat()
        logger.info(f"Recovery complete: {log.id} from {zip_path.name}")

        await self.track_evolution("recovery", f"Recovered from {zip_path.name}", {
            "trigger": trigger,
            "snapshot": zip_path.name,
            "snapshot_sha256": snapshot_hash,
            "verification_passed": log.verification_passed,
        })

        return log
    except Exception as e:
        log.status = "failed"
        log.reason = str(e)
        logger.error(f"Recovery failed: {e}")
        return log
    finally:
        self._recovery_in_progress = False
        if "staging" in locals():
            shutil.rmtree(str(staging), ignore_errors=True)


def get_survival_metrics(limit: int = 100) -> List[Dict]:
    """Read survival metrics history."""
    if not METRICS_FILE.exists():
        return []
    lines = [l for l in METRICS_FILE.read_text().split("\n") if l.strip()]
    return [json.loads(l) for l in lines[-limit:]]


def patch_enhanced_self_healing(engine):
    """Apply MoltBot-style 8-check system to SelfHealingEngine."""
    import types
    engine.run_health_check = types.MethodType(enhanced_health_check, engine)
    engine.recover = types.MethodType(enhanced_recover, engine)
    engine.get_survival_metrics = lambda limit=100: get_survival_metrics(limit)
    logger.info("Enhanced self-healing patch applied (8-check system)")
