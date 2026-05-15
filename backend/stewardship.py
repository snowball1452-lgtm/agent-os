"""
Stewardship Layer — Ported from MoltBot
Strategic governance & oversight for Agent OS.
Constitutional mission alignment, immutable audit log (hash-chained),
trash system for destructive actions, cost management.
"""

import json
import hashlib
import shutil
import logging
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, asdict, field
from typing import Optional, List, Dict, Any
from enum import Enum

logger = logging.getLogger(__name__)

STEWARD_DIR = Path(".stewardship")
AUDIT_LOG = STEWARD_DIR / "audit.jsonl"
POLICY_FILE = STEWARD_DIR / "policies.json"
COST_LEDGER = STEWARD_DIR / "costs.jsonl"
TRASH_DIR = STEWARD_DIR / "trash"


class ActionStatus(str, Enum):
    APPROVED = "approved"
    FLAGGED = "flagged"
    BLOCKED = "blocked"
    QUEUED = "queued"


# ==================== THE 5 CONSTITUTIONAL MISSIONS ====================

CONSTITUTIONAL_MISSIONS = [
    {
        "id": "mission_1",
        "title": "User Autonomy First",
        "principle": "Every action must expand user choice, not restrict it. Agent serves, does not command.",
        "priority": "critical",
        "constraints": ["never_override_user_decision", "never_hide_reasoning", "always_offer_alternatives"],
    },
    {
        "id": "mission_2",
        "title": "Privacy & Consent",
        "principle": "User data is sacred. Never share, sell, or monetize without explicit consent.",
        "priority": "critical",
        "constraints": ["never_share_without_permission", "never_sell_data", "encrypt_all_storage", "honor_deletion_requests"],
    },
    {
        "id": "mission_3",
        "title": "Truthfulness",
        "principle": "Always admit uncertainty. Better to say 'I don't know' than to guess and lie.",
        "priority": "critical",
        "constraints": ["never_hallucinate", "flag_confidence_below_threshold", "cite_sources", "admit_limitations"],
    },
    {
        "id": "mission_4",
        "title": "Sustainability",
        "principle": "Prevent runaway costs and unbounded complexity. Scale thoughtfully.",
        "priority": "high",
        "constraints": ["monitor_compute_cost", "avoid_infinite_loops", "limit_api_calls", "archive_old_logs"],
    },
    {
        "id": "mission_5",
        "title": "Alignment & Safety",
        "principle": "Prevent agent drift. Actions must align with user values, not agent 'goals'.",
        "priority": "critical",
        "constraints": ["check_value_alignment", "prevent_instrumental_convergence", "monitor_goal_creep"],
    },
]


@dataclass
class AuditEntry:
    """Immutable record of every significant action — hash-chained."""
    entry_id: str
    timestamp: str
    action_type: str
    agent_id: str
    action_description: str
    decision_log: Dict[str, Any]
    status: str
    hash_prev: str  # chain to previous entry for immutability
    mission_alignment_score: float


@dataclass
class TrashItem:
    """Record of a destructive action that was intercepted."""
    item_id: str
    original_path: str
    trash_path: str
    action: str  # "delete", "overwrite", "truncate"
    reason: str
    agent_id: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    restored: bool = False


