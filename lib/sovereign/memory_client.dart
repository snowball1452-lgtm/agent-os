// lib/memory_client.dart
// HTTP Client for Sovereign Memory API - Bridges Dart to Python memory system

import 'dart:convert';
import 'dart:typed_data';
import 'package:http/http.dart' as http;
import 'package:blake3/blake3.dart';

// ==================== MODELS ====================

class MemoryWriteRequest {
  final String content;
  final List<double> embedding;
  final double sigma;
  final String modality;
  final String source;
  final String? sessionId;

  MemoryWriteRequest({
    required this.content,
    required this.embedding,
    this.sigma = 0.5,
    this.modality = 'text',
    this.source = 'dart_client',
    this.sessionId,
  });

  Map<String, dynamic> toJson() => {
    'content': content,
    'embedding': embedding,
    'sigma': sigma,
    'modality': modality,
    'source': source,
    if (sessionId != null) 'session_id': sessionId,
  };
}

class MemoryWriteResponse {
  final String address;
  final String leafHash;
  final String sessionId;
  final String timestamp;

  MemoryWriteResponse.fromJson(Map<String, dynamic> json)
    : address = json['address'],
      leafHash = json['leaf_hash'],
      sessionId = json['session_id'],
      timestamp = json['timestamp'];
}

class MemoryQueryRequest {
  final List<double> queryEmbedding;
  final double querySigma;
  final int topK;
  final double minRelevance;
  final String? sessionId;

  MemoryQueryRequest({
    required this.queryEmbedding,
    this.querySigma = 1.0,
    this.topK = 5,
    this.minRelevance = 0.01,
    this.sessionId,
  });

  Map<String, dynamic> toJson() => {
    'query_embedding': queryEmbedding,
    'query_sigma': querySigma,
    'top_k': topK,
    'min_relevance': minRelevance,
    if (sessionId != null) 'session_id': sessionId,
  };
}

class MemoryQueryResult {
  final String address;
  final String content;
  final double relevance;
  final double sigma;
  final bool verified;
  final String modality;
  final String source;
  final String sealedAt;

  MemoryQueryResult.fromJson(Map<String, dynamic> json)
    : address = json['address'],
      content = json['content'],
      relevance = json['relevance'],
      sigma = json['sigma'],
      verified = json['verified'],
      modality = json['modality'],
      source = json['source'],
      sealedAt = json['sealed_at'];
}

class MerkleProof {
  final String address;
  final String leafHash;
  final String branchHash;
  final String rootHash;
  final String rootSealedAt;
  final bool valid;
  final String failureReason;

  MerkleProof.fromJson(Map<String, dynamic> json)
    : address = json['address'],
      leafHash = json['leaf_hash'],
      branchHash = json['branch_hash'],
      rootHash = json['root_hash'],
      rootSealedAt = json['root_sealed_at'],
      valid = json['valid'],
      failureReason = json['failure_reason'] ?? '';
}

// ==================== MEMORY CLIENT ====================

class SovereignMemoryClient {
  final String baseUrl;
  final http.Client _http = http.Client();
  String? _currentSessionId;

  SovereignMemoryClient({String baseUrl = 'http://localhost:8765'}) : baseUrl = baseUrl;

  String get sessionId => _currentSessionId ?? 'default';

  set sessionId(String id) => _currentSessionId = id;

  /// Write a memory to sovereign storage
  Future<MemoryWriteResponse> write(MemoryWriteRequest request) async {
    final url = Uri.parse('$baseUrl/memory/write');
    final response = await _http.post(
      url,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(request.toJson()),
    );

    if (response.statusCode != 200) {
      throw Exception('Write failed: ${response.body}');
    }

    final data = jsonDecode(response.body);
    return MemoryWriteResponse.fromJson(data);
  }

  /// Write a memory with automatic embedding (placeholder)
  Future<MemoryWriteResponse> writeSimple(String content, {double sigma = 0.5}) async {
    final embedding = await _pseudoEmbedding(content);
    return write(MemoryWriteRequest(
      content: content,
      embedding: embedding,
      sigma: sigma,
    ));
  }

