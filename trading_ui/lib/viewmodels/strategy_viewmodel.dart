import 'dart:async';
import 'package:flutter/material.dart';
import '../models/trading_models.dart';
import '../services/api_service.dart';
import '../services/websocket_service.dart';

class StrategyViewModel extends ChangeNotifier {
  final ApiService       _api;
  final WebSocketService _ws;

  // Config
  String _symbol   = 'NIFTY';
  String _exchange = 'NFO';
  int    _interval = 15;
  DateTime? _selectedDate;

  // State
  List<CandleModel>    _candles      = [];
  LevelsModel?         _levels;
  double               _ltp          = 0;
  String               _ltpZone      = '';
  String               _statusMsg    = '';
  bool                 _loading      = false;
  bool                 _liveActive   = false;
  bool                 _analysing    = false;
  List<Map<String, dynamic>> _llmSignals = [];

  StreamSubscription?  _candleSub;
  StreamSubscription?  _ltpSub;
  StreamSubscription?  _levelsSub;
  StreamSubscription?  _errorSub;

  // Getters
  String            get symbol       => _symbol;
  String            get exchange     => _exchange;
  int               get interval     => _interval;
  DateTime?         get selectedDate => _selectedDate;
  List<CandleModel> get candles      => _candles;
  LevelsModel?      get levels       => _levels;
  double            get ltp          => _ltp;
  String            get ltpZone      => _ltpZone;
  String            get statusMsg    => _statusMsg;
  bool              get loading      => _loading;
  bool              get liveActive   => _liveActive;
  bool              get analysing    => _analysing;
  List<Map<String, dynamic>> get llmSignals => _llmSignals;

  StrategyViewModel(this._api, this._ws);

  // ── Config setters ────────────────────────────────────────────────────────

  void setSymbol(String v)   { _symbol   = v.toUpperCase(); notifyListeners(); }
  void setExchange(String v) { _exchange = v;               notifyListeners(); }
  void setInterval(int v)    { _interval = v;               notifyListeners(); }
  void setDate(DateTime? d)  { _selectedDate = d;           notifyListeners(); }
  void clearDate()           { _selectedDate = null;         notifyListeners(); }

  // ── Load historical candles ───────────────────────────────────────────────

  Future<void> loadCandles() async {
    _loading = true;
    _statusMsg = 'Loading candles...';
    _llmSignals = [];
    notifyListeners();
    try {
      final dateStr = _selectedDate != null
          ? '${_selectedDate!.year}-${_selectedDate!.month.toString().padLeft(2, '0')}-${_selectedDate!.day.toString().padLeft(2, '0')}'
          : null;
      final data = await _api.getCandles(_symbol, exchange: _exchange,
          interval: _interval, date: dateStr);
      _candles   = (data['candles'] as List)
          .map((c) => CandleModel.fromJson(c as Map<String, dynamic>))
          .toList();
      if (data['levels'] != null) {
        _levels = LevelsModel(
          symbol:  data['symbol'] ?? _symbol,
          expiry:  '',
          levels:  Map<String, double>.from(
              (data['levels'] as Map).map((k, v) => MapEntry(k.toString(), (v as num).toDouble()))),
          prevDay: {},
        );
      }
      final dateLabel = dateStr ?? 'today';
      _statusMsg = 'Loaded ${_candles.length} candles ($dateLabel) — tap AI Analyse for LLM signals';
    } catch (e) {
      _statusMsg = 'Error: $e';
    }
    _loading = false;
    notifyListeners();
  }

  // ── Batch LLM Analysis (single Ollama call) ───────────────────────────────

