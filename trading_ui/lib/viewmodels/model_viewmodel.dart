import 'package:flutter/material.dart';
import '../services/api_service.dart';

class ModelViewModel extends ChangeNotifier {
  final ApiService _api;

  String _ollamaHost  = '';
  String _ollamaModel = '';
  String _message     = '';
  bool   _loading     = false;

  String get ollamaHost  => _ollamaHost;
  String get ollamaModel => _ollamaModel;
  String get message     => _message;
  bool   get loading     => _loading;

  ModelViewModel(this._api) {
    _loadConfig();
  }

  Future<void> _loadConfig() async {
    _loading = true;
    notifyListeners();
    try {
      final data = await _api.getModelConfig();
      _ollamaHost  = data['ollama_host'] ?? '';
      _ollamaModel = data['ollama_model'] ?? '';
    } catch (e) {
      _message = 'Failed to load config: $e';
    }
    _loading = false;
    notifyListeners();
  }

  Future<void> saveConfig(String host, String model) async {
    _loading = true;
    _message = '';
    notifyListeners();
    try {
      await _api.saveModelConfig(host, model);
      _ollamaHost  = host;
      _ollamaModel = model;
      _message = 'Model config saved.';
    } catch (e) {
      _message = 'Error: $e';
    }
    _loading = false;
    notifyListeners();
  }
}
