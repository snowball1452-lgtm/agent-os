from typing import List, Dict, Any
import time

from sovereign_memory_prod import SovereignMemoryProd


class SovereignCognitiveCell:
    def __init__(self, cell_id: str, session_id: str):
        self.cell_id = cell_id
        self.memory = SovereignMemoryProd(session_id=session_id)
        self.neural_productions = self._initialize_productions()
        self.synaptic_weights: Dict[str, float] = {}
        self.temporal_buffer: List[Dict] = []
        self.meta_cognitive_insight = 0.5

    def perceive_and_remember(self, observation: str, embedding: List[float], sigma: float = 1.0):
        addr = self.memory.write(content=observation, embedding=embedding, sigma=sigma, modality="observation", source=self.cell_id)
        return addr, self.memory.prove(addr)

    def think(self, current_input: Dict, self_model: Any) -> str:
        perception = self._multi_scale_perception(current_input, self_model)
        actions = self._neural_production_matching(perception)
        action = self._meta_cognitive_validation(actions, self_model)
        result = self._execute_with_uncertainty(action)
        self._multi_level_learning(perception, action, result, self_model)
        return result

    def _initialize_productions(self):
        return [
            {"id": "explore_novel", "threshold": 0.7, "connected": {}},
            {"id": "exploit_known", "threshold": 0.6, "connected": {}},
            {"id": "creative_leap", "threshold": 0.5, "connected": {}},
        ]

    def _multi_scale_perception(self, inp, self_model):
        query_emb = inp.get("embedding", [0.0] * 64)
        return {
            "micro_patterns": self.memory.query("micro", query_embedding=query_emb, top_k=5, min_relevance=0.3),
            "meso_features": self.memory.query("meso", query_embedding=query_emb, top_k=5, min_relevance=0.1),
            "macro_concepts": self.memory.query("macro", query_embedding=query_emb, top_k=5, min_relevance=0.02),
        }

    def _calculate_activation(self, prod, state):
        return 0.5

    def _neural_production_matching(self, state):
        actions = []
        for prod in self.neural_productions:
            a = self._calculate_activation(prod, state)
            if a > prod["threshold"]:
                actions.append({"production": prod, "activation": a, "cost": 0.2, "sigma": 0.5})
        return actions or [{"production": {"id": "wait", "connected": {}}, "activation": 0.0, "cost": 0.1, "sigma": 1.5}]

    def _meta_cognitive_validation(self, actions, self_model):
        return sorted(actions, key=lambda x: x["activation"], reverse=True)[0]

    def _execute_with_uncertainty(self, action):
        sigma = action.get("sigma", 1.0)
        if sigma > 1.2:
            return "executed_cautiously"
        if sigma < 0.5:
            return "executed_confidently"
        return "executed_balanced"

    def _evaluate_outcome(self, result):
        return 0.8 if "error" not in result else 0.2

    def _multi_level_learning(self, perception, action, result, self_model):
        self.memory.write(content=f"Outcome of {action['production']['id']}: {result}", sigma=0.5, modality="outcome", source=self.cell_id)
        self.temporal_buffer.append({"action": action["production"]["id"], "result": result, "timestamp": time.time()})
        self.meta_cognitive_insight = self.meta_cognitive_insight * 0.9 + self._evaluate_outcome(result) * 0.1


if __name__ == "__main__":
    from cognitive_patches import patch_cognitive_cell

    cell = SovereignCognitiveCell(cell_id="demo_cell", session_id="demo")
    patch_cognitive_cell(cell)
    out = cell.think({"embedding": [0.0] * 64}, {"energy": 0.8})
    print(out)