  /// Query memory with Gaussian relevance
  Future<List<MemoryQueryResult>> query(MemoryQueryRequest request) async {
    final url = Uri.parse('$baseUrl/memory/query');
    final response = await _http.post(
      url,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode(request.toJson()),
    );

    if (response.statusCode != 200) {
      throw Exception('Query failed: ${response.body}');
    }

    final List data = jsonDecode(response.body);
    return data.map((j) => MemoryQueryResult.fromJson(j)).toList();
  }

  /// Query with text (auto-embedding)
  Future<List<MemoryQueryResult>> querySimple(String queryText, {int topK = 5}) async {
    final embedding = await _pseudoEmbedding(queryText);
    return query(MemoryQueryRequest(
      queryEmbedding: embedding,
      topK: topK,
      sessionId: _currentSessionId,
    ));
  }

  /// Get Merkle proof for a memory
  Future<MerkleProof> prove(String address, {String? sessionId}) async {
    final url = Uri.parse('$baseUrl/memory/prove');
    final response = await _http.post(
      url,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'address': address,
        if (sessionId != null) 'session_id': sessionId,
      }),
    );

    if (response.statusCode != 200) {
      throw Exception('Prove failed: ${response.body}');
    }

    final data = jsonDecode(response.body);
    return MerkleProof.fromJson(data);
  }

  /// Verify entire memory forest
  Future<Map<String, dynamic>> verifyAll({String? sessionId}) async {
    final url = Uri.parse('$baseUrl/memory/verify${sessionId != null ? '?session_id=$sessionId' : ''}');
    final response = await _http.post(url);

    if (response.statusCode != 200) {
      throw Exception('Verify failed: ${response.body}');
    }

    return jsonDecode(response.body);
  }

  /// Get memory system status
  Future<Map<String, dynamic>> status({String? sessionId}) async {
    final url = Uri.parse('$baseUrl/memory/status${sessionId != null ? '?session_id=$sessionId' : ''}');
    final response = await _http.get(url);

    if (response.statusCode != 200) {
      throw Exception('Status failed: ${response.body}');
    }

    return jsonDecode(response.body);
  }

  /// Run self-healing health check
  Future<Map<String, dynamic>> healCheck() async {
    final url = Uri.parse('$baseUrl/healing/check');
    final response = await _http.post(url);

    if (response.statusCode != 200) {
      throw Exception('Heal check failed: ${response.body}');
    }

    return jsonDecode(response.body);
  }

  /// Decompose query into swarm tasks
  Future<Map<String, dynamic>> swarmDecompose(String query) async {
    final url = Uri.parse('$baseUrl/swarm/decompose?query=${Uri.encodeComponent(query)}');
    final response = await _http.post(url);

    if (response.statusCode != 200) {
      throw Exception('Swarm decompose failed: ${response.body}');
    }

    return jsonDecode(response.body);
  }

  /// Get swarm job status
  Future<Map<String, dynamic>> swarmJobStatus(String jobId) async {
    final url = Uri.parse('$baseUrl/swarm/job/$jobId');
    final response = await _http.get(url);

    if (response.statusCode != 200) {
      throw Exception('Swarm job status failed: ${response.body}');
    }

    return jsonDecode(response.body);
  }

  /// Check if server is healthy
  Future<bool> isHealthy() async {
    try {
      final url = Uri.parse('$baseUrl/health');
      final response = await _http.get(url);
      return response.statusCode == 200;
    } catch (e) {
      return false;
    }
  }

  // ==================== PRIVATE ====================

  /// Pseudo-embedding from content (replace with real embedding model)
  Future<List<double>> _pseudoEmbedding(String text) async {
    final bytes = utf8.encode(text);
    final hash = blake3(bytes);
    final embedding = <double>[];
    for (int i = 0; i < 64 && i < hash.length; i++) {
      embedding.add(hash[i] / 255.0);
    }
    while (embedding.length < 64) embedding.add(0.0);
    return embedding;
  }

  void close() {
    _http.close();
  }
}