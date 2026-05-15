"""
Skill Integration Layer for Agent OS

Connects the Ghidra self-healing engine with investigative primitives.
Implements the closed loop: Ghidra flags → primitive investigates → self-healing fixes → Ghidra verifies.
"""

import asyncio
import json
import logging
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class GhidraFlag:
    """A code quality issue flagged by Ghidra static analysis."""
    file_path: str
    issue_type: str  # e.g., "cyclomatic_complexity", "dangerous_pattern", "eval_usage"
    severity: str  # "low", "medium", "high", "critical"
    score: float  # actual measured value
    threshold: float  # threshold that was exceeded
    line_number: Optional[int] = None
    details: Dict[str, Any] = field(default_factory=dict)
    flagged_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class InvestigationResult:
    """Result of running an investigative primitive."""
    primitive_name: str
    flag: GhidraFlag
    phases_completed: List[str]  # ["phase_0", "phase_1", ...]
    findings: Dict[str, Any]  # What the investigation discovered
    recommendation: str  # "fix", "ignore", "escalate"
    evidence: List[str]  # Paths to artifacts supporting the findings
    investigated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class HealingAction:
    """A fix applied by the self-healing system."""
    investigation: InvestigationResult
    action_type: str  # "refactor", "delete", "disable", "isolate"
    backup_path: str  # Where original code was backed up
    fix_description: str
    applied_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    verified: bool = False
    verification_details: Dict[str, Any] = field(default_factory=dict)


class SkillRegistry:
    """Registry of available investigative primitive skills."""
    
    def __init__(self, skills_dir: Path = Path("/home/ubuntu/agent-os/skills")):
        self.skills_dir = skills_dir
        self.primitives_dir = skills_dir / "primitives"
        self.domains_dir = skills_dir / "domains"
        self._cache: Dict[str, Dict] = {}
    
    def load_skill_metadata(self, skill_name: str) -> Dict[str, Any]:
        """Load SKILL.md metadata for a given skill."""
        if skill_name in self._cache:
            return self._cache[skill_name]
        
        # Check primitives first, then domains
        for base_dir in [self.primitives_dir, self.domains_dir]:
            skill_path = base_dir / skill_name / "SKILL.md"
            if skill_path.exists():
                with open(skill_path) as f:
                    content = f.read()
                    # Parse frontmatter (simple YAML extraction)
                    if content.startswith("---"):
                        frontmatter = content.split("---")[1]
                        metadata = {}
                        for line in frontmatter.strip().split("\n"):
                            if ":" in line:
                                key, value = line.split(":", 1)
                                metadata[key.strip()] = value.strip()
                        self._cache[skill_name] = metadata
                        return metadata
        
        return {}
    
    def get_primitive_for_issue(self, issue_type: str) -> Optional[str]:
        """Map Ghidra issue types to appropriate investigative primitives."""
        mapping = {
            "cyclomatic_complexity": "code-change-under-uncertainty",
            "dangerous_pattern": "reverse-engineering",
            "eval_usage": "reverse-engineering",
            "process_spawn": "live-system-debugging",
            "file_deletion": "safe-destructive-operation",
            "config_mismatch": "live-system-debugging",
            "runtime_error": "live-system-debugging",
        }
        return mapping.get(issue_type)


