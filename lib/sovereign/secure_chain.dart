// secure_chain.dart
// Cryptographic Foundation Layer
// ECDSA secp256k1 + Schnorr proofs + Merkle trees + immutable chain

import 'dart:convert';
import 'dart:math';
import 'dart:typed_data';
import 'package:cryptography/cryptography.dart';
import 'package:pointycastle/pointycastle.dart';
import 'package:pointycastle/digests/sha256.dart';
import 'package:pointycastle/signers/ecdsa_signer.dart';
import 'package:pointycastle/asymmetric/api.dart';

final _random = Random.secure();

String _randomNonce([int length = 32]) {
  final bytes = List<int>.generate(length, (_) => _random.nextInt(256));
  return base64Url.encode(bytes);
}

String _nowIso() => DateTime.now().toUtc().toIso8601String();

String _canonicalJson(dynamic value) {
  if (value == null) return 'null';
  if (value is num || value is bool) return json.encode(value);
  if (value is String) return json.encode(value);
  if (value is List) {
    final items = value.map((v) => _canonicalJson(v)).toList();
    return '[${items.join(',')}]';
  }
  if (value is Map) {
    final sortedKeys = value.keys.map((k) => k.toString()).toList()..sort();
    final pairs = sortedKeys.map((k) {
      final v = value[k] ?? value[k.toString()];
      return '${json.encode(k)}:${_canonicalJson(v)}';
    }).toList();
    return '{${pairs.join(',')}}';
  }
  return _canonicalJson(json.decode(json.encode(value)));
}

Future<Uint8List> _sha256(Uint8List data) async {
  final digest = Sha256();
  return Uint8List.fromList(digest.process(data));
}

// ==================== MERKLE TREE ====================

class MerkleTree {
  final List<String> leaves;
  final String rootHash;

  MerkleTree(this.leaves, this.rootHash);

  static Future<MerkleTree> build(List<String> data) async {
    if (data.isEmpty) return MerkleTree([], '');

    List<String> currentLevel = await Future.wait(
      data.map((item) => _sha256Hash(utf8.encode(item))),
    );

    while (currentLevel.length > 1) {
      final nextLevel = <String>[];
      for (int i = 0; i < currentLevel.length; i += 2) {
        if (i + 1 < currentLevel.length) {
          final combined = currentLevel[i] + currentLevel[i + 1];
          nextLevel.add(await _sha256Hash(utf8.encode(combined)));
        } else {
          nextLevel.add(currentLevel[i]);
        }
      }
      currentLevel = nextLevel;
    }

    return MerkleTree(data, currentLevel.first);
  }

  Future<bool> verifyInclusion(String data, List<String> proof) async {
    final leafHash = await _sha256Hash(utf8.encode(data));
    var currentHash = leafHash;

    for (final proofItem in proof) {
      if (currentHash.compareTo(proofItem) < 0) {
        currentHash = await _sha256Hash(utf8.encode(currentHash + proofItem));
      } else {
        currentHash = await _sha256Hash(utf8.encode(proofItem + currentHash));
      }
    }

    return currentHash == rootHash;
  }

  static Future<String> _sha256Hash(List<int> data) async {
    final digest = Sha256();
    final hash = digest.process(Uint8List.fromList(data));
    return base64Url.encode(hash);
  }
}

// ==================== ECDSA WITH SECP256K1 ====================

class ECDSASigner {
  static ECPrivateKey _privateKey = ECPrivateKey(BigInt.zero, null);
  
  static Future<ECPrivateKey> generatePrivateKey() async {
    final domain = ECDomainParameters('secp256k1');
    final generator = ECKeyGenerator();
    generator.init(ParametersWithRandom(
      ECKeyGeneratorParameters(domain),
      _secureRandom(),
    ));
    final keyPair = generator.generateKeyPair();
    _privateKey = keyPair.privateKey as ECPrivateKey;
    return _privateKey;
  }

