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

  // Stepper state
  bool   _stepperActive = false;
  int    _stepIndex     = -1;
  List<Map<String, dynamic>> _stepCandles = [];  // raw candles with CE/PE prices
  List<Map<String, dynamic>> _stepTrades  = [];  // simulated trades
  int    _stepLotSize   = 1;
  String _stepCeSymbol  = '';
  String _stepPeSymbol  = '';
  int    _stepStrikeCe  = 0;
  int    _stepStrikePe  = 0;
  String _stepExpiry    = '';
  double _stepTotalPnl  = 0;
  double _stepMargin    = 0;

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

  // Stepper getters
  bool   get stepperActive => _stepperActive;
  int    get stepIndex     => _stepIndex;
  int    get stepTotal     => _stepCandles.length;
  List<Map<String, dynamic>> get stepTrades => _stepTrades;
  double get stepTotalPnl  => _stepTotalPnl;
  String get stepCeSymbol  => _stepCeSymbol;
  String get stepPeSymbol  => _stepPeSymbol;
  int    get stepStrikeCe  => _stepStrikeCe;
  int    get stepStrikePe  => _stepStrikePe;
  String get stepExpiry    => _stepExpiry;
  double get stepMargin    => _stepMargin;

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
      _statusMsg = 'Loaded ${_candles.length} candles ($dateLabel)';
    } catch (e) {
      _statusMsg = 'Error: $e';
    }
    _loading = false;
    notifyListeners();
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

  // ── Step-through Trading ─────────────────────────────────────────────────

  Future<void> startStepper({
    required String expiry,
    required int strikeCe,
    required int strikePe,
    int lots = 1,
    double tpPct = 50,
    double slPct = 30,
    int otmLevel = 3,
  }) async {
    _loading = true;
    _statusMsg = 'Loading option prices...';
    notifyListeners();
    try {
      final dateStr = _selectedDate != null
          ? '${_selectedDate!.year}-${_selectedDate!.month.toString().padLeft(2, '0')}-${_selectedDate!.day.toString().padLeft(2, '0')}'
          : null;
      final data = await _api.getStepTrades(
        symbol: _symbol,
        expiry: expiry,
        strikeCe: strikeCe,
        strikePe: strikePe,
        exchange: _exchange,
        interval: _interval,
        date: dateStr,
        lots: lots,
        tpPct: tpPct,
        slPct: slPct,
        otmLevel: otmLevel,
      );
      _stepCandles = List<Map<String, dynamic>>.from(data['candles'] ?? []);
      _stepLotSize = (data['lot_size'] ?? 1) as int;
      _stepCeSymbol = data['ce_symbol'] ?? '';
      _stepPeSymbol = data['pe_symbol'] ?? '';
      _stepStrikeCe = (data['strike_ce'] ?? 0) as int;
      _stepStrikePe = (data['strike_pe'] ?? 0) as int;
      _stepExpiry = data['expiry'] ?? '';
      _stepTrades = [];
      _stepTotalPnl = 0;
      _stepMargin = 0;
      _stepIndex = -1;
      _stepperActive = true;
      _statusMsg = 'Stepper ready — ${_stepCandles.length} candles. Press Next to begin.';
    } catch (e) {
      _statusMsg = 'Error loading step data: $e';
    }
    _loading = false;
    notifyListeners();
  }

  void stepNext({required double tpPct, required double slPct, required int lots}) {
    if (!_stepperActive || _stepIndex >= _stepCandles.length - 1) return;
    _stepIndex++;

    // Update P&L on open trades
    final sc = _stepCandles[_stepIndex];
    for (final t in _stepTrades) {
      if (t['status'] != 'OPEN') continue;
      final isCall = t['option_type'] == 'CE';
      final isProxy = (t['symbol'] as String).contains('proxy');
      double curPrice, hi, lo;
      if (isProxy) {
        // Use underlying prices as proxy
        curPrice = (sc['close'] as num?)?.toDouble() ?? 0.0;
        hi = (sc['high'] as num?)?.toDouble() ?? 0.0;
        lo = (sc['low'] as num?)?.toDouble() ?? 0.0;
      } else {
        curPrice = (isCall ? (sc['ce_close'] as num?) : (sc['pe_close'] as num?))?.toDouble() ?? 0.0;
        hi = (isCall ? (sc['ce_high'] as num?) : (sc['pe_high'] as num?))?.toDouble() ?? 0.0;
        lo = (isCall ? (sc['ce_low'] as num?) : (sc['pe_low'] as num?))?.toDouble() ?? 0.0;
      }
      final entry = (t['entry_price'] as num).toDouble();
      final tp = (t['tp_price'] as num).toDouble();
      final sl = (t['sl_price'] as num).toDouble();

      // SL hit (option price went above SL for sell)
      if (hi >= sl) {
        t['exit_price'] = sl;
        t['current_price'] = sl;
        t['pnl'] = ((entry - sl) * 100).round() / 100.0;
        t['pnl_total'] = ((entry - sl) * (t['qty'] as int) * 100).round() / 100.0;
        t['status'] = 'CLOSED';
        t['exit_time'] = sc['time'];
        t['exit_reason'] = 'SL';
        continue;
      }
      // TP hit (option price went below TP for sell)
      if (lo <= tp) {
        t['exit_price'] = tp;
        t['current_price'] = tp;
        t['pnl'] = ((entry - tp) * 100).round() / 100.0;
        t['pnl_total'] = ((entry - tp) * (t['qty'] as int) * 100).round() / 100.0;
        t['status'] = 'CLOSED';
        t['exit_time'] = sc['time'];
        t['exit_reason'] = 'TP';
        continue;
      }
      t['current_price'] = curPrice;
      t['pnl'] = ((entry - curPrice) * 100).round() / 100.0;
      t['pnl_total'] = ((entry - curPrice) * (t['qty'] as int) * 100).round() / 100.0;
    }

    // Check trade action on the corresponding candle
    if (_stepIndex < _candles.length) {
      final candle = _candles[_stepIndex];
      final action = candle.tradeAction;
      final openTrade = _stepTrades.cast<Map<String, dynamic>?>().firstWhere(
        (t) => t!['status'] == 'OPEN', orElse: () => null);
      final openType = openTrade != null ? openTrade['option_type'] : null;

      // Determine if we should enter
      // SELL signal → Sell CE; BUY signal → Sell PE
      final wantType = action == 'SELL' ? 'CE' : (action == 'BUY' ? 'PE' : null);

      if (wantType != null && openType == wantType) {
        // Same direction already open — skip
      } else if (wantType != null) {
        // Close opposite trade if open
        if (openTrade != null && openType != wantType) {
          final isProxy = (openTrade['symbol'] as String).contains('proxy');
          final isCall = openType == 'CE';
          double exitPrice;
          if (isProxy) {
            exitPrice = (sc['close'] as num?)?.toDouble() ?? 0.0;
          } else {
            exitPrice = (isCall ? (sc['ce_open'] as num?) : (sc['pe_open'] as num?))?.toDouble() ?? 0.0;
            if (exitPrice == 0) exitPrice = (sc['close'] as num?)?.toDouble() ?? 0.0;
          }
          final entry = (openTrade['entry_price'] as num).toDouble();
          openTrade['exit_price'] = exitPrice;
          openTrade['current_price'] = exitPrice;
          openTrade['pnl'] = ((entry - exitPrice) * 100).round() / 100.0;
          openTrade['pnl_total'] = ((entry - exitPrice) * (openTrade['qty'] as int) * 100).round() / 100.0;
          openTrade['status'] = 'CLOSED';
          openTrade['exit_time'] = sc['time'];
          openTrade['exit_reason'] = 'REVERSAL';
        }

        // Open new trade
        if (wantType == 'CE') {
          final cePrice = (sc['ce_open'] as num?)?.toDouble() ?? 0.0;
          final entryPrice = cePrice > 0 ? cePrice : (sc['close'] as num?)?.toDouble() ?? 0.0;
          if (entryPrice > 0) {
            final qty = lots * _stepLotSize;
            final isCeAvail = cePrice > 0;
            _stepTrades.add({
              'option_type': 'CE',
              'symbol': isCeAvail ? _stepCeSymbol : '${_symbol}_CE(proxy)',
              'strike': _stepStrikeCe,
              'expiry': _stepExpiry,
              'entry_price': entryPrice,
              'current_price': entryPrice,
              'exit_price': null,
              'tp_price': (entryPrice * (1 - tpPct / 100) * 100).round() / 100.0,
              'sl_price': (entryPrice * (1 + slPct / 100) * 100).round() / 100.0,
              'qty': qty,
              'lots': lots,
              'pnl': 0.0,
              'pnl_total': 0.0,
              'status': 'OPEN',
              'entry_time': sc['time'],
              'exit_time': null,
              'exit_reason': null,
              'action': 'SELL $_stepStrikeCe CE${isCeAvail ? '' : '*'}',
              'margin': 0.0,
            });
            if (isCeAvail) _fetchMargin(_stepCeSymbol, qty, entryPrice);
            if (!isCeAvail) _statusMsg = 'Step ${_stepIndex + 1} — CE option data N/A, using underlying proxy';
          }
        } else {
          final pePrice = (sc['pe_open'] as num?)?.toDouble() ?? 0.0;
          final entryPrice = pePrice > 0 ? pePrice : (sc['close'] as num?)?.toDouble() ?? 0.0;
          if (entryPrice > 0) {
            final qty = lots * _stepLotSize;
            final isPeAvail = pePrice > 0;
            _stepTrades.add({
              'option_type': 'PE',
              'symbol': isPeAvail ? _stepPeSymbol : '${_symbol}_PE(proxy)',
              'strike': _stepStrikePe,
              'expiry': _stepExpiry,
              'entry_price': entryPrice,
              'current_price': entryPrice,
              'exit_price': null,
              'tp_price': (entryPrice * (1 - tpPct / 100) * 100).round() / 100.0,
              'sl_price': (entryPrice * (1 + slPct / 100) * 100).round() / 100.0,
              'qty': qty,
              'lots': lots,
              'pnl': 0.0,
              'pnl_total': 0.0,
              'status': 'OPEN',
              'entry_time': sc['time'],
              'exit_time': null,
              'exit_reason': null,
              'action': 'SELL $_stepStrikePe PE${isPeAvail ? '' : '*'}',
              'margin': 0.0,
            });
            if (isPeAvail) _fetchMargin(_stepPeSymbol, qty, entryPrice);
            if (!isPeAvail) _statusMsg = 'Step ${_stepIndex + 1} — PE option data N/A, using underlying proxy';
          }
        }
      }
    }

    // Compute total P&L
    _stepTotalPnl = 0;
    for (final t in _stepTrades) {
      _stepTotalPnl += (t['pnl_total'] as double?) ?? 0.0;
    }

    _statusMsg = 'Step ${_stepIndex + 1}/${_stepCandles.length}';
    notifyListeners();
  }

  Future<void> _fetchMargin(String tradingsymbol, int qty, double price) async {
    try {
      final data = await _api.getOrderMargin(
        tradingsymbol: tradingsymbol,
        quantity: qty,
        price: price,
      );
      _stepMargin = (data['total'] as num?)?.toDouble() ?? 0;
      // Update margin on last trade
      if (_stepTrades.isNotEmpty) {
        _stepTrades.last['margin'] = _stepMargin;
      }
      notifyListeners();
    } catch (_) {
      // Margin fetch is best-effort
    }
  }

  void resetStepper() {
    _stepperActive = false;
    _stepIndex = -1;
    _stepCandles = [];
    _stepTrades = [];
    _stepTotalPnl = 0;
    _statusMsg = 'Stepper reset';
    notifyListeners();
  }

  @override
  void dispose() {
    _cancelSubs();
    _ws.dispose();
    super.dispose();
  }
}
