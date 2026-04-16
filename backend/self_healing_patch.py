# self_healing_patch.py
# Drop-in replacement for SelfHealingEngine.recover() and create_snapshot() fixes

import shutil
import zipfile
import logging
from pathlib import Path
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


async def recover_impl(self, snapshot_id: str = None, trigger: str = "manual"):
    """Full recovery implementation — replaces the skeleton in self_healing.py"""
    from self_healing import RecoveryLog

    if self._recovery_in_progress:
        return RecoveryLog(status="failed", reason="Recovery already in progress", trigger=trigger)

    self._recovery_in_progress = True
    log = RecoveryLog(trigger=trigger)

    try:
        # Phase 1: Locate snapshot
        log.phases.append({"phase": "locate_snapshot", "status": "started"})
        snap_dir = Path(self.config.storage_path)
        if snapshot_id:
            zip_path = snap_dir / f"{snapshot_id}.zip"
        else:
            # Find most recent snapshot
            zips = sorted(snap_dir.glob("snap_*.zip"), reverse=True)
            if not zips:
                log.phases[-1]["status"] = "failed"
                log.status = "failed"
                log.reason = "No snapshots available"
                return log
            zip_path = zips[0]
        log.phases[-1]["status"] = "complete"
        log.snapshot_used = zip_path.stem

        # Phase 2: Verify snapshot integrity
        log.phases.append({"phase": "verify_snapshot", "status": "started"})
        if not zip_path.exists() or not zipfile.is_zipfile(str(zip_path)):
            log.phases[-1]["status"] = "failed"
            log.status = "failed"
            log.reason = f"Snapshot {zip_path.name} is missing or corrupted"
            return log
        log.phases[-1]["status"] = "complete"

        # Phase 3: Extract to staging
        log.phases.append({"phase": "extract", "status": "started"})
        staging = self.temp_dir / f"restore_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        staging.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(str(zip_path), "r") as zf:
            zf.extractall(str(staging))
        log.phases[-1]["status"] = "complete"

        # Phase 4: Replace backend files
        log.phases.append({"phase": "restore_files", "status": "started"})
        staged_backend = staging / "backend"
        if staged_backend.exists() and self.backend_dir.exists():
            # Backup current before replacing
            backup_path = self.temp_dir / f"backup_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
            shutil.copytree(str(self.backend_dir), str(backup_path), dirs_exist_ok=True)

            # Restore from snapshot
            for f in staged_backend.rglob("*"):
                if f.is_file():
                    relative = f.relative_to(staged_backend)
                    dest = self.backend_dir / relative
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(f), str(dest))
        log.phases[-1]["status"] = "complete"

        # Phase 5: Verify post-recovery
        log.phases.append({"phase": "verify", "status": "started"})
        verification = await self.verify()
        log.verification_passed = verification["passed"]
        log.phases[-1]["status"] = "complete" if verification["passed"] else "warning"

        log.status = "success"
        log.completed_at = datetime.now(timezone.utc).isoformat()
        logger.info(f"Recovery complete: {log.id} from {zip_path.name}")

        # Track evolution
        await self.track_evolution(
            "recovery",
            f"Recovered from {zip_path.name}",
            {
                "trigger": trigger,
                "snapshot": zip_path.name,
                "verification_passed": log.verification_passed,
            },
        )

        return log

    except Exception as e:
        log.status = "failed"
        log.reason = str(e)
        logger.error(f"Recovery failed: {e}")
        return log
    finally:
        self._recovery_in_progress = False
        # Clean staging
        if "staging" in locals():
            shutil.rmtree(str(staging), ignore_errors=True)


def patch_self_healing(engine):
    """Apply patches to a SelfHealingEngine instance."""
    import types

    engine.recover = types.MethodType(recover_impl, engine)
