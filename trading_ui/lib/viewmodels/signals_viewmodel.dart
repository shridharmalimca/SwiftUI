import 'package:flutter/material.dart';
import '../models/trading_models.dart';
import '../services/api_service.dart';

class SignalsViewModel extends ChangeNotifier {
  final ApiService _api;

  List<PriceActionLabel> _labels = [];
  bool _loading = false;
  String _error = '';
  String _filterType = '';
  bool _confirmedOnly = false;

  // Stats
  int _total = 0;
  int _confirmed = 0;
  int _correct = 0;
  int _incorrect = 0;

  // Date-based analyse
  String _symbol = 'NIFTY';
  String _exchange = 'NFO';
  int _interval = 15;
  DateTime? _selectedDate;
  bool _analysing = false;
  String _analyseMsg = '';

  List<PriceActionLabel> get labels => _labels;
  bool get loading => _loading;
  String get error => _error;
  String get filterType => _filterType;
  bool get confirmedOnly => _confirmedOnly;
  int get total => _total;
  int get confirmed => _confirmed;
  int get correct => _correct;
  int get incorrect => _incorrect;
  double get accuracy => _confirmed > 0 ? _correct / _confirmed * 100 : 0;

  String get symbol => _symbol;
  String get exchange => _exchange;
  int get interval => _interval;
  DateTime? get selectedDate => _selectedDate;
  bool get analysing => _analysing;
  String get analyseMsg => _analyseMsg;

  SignalsViewModel(this._api);

  void setSymbol(String v) { _symbol = v.toUpperCase(); notifyListeners(); }
  void setExchange(String v) { _exchange = v; notifyListeners(); }
  void setInterval(int v) { _interval = v; notifyListeners(); }
  void setSelectedDate(DateTime? d) { _selectedDate = d; notifyListeners(); }

  void setFilter(String type) {
    _filterType = type;
    notifyListeners();
    loadLabels();
  }

  void setConfirmedOnly(bool v) {
    _confirmedOnly = v;
    notifyListeners();
    loadLabels();
  }

  /// Fetch price action analysis for the selected date, generating new labels
  Future<void> analyseDate() async {
    if (_selectedDate == null) {
      _error = 'Please select a date first';
      notifyListeners();
      return;
    }
    _analysing = true;
    _analyseMsg = 'Analysing ${_symbol} for ${_fmtDate(_selectedDate!)}...';
    _error = '';
    notifyListeners();
    try {
      final fromDate = _fmtDate(_selectedDate!);
      final data = await _api.getPriceAction(_symbol,
          exchange: _exchange, interval: _interval, days: 1,
          fromDate: fromDate, toDate: fromDate);
      final labels = (data['labels'] as List?) ?? [];
      final summary = data['summary'] ?? '';
      _analyseMsg = '${labels.length} patterns found — $summary';
      // Reload labels from DB (newly saved labels will appear)
      await loadLabels();
    } catch (e) {
      _error = 'Analyse failed: $e';
      _analyseMsg = '';
    }
    _analysing = false;
    notifyListeners();
  }

  String _fmtDate(DateTime d) =>
      '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

  Future<void> loadLabels() async {
    _loading = true;
    _error = '';
    notifyListeners();
    try {
      final data = await _api.getAllLabels(
        symbol: _symbol,
        confirmedOnly: _confirmedOnly,
        labelType: _filterType,
      );
      final list = (data['labels'] as List?) ?? [];
      _labels = list.map((j) => PriceActionLabel.fromJson(j as Map<String, dynamic>)).toList();
      final stats = data['stats'] as Map<String, dynamic>? ?? {};
      _total = stats['total'] ?? 0;
      _confirmed = stats['confirmed'] ?? 0;
      _correct = stats['correct'] ?? 0;
      _incorrect = stats['incorrect'] ?? 0;
    } catch (e) {
      _error = e.toString();
    }
    _loading = false;
    notifyListeners();
  }

  Future<void> updateLabel(int labelId, {String? labelType, double? confidence,
      String? direction, String? description, bool? userCorrect, String? userNotes}) async {
    try {
      await _api.updateLabel(labelId,
          labelType: labelType, confidence: confidence, direction: direction,
          description: description, userCorrect: userCorrect, userNotes: userNotes);
      await loadLabels();
    } catch (e) {
      _error = 'Failed to update: $e';
      notifyListeners();
    }
  }

  Future<void> deleteLabel(int labelId) async {
    try {
      await _api.deleteLabel(labelId);
      await loadLabels();
    } catch (e) {
      _error = 'Failed to delete: $e';
      notifyListeners();
    }
  }

  Future<void> confirmLabel(int labelId, bool correct, {String notes = ''}) async {
    try {
      await _api.confirmLabel(labelId, correct, notes: notes);
      await loadLabels();
    } catch (e) {
      _error = 'Failed to confirm: $e';
      notifyListeners();
    }
  }
}