  Future<void> _analyseBatchLLM(String? dateStr) async {
    _analysing = true;
    _statusMsg = 'Analysing with AI (single batch call — this may take a few minutes)...';
    notifyListeners();
    try {
      final data = await _api.analyseBatchWithLLM(_symbol,
          exchange: _exchange, interval: _interval, date: dateStr);
      _llmSignals = (data['llm_signals'] as List)
          .map((s) => Map<String, dynamic>.from(s as Map))
          .toList();
      _mergeLLMSignals();
      final count = _llmSignals.length;
      final buyCount = _llmSignals.where((s) => s['signal'] == 'BUY').length;
      final sellCount = _llmSignals.where((s) => s['signal'] == 'SELL').length;
      _statusMsg = '🤖 AI: $count signal(s) — $buyCount BUY, $sellCount SELL (trained model + price action context)';
    } catch (e) {
      _statusMsg = 'AI Error: $e';
    }
    _analysing = false;
    notifyListeners();
  }

  void _mergeLLMSignals() {
    final llmMap = <int, Map<String, dynamic>>{};
    for (final sig in _llmSignals) {
      final idx = sig['candle_index'];
      if (idx is int && idx >= 0 && idx < _candles.length) {
        llmMap[idx] = sig;
      }
    }
    for (final entry in llmMap.entries) {
      final c = _candles[entry.key];
      final sig = entry.value;
      final conf = sig['confidence'] is num
          ? (sig['confidence'] * 100).toStringAsFixed(0)
          : '?';
      _candles[entry.key] = CandleModel(
        time: c.time,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
        volume: c.volume,
        zone: c.zone,
        signal: sig['signal'] ?? c.signal,
        strategy: sig['strategy'] ?? c.strategy,
        reason: '🤖 ${sig['reasoning'] ?? ''} (conf:$conf%)',
        trend: c.trend,
        signalId: c.signalId,
      );
    }
  }

  // ── LLM Analysis ──────────────────────────────────────────────────────────

  Future<void> analyseWithLLM({List<int>? candleIndices}) async {
    final dateStr = _selectedDate != null
        ? '${_selectedDate!.year}-${_selectedDate!.month.toString().padLeft(2, '0')}-${_selectedDate!.day.toString().padLeft(2, '0')}'
        : null;
    await _analyseBatchLLM(dateStr);
  }

  // ── Live WebSocket ────────────────────────────────────────────────────────

  void startLive() {
    _cancelSubs();
    _ws.connect(_symbol, exchange: _exchange, interval: _interval);
    _liveActive = true;
    _statusMsg  = 'Live feed active — waiting for candles...';
    notifyListeners();

    _levelsSub = _ws.levelsStream.listen((lv) {
      _levels = lv;
      _statusMsg = 'Connected: ${lv.symbol}';
      notifyListeners();
    });

    _candleSub = _ws.candleStream.listen((candle) {
      _candles.add(candle);
      notifyListeners();
    });

    _ltpSub = _ws.ltpStream.listen((data) {
      _ltp     = (data['ltp'] ?? 0).toDouble();
      _ltpZone = data['zone'] ?? '';
      notifyListeners();
    });

    _errorSub = _ws.errorStream.listen((err) {
      _statusMsg  = 'WS Error: $err';
      _liveActive = false;
      notifyListeners();
    });
  }

  void stopLive() {
    _ws.disconnect(shouldReconnect: false);
    _cancelSubs();
    _liveActive = false;
    _statusMsg  = 'Live feed stopped';
    notifyListeners();
  }

  // ── Signal Outcome Feedback ───────────────────────────────────────────────

  Future<void> recordOutcome(int signalId, String result) async {
    try {
      await _api.recordOutcome(signalId, result);
      _statusMsg = 'Outcome recorded: $result';
      notifyListeners();
    } catch (e) {
      _statusMsg = 'Error recording outcome: $e';
      notifyListeners();
    }
  }

  // ── Cleanup ───────────────────────────────────────────────────────────────

  void _cancelSubs() {
    _candleSub?.cancel();
    _ltpSub?.cancel();
    _levelsSub?.cancel();
    _errorSub?.cancel();
    _candleSub = _ltpSub = _levelsSub = _errorSub = null;
  }

  @override
  void dispose() {
    _cancelSubs();
    _ws.dispose();
    super.dispose();
  }
}
