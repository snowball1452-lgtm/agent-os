# swarm.py
# SwarmOrchestrator — Decompose goals into parallel tasks, manage via NATS JetStream

import os
import json
import asyncio
import logging
import random
import re
import uuid
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any

import httpx
import nats
from nats.js.api import StreamConfig, RetentionPolicy

from providers import ProviderManager
from model_router import ModelRouter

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
    def __init__(self, memory=None, provider_manager: Optional[ProviderManager] = None):
        self.memory = memory  # SovereignMemoryProd instance
        self._nc: Optional[nats.NATS] = None
        self._js = None
        self._jobs: Dict[str, SwarmJob] = {}
        self._provider_manager = provider_manager or ProviderManager()
        self._model_router = ModelRouter(self._provider_manager)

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

    @staticmethod
    def _compute_backoff_seconds(attempt: int, base: float = 1.0, cap: float = 20.0) -> float:
        exponential = min(cap, base * (2 ** max(0, attempt - 1)))
        jitter = random.uniform(0.0, exponential * 0.35)
        return exponential + jitter

    @staticmethod
    def _extract_json_with_regex_fallback(text: str, expect: str = "array") -> Any:
        """
        Parse model output as JSON. If direct parsing fails, fallback to regex extraction.
        expect: "array" or "object"
        """
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        patterns = [r"\[[\s\S]*\]", r"\{[\s\S]*\}"]
        if expect == "object":
            patterns = [r"\{[\s\S]*\}", r"\[[\s\S]*\]"]

        for pattern in patterns:
            match = re.search(pattern, text)
            if not match:
                continue
            candidate = match.group(0)
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                continue

        raise ValueError("Unable to parse JSON from AI response, including regex fallback")

    async def _call_ai(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 4096,
        parse_json: bool = False,
        expected_json: str = "object",
    ) -> Any:
        """
        Robust AI caller with retry/backoff semantics.
        Retries: timeout/network/429/5xx
        No retry: other 4xx (except 429)

        If parse_json=True, the response is JSON-parsed with regex fallback.
        """
        if not ANTHROPIC_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured")

        max_attempts = 5
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": ANTHROPIC_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }

        for attempt in range(1, max_attempts + 1):
            logger.info("[swarm.ai] attempt=%s/%s model=%s", attempt, max_attempts, model)
            try:
                timeout = httpx.Timeout(timeout=60.0, connect=10.0)
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, headers=headers, json=payload)

                status_code = resp.status_code
                if status_code == 429 or status_code >= 500:
                    body_preview = (resp.text or "")[:400]
                    logger.warning(
                        "[swarm.ai] retryable HTTP status=%s attempt=%s body=%s",
                        status_code,
                        attempt,
                        body_preview,
                    )
                    if attempt >= max_attempts:
                        resp.raise_for_status()
                    delay = self._compute_backoff_seconds(attempt)
                    logger.info("[swarm.ai] sleeping %.2fs before retry", delay)
                    await asyncio.sleep(delay)
                    continue

                if 400 <= status_code < 500:
                    body_preview = (resp.text or "")[:400]
                    logger.error(
                        "[swarm.ai] non-retryable HTTP status=%s attempt=%s body=%s",
                        status_code,
                        attempt,
                        body_preview,
                    )
                    resp.raise_for_status()

                resp.raise_for_status()
                data = resp.json()
                content = data.get("content") or []
                if not content or "text" not in content[0]:
                    raise ValueError("Anthropic response missing content text")

                text = content[0]["text"]
                logger.info("[swarm.ai] successful response received on attempt=%s", attempt)

                if not parse_json:
                    return text

                try:
                    parsed = json.loads(text)
                    logger.info("[swarm.ai] JSON parse succeeded without fallback")
                    return parsed
                except json.JSONDecodeError as parse_error:
                    logger.warning("[swarm.ai] direct JSON parse failed: %s; attempting regex fallback", parse_error)
                    parsed = self._extract_json_with_regex_fallback(text, expect=expected_json)
                    logger.info("[swarm.ai] JSON parse succeeded via regex fallback")
                    return parsed

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                logger.warning("[swarm.ai] transient network/timeout error on attempt=%s: %s", attempt, exc)
                if attempt >= max_attempts:
                    logger.error("[swarm.ai] exhausted retries after transient failure")
                    raise
                delay = self._compute_backoff_seconds(attempt)
                logger.info("[swarm.ai] sleeping %.2fs before retry", delay)
                await asyncio.sleep(delay)

            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else None
                if status == 429 or (status is not None and status >= 500):
                    logger.warning("[swarm.ai] retryable HTTPStatusError status=%s attempt=%s", status, attempt)
                    if attempt >= max_attempts:
                        logger.error("[swarm.ai] exhausted retries for HTTP status=%s", status)
                        raise
                    delay = self._compute_backoff_seconds(attempt)
                    logger.info("[swarm.ai] sleeping %.2fs before retry", delay)
                    await asyncio.sleep(delay)
                    continue

                logger.error("[swarm.ai] non-retryable HTTPStatusError status=%s: %s", status, exc)
                raise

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
            raw_tasks = await self._call_ai(
                system_prompt=DECOMPOSE_PROMPT,
                user_prompt=f"Goal: {goal}{memory_context}",
                model="claude-opus-4-6-20250415",
                max_tokens=4096,
                parse_json=True,
                expected_json="array",
            )
            if not isinstance(raw_tasks, list):
                raise ValueError("Decomposer response is not a JSON array")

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
            logger.exception("Decomposition failed for goal=%r", goal)

        # Store decomposition in memory for future reference
        if self.memory and job.tasks:
            self.memory.write(
                content=f"Decomposition of '{goal}': {len(job.tasks)} tasks — " + ", ".join(t.id + ":" + t.type for t in job.tasks),
                sigma=0.6,
                modality="outcome",
                source="decomposer",
            )

        self._jobs[job.id] = job
        return job

    async def publish_tasks(self, job: SwarmJob):
        """Publish all tasks from a job to NATS JetStream.

        Each task is enriched with routed provider info (base_url, api_key,
        chat_model_class) so workers use the correct endpoint.
        """
        if not self._js:
            raise RuntimeError("Not connected to NATS")
        for task in job.tasks:
            task_data = asdict(task)
            # Use model router to resolve provider details for each task
            routing = self._model_router.route(task.type, budget=task.budget)
            if routing:
                task_data["routed_provider_id"] = routing["provider_id"]
                task_data["routed_model_id"] = routing["model_id"]
                task_data["routed_base_url"] = routing["base_url"]
                task_data["routed_api_key"] = routing["api_key"]
                task_data["routed_chat_model_class"] = routing["chat_model_class"]
                logger.info(
                    "[swarm] task %s routed to %s/%s",
                    task.id, routing["provider_id"], routing["model_id"],
                )
            else:
                logger.warning("[swarm] task %s: no provider routed, using original model", task.id)
            await self._js.publish(f"TASKS.{task.type}", json.dumps(task_data).encode())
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
