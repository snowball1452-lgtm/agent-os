"""
providers.py — CoPaw-style provider-based model system for Agent OS.

Provides a registry of AI model providers (Ollama, NVIDIA, Anthropic)
with auto-discovery, model metadata, and a unified interface.
"""

import os
import logging
from dataclasses import dataclass, field, asdict
from typing import List, Optional, Dict, Any

import httpx

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class ModelInfo:
    """Metadata about a single model available through a provider."""
    id: str
    name: str
    provider_id: str
    supports_multimodal: bool = False
    supports_image: bool = False
    supports_video: bool = False
    context_window: int = 4096
    cost_per_1k_tokens: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# Base Provider
# ---------------------------------------------------------------------------

class Provider:
    """Base class for all model providers."""

    id: str = ""
    name: str = ""
    base_url: str = ""
    api_key: str = ""
    models: List[ModelInfo] = []
    is_local: bool = False
    require_api_key: bool = True
    support_model_discovery: bool = False
    chat_model_class: str = "openai"  # openai-compatible by default

    def __init__(self):
        self.models: List[ModelInfo] = []

    async def discover_models(self) -> List[ModelInfo]:
        """Override in subclasses to auto-discover available models."""
        return self.models

    def get_model(self, model_id: str) -> Optional[ModelInfo]:
        for m in self.models:
            if m.id == model_id:
                return m
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "base_url": self.base_url,
            "is_local": self.is_local,
            "require_api_key": self.require_api_key,
            "support_model_discovery": self.support_model_discovery,
            "chat_model_class": self.chat_model_class,
            "model_count": len(self.models),
        }


# ---------------------------------------------------------------------------
# Ollama Provider
# ---------------------------------------------------------------------------

class OllamaProvider(Provider):
    """Provider for Ollama — local or cloud."""

    def __init__(self):
        super().__init__()
        self.id = "ollama"
        self.name = "Ollama"
        self.base_url = os.getenv("OLLAMA_URL", "https://api.ollama.com")
        self.api_key = os.getenv("OLLAMA_API_KEY", "")
        self.is_local = self.base_url.startswith("http://127.0.0.1") or self.base_url.startswith("http://localhost")
        self.require_api_key = not self.is_local
        self.support_model_discovery = True
        self.chat_model_class = "openai"

    async def discover_models(self) -> List[ModelInfo]:
        """Auto-discover models from Ollama API (GET /api/tags)."""
        self.models = []
        url = f"{self.base_url.rstrip('/')}/api/tags"
        headers: Dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.json()

            for m in data.get("models", []):
                model_name = m.get("name", m.get("model", "unknown"))
                self.models.append(
                    ModelInfo(
                        id=model_name,
                        name=m.get("name", model_name),
                        provider_id=self.id,
                        context_window=m.get("context_length", 4096),
                        cost_per_1k_tokens=0.0,  # Ollama models are free/self-hosted
                    )
                )
            logger.info("[providers] Ollama discovered %d models", len(self.models))

        except Exception as exc:
            logger.warning("[providers] Ollama model discovery failed: %s", exc)

        return self.models


# ---------------------------------------------------------------------------
# NVIDIA Provider
# ---------------------------------------------------------------------------

class NvidiaProvider(Provider):
    """Provider for NVIDIA NIM — OpenAI-compatible cloud API."""

    NVIDIA_API_BASE = "https://integrate.api.nvidia.com/v1"

    def __init__(self):
        super().__init__()
        self.id = "nvidia"
        self.name = "NVIDIA NIM"
        self.base_url = self.NVIDIA_API_BASE
        self.api_key = os.getenv("NVIDIA_API_KEY", "")
        self.is_local = False
        self.require_api_key = True
        self.support_model_discovery = True
        self.chat_model_class = "openai"

    async def discover_models(self) -> List[ModelInfo]:
        """Discover models from NVIDIA API (GET /v1/models)."""
        self.models = []
        url = f"{self.base_url}/models"
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.json()

            for m in data.get("data", []):
                model_id = m.get("id", "unknown")
                self.models.append(
                    ModelInfo(
                        id=model_id,
                        name=model_id,
                        provider_id=self.id,
                        context_window=m.get("context_length", m.get("max_model_len", 4096)),
                        cost_per_1k_tokens=0.0,  # varies by model
                    )
                )
            logger.info("[providers] NVIDIA discovered %d models", len(self.models))

        except Exception as exc:
            logger.warning("[providers] NVIDIA model discovery failed: %s", exc)

        return self.models


# ---------------------------------------------------------------------------
# Anthropic Provider
# ---------------------------------------------------------------------------

class AnthropicProvider(Provider):
    """Provider for Anthropic — used by the decomposer's Opus calls."""

    # Well-known Anthropic models (no discovery API)
    KNOWN_MODELS = [
        ModelInfo(id="claude-opus-4-6-20250415", name="Claude Opus 4.6", provider_id="anthropic",
                  supports_multimodal=True, supports_image=True, context_window=200000, cost_per_1k_tokens=0.015),
        ModelInfo(id="claude-sonnet-4-5", name="Claude Sonnet 4.5", provider_id="anthropic",
                  supports_multimodal=True, supports_image=True, context_window=200000, cost_per_1k_tokens=0.003),
        ModelInfo(id="claude-haiku-3-5", name="Claude Haiku 3.5", provider_id="anthropic",
                  supports_multimodal=True, supports_image=True, context_window=200000, cost_per_1k_tokens=0.00025),
    ]

    def __init__(self):
        super().__init__()
        self.id = "anthropic"
        self.name = "Anthropic"
        self.base_url = "https://api.anthropic.com/v1"
        self.api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.is_local = False
        self.require_api_key = True
        self.support_model_discovery = False
        self.chat_model_class = "anthropic"
        self.models = list(self.KNOWN_MODELS)

    async def discover_models(self) -> List[ModelInfo]:
        """Anthropic has no discovery endpoint — return known models."""
        self.models = list(self.KNOWN_MODELS)
        return self.models


