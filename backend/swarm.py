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
from ai_client import call_ai

logger = logging.getLogger(__name__)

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


# ---------------------------------------------------------------------------
# Fallback chain for the decomposer
# ---------------------------------------------------------------------------
# The decomposer needs a smart model that outputs valid JSON.
# We try providers in order: Ollama cloud → NVIDIA → Anthropic.
# Each entry: (provider_id, model_id)
DECOMPOSE_FALLBACK_CHAIN = [
    ("nvidia", "meta/llama-3.3-70b-instruct"),    # fast, reliable JSON output
    ("nvidia", "meta/llama-3.1-405b-instruct"),   # stronger but slower fallback
    ("ollama", "deepseek-v3.2:cloud"),            # Ollama cloud (can be slow)
    ("anthropic", "claude-sonnet-4-5"),           # Anthropic (needs API key)
]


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

    def _resolve_decompose_provider(self) -> Optional[Dict[str, Any]]:
        """
        Walk the decomposer fallback chain and return the first available
        provider + model that has a valid API key configured.

        Returns dict with: provider_id, model_id, base_url, api_key, chat_model_class
        """
        for provider_id, model_id in DECOMPOSE_FALLBACK_CHAIN:
            prov = self._provider_manager.get_provider(provider_id)
            if not prov:
                continue
            if prov.require_api_key and not prov.api_key:
                logger.debug("[swarm] skipping %s — no API key", provider_id)
                continue
            logger.info(
                "[swarm] decomposer resolved to %s/%s (class=%s)",
                provider_id, model_id, prov.chat_model_class,
            )
            return {
                "provider_id": provider_id,
                "model_id": model_id,
                "base_url": prov.base_url,
                "api_key": prov.api_key,
                "chat_model_class": prov.chat_model_class,
            }

        # Also try the ModelRouter's "synthesize" routing as last resort
        routed = self._model_router.route("synthesize")
        if routed:
            logger.info(
                "[swarm] decomposer using ModelRouter synthesize fallback: %s/%s",
                routed["provider_id"], routed["model_id"],
            )
            return routed

        return None

    async def _call_ai_routed(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 4096,
        parse_json: bool = False,
        expected_json: str = "object",
    ) -> Any:
        """
        Call AI using the ModelRouter fallback chain.
        Uses the unified ai_client.call_ai for OpenAI-compatible providers.
        """
        routing = self._resolve_decompose_provider()
        if not routing:
            raise RuntimeError(
                "No AI provider available for decomposition. "
                "Configure at least one of: OLLAMA_API_KEY, NVIDIA_API_KEY, ANTHROPIC_API_KEY"
            )

        provider_id = routing["provider_id"]
        model_id = routing["model_id"]
        base_url = routing["base_url"]
        api_key = routing["api_key"]
        chat_class = routing["chat_model_class"]

        logger.info(
            "[swarm.ai] calling %s/%s via %s-compatible API at %s",
            provider_id, model_id, chat_class, base_url,
        )

        # Normalize base_url to include /v1 for OpenAI-compatible endpoints
        api_base = base_url.rstrip("/")
        if chat_class == "openai":
            # Ollama cloud: https://api.ollama.com -> https://api.ollama.com/v1
            # NVIDIA: https://integrate.api.nvidia.com/v1 -> already has /v1
            if not api_base.endswith("/v1"):
                api_base = f"{api_base}/v1"

        text = await call_ai(
            base_url=api_base,
            api_key=api_key,
            model=model_id,
            system_prompt=system_prompt,
            user_message=user_prompt,
            max_tokens=max_tokens,
            temperature=0.3,
            max_attempts=5,
            timeout_seconds=90.0,
        )

        if not parse_json:
            return text

        try:
            parsed = json.loads(text)
            logger.info("[swarm.ai] JSON parse succeeded without fallback")
            return parsed
        except json.JSONDecodeError as e:
            logger.warning(
                "[swarm.ai] direct JSON parse failed: %s; attempting regex fallback", e
            )
            parsed = self._extract_json_with_regex_fallback(text, expect=expected_json)
            logger.info("[swarm.ai] JSON parse succeeded via regex fallback")
            return parsed

    async def decompose(self, goal: str, use_memory: bool = True) -> SwarmJob:
        """Decompose a goal into parallel tasks using the best available AI provider."""
        job = SwarmJob(goal=goal)

        # Query past decompositions from memory for context
        memory_context = ""
        if use_memory and self.memory:
            past = self.memory.query(f"decomposition for: {goal}", top_k=3, min_relevance=0.05)
            if past:
                memory_context = "\n\nPast similar decompositions:\n"
                for p in past:
                    memory_context += f"- {p['content'][:200]}\n"

        # Call AI for decomposition — routes through fallback chain
        try:
            raw_tasks = await self._call_ai_routed(
                system_prompt=DECOMPOSE_PROMPT,
                user_prompt=f"Goal: {goal}{memory_context}",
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
