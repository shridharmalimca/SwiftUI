import 'package:flutter/material.dart';
import '../models/trading_models.dart';
import '../services/api_service.dart';

class PriceActionViewModel extends ChangeNotifier {
  final ApiService _api;

  PriceActionResult? _result;
  bool _loading = false;
  String _error = '';
  String _symbol = 'NIFTY';
  DateTime? _fromDate;
  DateTime? _toDate;
  int _days = 5;

  PriceActionResult? get result => _result;
  bool get loading => _loading;
  String get error => _error;
  String get symbol => _symbol;
  DateTime? get fromDate => _fromDate;
  DateTime? get toDate => _toDate;
  int get days => _days;

  PriceActionViewModel(this._api);

  void setDateRange(DateTime? from, DateTime? to) {
    _fromDate = from;
    _toDate = to;
    notifyListeners();
  }

  void clearDateRange() {
    _fromDate = null;
    _toDate = null;
    notifyListeners();
  }

  void setDays(int d) {
    _days = d;
    _fromDate = null;
    _toDate = null;
    notifyListeners();
  }

  Future<void> analyse({String symbol = 'NIFTY', String exchange = 'NFO',
      int interval = 15}) async {
    _loading = true;
    _error = '';
    _symbol = symbol;
    notifyListeners();
    try {
      final fromStr = _fromDate != null
          ? '${_fromDate!.year}-${_fromDate!.month.toString().padLeft(2, '0')}-${_fromDate!.day.toString().padLeft(2, '0')}'
          : null;
      final toStr = _toDate != null
          ? '${_toDate!.year}-${_toDate!.month.toString().padLeft(2, '0')}-${_toDate!.day.toString().padLeft(2, '0')}'
          : null;
      final data = await _api.getPriceAction(symbol,
          exchange: exchange, interval: interval, days: _days,
          fromDate: fromStr, toDate: toStr);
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
          candles: _result!.candles,
        );
      }
      notifyListeners();
    } catch (_) {}
  }
}