  static Future<Uint8List> sign(Uint8List message, ECPrivateKey privateKey) async {
    final signer = ECDSASigner(SHA256Digest());
    signer.init(true, PrivateKeyParameter(privateKey));
    final signature = signer.generateSignature(message);
    return Uint8List.fromList(_encodeDerSignature(signature));
  }

  static Future<bool> verify(Uint8List message, Uint8List signature, ECPublicKey publicKey) async {
    final signer = ECDSASigner(SHA256Digest());
    signer.init(false, PublicKeyParameter(publicKey));
    final decoded = _decodeDerSignature(signature);
    return signer.verifySignature(message, decoded);
  }

  static List<int> _encodeDerSignature(ECSignature sig) {
    final rBytes = sig.r.toByteArray();
    final sBytes = sig.s.toByteArray();
    while (rBytes.isNotEmpty && rBytes[0] == 0) rBytes.removeAt(0);
    while (sBytes.isNotEmpty && sBytes[0] == 0) sBytes.removeAt(0);
    final der = <int>[0x30, rBytes.length + sBytes.length + 4, 0x02, rBytes.length, ...rBytes, 0x02, sBytes.length, ...sBytes];
    return der;
  }

  static ECSignature _decodeDerSignature(Uint8List der) {
    if (der[0] != 0x30) throw FormatException('Invalid DER');
    final rLen = der[3];
    final rBytes = der.sublist(4, 4 + rLen);
    final sLen = der[4 + rLen + 1];
    final sBytes = der.sublist(4 + rLen + 2, 4 + rLen + 2 + sLen);
    final r = BigInt.parse(rBytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join(), radix: 16);
    final s = BigInt.parse(sBytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join(), radix: 16);
    return ECSignature(r, s);
  }
}

SecureRandom _secureRandom() {
  final random = SecureRandom('Fortuna')..seed(KeyParameter(Uint8List.fromList(List.generate(32, (_) => _random.nextInt(256)))));
  return random;
}

// ==================== ZERO-KNOWLEDGE PROOFS (SCHNORR) ====================

class SchnorrProof {
  final BigInt commitment;
  final BigInt response;

  SchnorrProof(this.commitment, this.response);

  static final BigInt _primeModulus = BigInt.parse('FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F', radix: 16);
  static final BigInt _generator = BigInt.parse('79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798', radix: 16);

  static Future<SchnorrProof> generate(BigInt privateKey, Uint8List message) async {
    final k = BigInt.parse(_randomNonce(32), radix: 16);
    final commitment = _modExp(_generator, k, _primeModulus);
    final challenge = await _createChallenge(commitment, message);
    final response = (k + privateKey * challenge) % (_primeModulus - BigInt.one);
    return SchnorrProof(commitment, response);
  }

  static Future<bool> verify(BigInt publicKey, Uint8List message, SchnorrProof proof) async {
    final challenge = await _createChallenge(proof.commitment, message);
    final left = _modExp(_generator, proof.response, _primeModulus);
    final right = (proof.commitment * _modExp(publicKey, challenge, _primeModulus)) % _primeModulus;
    return left == right;
  }

  static Future<BigInt> _createChallenge(BigInt commitment, Uint8List message) async {
    final combined = Uint8List.fromList([...commitment.toByteArray(), ...message]);
    final hash = await _sha256(combined);
    return BigInt.parse(base64Url.encode(hash), radix: 16) % _primeModulus;
  }

  static BigInt _modExp(BigInt base, BigInt exp, BigInt mod) => base.modPow(exp, mod);
}

// ==================== SIGNED RECORD ====================

class SignedRecord {
  final Map<String, dynamic> payload;
  final String timestamp;
  final String nonce;
  final String? previousHash;
  final String recordHash;
  final String publicKey;
  final String signature;
  final String merkleRoot;
  final String zkProof;

  SignedRecord({
    required this.payload,
    required this.timestamp,
    required this.nonce,
    required this.previousHash,
    required this.recordHash,
    required this.publicKey,
    required this.signature,
    required this.merkleRoot,
    required this.zkProof,
  });

