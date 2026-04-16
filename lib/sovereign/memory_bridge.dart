// memory_bridge.dart
// Bridge between Sovereign Memory (Python) and Secure Chain (Dart)

import 'dart:convert';
import 'dart:typed_data';
import 'secure_chain.dart';
import 'synaptic_architecture.dart';

class MemoryBridge {
  final SecureChain _secureChain = SecureChain();
  final SynapticIntegrationArchitecture _cognitiveCore = SynapticIntegrationArchitecture();
  final Map<String, dynamic> _memoryCache = {};

  Future<Map<String, dynamic>> storeMemory({
    required String content,
    required List<double> embedding,
    required double sigma,
    required String modality,
    required ECPrivateKey privateKey,
  }) async {
    final record = await _secureChain.createRecord(
      payload: {
        'content': content,
        'embedding': embedding,
        'sigma': sigma,
        'modality': modality,
        'timestamp': DateTime.now().toUtc().toIso8601String(),
      },
      privateKey: privateKey,
    );
    
    _secureChain.addRecord(record);
    _memoryCache[record.recordHash] = {
      'content': content,
      'embedding': embedding,
      'sigma': sigma,
      'record': record.toJson(),
    };
    
    return {
      'address': record.recordHash,
      'merkle_root': record.merkleRoot,
      'signature': record.signature,
      'timestamp': record.timestamp,
    };
  }

  Future<Map<String, dynamic>?> retrieveMemory(String address) async {
    return _memoryCache[address];
  }

  Future<List<Map<String, dynamic>>> queryMemories({
    required List<double> queryEmbedding,
    required int topK,
  }) async {
    final scored = <Map<String, dynamic>>[];
    for (final entry in _memoryCache.entries) {
      final memory = entry.value;
      final relevance = _gaussianRelevance(queryEmbedding, memory['embedding'] as List<double>, memory['sigma'] as double);
      scored.add({
        'address': entry.key,
        'content': memory['content'],
        'relevance': relevance,
        'sigma': memory['sigma'],
      });
    }
    scored.sort((a, b) => b['relevance'].compareTo(a['relevance']));
    return scored.take(topK).toList();
  }

  double _gaussianRelevance(List<double> query, List<double> mu, double sigma) {
    if (query.length != mu.length) return 0.0;
    double distance = 0.0;
    for (int i = 0; i < query.length; i++) {
      distance += pow(query[i] - mu[i], 2);
    }
    distance = sqrt(distance);
    return exp(-0.5 * pow(distance / max(sigma, 1e-10), 2));
  }

  Future<bool> verifyMemory(String address) async {
    final memory = _memoryCache[address];
    if (memory == null) return false;
    final record = SignedRecord(
      payload: memory['record']['payload'],
      timestamp: memory['record']['timestamp'],
      nonce: memory['record']['nonce'],
      previousHash: memory['record']['previousHash'],
      recordHash: memory['record']['recordHash'],
      publicKey: memory['record']['publicKey'],
      signature: memory['record']['signature'],
      merkleRoot: memory['record']['merkleRoot'],
      zkProof: memory['record']['zkProof'],
    );
    return await _secureChain.verifyRecord(record);
  }

  Future<bool> verifyEntireChain() async => await _secureChain.verifyChain();

  Future<String> cognitiveProcess(String input, ECPrivateKey privateKey) async {
    final selfModel = SelfModel();
    final result = await _cognitiveCore.integrationCycle({'input': input}, selfModel);
    
    await storeMemory(
      content: input,
      embedding: await _textToEmbedding(input),
      sigma: 0.5,
      modality: 'user_input',
      privateKey: privateKey,
    );
    
    return result;
  }

  Future<List<double>> _textToEmbedding(String text) async {
    final bytes = utf8.encode(text);
    final hash = await _sha256(Uint8List.fromList(bytes));
    final embedding = <double>[];
    for (int i = 0; i < 64 && i < hash.length; i++) {
      embedding.add(hash[i] / 255.0);
    }
    while (embedding.length < 64) embedding.add(0.0);
    return embedding;
  }

  Future<Uint8List> _sha256(Uint8List data) async {
    final digest = Sha256();
    return Uint8List.fromList(digest.process(data));
  }

  Map<String, dynamic> getStatus() => {
    'memories_stored': _memoryCache.length,
    'chain_verified': _secureChain.chain.isNotEmpty ? 'pending' : 'empty',
    'cognitive_state': _cognitiveCore.getArchitecturalState(),
  };
}