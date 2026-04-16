// synaptic_architecture.dart
// Bicameral Agent Core - Quantum-inspired cognition + neural dynamics

import 'dart:math';
import 'dart:typed_data';
import 'dart:convert';

// ==================== COGNITIVE STATE ====================

class CognitiveState {
  final Map<String, dynamic> interpretation;
  double probability;
  final double energyCost;

  CognitiveState([this.interpretation = const {}, this.probability = 0.0, this.energyCost = 0.0]);

  CognitiveState copyWith({Map<String, dynamic>? interpretation, double? probability, double? energyCost}) {
    return CognitiveState(
      interpretation ?? this.interpretation,
      probability ?? this.probability,
      energyCost ?? this.energyCost,
    );
  }
}

// ==================== NEURAL PRODUCTION ====================

class NeuralProduction {
  final String id;
  final Map<String, dynamic> activationPattern;
  double threshold;
  final List<String> actionTypes;
  final Map<String, double> connectedProductions = {};

  NeuralProduction(this.id, this.activationPattern, this.threshold, this.actionTypes);
}

class NeuralAction {
  final NeuralProduction production;
  final double activation;
  final double executionCost;

  NeuralAction(this.production, this.activation, this.executionCost);
}

// ==================== TEMPORAL BUFFER ====================

class TemporalBuffer {
  final List<Map<String, dynamic>> _history = [];
  final List<double> _timeStamps = [];

  void addEvent(Map<String, dynamic> event) {
    _history.add(event);
    _timeStamps.add(DateTime.now().millisecondsSinceEpoch.toDouble());
    if (_history.length > 100) {
      _history.removeAt(0);
      _timeStamps.removeAt(0);
    }
  }

  Map<String, dynamic> getContext() {
    if (_history.isEmpty) return {};
    return {
      'immediate': _history.last,
      'recent_trend': _calculateRecentTrend(),
      'rhythmic_patterns': _extractRhythmicPatterns(),
    };
  }

  double getUrgency() {
    if (_timeStamps.length < 2) return 0.5;
    final recentInterval = _timeStamps.last - _timeStamps[_timeStamps.length - 2];
    return (1.0 / (1.0 + recentInterval / 1000)).clamp(0.0, 1.0);
  }

  List<Map<String, dynamic>> getRecentHistory([int count = 10]) {
    return _history.reversed.take(count).toList();
  }

  Map<String, dynamic> getState() => {
    'history_length': _history.length,
    'urgency': getUrgency(),
    'trend': _calculateRecentTrend(),
  };

  double _calculateRecentTrend() {
    if (_timeStamps.length < 3) return 0.5;
    final recent = _timeStamps.reversed.take(3).toList();
    final avgInterval = (recent[0] - recent[2]) / 2;
    return (1.0 / (1.0 + avgInterval / 1000)).clamp(0.0, 1.0);
  }

  List<double> _extractRhythmicPatterns() {
    if (_timeStamps.length < 5) return [];
    final intervals = <double>[];
    for (int i = 1; i < _timeStamps.length; i++) {
      intervals.add(_timeStamps[i] - _timeStamps[i - 1]);
    }
    return intervals;
  }
}

// ==================== PREDICTIVE ENGINE ====================

class PredictionModel {
  final String domain;
  double accuracy = 0.5;
  final List<Map<String, dynamic>> _history = [];

  PredictionModel(this.domain);

  Map<String, dynamic> predict(List<CognitiveState> states, Map<String, dynamic> self) {
    // Simple predictive model - can be replaced with actual ML
    final confidence = _history.isEmpty ? 0.5 : accuracy;
    return {'confidence': confidence, 'prediction': 'nominal', 'domain': domain};
  }

  void update(Map<String, dynamic> perception, NeuralAction action, String result) {
    _history.add({'perception': perception, 'action': action.production.id, 'result': result});
    if (_history.length > 100) _history.removeAt(0);
    // Update accuracy based on outcome
    accuracy = (accuracy * 0.9 + (_wasSuccessful(result) ? 0.1 : 0.0)).clamp(0.0, 1.0);
  }

  bool _wasSuccessful(String result) => result.contains('success') || result.contains('completed');
}

class PredictiveEngine {
  final List<PredictionModel> _models = [];

  void registerModel(PredictionModel model) => _models.add(model);

  Map<String, dynamic> generatePredictions(List<CognitiveState> states, Map<String, dynamic> self) {
    final predictions = <String, dynamic>{};
    for (final model in _models) {
      predictions[model.domain] = model.predict(states, self);
    }
    return predictions;
  }

  void updateModels(Map<String, dynamic> perception, NeuralAction action, String result) {
    for (final model in _models) {
      model.update(perception, action, result);
    }
  }

  double getAccuracy() {
    if (_models.isEmpty) return 0.5;
    return _models.map((m) => m.accuracy).reduce((a, b) => a + b) / _models.length;
  }
}

