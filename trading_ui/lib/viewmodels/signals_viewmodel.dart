import 'package:flutter/material.dart';
import '../models/trading_models.dart';
import '../services/api_service.dart';

class SignalsViewModel extends ChangeNotifier {
  final ApiService _api;

  List<SignalHistoryItem> _signals = [];
  bool _loading = false;
  String _error = '';

  // Stats
  int _totalSignals = 0;
  int _withOutcomes = 0;
  int _wins = 0;
  int _losses = 0;

  List<SignalHistoryItem> get signals => _signals;
  bool get loading => _loading;
  String get error => _error;
  int get totalSignals => _totalSignals;
  int get withOutcomes => _withOutcomes;
  int get wins => _wins;
  int get losses => _losses;
  double get winRate => _withOutcomes > 0 ? _wins / _withOutcomes * 100 : 0;

  SignalsViewModel(this._api);

  Future<void> loadSignals() async {
    _loading = true;
    _error = '';
    notifyListeners();
    try {
      final data = await _api.getSignalHistory();
      final list = (data['signals'] as List?) ?? [];
      _signals = list.map((j) => SignalHistoryItem.fromJson(j as Map<String, dynamic>)).toList();

      _totalSignals = _signals.length;
      _withOutcomes = _signals.where((s) => s.result != null).length;
      _wins = _signals.where((s) => s.result == 'hit_target').length;
      _losses = _signals.where((s) => s.result == 'hit_stop').length;
    } catch (e) {
      _error = e.toString();
    }
    _loading = false;
    notifyListeners();
  }

  Future<void> recordOutcome(int signalId, String result, {double? pnlPoints, String? notes}) async {
    try {
      await _api.recordOutcome(signalId, result, pnlPoints: pnlPoints, notes: notes);
      await loadSignals();
    } catch (e) {
      _error = 'Failed to record outcome: $e';
      notifyListeners();
    }
  }

  Future<void> updateOutcome(int signalId, String result, {double? pnlPoints, String? notes}) async {
    try {
      await _api.updateOutcome(signalId, result, pnlPoints: pnlPoints, notes: notes);
      await loadSignals();
    } catch (e) {
      _error = 'Failed to update outcome: $e';
      notifyListeners();
    }
  }
}
