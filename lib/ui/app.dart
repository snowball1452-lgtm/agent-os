// ============================================================
// FILE: lib/ui/app.dart (Flutter Shell)
// ============================================================

import 'package:flutter/material.dart';

class AgentOSApp extends StatelessWidget {
  const AgentOSApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Agent OS',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(brightness: Brightness.dark, colorSchemeSeed: const Color(0xFF6366F1), useMaterial3: true),
      home: const AgentShell(),
    );
  }
}

class AgentShell extends StatefulWidget {
  const AgentShell({super.key});

  @override
  State<AgentShell> createState() => _AgentShellState();
}

class _AgentShellState extends State<AgentShell> {
  final _inputController = TextEditingController();
  String? _activeSessionId;
  final Map<String, SessionUIState> _sessions = {};
  String _status = 'idle';
  String? _currentTool;

  void _send() {
    final text = _inputController.text.trim();
    if (text.isEmpty) return;
    _inputController.clear();
    final sid = _activeSessionId ?? 'session_${DateTime.now().millisecondsSinceEpoch}';
    _sessions.putIfAbsent(sid, () => SessionUIState(id: sid));
    _sessions[sid]!.messages.add(UIMessage(role: 'user', text: text, timestamp: DateTime.now()));
    _activeSessionId = sid;
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final session = _activeSessionId != null ? _sessions[_activeSessionId!] : null;

    return Scaffold(
      body: Row(
        children: [
          SizedBox(
            width: 260,
            child: Container(
              color: Colors.black12,
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Padding(padding: EdgeInsets.all(16), child: Text('AGENT OS', style: TextStyle(letterSpacing: 3))),
                const Divider(height: 1),
                Expanded(
                  child: ListView.builder(
                    itemCount: _sessions.length,
                    itemBuilder: (ctx, i) {
                      final s = _sessions.values.toList()[i];
                      return ListTile(
                        dense: true,
                        selected: s.id == _activeSessionId,
                        selectedTileColor: Colors.white10,
                        leading: Icon(s.depth == 'deep' ? Icons.memory : Icons.bolt, size: 18),
                        title: Text('${s.channel} · ${s.depth}', style: const TextStyle(fontSize: 13)),
                        subtitle: Text(s.status, style: TextStyle(fontSize: 11, color: s.status == 'idle' ? Colors.white24 : Colors.amber)),
                        onTap: () => setState(() => _activeSessionId = s.id),
                      );
                    },
                  ),
                ),
              ]),
            ),
          ),
          const VerticalDivider(width: 1),
          Expanded(
            child: Column(children: [
              Container(
                height: 40,
                padding: const EdgeInsets.symmetric(horizontal: 16),
                decoration: BoxDecoration(color: Colors.black26, border: Border(bottom: BorderSide(color: Colors.white10))),
                child: Row(children: [
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                    decoration: BoxDecoration(color: (session?.depth == 'deep' ? Colors.deepPurple : Colors.teal).withAlpha(76), borderRadius: BorderRadius.circular(4)),
                    child: Text((session?.depth ?? 'shallow').toUpperCase(), style: const TextStyle(fontSize: 10)),
                  ),
                  const SizedBox(width: 12),
                  if (_status == 'thinking') _PulsingDot(color: Colors.amber),
                  if (_status == 'tool_exec') _PulsingDot(color: Colors.cyan),
                  const SizedBox(width: 6),
                  Text(_status == 'tool_exec' ? 'executing: $_currentTool' : _status, style: const TextStyle(fontSize: 12, color: Colors.white54)),
                  const Spacer(),
                  Text('${session?.messages.length ?? 0} messages', style: const TextStyle(fontSize: 11, color: Colors.white24)),
                ]),
              ),
              Expanded(
                child: session != null
                    ? ListView.builder(
                        reverse: true,
                        padding: const EdgeInsets.all(16),
                        itemCount: session.messages.length,
                        itemBuilder: (ctx, i) {
                          final msg = session.messages[session.messages.length - 1 - i];
                          final isUser = msg.role == 'user';
                          return Align(
                            alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                            child: Container(
                              constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * 0.6),
                              margin: const EdgeInsets.only(bottom: 8),
                              padding: const EdgeInsets.all(12),
                              decoration: BoxDecoration(
                                color: isUser ? Colors.indigo.shade800 : Colors.white10,
                                borderRadius: BorderRadius.circular(12),
                              ),
                              child: SelectableText(msg.text, style: const TextStyle(fontSize: 14, height: 1.5)),
                            ),
                          );
                        },
                      )
                    : const Center(child: Text('Send a message to begin.', style: TextStyle(color: Colors.white38))),
              ),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(border: Border(top: BorderSide(color: Colors.white10))),
                child: Row(children: [
                  Expanded(
                    child: TextField(
                      controller: _inputController,
                      maxLines: 5,
                      minLines: 1,
                      onSubmitted: (_) => _send(),
                      decoration: InputDecoration(
                        hintText: _status == 'thinking' ? 'Agent is working...' : 'Message the OS...',
                        border: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide.none),
                        filled: true,
                        fillColor: Colors.white10,
                        contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(onPressed: _send, icon: const Icon(Icons.arrow_upward, size: 20)),
                ]),
              ),
            ]),
          ),
        ],
      ),
    );
  }
}

class SessionUIState {
  final String id;
  String status = 'idle';
  String depth = 'shallow';
  String channel = '';
  String peerId = '';
  final List<UIMessage> messages = [];
  SessionUIState({required this.id});
}

class UIMessage {
  final String role;
  final String text;
  final DateTime timestamp;
  UIMessage({required this.role, required this.text, required this.timestamp});
}

class _PulsingDot extends StatefulWidget {
  final Color color;
  const _PulsingDot({required this.color});
  @override
  State<_PulsingDot> createState() => _PulsingDotState();
}

class _PulsingDotState extends State<_PulsingDot> with SingleTickerProviderStateMixin {
  late AnimationController _ctrl;
  @override
  void initState() { super.initState(); _ctrl = AnimationController(vsync: this, duration: const Duration(milliseconds: 800))..repeat(reverse: true); }
  @override
  void dispose() { _ctrl.dispose(); super.dispose(); }
  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _ctrl,
      builder: (_, __) => Container(width: 8, height: 8, decoration: BoxDecoration(shape: BoxShape.circle, color: widget.color.withAlpha((0.4 + _ctrl.value * 0.6).toInt()))),
    );
  }
}