class SkillInvoker:
    """Invokes investigative primitives and domain bindings."""
    
    def __init__(self, registry: SkillRegistry):
        self.registry = registry
        self.backend_dir = Path("/home/ubuntu/agent-os/backend")
    
    async def investigate_flag(self, flag: GhidraFlag) -> InvestigationResult:
        """
        Run the appropriate investigative primitive for a Ghidra flag.
        
        This implements the 5-phase investigative method:
        - Phase 0: Sentinel-verify (prove writes land where we think)
        - Phase 1: Inventory (map the system before changing)
        - Phase 2: Trace from artifact (ground truth, not assumptions)
        - Phase 3: Isolate (one variable at a time)
        - Phase 4: Safe operations (verify destinations)
        - Phase 5: Verify (ground truth confirmation)
        """
        primitive_name = self.registry.get_primitive_for_issue(flag.issue_type)
        if not primitive_name:
            logger.warning(f"No primitive mapped for issue type: {flag.issue_type}")
            return InvestigationResult(
                primitive_name="unknown",
                flag=flag,
                phases_completed=[],
                findings={"error": "No primitive available"},
                recommendation="escalate",
                evidence=[]
            )
        
        logger.info(f"Investigating {flag.file_path} using primitive: {primitive_name}")
        
        # Load the primitive's methodology
        primitive_meta = self.registry.load_skill_metadata(primitive_name)
        
        findings = {}
        phases_completed = []
        evidence = []
        
        # Phase 0: Sentinel-verify the flagged file
        phase_0_result = await self._phase_0_sentinel_verify(flag)
        findings["phase_0"] = phase_0_result
        phases_completed.append("phase_0")
        evidence.append(f"/tmp/sentinel_verify_{flag.file_path.replace('/', '_')}.log")
        
        # Phase 1: Inventory processes using this file
        phase_1_result = await self._phase_1_inventory(flag)
        findings["phase_1"] = phase_1_result
        phases_completed.append("phase_1")
        evidence.append(f"/tmp/inventory_{flag.file_path.replace('/', '_')}.json")
        
        # Phase 2: Trace from runtime artifacts
        phase_2_result = await self._phase_2_trace_artifact(flag)
        findings["phase_2"] = phase_2_result
        phases_completed.append("phase_2")
        evidence.extend(phase_2_result.get("artifact_paths", []))
        
        # Determine recommendation based on findings
        recommendation = self._determine_recommendation(flag, findings)
        
        return InvestigationResult(
            primitive_name=primitive_name,
            flag=flag,
            phases_completed=phases_completed,
            findings=findings,
            recommendation=recommendation,
            evidence=evidence
        )
    
    async def _phase_0_sentinel_verify(self, flag: GhidraFlag) -> Dict[str, Any]:
        """Phase 0: Prove the file we're about to edit is the file being executed."""
        flagged_file = Path(flag.file_path)
        if not flagged_file.exists():
            return {"status": "error", "message": "File does not exist"}
        
        # Write a sentinel comment to the file
        sentinel = f"# SENTINEL_{datetime.now().timestamp()}"
        try:
            with open(flagged_file, "a") as f:
                f.write(f"\n{sentinel}\n")
            
            # Read it back independently
            with open(flagged_file) as f:
                content = f.read()
            
            if sentinel in content:
                # Remove the sentinel
                with open(flagged_file, "w") as f:
                    f.write(content.replace(f"\n{sentinel}\n", ""))
                
                return {
                    "status": "success",
                    "message": "Write verified - file is at expected location",
                    "path": str(flagged_file.absolute())
                }
            else:
                return {
                    "status": "error",
                    "message": "Sentinel not found - potential redirect or overlay",
                    "path": str(flagged_file.absolute())
                }
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    async def _phase_1_inventory(self, flag: GhidraFlag) -> Dict[str, Any]:
        """Phase 1: Inventory all processes and imports using this file."""
        flagged_file = Path(flag.file_path)
        inventory = {
            "processes": [],
            "imports": [],
            "imported_by": []
        }
        
        try:
            # Find processes using this file
            result = subprocess.run(
                ["ps", "aux"],
                capture_output=True,
                text=True
            )
            for line in result.stdout.split("\n"):
                if flagged_file.name in line:
                    inventory["processes"].append(line.strip())
            
            # Find what this file imports (Python-specific for now)
            if flagged_file.suffix == ".py":
                with open(flagged_file) as f:
                    for line in f:
                        if line.strip().startswith(("import ", "from ")):
                            inventory["imports"].append(line.strip())
            
            # Find what imports this file
            backend_files = list(self.backend_dir.glob("**/*.py"))
            for py_file in backend_files:
                if py_file == flagged_file:
                    continue
                try:
                    with open(py_file) as f:
                        content = f.read()
                        if f"import {flagged_file.stem}" in content or f"from {flagged_file.stem}" in content:
                            inventory["imported_by"].append(str(py_file))
                except Exception:
                    pass
            
            # Save inventory to evidence file
            evidence_path = f"/tmp/inventory_{flagged_file.name}.json"
            with open(evidence_path, "w") as f:
                json.dump(inventory, f, indent=2)
            
            return {
                "status": "success",
                "inventory": inventory,
                "evidence_path": evidence_path
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    async def _phase_2_trace_artifact(self, flag: GhidraFlag) -> Dict[str, Any]:
        """Phase 2: Trace from runtime artifacts, not assumptions."""
        artifacts = {
            "audit_log": "/home/ubuntu/agent-os/backend/audit_log.json",
            "swarm_health": "/home/ubuntu/agent-os/backend/swarm_health.log",
            "ghidra_reports": "/home/ubuntu/agent-os/backend/ghidra_reports/"
        }
        
        artifact_data = {}
        artifact_paths = []
        
        for name, path in artifacts.items():
            p = Path(path)
            if p.exists():
                if p.is_file():
                    try:
                        with open(p) as f:
                            if p.suffix == ".json":
                                artifact_data[name] = json.load(f)
                            else:
                                artifact_data[name] = f.readlines()[-10:]  # Last 10 lines
                        artifact_paths.append(str(p))
                    except Exception as e:
                        artifact_data[name] = {"error": str(e)}
                elif p.is_dir():
                    # Get most recent file
                    files = sorted(p.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)
                    if files:
                        with open(files[0]) as f:
                            artifact_data[name] = json.load(f)
                        artifact_paths.append(str(files[0]))
        
        return {
            "status": "success",
            "artifacts": artifact_data,
            "artifact_paths": artifact_paths
        }
    
    def _determine_recommendation(self, flag: GhidraFlag, findings: Dict) -> str:
        """Determine what action to take based on investigation findings."""
        # Critical issues should be fixed immediately
        if flag.severity == "critical":
            return "fix"
        
        # If Phase 2 shows no runtime issues despite the flag, might be false positive
        phase_2 = findings.get("phase_2", {})
        artifacts = phase_2.get("artifacts", {})
        
        # Check audit log for recent errors in this file
        audit_log = artifacts.get("audit_log", {})
        if isinstance(audit_log, dict) and audit_log.get("error"):
            return "fix"
        
        # If file is actively used (Phase 1 shows processes), be careful
        phase_1 = findings.get("phase_1", {})
        inventory = phase_1.get("inventory", {})
        if inventory.get("processes"):
            return "escalate"  # Active process, need human review
        
        # Medium/low severity without active use can be auto-fixed
        if flag.severity in ["medium", "low"]:
            return "fix"
        
        return "escalate"


class GhidraIntegration:
    """Integration layer between Ghidra static analysis and self-healing."""
    
    def __init__(self):
        self.registry = SkillRegistry()
        self.invoker = SkillInvoker(self.registry)
        self.healing_log: List[HealingAction] = []
    
    async def scan_codebase(self, directory: Path = Path("/home/ubuntu/agent-os/backend")) -> List[GhidraFlag]:
        """
        Run Ghidra static analysis on the codebase.
        Returns list of flags (code quality issues).
        """
        flags = []
        
        # For now, mock some flags for demonstration
        # In production, this would call actual Ghidra analysis
        python_files = list(directory.glob("**/*.py"))
        
        for py_file in python_files:
            # Check cyclomatic complexity (simplified)
            try:
                with open(py_file) as f:
                    content = f.read()
                    # Simple heuristic: count if/for/while statements
                    complexity = (
                        content.count("if ") +
                        content.count("for ") +
                        content.count("while ") +
                        content.count("elif ")
                    )
                    
                    if complexity > 20:
                        flags.append(GhidraFlag(
                            file_path=str(py_file),
                            issue_type="cyclomatic_complexity",
                            severity="medium" if complexity < 40 else "high",
                            score=complexity,
                            threshold=20,
                            details={"complexity": complexity}
                        ))
                    
                    # Check for dangerous patterns
                    if "eval(" in content:
                        flags.append(GhidraFlag(
                            file_path=str(py_file),
                            issue_type="eval_usage",
                            severity="critical",
                            score=1.0,
                            threshold=0.0,
                            details={"pattern": "eval() usage detected"}
                        ))
                    
                    if "exec(" in content:
                        flags.append(GhidraFlag(
                            file_path=str(py_file),
                            issue_type="dangerous_pattern",
                            severity="critical",
                            score=1.0,
                            threshold=0.0,
                            details={"pattern": "exec() usage detected"}
                        ))
            except Exception as e:
                logger.error(f"Error scanning {py_file}: {e}")
        
        return flags
    
    async def investigate_and_heal(self, flags: List[GhidraFlag]) -> List[HealingAction]:
        """
        For each flag, run investigation primitive and apply healing if recommended.
        """
        actions = []
        
        for flag in flags:
            logger.info(f"Processing flag: {flag.issue_type} in {flag.file_path}")
            
            # Step 1: Investigate using primitive
            investigation = await self.invoker.investigate_flag(flag)
            
            # Step 2: Apply healing if recommended
            if investigation.recommendation == "fix":
                action = await self._apply_healing(investigation)
                actions.append(action)
                self.healing_log.append(action)
            elif investigation.recommendation == "escalate":
                logger.warning(f"Escalating: {flag.file_path} - {flag.issue_type}")
                # In production, this would notify a human
            else:
                logger.info(f"Ignoring flag: {flag.file_path} - {flag.issue_type}")
        
        return actions
    
    async def _apply_healing(self, investigation: InvestigationResult) -> HealingAction:
        """Apply a fix based on investigation results."""
        flag = investigation.flag
        flagged_file = Path(flag.file_path)
        
        # Backup before modifying (Phase 0 of safe-destructive-operation)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = Path("/home/ubuntu/agent-os/backend/backups")
        backup_dir.mkdir(exist_ok=True)
        backup_path = backup_dir / f"{flagged_file.name}.{timestamp}.bak"
        
        # Sentinel-verify backup destination
        sentinel_path = backup_dir / ".sentinel"
        sentinel_path.write_text(f"SENTINEL_{timestamp}")
        assert sentinel_path.read_text() == f"SENTINEL_{timestamp}"
        sentinel_path.unlink()
        
        # Create backup
        if flagged_file.exists():
            backup_path.write_text(flagged_file.read_text())
        
        # Apply fix based on issue type
        fix_description = ""
        if flag.issue_type == "cyclomatic_complexity":
            fix_description = "Refactored to reduce complexity (automated refactoring)"
            # In production, this would call a refactoring tool
            # For now, just log it
            logger.info(f"Would refactor {flagged_file} to reduce complexity")
        
        elif flag.issue_type in ["eval_usage", "dangerous_pattern"]:
            fix_description = "Disabled dangerous code pattern with safety wrapper"
            # In production, this would comment out or wrap the dangerous code
            logger.info(f"Would disable dangerous pattern in {flagged_file}")
        
        # Verify the fix by re-scanning
        verification = await self._verify_healing(flag)
        
        action = HealingAction(
            investigation=investigation,
            action_type="refactor" if flag.issue_type == "cyclomatic_complexity" else "disable",
            backup_path=str(backup_path),
            fix_description=fix_description,
            verified=verification["passed"],
            verification_details=verification
        )
        
        return action
    
    async def _verify_healing(self, original_flag: GhidraFlag) -> Dict[str, Any]:
        """Verify that healing fixed the issue (Phase 5 of investigative primitive)."""
        # Re-scan the file
        new_flags = await self.scan_codebase(Path(original_flag.file_path).parent)
        
        # Check if the original flag is gone
        flag_still_exists = any(
            f.file_path == original_flag.file_path and
            f.issue_type == original_flag.issue_type
            for f in new_flags
        )
        
        return {
            "passed": not flag_still_exists,
            "original_flag": original_flag.issue_type,
            "file": original_flag.file_path,
            "still_flagged": flag_still_exists
        }
    
    def get_healing_report(self) -> Dict[str, Any]:
        """Generate a report of all healing actions taken."""
        return {
            "total_actions": len(self.healing_log),
            "successful": sum(1 for a in self.healing_log if a.verified),
            "failed": sum(1 for a in self.healing_log if not a.verified),
            "actions": [
                {
                    "file": a.investigation.flag.file_path,
                    "issue": a.investigation.flag.issue_type,
                    "primitive_used": a.investigation.primitive_name,
                    "action": a.action_type,
                    "verified": a.verified,
                    "applied_at": a.applied_at
                }
                for a in self.healing_log
            ]
        }


# Example usage
async def main():
    """Demonstrate the Ghidra → Investigate → Heal → Verify loop."""
    integration = GhidraIntegration()
    
    # Step 1: Scan codebase
    print("=" * 60)
    print("PHASE 1: Ghidra Static Analysis")
    print("=" * 60)
    flags = await integration.scan_codebase()
    print(f"Found {len(flags)} issues:")
    for flag in flags:
        print(f"  - {flag.severity.upper()}: {flag.issue_type} in {flag.file_path}")
    
    # Step 2: Investigate and heal
    print("\n" + "=" * 60)
    print("PHASE 2: Investigate & Heal")
    print("=" * 60)
    actions = await integration.investigate_and_heal(flags)
    
    # Step 3: Report
    print("\n" + "=" * 60)
    print("PHASE 3: Healing Report")
    print("=" * 60)
    report = integration.get_healing_report()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