# ---------------------------------------------------------------------------
# Provider Manager
# ---------------------------------------------------------------------------

class ProviderManager:
    """
    Central registry of all providers.
    Supports discovery, model lookup, and task-based model routing.
    """

    def __init__(self):
        self._providers: Dict[str, Provider] = {}
        self._register_defaults()

    def _register_defaults(self):
        """Register the built-in providers."""
        for prov in [OllamaProvider(), NvidiaProvider(), AnthropicProvider()]:
            self._providers[prov.id] = prov

    def register(self, provider: Provider):
        """Register a custom provider."""
        self._providers[provider.id] = provider

    def get_provider(self, provider_id: str) -> Optional[Provider]:
        return self._providers.get(provider_id)

    def list_providers(self) -> List[Dict[str, Any]]:
        return [p.to_dict() for p in self._providers.values()]

    def list_all_models(self) -> List[Dict[str, Any]]:
        result = []
        for p in self._providers.values():
            for m in p.models:
                result.append(m.to_dict())
        return result

    def get_model(self, model_id: str) -> Optional[tuple]:
        """Find a model by ID across all providers. Returns (provider, model) or None."""
        for p in self._providers.values():
            m = p.get_model(model_id)
            if m:
                return (p, m)
        return None

    async def discover_all(self) -> Dict[str, int]:
        """
        Trigger model discovery across all providers that support it.
        Returns a dict of provider_id -> number of models discovered.
        """
        results: Dict[str, int] = {}
        for pid, prov in self._providers.items():
            if prov.support_model_discovery:
                models = await prov.discover_models()
                results[pid] = len(models)
            else:
                results[pid] = len(prov.models)
        return results

    # ------------------------------------------------------------------
    # Task-to-model routing
    # ------------------------------------------------------------------

    # Default model preferences by task type — maps task type to ordered
    # list of (provider_id, model_id) fallback chains.
    DEFAULT_ROUTING: Dict[str, List[tuple]] = {
        "research": [
            ("ollama", "qwen3.5:122b-cloud"),
            ("nvidia", "meta/llama-3.1-70b-instruct"),
            ("anthropic", "claude-sonnet-4-5"),
        ],
        "browse": [
            ("ollama", "qwen3.5:122b-cloud"),
            ("nvidia", "meta/llama-3.1-70b-instruct"),
            ("anthropic", "claude-sonnet-4-5"),
        ],
        "code": [
            ("ollama", "qwen3-coder:480b-cloud"),
            ("nvidia", "meta/llama-3.1-70b-instruct"),
            ("anthropic", "claude-sonnet-4-5"),
        ],
        "analyze": [
            ("ollama", "deepseek-v3.2:cloud"),
            ("nvidia", "meta/llama-3.1-70b-instruct"),
            ("anthropic", "claude-sonnet-4-5"),
        ],
        "synthesize": [
            ("ollama", "gemma4:cloud"),
            ("nvidia", "meta/llama-3.1-70b-instruct"),
            ("anthropic", "claude-sonnet-4-5"),
        ],
        "write": [
            ("ollama", "gemma4:cloud"),
            ("nvidia", "meta/llama-3.1-70b-instruct"),
            ("anthropic", "claude-sonnet-4-5"),
        ],
    }

    def route_task_to_model(
        self, task_type: str, budget: float = 0.0
    ) -> Optional[Dict[str, Any]]:
        """
        Given a task type, pick the best available provider + model combo.
        Walks the fallback chain for the task type; skips providers that
        require an API key if none is configured.

        Returns dict with provider_id, model_id, base_url, api_key,
        chat_model_class, or None if nothing available.
        """
        chain = self.DEFAULT_ROUTING.get(task_type, self.DEFAULT_ROUTING.get("research", []))

        for provider_id, model_id in chain:
            prov = self._providers.get(provider_id)
            if not prov:
                continue
            # Skip if provider requires API key but none is set
            if prov.require_api_key and not prov.api_key:
                logger.debug("[providers] skipping %s — no API key", provider_id)
                continue
            # Budget constraint: skip expensive providers when budget is tight
            model = prov.get_model(model_id)
            if model and budget > 0 and model.cost_per_1k_tokens > budget:
                logger.debug("[providers] skipping %s/%s — too expensive", provider_id, model_id)
                continue

            logger.info(
                "[providers] routed task_type=%s -> %s/%s",
                task_type, provider_id, model_id,
            )
            return {
                "provider_id": provider_id,
                "model_id": model_id,
                "base_url": prov.base_url,
                "api_key": prov.api_key,
                "chat_model_class": prov.chat_model_class,
            }

        # Ultimate fallback — first provider with any model
        for prov in self._providers.values():
            if prov.require_api_key and not prov.api_key:
                continue
            if prov.models:
                m = prov.models[0]
                logger.warning(
                    "[providers] fallback routing task_type=%s -> %s/%s",
                    task_type, prov.id, m.id,
                )
                return {
                    "provider_id": prov.id,
                    "model_id": m.id,
                    "base_url": prov.base_url,
                    "api_key": prov.api_key,
                    "chat_model_class": prov.chat_model_class,
                }

        logger.error("[providers] no available provider for task_type=%s", task_type)
        return None
