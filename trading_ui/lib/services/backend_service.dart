import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

/// Manages starting/stopping the FastAPI backend process
class BackendService {
  Process? _process;
  bool _running = false;
  int _port = 8000;

  bool get isRunning => _running;
  int get port => _port;

  /// Start uvicorn on the first available port (tries 8000-8020).
  Future<bool> start() async {
    if (_running) return true;
    _running = false;

    // First check if our server is already running on any port
    for (int p = 8000; p <= 8020; p++) {
      if (await _isPortOpen(p) && await _isOurServer(p)) {
        debugPrint('[BackendService] Found our server on port $p');
        _port = p;
        _running = true;
        return true;
      }
    }

    // Find first free port
    int? freePort;
    for (int p = 8000; p <= 8020; p++) {
      if (!await _isPortOpen(p)) {
        freePort = p;
        break;
      }
    }
    if (freePort == null) {
      debugPrint('[BackendService] All ports 8000-8020 occupied');
      return false;
    }

    debugPrint('[BackendService] Starting on port $freePort');
    return _startOnPort(freePort);
  }

  Future<bool> _startOnPort(int port) async {
    final python = await _findPython();
    final serverFile = _serverPath();
    final workDir = _tradingLlmDir();

    debugPrint('[BackendService] python=$python server=$serverFile workDir=$workDir');

    try {
      _process = await Process.start(
        python,
        [serverFile, '--port', '$port'],
        workingDirectory: workDir,
      );
    } catch (e) {
      debugPrint('[BackendService] Process.start failed: $e');
      return false;
    }

    // Capture stderr for debugging
    _process!.stderr.transform(const SystemEncoding().decoder).listen(
      (line) => debugPrint('[Backend stderr] $line'),
    );
    _process!.stdout.transform(const SystemEncoding().decoder).listen(
      (line) => debugPrint('[Backend stdout] $line'),
    );

    // Listen for early exit (crash)
    bool exited = false;
    _process!.exitCode.then((code) {
      debugPrint('[BackendService] Process exited with code $code');
      exited = true;
    });

    final deadline = DateTime.now().add(const Duration(seconds: 15));
    while (DateTime.now().isBefore(deadline) && !exited) {
      await Future.delayed(const Duration(milliseconds: 500));
      if (await _isPortOpen(port)) {
        debugPrint('[BackendService] Server ready on port $port');
        _port = port;
        _running = true;
        return true;
      }
    }
    debugPrint('[BackendService] Timed out or crashed (exited=$exited)');
    _process?.kill();
    _process = null;
    return false;
  }

  Future<bool> _isPortOpen(int port) async {
    try {
      final sock = await Socket.connect('127.0.0.1', port,
          timeout: const Duration(milliseconds: 300));
      await sock.close();
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Check that the server on given port is the Trading LLM API
  Future<bool> _isOurServer(int port) async {
    try {
      final r = await http.get(Uri.parse('http://127.0.0.1:$port/'))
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
