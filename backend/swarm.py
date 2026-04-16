# swarm.py
# SwarmOrchestrator — Decompose goals into parallel tasks, manage via NATS JetStream

import os
import json
import asyncio
import logging
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any

import httpx
import nats
from nats.js.api import StreamConfig, RetentionPolicy

logger = logging.getLogger(__name__)

OLLAMA_URL = os.getenv("OLLAMA_URL", "https://api.ollama.com")
OLLAMA_KEY = os.getenv("OLLAMA_API_KEY", "")
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")
NATS_URL = os.getenv("NATS_URL", "nats://localhost:4222")

DECOMPOSE_PROMPT = """You are a task decomposition engine. Given a user's goal,
break it into atomic tasks that can be executed in parallel by independent workers.

Each task must have:
- id: unique string (task-1, task-2, etc.)
- type: one of [research, code, analyze, synthesize, browse, write]
- description: clear, self-contained instruction
- model: recommended Ollama cloud model:
    - research/browse: \"qwen3.5:122b-cloud\"
    - code: \"qwen3-coder:480b-cloud\" or \"glm-5.1:cloud\"
    - analyze: \"deepseek-v3.2:cloud\"
    - synthesize/write: \"gemma4:cloud\"
- blockedBy: array of task IDs this depends on (empty if independent)
- budget: max tokens (default 4000, max 12000)
- payload: any additional context as object

Output ONLY a valid JSON array of tasks. No explanation. Maximize parallelism."""


@dataclass
class SwarmTask:
    id: str
    type: str
    description: str
    model: str
    blockedBy: List[str] = field(default_factory=list)
    budget: int = 4000
    payload: Dict[str, Any] = field(default_factory=dict)
    status: str = "pending"


@dataclass
class SwarmJob:
    id: str = field(default_factory=lambda: f"job_{uuid.uuid4().hex[:12]}")
    goal: str = ""
    tasks: List[SwarmTask] = field(default_factory=list)
    artifacts: Dict[str, str] = field(default_factory=dict)
    status: str = "pending"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: Optional[str] = None
    error: Optional[str] = None


class SwarmOrchestrator:
    def __init__(self, memory=None):
        self.memory = memory  # SovereignMemoryProd instance
        self._nc: Optional[nats.NATS] = None
        self._js = None
        self._jobs: Dict[str, SwarmJob] = {}

    async def connect(self):
        """Connect to NATS and set up JetStream streams."""
        self._nc = await nats.connect(NATS_URL)
        self._js = self._nc.jetstream()

        # Create TASKS stream (work-queue: each message processed once)
        try:
            await self._js.add_stream(
                StreamConfig(
                    name="TASKS",
                    subjects=["TASKS.*"],
                    retention=RetentionPolicy.WORK_QUEUE,
                    max_msgs=1000,
                )
            )
        except Exception:
            pass  # stream exists

        # Create SIGNALS stream (scent field, 5 min TTL)
        try:
            await self._js.add_stream(
                StreamConfig(
                    name="SIGNALS",
                    subjects=["SIGNALS.*"],
                    retention=RetentionPolicy.LIMITS,
                    max_age=300_000_000_000,  # 5 min in nanoseconds
                )
            )
        except Exception:
            pass

        # Create ARTIFACTS stream (completion signals)
        try:
            await self._js.add_stream(
                StreamConfig(
                    name="ARTIFACTS",
                    subjects=["artifact.*.complete"],
                    retention=RetentionPolicy.LIMITS,
                    max_age=3600_000_000_000,  # 1 hour
                )
            )
        except Exception:
            pass

        logger.info("SwarmOrchestrator connected to NATS")

    async def decompose(self, goal: str, use_memory: bool = True) -> SwarmJob:
        """Decompose a goal into parallel tasks. Single LLM call."""
        job = SwarmJob(goal=goal)

        # Query past decompositions from memory for context
        memory_context = ""
        if use_memory and self.memory:
            past = self.memory.query(f"decomposition for: {goal}", top_k=3, min_relevance=0.05)
            if past:
                memory_context = "\n\nPast similar decompositions:\n"
                for p in past:
                    memory_context += f"- {p['content'][:200]}\n"

        # Call Claude Opus for decomposition (the ONE frontier call)
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": ANTHROPIC_KEY,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": "claude-opus-4-6-20250415",
                        "max_tokens": 4096,
                        "system": DECOMPOSE_PROMPT,
                        "messages": [{"role": "user", "content": f"Goal: {goal}{memory_context}"}],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["content"][0]["text"]

                # Extract JSON array
                import re

                match = re.search(r"\[[\s\S]*\]", text)
                if not match:
                    raise ValueError("No JSON array in decomposer response")

                raw_tasks = json.loads(match.group())
                job.tasks = [
                    SwarmTask(
                        id=t["id"],
                        type=t.get("type", "research"),
                        description=t["description"],
                        model=t.get("model", "qwen3.5:122b-cloud"),
                        blockedBy=t.get("blockedBy", []),
                        budget=min(t.get("budget", 4000), 12000),
                        payload=t.get("payload", {}),
                    )
                    for t in raw_tasks
                ]
                job.status = "decomposed"

        except Exception as e:
            job.status = "failed"
            job.error = str(e)
            logger.error(f"Decomposition failed: {e}")

        # Store decomposition in memory for future reference
        if self.memory and job.tasks:
            self.memory.write(
                content=f"Decomposition of '{goal}': {len(job.tasks)} tasks — "
                + ", ".join(t.id + ":" + t.type for t in job.tasks),
                sigma=0.6,
                modality="outcome",
                source="decomposer",
            )

        self._jobs[job.id] = job
        return job

    async def publish_tasks(self, job: SwarmJob):
        """Publish all tasks from a job to NATS JetStream."""
        if not self._js:
            raise RuntimeError("Not connected to NATS")
        for task in job.tasks:
            await self._js.publish(f"TASKS.{task.type}", json.dumps(asdict(task)).encode())
        job.status = "published"
        logger.info(f"Published {len(job.tasks)} tasks for job {job.id}")

    async def publish_signal(self, signal_type: str, tag: str, data: str, source: str = ""):
        """Publish a scent field signal."""
        if not self._js:
            return
        payload = {
            "type": signal_type,
            "tag": tag,
            "data": data[:500],
            "source": source,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        await self._js.publish(f"SIGNALS.{signal_type}", json.dumps(payload).encode())

    def get_job(self, job_id: str) -> Optional[SwarmJob]:
        return self._jobs.get(job_id)

    async def close(self):
        if self._nc:
            await self._nc.close()