  Map<String, dynamic> toJson() => {
    'payload': payload,
    'timestamp': timestamp,
    'nonce': nonce,
    'previousHash': previousHash,
    'recordHash': recordHash,
    'publicKey': publicKey,
    'signature': signature,
    'merkleRoot': merkleRoot,
    'zkProof': zkProof,
  };

  String get contentForSigning {
    final obj = {
      'payload': payload,
      'timestamp': timestamp,
      'nonce': nonce,
      'previousHash': previousHash,
      'merkleRoot': merkleRoot,
    };
    return _canonicalJson(obj);
  }
}

// ==================== SECURE CHAIN ====================

class SecureChain {
  final List<SignedRecord> _chain = [];
  final Map<String, List<String>> _merkleProofs = {};

  List<SignedRecord> get chain => List.unmodifiable(_chain);

  Future<SignedRecord> createRecord({
    required Map<String, dynamic> payload,
    required ECPrivateKey privateKey,
  }) async {
    final timestamp = _nowIso();
    final nonce = _randomNonce();
    final previousHash = _chain.isEmpty ? null : _chain.last.recordHash;

    final payloadHashes = _extractHashesFromPayload(payload);
    final merkleTree = await MerkleTree.build(payloadHashes);

    final content = {
      'payload': payload,
      'timestamp': timestamp,
      'nonce': nonce,
      'previousHash': previousHash,
      'merkleRoot': merkleTree.rootHash,
    };
    final canonical = _canonicalJson(content);
    final message = utf8.encode(canonical) as Uint8List;

    final hash = await _sha256(message);
    final recordHash = base64Url.encode(hash);
    final signatureBytes = await ECDSASigner.sign(message, privateKey);
    final signature = base64Url.encode(signatureBytes);
    final publicKey = base64Url.encode(_privateKeyToPublic(privateKey).Q!.getEncoded(false));
    
    final zkProof = await _createZKProof(privateKey, message);
    _merkleProofs[merkleTree.rootHash] = payloadHashes;

    return SignedRecord(
      payload: payload,
      timestamp: timestamp,
      nonce: nonce,
      previousHash: previousHash,
      recordHash: recordHash,
      publicKey: publicKey,
      signature: signature,
      merkleRoot: merkleTree.rootHash,
      zkProof: zkProof,
    );
  }

  Future<bool> verifyRecord(SignedRecord record) async {
    final content = record.contentForSigning;
    final computedHash = await _sha256(utf8.encode(content) as Uint8List);
    if (base64Url.encode(computedHash) != record.recordHash) return false;

    final publicKey = _decodePublicKey(record.publicKey);
    final signature = base64Url.decode(record.signature);
    final message = utf8.encode(record.contentForSigning) as Uint8List;
    if (!await ECDSASigner.verify(message, signature, publicKey)) return false;

    return true;
  }

  Future<bool> verifyChain() async {
    if (_chain.isEmpty) return true;
    for (final record in _chain) if (!await verifyRecord(record)) return false;
    for (int i = 1; i < _chain.length; i++) if (_chain[i].previousHash != _chain[i - 1].recordHash) return false;
    return true;
  }

  void addRecord(SignedRecord record) => _chain.add(record);

  List<String> _extractHashesFromPayload(Map<String, dynamic> payload) =>
      payload.entries.map((e) => '${e.key}:${_canonicalJson(e.value)}').toList();

  Future<String> _createZKProof(ECPrivateKey privateKey, Uint8List message) async {
    final proof = await SchnorrProof.generate(BigInt.parse(base64Url.encode(privateKey.d!.toByteArray()), radix: 16), message);
    return '${proof.commitment}:${proof.response}';
  }

  ECPublicKey _privateKeyToPublic(ECPrivateKey privateKey) {
    final domain = ECDomainParameters('secp256k1');
    final point = domain.G * privateKey.d!;
    return ECPublicKey(point, domain);
  }

  ECPublicKey _decodePublicKey(String encoded) {
    final bytes = base64Url.decode(encoded);
    final domain = ECDomainParameters('secp256k1');
    return ECPublicKey(domain.curve.decodePoint(bytes), domain);
  }
}