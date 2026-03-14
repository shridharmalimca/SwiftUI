import 'package:flutter/material.dart';
import '../services/api_service.dart';

class ModelViewModel extends ChangeNotifier {
  final ApiService _api;

  String _ollamaHost  = '';
  String _ollamaModel = '';
  String _message     = '';
  bool   _loading     = false;
  bool   _loaded      = false;

  // Fine-tune state
  bool   _finetuning  = false;
  int    _ftExamples  = 0;
  int    _ftCorrect   = 0;
  int    _ftIncorrect = 0;
  String _ftMessage   = '';
  String _ftModelName = '';

  String get ollamaHost  => _ollamaHost;
  String get ollamaModel => _ollamaModel;
  String get message     => _message;
  bool   get loading     => _loading;
  bool   get finetuning  => _finetuning;
  int    get ftExamples  => _ftExamples;
  int    get ftCorrect   => _ftCorrect;
  int    get ftIncorrect => _ftIncorrect;
  String get ftMessage   => _ftMessage;
  String get ftModelName => _ftModelName;

  ModelViewModel(this._api);

  /// Call after backend is confirmed ready
  Future<void> loadConfig() async {
    if (_loaded) return;
    _loading = true;
    notifyListeners();
    try {
      final data = await _api.getModelConfig();
      _ollamaHost  = data['ollama_host'] ?? '';
      _ollamaModel = data['ollama_model'] ?? '';
      _loaded = true;
    } catch (e) {
      _message = 'Failed to load config: $e';
    }
    _loading = false;
    notifyListeners();
    // Also check fine-tune status
    await previewFineTune();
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

  Future<void> previewFineTune() async {
    try {
      final data = await _api.fineTunePreview();
      _ftExamples  = data['num_examples'] ?? 0;
      _ftCorrect   = data['num_correct'] ?? 0;
      _ftIncorrect = data['num_incorrect'] ?? 0;
      notifyListeners();
    } catch (_) {}
  }

  Future<void> fineTune() async {
    _finetuning = true;
    _ftMessage  = 'Building custom model...';
    notifyListeners();
    try {
      final data = await _api.fineTuneModel();
      _ftMessage   = data['message'] ?? 'Done';
      _ftModelName = data['model_name'] ?? '';
      _ftExamples  = data['num_examples'] ?? 0;
      _ftCorrect   = data['num_correct'] ?? 0;
      _ftIncorrect = data['num_incorrect'] ?? 0;
      if (data['status'] == 'success' && _ftModelName.isNotEmpty) {
        _ollamaModel = _ftModelName;
      }
    } catch (e) {
      _ftMessage = 'Error: $e';
    }
    _finetuning = false;
    notifyListeners();
  }
}