// ==================== META-COGNITIVE LAYER ====================

class ValidationRule {
  final String name;
  final double weight;

  ValidationRule(this.name, this.weight);
}

class MetaCognitiveLayer {
  double _insightLevel = 0.5;
  final List<ValidationRule> _validationRules = [];

  MetaCognitiveLayer() {
    _validationRules.addAll([
      ValidationRule('coherence', 0.3),
      ValidationRule('utility', 0.3),
      ValidationRule('safety', 0.2),
      ValidationRule('efficiency', 0.2),
    ]);
  }

  NeuralAction validateActions(List<NeuralAction> actions, CognitiveState state, Map<String, dynamic> self, List<Map<String, dynamic>> history) {
    final validated = actions.map((action) {
      double score = action.activation;
      score *= _validateCoherence(action, state);
      score *= _validateUtility(action, self);
      score *= _validateSafety(action, self);
      return NeuralAction(action.production, score, action.executionCost);
    }).toList();

    validated.sort((a, b) => b.activation.compareTo(a.activation));
    return validated.isNotEmpty ? validated.first : NeuralAction(NeuralProduction('default', {}, 0.5, []), 0.0, 1.0);
  }

  void learnFromOutcome(NeuralAction action, String result, Map<String, dynamic> self) {
    final outcomeQuality = _evaluateOutcome(result);
    _insightLevel = (_insightLevel * 0.9) + (outcomeQuality * 0.1);
  }

  double getInsightLevel() => _insightLevel;

  double _validateCoherence(NeuralAction action, CognitiveState state) {
    // Check if action makes sense given current state
    return 0.8 + (_insightLevel * 0.2);
  }

  double _validateUtility(NeuralAction action, Map<String, dynamic> self) {
    // Check if action is useful for current goals
    return 0.7;
  }

  double _validateSafety(NeuralAction action, Map<String, dynamic> self) {
    // Check if action is safe to execute
    return 0.9;
  }

  double _evaluateOutcome(String result) {
    if (result.contains('success')) return 0.9;
    if (result.contains('partial')) return 0.5;
    return 0.2;
  }
}

// ==================== SELF MODEL ====================

class SelfModel {
  double _energy = 1.0;
  final List<String> _goals = [];
  final Map<String, double> _capabilities = {};

  SelfModel() {
    _capabilities['reasoning'] = 0.7;
    _capabilities['memory'] = 0.8;
    _capabilities['execution'] = 0.6;
  }

  Map<String, dynamic> exportState() => {
    'minimal': {'energy': _energy},
    'goals': _goals,
    'capabilities': _capabilities,
  };

  void updateEnergy(double delta) => _energy = (_energy + delta).clamp(0.0, 1.0);
  void addGoal(String goal) => _goals.add(goal);
}

// ==================== SYNAPTIC INTEGRATION ARCHITECTURE ====================

class SynapticIntegrationArchitecture {
  final Map<String, dynamic> _quantumWorkspace = {};
  final List<NeuralProduction> _neuralProductions = [];
  final Map<String, double> _synapticWeights = {};
  final TemporalBuffer _temporalBuffer = TemporalBuffer();
  final PredictiveEngine _predictiveEngine = PredictiveEngine();
  final MetaCognitiveLayer _metaCognitiveLayer = MetaCognitiveLayer();
  
  List<CognitiveState> _stateSuperposition = [];
  CognitiveState _collapsedState = CognitiveState();
  
  double _thetaPhase = 0.0;
  double _gammaAmplitude = 1.0;

  SynapticIntegrationArchitecture() {
    _initializeNeuralProductions();
    _predictiveEngine.registerModel(PredictionModel('outcome'));
    _predictiveEngine.registerModel(PredictionModel('resource'));
  }

  void _initializeNeuralProductions() {
    _neuralProductions.addAll([
      NeuralProduction('explore_novel', {'novelty': 0.8, 'uncertainty': 0.6}, 0.7, ['seek_information', 'hypothesis']),
      NeuralProduction('exploit_known', {'familiarity': 0.8, 'certainty': 0.7}, 0.6, ['pattern_completion', 'execute']),
      NeuralProduction('creative_leap', {'constraint_relaxation': 0.7, 'remote_association': 0.8}, 0.5, ['conceptual_blend', 'analogy']),
    ]);
  }

  Future<String> integrationCycle(Map<String, dynamic> input, SelfModel self) async {
    final perception = _multiScalePerception(input, self);
    _generateStateSuperposition(perception, self);
    final constraints = _applyPredictiveConstraints(self);
    _collapseToConsciousState(constraints);
    final actions = _neuralProductionMatching();
    final validatedAction = _metaCognitiveLayer.validateActions(actions, _collapsedState, self.exportState(), _temporalBuffer.getRecentHistory());
    final result = _executeWithUncertainty(validatedAction, self);
    _multiLevelLearning(perception, validatedAction, result, self);
    _temporalBuffer.addEvent({'action': validatedAction.production.id, 'result': result});
    return result;
  }

