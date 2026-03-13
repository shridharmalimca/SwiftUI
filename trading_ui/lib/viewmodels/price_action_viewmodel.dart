import 'package:flutter/material.dart';
import '../models/trading_models.dart';
import '../services/api_service.dart';

class PriceActionViewModel extends ChangeNotifier {
  final ApiService _api;

  PriceActionResult? _result;
  bool _loading = false;
  String _error = '';
  String _symbol = 'NIFTY';

  PriceActionResult? get result => _result;
  bool get loading => _loading;
  String get error => _error;
  String get symbol => _symbol;

  PriceActionViewModel(this._api);

  Future<void> analyse({String symbol = 'NIFTY', String exchange = 'NFO',
      int interval = 15, int days = 5}) async {
    _loading = true;
    _error = '';
    _symbol = symbol;
    notifyListeners();
    try {
      final data = await _api.getPriceAction(symbol,
          exchange: exchange, interval: interval, days: days);
      _result = PriceActionResult.fromJson(data);
    } catch (e) {
      _error = e.toString();
    }
    _loading = false;
    notifyListeners();
  }

  Future<void> confirmLabel(int labelId, bool correct, {String notes = ''}) async {
    try {
      await _api.confirmLabel(labelId, correct, notes: notes);
      // Reload labels to reflect change
      await _loadLabels();
    } catch (e) {
      _error = 'Failed to confirm label: $e';
      notifyListeners();
    }
  }

  Future<void> _loadLabels() async {
    try {
      final data = await _api.getPriceActionLabels(_symbol);
      final labels = (data['labels'] as List? ?? [])
          .map((l) => PriceActionLabel.fromJson(l as Map<String, dynamic>))
          .toList();
      if (_result != null) {
        _result = PriceActionResult(
          labels: labels,
          zoneStats: _result!.zoneStats,
          vwap: _result!.vwap,
          atr: _result!.atr,
          summary: _result!.summary,
        );
      }
      notifyListeners();
    } catch (_) {}
  }
}