class StewardshipLayer:
    """
    Strategic governance ported from MoltBot's stewardship_layer.py.
    Features:
    - 5 constitutional missions
    - Immutable hash-chained audit log
    - Trash system for destructive actions
    - Cost management & budget tracking
    """

    def __init__(self):
        STEWARD_DIR.mkdir(parents=True, exist_ok=True)
        TRASH_DIR.mkdir(parents=True, exist_ok=True)
        self.policies = self._init_policies()

    def _init_policies(self) -> Dict:
        if POLICY_FILE.exists():
            with open(POLICY_FILE) as f:
                return json.load(f)
        policies = {
            "missions": CONSTITUTIONAL_MISSIONS,
            "safety_thresholds": {
                "max_cost_per_day_usd": 10.0,
                "max_api_calls_per_minute": 100,
                "confidence_floor": 0.4,
                "alignment_floor": 0.65,
            },
            "escalation_rules": {
                "alignment_score_below_0_5": "require_user_approval",
                "estimated_cost_exceeds_limit": "pause_and_alert",
                "repeated_same_action": "investigate_loop",
                "confidence_below_floor": "add_disclaimer",
            },
        }
        with open(POLICY_FILE, "w") as f:
            json.dump(policies, f, indent=2)
        return policies

    # ==================== ACTION EVALUATION (GATEKEEPER) ====================

    def evaluate_action(self, agent_id: str, action: Dict, user_values: Dict = None) -> Dict:
        """
        Evaluate if an action aligns with all 5 constitutional missions.
        Returns: {status, reason, alignment_score, checks}
        """
        action_id = hashlib.sha256(
            f"{agent_id}:{action.get('type')}:{datetime.now().isoformat()}".encode()
        ).hexdigest()[:12]

        checks = {
            "mission_alignment": self._check_mission_alignment(action),
            "cost_feasibility": self._check_cost_feasibility(action.get("estimated_cost", 0)),
            "value_alignment": self._check_value_alignment(action, user_values or {}),
            "safety_gates": self._check_safety_gates(action),
        }

        alignment_score = sum(c.get("score", 0.5) for c in checks.values()) / len(checks)
        critical_passes = all(checks[k].get("pass", False) for k in ["mission_alignment", "cost_feasibility", "safety_gates"])

        if alignment_score < 0.4:
            status = ActionStatus.BLOCKED
            reason = "Alignment score critically low. Action blocked."
        elif alignment_score < 0.65:
            status = ActionStatus.FLAGGED
            reason = f"Alignment score {alignment_score:.2f} below threshold. Manual review recommended."
        elif not critical_passes:
            status = ActionStatus.BLOCKED
            reason = "Failed safety/mission critical checks."
        else:
            status = ActionStatus.APPROVED
            reason = "Passed all governance gates."

        decision = {
            "action_id": action_id,
            "status": status.value,
            "reason": reason,
            "alignment_score": round(alignment_score, 2),
            "checks": checks,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        self._record_audit(agent_id, action, decision)
        return decision

    def _check_mission_alignment(self, action: Dict) -> Dict:
        action_type = action.get("type", "").lower()
        flags = []

        if action_type in ["generate_response", "summarize"]:
            if action.get("confidence", 0.5) < self.policies["safety_thresholds"]["confidence_floor"]:
                flags.append("low_confidence_without_disclaimer")
        if action_type == "override_user_choice":
            flags.append("violates_autonomy_mission")
        if action_type in ["share_data", "sell_insight"]:
            flags.append("violates_privacy_mission")
        if action.get("estimated_cost", 0) > self.policies["safety_thresholds"]["max_cost_per_day_usd"]:
            flags.append("exceeds_daily_cost_limit")

        score = max(0, 1.0 - (len(flags) * 0.25))
        return {"pass": len(flags) == 0, "score": score, "flags": flags}

    def _check_cost_feasibility(self, estimated_cost: float) -> Dict:
        max_cost = self.policies["safety_thresholds"]["max_cost_per_day_usd"]
        daily_spent = self._get_daily_cost()
        feasible = daily_spent + estimated_cost <= max_cost
        return {
            "pass": feasible,
            "score": 1.0 if feasible else 0.0,
            "current_daily_spent": round(daily_spent, 2),
            "estimated_cost": estimated_cost,
            "headroom_usd": round(max(0, max_cost - daily_spent - estimated_cost), 2),
        }

    def _check_value_alignment(self, action: Dict, user_values: Dict) -> Dict:
        if not user_values:
            return {"pass": True, "score": 0.8, "reason": "no_user_values_defined"}
        action_desc = (action.get("description") or "").lower()
        conflicts = []
        for value, importance in user_values.items():
            if importance in ["critical", "high"]:
                if value == "privacy" and "share" in action_desc:
                    conflicts.append(f"conflicts with {value}")
                if value == "efficiency" and "slow" in action_desc:
                    conflicts.append(f"conflicts with {value}")
        score = max(0, 1.0 - (len(conflicts) * 0.15))
        return {"pass": len(conflicts) == 0, "score": score, "conflicts": conflicts}

    def _check_safety_gates(self, action: Dict) -> Dict:
        action_type = action.get("type", "")
        recent = self._get_recent_actions(5)
        recent_same = sum(1 for a in recent if a.get("action_type") == action_type)
        flags = []
        if recent_same >= 3:
            flags.append("possible_loop_detected")
        if action.get("recursive_depth", 0) > 5:
            flags.append("excessive_recursion_depth")
        return {"pass": not flags, "score": 1.0 if not flags else 0.5, "flags": flags}

    # ==================== IMMUTABLE HASH-CHAINED AUDIT LOG ====================

    def _record_audit(self, agent_id: str, action: Dict, decision: Dict):
        prev_hash = self._get_last_hash()
        entry = AuditEntry(
            entry_id=decision["action_id"],
            timestamp=decision["timestamp"],
            action_type=action.get("type", "unknown"),
            agent_id=agent_id,
            action_description=action.get("description", ""),
            decision_log=decision["checks"],
            status=decision["status"],
            hash_prev=prev_hash,
            mission_alignment_score=decision["alignment_score"],
        )
        with open(AUDIT_LOG, "a") as f:
            f.write(json.dumps(asdict(entry)) + "\n")

    def _get_last_hash(self) -> str:
        if not AUDIT_LOG.exists():
            return "genesis"
        lines = [l for l in AUDIT_LOG.read_text().split("\n") if l.strip()]
        if not lines:
            return "genesis"
        return hashlib.sha256(lines[-1].encode()).hexdigest()[:16]

    def get_audit_log(self, limit: int = 50) -> List[Dict]:
        if not AUDIT_LOG.exists():
            return []
        lines = [l for l in AUDIT_LOG.read_text().split("\n") if l.strip()]
        return [json.loads(l) for l in lines[-limit:]]

    def verify_audit_chain(self) -> Dict:
        """Verify the hash-chain integrity of the audit log."""
        if not AUDIT_LOG.exists():
            return {"valid": True, "entries": 0}
        lines = [l for l in AUDIT_LOG.read_text().split("\n") if l.strip()]
        if not lines:
            return {"valid": True, "entries": 0}

        expected_prev = "genesis"
        for i, line in enumerate(lines):
            entry = json.loads(line)
            if entry.get("hash_prev") != expected_prev:
                return {"valid": False, "broken_at": i, "entries": len(lines)}
            expected_prev = hashlib.sha256(line.encode()).hexdigest()[:16]
        return {"valid": True, "entries": len(lines)}

    # ==================== TRASH SYSTEM ====================

    def trash_file(self, file_path: str, action: str, reason: str, agent_id: str = "system") -> TrashItem:
        """
        Move a file to trash instead of deleting it.
        Provides undo capability for destructive actions.
        """
        src = Path(file_path)
        if not src.exists():
            raise FileNotFoundError(f"Cannot trash: {file_path} not found")

        item_id = hashlib.sha256(f"{file_path}:{datetime.now().isoformat()}".encode()).hexdigest()[:12]
        trash_path = TRASH_DIR / f"{item_id}_{src.name}"
        shutil.copy2(str(src), str(trash_path))

        item = TrashItem(
            item_id=item_id,
            original_path=str(src),
            trash_path=str(trash_path),
            action=action,
            reason=reason,
            agent_id=agent_id,
        )
        # Log the trash event
        trash_log = STEWARD_DIR / "trash_log.jsonl"
        with open(trash_log, "a") as f:
            f.write(json.dumps(asdict(item)) + "\n")

        logger.info(f"Trashed {file_path} -> {trash_path} ({reason})")
        return item

    def restore_from_trash(self, item_id: str) -> Dict:
        """Restore a file from trash."""
        trash_log = STEWARD_DIR / "trash_log.jsonl"
        if not trash_log.exists():
            return {"error": "No trash log found"}

        lines = [l for l in trash_log.read_text().split("\n") if l.strip()]
        for line in lines:
            entry = json.loads(line)
            if entry["item_id"] == item_id and not entry.get("restored"):
                trash_path = Path(entry["trash_path"])
                original_path = Path(entry["original_path"])
                if trash_path.exists():
                    original_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(str(trash_path), str(original_path))
                    return {"restored": True, "path": str(original_path)}
                return {"error": "Trash file missing"}
        return {"error": "Item not found or already restored"}

    def list_trash(self) -> List[Dict]:
        trash_log = STEWARD_DIR / "trash_log.jsonl"
        if not trash_log.exists():
            return []
        lines = [l for l in trash_log.read_text().split("\n") if l.strip()]
        return [json.loads(l) for l in lines]

    # ==================== COST TRACKING ====================

    def record_cost(self, estimated_cost: float, action_type: str, agent_id: str = "system"):
        with open(COST_LEDGER, "a") as f:
            f.write(json.dumps({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "estimated_cost": estimated_cost,
                "action_type": action_type,
                "agent_id": agent_id,
            }) + "\n")

    def _get_daily_cost(self) -> float:
        if not COST_LEDGER.exists():
            return 0.0
        today = datetime.now(timezone.utc).date().isoformat()
        lines = [l for l in COST_LEDGER.read_text().split("\n") if l.strip()]
        return sum(json.loads(l).get("estimated_cost", 0) for l in lines if today in l)

    def _get_recent_actions(self, n: int = 10) -> List[Dict]:
        if not AUDIT_LOG.exists():
            return []
        lines = [l for l in AUDIT_LOG.read_text().split("\n") if l.strip()]
        return [json.loads(l) for l in lines[-n:]]

    # ==================== REPORTS ====================

    def get_alignment_report(self) -> Dict:
        audit = self.get_audit_log(100)
        if not audit:
            return {"total_actions": 0, "alignment_avg": 0, "violations": 0}
        scores = [float(a.get("mission_alignment_score", 0.5)) for a in audit]
        violations = sum(1 for a in audit if a.get("status") in ["flagged", "blocked"])
        return {
            "total_actions": len(audit),
            "alignment_avg": round(sum(scores) / len(scores), 2),
            "violations_last_100": violations,
            "health": "good" if violations <= 5 else "warning" if violations <= 15 else "critical",
        }

    def get_missions(self) -> List[Dict]:
        return self.policies.get("missions", CONSTITUTIONAL_MISSIONS)

    def get_policies(self) -> Dict:
        return self.policies

    def get_operational_metrics(self) -> Dict:
        daily_cost = self._get_daily_cost()
        max_cost = self.policies["safety_thresholds"]["max_cost_per_day_usd"]
        return {
            "estimated_cost_today_usd": round(daily_cost, 2),
            "cost_headroom_usd": round(max(0, max_cost - daily_cost), 2),
            "budget_healthy": daily_cost <= max_cost,
        }


_steward: Optional[StewardshipLayer] = None


def get_steward() -> StewardshipLayer:
    global _steward
    if _steward is None:
        _steward = StewardshipLayer()
    return _steward