  Map<String, dynamic> _multiScalePerception(Map<String, dynamic> input, SelfModel self) {
    return {
      'micro_patterns': _extractMicroPatterns(input),
      'meso_features': _extractMesoFeatures(input),
      'macro_concepts': _extractMacroConcepts(input),
      'integrated_representation': input,
      'temporal_context': _temporalBuffer.getContext(),
    };
  }

  List<dynamic> _extractMicroPatterns(Map<String, dynamic> input) => [];
  List<dynamic> _extractMesoFeatures(Map<String, dynamic> input) => [];
  List<dynamic> _extractMacroConcepts(Map<String, dynamic> input) => [];

  void _generateStateSuperposition(Map<String, dynamic> perception, SelfModel self) {
    _stateSuperposition = [
      CognitiveState({'interpretation': 'optimistic', 'data': perception}, 0.3, 0.2),
      CognitiveState({'interpretation': 'pessimistic', 'data': perception}, 0.3, 0.3),
      CognitiveState({'interpretation': 'novel', 'data': perception}, 0.2, 0.4),
      CognitiveState({'interpretation': 'conservative', 'data': perception}, 0.2, 0.1),
    ];
    _applyNeuralOscillations();
  }

  void _applyNeuralOscillations() {
    for (int i = 0; i < _stateSuperposition.length; i++) {
      final modulated = _stateSuperposition[i].probability * (1.0 + _gammaAmplitude * sin(_thetaPhase));
      _stateSuperposition[i].probability = modulated.clamp(0.0, 1.0);
    }
    _thetaPhase += 0.1;
    _gammaAmplitude = 0.8 + 0.4 * sin(_thetaPhase * 2);
  }

  Map<String, dynamic> _applyPredictiveConstraints(SelfModel self) {
    final predictions = _predictiveEngine.generatePredictions(_stateSuperposition, self.exportState());
    return {
      'energy_constraint': self.exportState()['minimal']['energy']!,
      'attention_constraint': _calculateAttentionBudget(),
      'temporal_constraint': _temporalBuffer.getUrgency(),
      'predictions': predictions,
    };
  }

  double _calculateAttentionBudget() => 0.7;

  void _collapseToConsciousState(Map<String, dynamic> constraints) {
    double totalProb = 0;
    for (final state in _stateSuperposition) totalProb += state.probability;
    if (totalProb > 0) {
      double r = Random().nextDouble() * totalProb;
      double accum = 0;
      for (final state in _stateSuperposition) {
        accum += state.probability;
        if (r <= accum) {
          _collapsedState = state;
          break;
        }
      }
    }
  }

  List<NeuralAction> _neuralProductionMatching() {
    final activations = <NeuralAction>[];
    for (final production in _neuralProductions) {
      double activation = 0.5;
      final weight = _synapticWeights[production.id] ?? 0.5;
      activation = (activation + weight) / 2;
      if (activation > production.threshold) {
        activations.add(NeuralAction(production, activation, 0.5));
      }
    }
    return activations;
  }

  String _executeWithUncertainty(NeuralAction action, SelfModel self) {
    final uncertainty = _modelExecutionUncertainty(action, self);
    if (uncertainty > 0.7) return _cautiousExecution(action);
    if (uncertainty < 0.3) return _confidentExecution(action);
    return _balancedExecution(action);
  }

  double _modelExecutionUncertainty(NeuralAction action, SelfModel self) => 0.3;
  String _cautiousExecution(NeuralAction action) => 'executed_cautiously: ${action.production.id}';
  String _confidentExecution(NeuralAction action) => 'executed_confidently: ${action.production.id}';
  String _balancedExecution(NeuralAction action) => 'executed_balanced: ${action.production.id}';

  void _multiLevelLearning(Map<String, dynamic> perception, NeuralAction action, String result, SelfModel self) {
    _updateSynapticWeights(action, result);
    _predictiveEngine.updateModels(perception, action, result);
    _metaCognitiveLayer.learnFromOutcome(action, result, self.exportState());
  }

  void _updateSynapticWeights(NeuralAction action, String result) {
    final outcomeQuality = result.contains('success') ? 1.0 : 0.0;
    final current = _synapticWeights[action.production.id] ?? 0.5;
    _synapticWeights[action.production.id] = (current + 0.1 * outcomeQuality).clamp(0.0, 1.0);
  }

  Map<String, dynamic> getArchitecturalState() => {
    'neural_productions_count': _neuralProductions.length,
    'synaptic_weights': _synapticWeights.length,
    'temporal_context': _temporalBuffer.getState(),
    'predictive_accuracy': _predictiveEngine.getAccuracy(),
    'meta_cognitive_insight': _metaCognitiveLayer.getInsightLevel(),
    'theta_phase': _thetaPhase,
    'gamma_amplitude': _gammaAmplitude,
    'state_superposition': _stateSuperposition.length,
  };
}