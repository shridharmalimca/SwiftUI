import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

/// Manages starting/stopping the FastAPI backend process
class BackendService {
  Process? _process;
  bool _running = false;

  bool get isRunning => _running;

  /// Start uvicorn. Returns when server is ready (or times out after 15s).
  Future<bool> start() async {
    if (_running) return true;
    // Reset in case of retry
    _running = false;

    // Check if an existing server is already running on port 8000
    if (await _isPortOpen()) {
      // Validate it's our server (check health endpoint returns expected version)
      if (await _isOurServer()) {
        _running = true;
        return true;
      }
      // Stale server on port — cannot start; inform user
      return false;
    }

    // Find Python path
    final python = await _findPython();
    final serverFile = _serverPath();

    _process = await Process.start(
      python,
      [serverFile],
      workingDirectory: _tradingLlmDir(),
    );

    // Wait for server to be ready
    final deadline = DateTime.now().add(const Duration(seconds: 20));
    while (DateTime.now().isBefore(deadline)) {
      await Future.delayed(const Duration(milliseconds: 500));
      if (await _isPortOpen()) {
        _running = true;
        return true;
      }
    }
    return false;
  }

  Future<bool> _isPortOpen() async {
    try {
      final sock = await Socket.connect('127.0.0.1', 8000,
          timeout: const Duration(milliseconds: 300));
      await sock.close();
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Check that the server on port 8000 is the Trading LLM API (not a stale process)
  Future<bool> _isOurServer() async {
    try {
      final r = await http.get(Uri.parse('http://127.0.0.1:8000/'))
          .timeout(const Duration(seconds: 2));
      if (r.statusCode == 200) {
        final body = jsonDecode(r.body) as Map<String, dynamic>;
        return body['status'] == 'ok' && body['version'] == '1.0.0';
      }
    } catch (_) {}
    return false;
  }

  void stop() {
    _process?.kill();
    _process = null;
    _running = false;
  }

  String _tradingLlmDir() {
    final exe = Platform.resolvedExecutable;
    // Walk up from the executable looking for a folder that contains trading_llm/
    var dir = File(exe).parent;
    for (int i = 0; i < 10; i++) {
      final candidate = '${dir.path}/trading_llm';
      if (Directory(candidate).existsSync()) return candidate;
      dir = dir.parent;
    }
    return _fallbackPath();
  }

  String _fallbackPath() {
    // trading_llm is now inside trading_ui/ — find trading_ui in path
    final exe = Platform.resolvedExecutable;
    final parts = exe.split('/');
    for (int i = parts.length - 1; i >= 0; i--) {
      if (parts[i] == 'trading_ui') {
        final base = parts.sublist(0, i + 1).join('/');
        final candidate = '$base/trading_llm';
        if (Directory(candidate).existsSync()) return candidate;
      }
    }
    // Last resort: next to the executable
    return '${File(exe).parent.path}/trading_llm';
  }

  String _serverPath() => '${_tradingLlmDir()}/api_server.py';

  Future<String> _findPython() async {
    for (final p in [
      '/Library/Frameworks/Python.framework/Versions/3.13/bin/python3',
      '/usr/local/bin/python3',
      '/opt/homebrew/bin/python3',
      'python3',
    ]) {
      try {
        final r = await Process.run(p, ['--version']);
        if (r.exitCode == 0) return p;
      } catch (_) {}
    }
    return 'python3';
  }
}
