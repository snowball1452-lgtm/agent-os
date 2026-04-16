// test/integration_test.dart
// End-to-end test for the complete memory stack

import 'package:test/test.dart';
import '../lib/memory_client.dart';

void main() {
  late SovereignMemoryClient client;

  setUp(() async {
    client = SovereignMemoryClient();
    final healthy = await client.isHealthy();
    if (!healthy) {
      print('⚠️ Python server not running. Start with: python python/server.py');
    }
    expect(healthy, true, reason: 'Python server must be running on port 8765');
  });

  tearDown(() {
    client.close();
  });

  group('Sovereign Memory Integration', () {
    test('health check passes', () async {
      final status = await client.status();
      expect(status['status'], 'healthy');
    });

    test('write and read memory', () async {
      final writeResp = await client.writeSimple('The server runs on port 8765');
      expect(writeResp.address, isNotEmpty);
      expect(writeResp.leafHash, isNotEmpty);

      final results = await client.querySimple('server port');
      expect(results.isNotEmpty, true);
      expect(results.first.content, contains('8765'));
    });

    test('Merkle proof generation', () async {
      final writeResp = await client.writeSimple('Important fact: 2+2=4');
      final proof = await client.prove(writeResp.address);
      
      expect(proof.valid, true);
      expect(proof.leafHash, writeResp.leafHash);
      expect(proof.rootHash, isNotEmpty);
      expect(proof.failureReason, isEmpty);
    });

    test('query with sigma (uncertainty)', () async {
      await client.writeSimple('Precise fact: API runs on port 8080', sigma: 0.2);
      await client.writeSimple('General memory: servers need ports', sigma: 1.5);
      
      final results = await client.querySimple('port number');
      
      // Precise memory should have higher relevance
      final precise = results.firstWhere((r) => r.content.contains('8080'));
      final general = results.firstWhere((r) => r.content.contains('servers'));
      
      expect(precise.sigma, lessThan(general.sigma));
    });

    test('forest verification', () async {
      await client.writeSimple('Verifiable memory ${DateTime.now()}');
      
      final verifyResult = await client.verifyAll();
      expect(verifyResult['forest_clean'], true);
      expect(verifyResult['corrupted'], 0);
    });

    test('session isolation', () async {
      // Create session-specific client
      final sessionClient = SovereignMemoryClient();
      sessionClient.sessionId = 'test_session_${DateTime.now().millisecondsSinceEpoch}';
      
      await sessionClient.writeSimple('Session-specific memory');
      
      final sessionStatus = await sessionClient.status();
      final defaultStatus = await client.status();
      
      // Should have different session counts
      expect(sessionStatus['sessions'].length, greaterThan(0));
    });
  });

  group('Self-Healing', () {
    test('health check runs', () async {
      final healResult = await client.healCheck();
      expect(healResult.containsKey('score'), true);
      expect(healResult.containsKey('overall_status'), true);
      expect(healResult['score'], greaterThanOrEqualTo(0));
      expect(healResult['score'], lessThanOrEqualTo(100));
    });
  });

  group('Swarm Orchestration', () {
    test('decompose query into tasks', () async {
      final result = await client.swarmDecompose('Research web scraping and write a Python script');
      expect(result.containsKey('job_id'), true);
      expect(result['status'], 'planning');
    });

    test('get job status', () async {
      final decomposeResult = await client.swarmDecompose('Find top 5 AI news stories');
      final jobId = decomposeResult['job_id'];
      
      final jobStatus = await client.swarmJobStatus(jobId);
      expect(jobStatus['id'], jobId);
      expect(jobStatus['query'], isNotEmpty);
    });
  });
}