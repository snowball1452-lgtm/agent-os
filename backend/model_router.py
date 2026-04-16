"""
model_router.py — Smart model selection for Agent OS.

Takes a task type and returns the best provider + model combo,
with fallback chains and budget constraints.
"""

import logging
from typing import Optional, Dict, Any

from providers import ProviderManager

logger = logging.getLogger(__name__)


class ModelRouter:
    """
    High-level model routing engine.
    Wraps ProviderManager.route_task_to_model with logging, validation,
    and fallback chain support.
    """

    def __init__(self, provider_manager: ProviderManager):
        self.pm = provider_manager
        self._selection_log: list[Dict[str, Any]] = []

    def route(
        self,
        task_type: str,
        budget: float = 0.0,
    ) -> Optional[Dict[str, Any]]:
        """
        Select the best model for a task type.

        Args:
            task_type: One of research, code, analyze, synthesize, browse, write.
            budget: Max cost per 1k tokens (0 = no budget constraint).

        Returns:
            Dict with provider_id, model_id, base_url, api_key, chat_model_class
            or None if no provider available.
        """
        result = self.pm.route_task_to_model(task_type, budget)

        entry = {
            "task_type": task_type,
            "budget": budget,
            "selected": result,
        }
        self._selection_log.append(entry)

        if result:
            logger.info(
                "[model_router] task_type=%s -> provider=%s model=%s",
                task_type,
                result["provider_id"],
                result["model_id"],
            )
        else:
            logger.warning("[model_router] no model found for task_type=%s", task_type)

        return result

    def get_selection_log(self) -> list[Dict[str, Any]]:
        """Return recent model selection decisions for debugging."""
        return list(self._selection_log[-50:])

    async def discover_and_route(self, task_type: str, budget: float = 0.0) -> Optional[Dict[str, Any]]:
        """
        Trigger model discovery across all providers, then route.
        Useful when providers may have new models available.
        """
        await self.pm.discover_all()
        return self.route(task_type, budget)
