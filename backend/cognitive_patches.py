# cognitive_patches.py
# Real implementations replacing stubs in sovereign_cognitive_cell.py
# Call patch_cognitive_cell(cell) after instantiation

import math
import time


def real_calculate_activation(self, prod, state):
    """
    Activation based on memory outcomes: query sovereign memory for past
    uses of this production. Good outcomes → higher activation.
    """
    past = self.memory.query(
        f"Outcome of {prod['id']}",
        top_k=10,
        min_relevance=0.02,
    )
    if not past:
        return prod["threshold"]  # No history: use default threshold

    # Score: average relevance of positive outcomes (high relevance = similar context)
    # weighted by recency
    now = time.time()
    weighted_score = 0.0
    weight_sum = 0.0
    for p in past:
        try:
            ts = float(p.get("timestamp", "0") or "0")
        except (ValueError, TypeError):
            ts = 0
        recency = math.exp(-0.001 * (now - ts)) if ts > 0 else 0.5
        weighted_score += p["relevance"] * recency
        weight_sum += recency

    activation = weighted_score / max(weight_sum, 1e-10)

    # Apply synaptic weight if exists
    weight = self.synaptic_weights.get(prod["id"], 1.0)
    return min(1.0, activation * weight)


def real_multi_scale_perception(self, inp, self_model):
    """
    Query sovereign memory at three sigma scales for multi-resolution perception.
    """
    query_emb = inp.get("embedding", [0.0] * 64)

    # Micro: precise facts (only highly relevant memories)
    micro = self.memory.query("micro", query_embedding=query_emb, top_k=5, min_relevance=0.3)

    # Meso: contextual (moderately relevant)
    meso = self.memory.query("meso", query_embedding=query_emb, top_k=5, min_relevance=0.1)

    # Macro: general knowledge (even loosely relevant)
    macro = self.memory.query("macro", query_embedding=query_emb, top_k=5, min_relevance=0.02)

    return {
        "micro_patterns": micro,
        "meso_features": meso,
        "macro_concepts": macro,
        "integrated": {"micro": len(micro), "meso": len(meso), "macro": len(macro)},
        "temporal_context": self.temporal_buffer[-5:] if self.temporal_buffer else [],
    }


def real_meta_cognitive_validation(self, actions, self_model):
    """
    Validate actions by verifying the memories they depend on via Merkle proofs.
    Reject if corruption detected. Also enforce energy/attention budget.
    """
    if not actions:
        return {"action": "wait", "production": {"id": "wait"}, "sigma": 1.5}

    energy = self_model.get("energy", 0.5) if isinstance(self_model, dict) else 0.5

    for action in actions:
        # Check cost vs energy budget
        cost = action.get("cost", 0.2)
        if cost > energy:
            continue  # Skip actions that exceed energy budget

        # Verify any memories this action depends on
        memory_addresses = action.get("payload", {}).get("memory_addresses", [])
        all_verified = True
        for addr in memory_addresses:
            proof = self.memory.prove(addr)
            if not proof.valid:
                all_verified = False
                break

        if all_verified:
            # Update meta-cognitive insight based on confidence
            self.meta_cognitive_insight = min(1.0, self.meta_cognitive_insight + 0.02)
            return action

    # All actions failed validation — fallback
    self.meta_cognitive_insight = max(0.0, self.meta_cognitive_insight - 0.05)
    return {"action": "wait", "production": {"id": "wait"}, "sigma": 1.5}


def real_hebbian_learning(self, perception, action, result, self_model):
    """
    Real Hebbian update: strengthen synaptic weights for co-activated productions
    that led to good outcomes, weaken those that didn't.
    """
    prod_id = action.get("production", {}).get("id", "unknown")
    outcome_quality = real_evaluate_outcome(self, result)

    # Hebbian rule: Δw = η × (outcome - baseline)
    eta = 0.1  # learning rate
    baseline = 0.5
    delta = eta * (outcome_quality - baseline)

    current_weight = self.synaptic_weights.get(prod_id, 1.0)
    new_weight = max(0.1, min(2.0, current_weight + delta))
    self.synaptic_weights[prod_id] = new_weight

    # Update connected productions (spread activation)
    connected = action.get("production", {}).get("connected", {})
    for connected_id, strength in connected.items():
        connected_weight = self.synaptic_weights.get(connected_id, 1.0)
        spread_delta = delta * strength * 0.5  # Half the primary update
        self.synaptic_weights[connected_id] = max(0.1, min(2.0, connected_weight + spread_delta))


def real_evaluate_outcome(self, result):
    """Evaluate outcome quality: 0.0 (bad) to 1.0 (good)."""
    if isinstance(result, str):
        # Simple heuristic: longer, non-error results are better
        if "error" in result.lower() or "failed" in result.lower():
            return 0.2
        if "wait" in result.lower():
            return 0.4
        return min(1.0, 0.5 + len(result) / 500)
    return 0.5


def patch_cognitive_cell(cell):
    """Apply real implementations to a SovereignCognitiveCell instance."""
    import types

    cell._calculate_activation = types.MethodType(real_calculate_activation, cell)
    cell._multi_scale_perception = types.MethodType(real_multi_scale_perception, cell)
    cell._meta_cognitive_validation = types.MethodType(real_meta_cognitive_validation, cell)
    cell._multi_level_learning = types.MethodType(real_hebbian_learning, cell)
    cell._evaluate_outcome = types.MethodType(real_evaluate_outcome, cell)
