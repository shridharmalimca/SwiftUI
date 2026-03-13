import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../models/auth_state.dart';
import '../services/api_service.dart';
import '../services/backend_service.dart';
import 'model_viewmodel.dart';

enum LoginStep { credentials, requestToken, loggedIn }

class LoginViewModel extends ChangeNotifier {
  final ApiService _api;
  final BackendService _backend;
  final ModelViewModel? _modelVm;

  AuthState _auth = const AuthState();
  LoginStep _step = LoginStep.credentials;
  String _error = '';
  bool _loading = false;
  bool _backendReady = false;

  AuthState  get auth         => _auth;
  LoginStep  get step         => _step;
  String     get error        => _error;
  bool       get loading      => _loading;
  bool       get backendReady => _backendReady;

  LoginViewModel(this._api, this._backend, {ModelViewModel? modelVm})
      : _modelVm = modelVm {
    _init();
  }

  Future<void> _init() async {
    _setLoading(true);
    // Start backend
    final ok = await _backend.start();
    _backendReady = ok;
    if (!ok) {
      _setError('Backend failed to start. Another server may be running on port 8000 — kill it and restart.');
      _setLoading(false);
      return;
    }
    // Backend is up — trigger model config load
    _modelVm?.loadConfig();
    // Load saved credentials from backend config
    try {
      final creds = await _api.getCredentials();
      _auth = _auth.copyWith(
        apiKey:      creds['api_key'] ?? '',
        apiSecret:   creds['api_secret'] ?? '',
        accessToken: creds['access_token'] ?? '',
      );
    } catch (_) {
      // Fallback to SharedPreferences
      final prefs = await SharedPreferences.getInstance();
      _auth = _auth.copyWith(
        apiKey:    prefs.getString('api_key') ?? '',
        apiSecret: prefs.getString('api_secret') ?? '',
      );
    }

    // Check if already logged in (use access_token from backend)
    if (_auth.accessToken.isNotEmpty) {
      try {
        final status = await _api.getAuthStatus();
        if (status['logged_in'] == true) {
          _auth = _auth.copyWith(loggedIn: true, userName: status['user_name'] ?? '');
          _step = LoginStep.loggedIn;
        } else {
          final err = status['error'] ?? '';
          if (err.isNotEmpty) {
            _setError(err);
          } else {
            _setError('Session expired. Please re-authenticate.');
          }
        }
      } catch (e) {
        _setError('Auth check failed: $e');
      }
    }
    _setLoading(false);
  }

  Future<void> saveCredentials(String apiKey, String secret, {String? accessToken}) async {
    _setLoading(true);
    _clearError();
    try {
      await _api.saveCredentials(apiKey, secret, accessToken: accessToken);
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('api_key', apiKey);
      await prefs.setString('api_secret', secret);
      _auth = _auth.copyWith(apiKey: apiKey, apiSecret: secret);
      if (accessToken != null) {
        _auth = _auth.copyWith(accessToken: accessToken);
      }
      _setInfo('Credentials saved.');
    } catch (e) {
      _setError(e.toString());
    }
    _setLoading(false);
  }

  Future<void> openKiteLogin() async {
    _setLoading(true);
    _clearError();
    try {
      await _api.openLogin();
      _step = LoginStep.requestToken;
      notifyListeners();
    } catch (e) {
      _setError(e.toString());
    }
    _setLoading(false);
  }

  Future<void> completeLogin(String requestToken) async {
    _setLoading(true);
    _clearError();
    try {
      final data = await _api.completeLogin(requestToken.trim());
      _auth = _auth.copyWith(
          loggedIn: true, userName: data['user_name'] ?? '');
      _step = LoginStep.loggedIn;
      notifyListeners();
    } catch (e) {
      _setError(e.toString());
    }
    _setLoading(false);
  }

  /// Retry backend connection (e.g., after killing a stale process)
  Future<void> retryBackend() async {
    _clearError();
    _backendReady = false;
    await _init();
  }

  Future<void> logout() async {
    _setLoading(true);
    try {
      await _api.logout();
    } catch (_) {}
    _auth = _auth.copyWith(loggedIn: false, userName: '');
    _step = LoginStep.credentials;
    _setLoading(false);
  }

  void _setLoading(bool v) {
    _loading = v;
    notifyListeners();
  }

  void _setError(String msg) {
    _error = msg;
    notifyListeners();
  }

  void _setInfo(String msg) {
    _error = msg;
    notifyListeners();
  }

  void _clearError() {
    _error = '';
    notifyListeners();
  }
}
