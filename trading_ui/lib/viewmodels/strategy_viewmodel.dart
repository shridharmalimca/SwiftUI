import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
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
  int    _ema1     = 5;
  int    _ema2     = 15;
  DateTime? _selectedDate;

  // LTP throttle: max ~2 UI updates per second for tick data
  Timer?   _ltpThrottleTimer;
  bool     _ltpDirty = false;
  static const _ltpThrottleMs = 500; // 500ms = 2 updates/sec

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
  List<Map<String, dynamic>> _stepCandles = [];  // raw candles with options map
  List<Map<String, dynamic>> _stepTrades  = [];  // simulated trades
  int    _stepLotSize   = 1;
  Map<String, dynamic> _strikesInfo = {};  // "CE_25200" -> {tradingsymbol, lot_size}
  String _stepExpiry    = '';
  int    _stepOtmLevel  = 3;
  double _stepTotalPnl  = 0;
  double _stepMargin    = 0;
  double _liveTpPct     = 20;
  double _liveSlPct     = 12;   // tightened from 20% → 12%
  int    _liveLots      = 1;
  int    _liveLotSize   = 1;
  int    _liveMinScore  = 50;
  bool   _liveCloseOnOpp = false;
  bool   _liveKiteOrders = true;   // Live Kite (true=default) vs Paper (false)
  // Rule: candle index after which new entries are blocked (cooldown after SL)
  int    _slCooldownUntil = -1;

  // Session export state
  bool _sessionExporting = false;
  String _lastExportPath = '';

  StreamSubscription?  _candleSub;
  StreamSubscription?  _ltpSub;
  StreamSubscription?  _levelsSub;
  StreamSubscription?  _errorSub;

  // Lifecycle: pause UI updates when app is backgrounded
  bool _paused = false;
  bool get paused => _paused;
  void setPaused(bool v) {
    _paused = v;
    // When resuming, flush pending updates
    if (!v) {
      if (_ltpDirty) _flushLtpUpdate();
      notifyListeners(); // Catch any candle/level changes missed while paused
    }
  }

  // Getters
  String            get symbol       => _symbol;
  String            get exchange     => _exchange;
  int               get interval     => _interval;
  int               get ema1         => _ema1;
  int               get ema2         => _ema2;
  DateTime?         get selectedDate => _selectedDate;
  List<CandleModel> get candles      => _candles;
  LevelsModel?      get levels       => _levels;
  double            get ltp          => _ltp;
  String            get ltpZone      => _ltpZone;
  String            get statusMsg    => _statusMsg;
  bool              get loading      => _loading;
  bool              get liveActive   => _liveActive;

  // Stepper getters
  bool   get stepperActive    => _stepperActive;
  int    get stepIndex        => _stepIndex;
  int    get stepTotal        => _stepCandles.length;
  List<Map<String, dynamic>> get stepTrades => _stepTrades;
  double get stepTotalPnl     => _stepTotalPnl;
  String get stepExpiry       => _stepExpiry;
  double get stepMargin       => _stepMargin;
  int    get stepOtmLevel     => _stepOtmLevel;
  int    get liveLotSize      => _liveLotSize;
  bool   get liveKiteOrders   => _liveKiteOrders;
  bool   get sessionExporting  => _sessionExporting;

  // ── Live config hot-update (no restart needed) ─────────────────────────
  void updateLiveLots(int v)          { _liveLots = v;          notifyListeners(); }
  void updateLiveTpPct(double v)      { _liveTpPct = v;         notifyListeners(); }
  void updateLiveSlPct(double v)      { _liveSlPct = v;         notifyListeners(); }
  void updateLiveCloseOnOpp(bool v)   { _liveCloseOnOpp = v;    notifyListeners(); }
  void updateLiveKiteOrders(bool v)   { _liveKiteOrders = v;    notifyListeners(); }
  String get lastExportPath    => _lastExportPath;

  // Win rate stats (computed from trades)
  Map<String, dynamic> get tradeStats {
    final closed = _stepTrades.where((t) => t['status'] == 'CLOSED' && t['is_hedge'] != true).toList();
    final wins = closed.where((t) => ((t['pnl'] as num?)?.toDouble() ?? 0) > 0).length;
    final losses = closed.where((t) => ((t['pnl'] as num?)?.toDouble() ?? 0) < 0).length;
    final total = closed.length;
    final open = _stepTrades.where((t) => t['status'] == 'OPEN' && t['is_hedge'] != true).length;
    final winRate = total > 0 ? (wins * 100.0 / total) : 0.0;
    return {'wins': wins, 'losses': losses, 'total': total, 'open': open, 'winRate': winRate};
  }

  /// Current step's dynamic CE/PE strikes (from candle data)
  int get stepStrikeCe => _stepperActive && _stepIndex >= 0 && _stepIndex < _stepCandles.length
      ? ((_stepCandles[_stepIndex]['ce_strike'] as num?)?.toInt() ?? 0) : 0;
  int get stepStrikePe => _stepperActive && _stepIndex >= 0 && _stepIndex < _stepCandles.length
      ? ((_stepCandles[_stepIndex]['pe_strike'] as num?)?.toInt() ?? 0) : 0;

  StrategyViewModel(this._api, this._ws) {
    _loadTrades();
  }

  // ── Trade Persistence ──────────────────────────────────────────────────────

  static String get _todayKey {
    final now = DateTime.now();
    return 'trades_${now.year}-${now.month.toString().padLeft(2, '0')}-${now.day.toString().padLeft(2, '0')}';
  }

  Timer? _saveThrottleTimer;
  bool _saveDirty = false;

  Future<void> _saveTrades() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final json = jsonEncode(_stepTrades);
      await prefs.setString(_todayKey, json);
      _saveDirty = false;
    } catch (_) {}
  }

  /// Throttled save — queues a save at most every 5 seconds during live ticks
  void _saveTradesThrottled() {
    _saveDirty = true;
    _saveThrottleTimer ??= Timer(const Duration(seconds: 5), () {
      _saveThrottleTimer = null;
      if (_saveDirty) _saveTrades();
    });
  }

  Future<void> _loadTrades() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final json = prefs.getString(_todayKey);
      if (json != null && json.isNotEmpty) {
        final List<dynamic> decoded = jsonDecode(json);
        _stepTrades = decoded.map((e) => Map<String, dynamic>.from(e)).toList();
        _stepTotalPnl = 0;
        for (final t in _stepTrades) {
          _stepTotalPnl += (t['pnl_total'] as num?)?.toDouble() ?? 0.0;
        }
        _statusMsg = 'Restored ${_stepTrades.length} trades from today';
        notifyListeners();
      }
    } catch (_) {}
  }

  Future<void> clearAllTrades() async {
    _stepTrades.clear();
    _stepTotalPnl = 0;
    _stepMargin = 0;
    await _saveTrades();
    _statusMsg = 'All trades cleared';
    notifyListeners();
  }

  // ── Config setters ────────────────────────────────────────────────────────

  void setSymbol(String v)   { _symbol   = v.toUpperCase(); notifyListeners(); }
  void setExchange(String v) { _exchange = v;               notifyListeners(); }
  void setInterval(int v)    { _interval = v;               notifyListeners(); }
  void setEma1(int v)        { _ema1 = v; notifyListeners(); _reloadForEmaChange(); }
  void setEma2(int v)        { _ema2 = v; notifyListeners(); _reloadForEmaChange(); }
  void setDate(DateTime? d)  { _selectedDate = d;           notifyListeners(); }
  void clearDate()           { _selectedDate = null;         notifyListeners(); }

  void _reloadForEmaChange() {
    if (_liveActive) {
      // Reconnect WS with new EMA periods
      _ws.disconnect();
      _ws.connect(_symbol, exchange: _exchange, interval: _interval, ema1: _ema1, ema2: _ema2);
    } else if (_candles.isNotEmpty) {
      loadCandles();
    }
  }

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
          interval: _interval, date: dateStr, ema1: _ema1, ema2: _ema2);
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

  bool _liveTicksStarted = false; // true after first LTP event (live ticks flowing)
  CandleModel? _liveCurrentCandle;  // forming candle
  Map<String, dynamic>? _pendingLiveCandle; // raw JSON, parsed on UI flush only
  CandleModel? get liveCurrentCandle => _liveCurrentCandle;

  // Live option strike tracking
  Map<String, dynamic> _liveStrikeInfo = {};

  int get liveCeStrike => (_liveStrikeInfo['ce_strike'] as num?)?.toInt() ?? 0;
  int get livePeStrike => (_liveStrikeInfo['pe_strike'] as num?)?.toInt() ?? 0;
  double get liveCeLtp => (_liveStrikeInfo['ce_ltp'] as num?)?.toDouble() ?? 0;
  double get livePeLtp => (_liveStrikeInfo['pe_ltp'] as num?)?.toDouble() ?? 0;
  String get liveExpiry => _liveStrikeInfo['expiry']?.toString() ?? '';

  void startLive({double tpPct = 20, double slPct = 20, int lots = 1, int minScore = 50, bool closeOnOpposite = false}) {
    _liveTpPct = tpPct;
    _liveSlPct = slPct;
    _liveLots = lots;
    _liveMinScore = minScore;
    _liveCloseOnOpp = closeOnOpposite;
    _cancelSubs();
    _candles.clear();
    _liveTicksStarted = false;
    _ws.connect(_symbol, exchange: _exchange, interval: _interval, ema1: _ema1, ema2: _ema2);
    _liveActive = true;
    _liveCurrentCandle = null;
    _statusMsg  = 'Live feed active — loading candles...';
    notifyListeners();

    _levelsSub = _ws.levelsStream.listen((lv) {
      _levels = lv;
      _liveLotSize = lv.lotSize > 0 ? lv.lotSize : 1;
      // Populate strike info from WS init event (no HTTP calls needed)
      _liveStrikeInfo = {
        'ce_strike': lv.ceStrike,
        'pe_strike': lv.peStrike,
        'ce_symbol': lv.ceSymbol,
        'pe_symbol': lv.peSymbol,
        'ce_token': lv.ceToken,
        'pe_token': lv.peToken,
        'ce_ltp': lv.ceLtp,
        'pe_ltp': lv.peLtp,
        'hedge_ce': lv.hedgeCe,
        'hedge_pe': lv.hedgePe,
      };
      _statusMsg = 'Connected: ${lv.symbol}';
      notifyListeners();
    });

    _candleSub = _ws.candleStream.listen((candle) {
      _candles.add(candle);
      _liveCurrentCandle = null;
      _statusMsg = 'Live: ${_candles.length} candles';
      // Place trade using real-time WS option prices (no HTTP call needed)
      if (_liveActive && _levels != null) {
        _onLiveCandleClose(candle);
      }
      if (!_paused) notifyListeners();
    });

    _ltpSub = _ws.ltpStream.listen((data) {
      _liveTicksStarted = true;
      _ltp     = (data['ltp'] as num?)?.toDouble() ?? 0;
      _ltpZone = data['zone'] ?? '';
      // Real-time option LTPs from WS (streamed on every tick)
      final wsCeLtp = (data['ce_ltp'] as num?)?.toDouble() ?? 0;
      final wsPeLtp = (data['pe_ltp'] as num?)?.toDouble() ?? 0;
      if (wsCeLtp > 0) _liveStrikeInfo['ce_ltp'] = wsCeLtp;
      if (wsPeLtp > 0) _liveStrikeInfo['pe_ltp'] = wsPeLtp;
      _updateLiveTradePnl();
      // Stash raw current_candle JSON, parse only on UI flush (avoid per-tick parsing)
      final cc = data['current_candle'];
      if (cc != null && cc is Map) {
        _pendingLiveCandle = Map<String, dynamic>.from(cc);
      }
      // Throttled UI update: batch tick data, flush max 2x/sec
      _ltpDirty = true;
      _ltpThrottleTimer ??= Timer(
        const Duration(milliseconds: _ltpThrottleMs),
        _flushLtpUpdate,
      );
    });

    _errorSub = _ws.errorStream.listen((err) {
      _statusMsg  = 'WS Error: $err';
      _liveActive = false;
      notifyListeners();
    });
  }

  /// Auto-place trade when a live candle closes with BUY/SELL trade_action
  void _onLiveCandleClose(CandleModel candle) {
    // Only place trades on candles from live ticks, not historical batch
    if (!_liveTicksStarted) return;

    // ── Derive trade direction from fib_signal column ──────────────────
    final fib = candle.fibSignal;
    debugPrint('[FIB TRADE] candle=${candle.time} fib="$fib"');
    if (fib.isEmpty) return;

    final isBuy  = fib.contains('Buy') && !fib.contains('Sell');
    final isSell = fib.contains('Sell') && !fib.contains('Buy');
    if (!isBuy && !isSell) {
      debugPrint('[FIB TRADE] skip: neither Buy nor Sell');
      return;
    }

    final isContinue = fib.contains('Continue');
    final isFlip     = fib.contains('Flip');
    final wantType = isSell ? 'CE' : 'PE';
    final oppositeType = wantType == 'CE' ? 'PE' : 'CE';
    debugPrint('[FIB TRADE] direction=$wantType isContinue=$isContinue isFlip=$isFlip');

    // Close opposite trades on new signal or Flip (only if enabled)
    if (_liveCloseOnOpp) {
      for (final t in _stepTrades) {
        if (t['status'] == 'OPEN' && t['option_type'] == oppositeType && t['is_hedge'] != true) {
          final entry = (t['entry_price'] as num).toDouble();
          final cur = (t['current_price'] as num).toDouble();
          t['exit_price'] = cur;
          t['pnl'] = cur > 0 ? (((entry - cur) / entry * 100 * 100).round() / 100.0) : 0.0;
          t['pnl_total'] = ((entry - cur) * (t['qty'] as int) * 100).round() / 100.0;
          t['status'] = 'CLOSED';
          t['exit_time'] = candle.time;
          t['exit_reason'] = isFlip ? 'S/R FLIP' : 'OPP SIGNAL';
          if (_liveKiteOrders) _exitLiveKiteOrder(t, t['exit_reason']);
        }
      }
    }

    // Only place new trades on actual Buy/Sell (not Continue)
    if (isContinue) {
      debugPrint('[FIB TRADE] skip: Continue signal');
      return;
    }

    // Anti-pyramid: skip if same type non-hedge trade already open
    final hasSameOpen = _stepTrades.any(
      (t) => t['option_type'] == wantType &&
             t['is_hedge'] != true &&
             (t['status'] == 'OPEN' || t['exit_time'] == candle.time));
    if (hasSameOpen) {
      debugPrint('[FIB TRADE] skip: anti-pyramid ($wantType already open)');
      return;
    }

    // Use real option price from live strikes API
    final strike = wantType == 'CE' ? liveCeStrike : livePeStrike;
    final entryPrice = wantType == 'CE' ? liveCeLtp : livePeLtp;
    if (entryPrice <= 0 || strike <= 0) {
      debugPrint('[FIB TRADE] skip: no price/strike (strike=$strike ltp=$entryPrice)');
      return;
    }

    _stepTrades.add({
      'option_type': wantType,
      'symbol': wantType == 'CE'
          ? (_liveStrikeInfo['ce_symbol'] ?? '${_symbol}_${strike}CE')
          : (_liveStrikeInfo['pe_symbol'] ?? '${_symbol}_${strike}PE'),
      'strike': strike,
      'expiry': liveExpiry,
      'entry_price': entryPrice,
      'current_price': entryPrice,
      'exit_price': null,
      'tp_price': (entryPrice * (1 - _liveTpPct / 100) * 100).round() / 100.0,
      'sl_price': (entryPrice * (1 + _liveSlPct / 100) * 100).round() / 100.0,
      'qty': _liveLots * _liveLotSize,
      'lots': _liveLots,
      'pnl': 0.0,
      'pnl_total': 0.0,
      'max_profit_pct': 0.0,
      'sl_trailing': false,
      'status': 'OPEN',
      'entry_time': candle.time,
      'exit_time': null,
      'exit_reason': null,
      'action': 'SELL $strike $wantType (${isContinue ? "Continue" : "Fresh"})',
      'margin': 0.0,
      'order_id': '',
      'sl_order_id': '',
    });
    final sellTrade = _stepTrades.last;
    _statusMsg = 'Fib ${isContinue ? "Continue" : "Signal"}: SELL $strike $wantType @ ₹${entryPrice.toStringAsFixed(1)}';

    // Fetch margin for the SELL trade
    final sellSym = wantType == 'CE'
        ? (_liveStrikeInfo['ce_symbol'] ?? '')
        : (_liveStrikeInfo['pe_symbol'] ?? '');
    final sellQty = _liveLots * _liveLotSize;
    if (sellSym.isNotEmpty) {
      _fetchMargin(sellSym, sellQty, entryPrice);
    }

    // Send SELL + SL-M to Kite if live mode
    if (_liveKiteOrders && sellSym.isNotEmpty) {
      _placeLiveKiteOrder(sellTrade, sellSym, sellQty);
    }

    // Place hedge BUY trade (far OTM for margin benefit, no TP/SL)
    // Skip if a hedge of the same option type is already open
    final hasHedge = _stepTrades.any(
      (t) => t['is_hedge'] == true && t['option_type'] == wantType && t['status'] == 'OPEN');
    final hedgeInfo = wantType == 'CE'
        ? _liveStrikeInfo['hedge_ce'] as Map<String, dynamic>?
        : _liveStrikeInfo['hedge_pe'] as Map<String, dynamic>?;
    if (hedgeInfo != null && !hasHedge) {
      final hedgeStrike = (hedgeInfo['strike'] as num?)?.toInt() ?? 0;
      final hedgeLtp = (hedgeInfo['ltp'] as num?)?.toDouble() ?? 0;
      final hedgeSym = hedgeInfo['symbol'] ?? '';
      if (hedgeStrike > 0 && hedgeLtp > 0) {
        _stepTrades.add({
          'option_type': wantType,
          'symbol': hedgeSym,
          'strike': hedgeStrike,
          'expiry': liveExpiry,
          'entry_price': hedgeLtp,
          'current_price': hedgeLtp,
          'exit_price': null,
          'tp_price': 0.0,
          'sl_price': 0.0,
          'qty': _liveLots * _liveLotSize,
          'lots': _liveLots,
          'pnl': 0.0,
          'pnl_total': 0.0,
          'max_profit_pct': 0.0,
          'sl_trailing': false,
          'status': 'OPEN',
          'entry_time': candle.time,
          'exit_time': null,
          'exit_reason': null,
          'action': 'BUY $hedgeStrike $wantType (HEDGE)',
          'margin': 0.0,
          'is_hedge': true,
          'order_id': '',
          'sl_order_id': '',
        });
        _statusMsg += ' + HEDGE BUY $hedgeStrike @ ₹${hedgeLtp.toStringAsFixed(1)}';
        // Send hedge BUY to Kite if live mode
        if (_liveKiteOrders && hedgeSym.isNotEmpty) {
          _placeHedgeKiteOrder(_stepTrades.last, hedgeSym, _liveLots * _liveLotSize);
        }
      }
    }

    _saveTrades();
  }

  // ── Kite Live Order Helpers ─────────────────────────────────────────────

  Future<void> _placeLiveKiteOrder(Map<String, dynamic> trade, String symbol, int qty) async {
    try {
      final slPrice = (trade['sl_price'] as num?)?.toDouble() ?? 0;
      debugPrint('[KITE] Placing SELL $symbol qty=$qty sl=$slPrice');
      final resp = await _api.placeLiveOrder(
        symbol: symbol,
        transactionType: 'SELL',
        qty: qty,
        slPrice: slPrice,
      );
      trade['order_id'] = resp['order_id'] ?? '';
      trade['sl_order_id'] = resp['sl_order_id'] ?? '';
      debugPrint('[KITE] SELL placed: order=${trade['order_id']} sl_order=${trade['sl_order_id']}');
      _statusMsg += ' [KITE OK]';
      notifyListeners();
    } catch (e) {
      debugPrint('[KITE] SELL failed: $e');
      _statusMsg += ' [KITE FAIL: $e]';
      notifyListeners();
    }
  }

  Future<void> _placeHedgeKiteOrder(Map<String, dynamic> trade, String symbol, int qty) async {
    try {
      debugPrint('[KITE] Placing BUY hedge $symbol qty=$qty');
      final resp = await _api.placeLiveOrder(
        symbol: symbol,
        transactionType: 'BUY',
        qty: qty,
      );
      trade['order_id'] = resp['order_id'] ?? '';
      debugPrint('[KITE] HEDGE placed: order=${trade['order_id']}');
    } catch (e) {
      debugPrint('[KITE] HEDGE failed: $e');
      _statusMsg += ' [HEDGE FAIL: $e]';
      notifyListeners();
    }
  }

  Future<void> _exitLiveKiteOrder(Map<String, dynamic> trade, String exitReason) async {
    final symbol = trade['symbol'] as String? ?? '';
    final qty = (trade['qty'] as num?)?.toInt() ?? 0;
    final slOrderId = trade['sl_order_id'] as String? ?? '';
    if (symbol.isEmpty || qty <= 0) return;
    try {
      debugPrint('[KITE] Exiting $symbol qty=$qty sl_order=$slOrderId reason=$exitReason');
      final resp = await _api.exitLiveOrder(
        symbol: symbol,
        qty: qty,
        slOrderId: slOrderId,
        exitReason: exitReason,
      );
      trade['sl_order_id'] = '';  // Cleared after cancel
      debugPrint('[KITE] EXIT done: ${resp['exit_order_id']} sl_cancelled=${resp['sl_cancelled']}');
      _statusMsg = 'KITE EXIT: $symbol ($exitReason)';
      notifyListeners();
    } catch (e) {
      debugPrint('[KITE] EXIT failed: $e');
      _statusMsg = 'KITE EXIT FAIL: $e';
      notifyListeners();
    }
  }

  /// Update P&L for open live trades using real option prices
  void _updateLiveTradePnl() {
    for (final t in _stepTrades) {
      if (t['status'] != 'OPEN') continue;
      final entry = (t['entry_price'] as num?)?.toDouble() ?? 0;
      if (entry <= 0) continue;
      final optType = t['option_type'];
      final isHedge = t['is_hedge'] == true;

      // Update price if the trade's strike matches the current live strike
      final tradeStrike = (t['strike'] as num?)?.toInt() ?? 0;
      final liveStrike = optType == 'CE' ? liveCeStrike : livePeStrike;
      final currentOptPrice = optType == 'CE' ? liveCeLtp : livePeLtp;

      if (tradeStrike == liveStrike && currentOptPrice > 0) {
        t['current_price'] = currentOptPrice;
      }
      // Hedge trades at different strikes won't get price updates from WS
      // (the WS only streams the selling strike). current_price stays at entry.

      final curPrice = (t['current_price'] as num?)?.toDouble() ?? entry;
      final qty = (t['qty'] as num?)?.toInt() ?? 1;

      if (isHedge) {
        // BUY trade P&L: (current - entry) * qty
        final pnlPct = ((curPrice - entry) / entry) * 100;
        t['pnl'] = pnlPct;
        t['pnl_total'] = ((curPrice - entry) * qty * 100).round() / 100.0;
        // No TP/SL for hedge trades — stays until day end
      } else {
        // SELL trade P&L: (entry - current) * qty
        final pnlPct = ((entry - curPrice) / entry) * 100;
        t['pnl'] = pnlPct;
        t['pnl_total'] = ((entry - curPrice) * qty * 100).round() / 100.0;
        final maxProfit = (t['max_profit_pct'] as num?)?.toDouble() ?? 0;
        if (pnlPct > maxProfit) t['max_profit_pct'] = pnlPct;
        // Trailing SL: at 7% profit, lock 1.5% (covers charges), then trail 5.5% below peak
        if (pnlPct >= 7.0) {
          final trailPct = pnlPct - 5.5;
          if (trailPct > 0) {
            final trailSl = entry * (1 - trailPct / 100);
            final currentSl = (t['sl_price'] as num?)?.toDouble() ?? double.infinity;
            if (trailSl < currentSl) {
              t['sl_price'] = trailSl;
              t['sl_trailing'] = true;
            }
          }
        }
        final tpPrice = (t['tp_price'] as num?)?.toDouble() ?? 0;
        final slPrice = (t['sl_price'] as num?)?.toDouble() ?? double.infinity;
        if (tpPrice > 0 && curPrice <= tpPrice) {
          t['status'] = 'CLOSED';
          t['exit_price'] = curPrice;
          t['exit_reason'] = 'TP HIT +${pnlPct.toStringAsFixed(1)}%';
          if (_liveKiteOrders) _exitLiveKiteOrder(t, t['exit_reason']);
        } else if (curPrice >= slPrice) {
          t['status'] = 'CLOSED';
          t['exit_price'] = curPrice;
          t['exit_reason'] = '${t['sl_trailing'] == true ? 'TRAIL SL' : 'SL HIT'} ${pnlPct.toStringAsFixed(1)}%';
          if (_liveKiteOrders) _exitLiveKiteOrder(t, t['exit_reason']);
        }
      }
    }
    // Recalculate total P&L across all trades
    _stepTotalPnl = 0;
    for (final t in _stepTrades) {
      _stepTotalPnl += (t['pnl_total'] as num?)?.toDouble() ?? 0.0;
    }
    _saveTradesThrottled();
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

  void _flushLtpUpdate() {
    _ltpThrottleTimer = null;
    if (_ltpDirty && !_paused) {
      _ltpDirty = false;
      // Parse pending live candle only on UI flush (not every tick)
      if (_pendingLiveCandle != null) {
        _liveCurrentCandle = CandleModel.fromJson(_pendingLiveCandle!);
        _pendingLiveCandle = null;
      }
      notifyListeners();
    }
  }

  void _cancelSubs() {
    _candleSub?.cancel();
    _ltpSub?.cancel();
    _levelsSub?.cancel();
    _errorSub?.cancel();
    _candleSub = _ltpSub = _levelsSub = _errorSub = null;
    _ltpThrottleTimer?.cancel();
    _ltpThrottleTimer = null;
    // Flush any pending trade save
    _saveThrottleTimer?.cancel();
    _saveThrottleTimer = null;
    if (_saveDirty) _saveTrades();
  }

  // ── Step-through Trading ─────────────────────────────────────────────────

  Future<void> startStepper({
    required String expiry,
    required int strikeCe,
    required int strikePe,
    int lots = 1,
    double tpPct = 20,
    double slPct = 20,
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
      _strikesInfo = Map<String, dynamic>.from(data['strikes_info'] ?? {});
      _stepExpiry = data['expiry'] ?? '';
      _stepOtmLevel = otmLevel;
      _stepTrades = [];
      _stepTotalPnl = 0;
      _stepMargin = 0;
      _stepIndex = -1;
      _slCooldownUntil = -1;
      _stepperActive = true;
      _statusMsg = 'Stepper ready — ${_stepCandles.length} candles. Press Next to begin.';
    } catch (e) {
      _statusMsg = 'Error loading step data: $e';
    }
    _loading = false;
    notifyListeners();
  }

  Future<String> exportSession() async {
    if (_stepCandles.isEmpty) return '';
    _sessionExporting = true;
    notifyListeners();
    try {
      final stats = tradeStats;
      final dateStr = _selectedDate != null
          ? '${_selectedDate!.year}-${_selectedDate!.month.toString().padLeft(2, '0')}-${_selectedDate!.day.toString().padLeft(2, '0')}'
          : DateTime.now().toIso8601String().substring(0, 10);

      // Build enriched candle list — merge from CandleModel (has score/zone/trend)
      final candlesList = _stepCandles.asMap().entries.map((e) {
        final i = e.key;
        final c = e.value;
        // Prefer enriched data from _candles (CandleModel) when available
        CandleModel? cm;
        if (i < _candles.length && _candles[i].time == c['time']) {
          cm = _candles[i];
        } else {
          final idx = _candles.indexWhere((m) => m.time == c['time']);
          if (idx >= 0) cm = _candles[idx];
        }
        final scoreBd = cm?.scoreBd ?? {};
        return {
          'time'            : c['time'],
          'open'            : c['open'],
          'high'            : c['high'],
          'low'             : c['low'],
          'close'           : c['close'],
          'volume'          : c['volume'],
          'score'           : cm?.scoreBd.values.fold(0, (a, b) => a + b.abs()) ?? 0,
          'score_breakdown' : scoreBd,
          'zone'            : cm?.zone ?? c['zone'],
          'trend'           : cm?.trend ?? c['trend'],
          'vol_signal'      : cm?.volSignal ?? c['vol_signal'],
          'oi_signal'       : cm?.oiSignal ?? c['oi_signal'],
          'level_signal'    : cm?.levelSignal ?? c['level_signal'],
          'vwap'            : c['vwap'],
          'vwap_signal'     : cm?.vwapSignal ?? c['vwap_signal'] ?? '',
          'ema_signal'      : cm?.emaSignal ?? c['ema_signal'] ?? '',
          'ce_strike'       : c['ce_strike'],
          'pe_strike'       : c['pe_strike'],
        };
      }).toList();

      // Build trade list with extra fields
      final tradesList = _stepTrades.map((t) {
        final entryTime = t['open_time'] ?? t['entry_time'] ?? '';
        final candleIdx = _stepCandles.indexWhere((c) => c['time'] == entryTime);
        final candle    = candleIdx >= 0 ? _stepCandles[candleIdx] : <String, dynamic>{};
        // Use enriched CandleModel for entry candle snapshot
        CandleModel? entryCm;
        if (candleIdx >= 0 && candleIdx < _candles.length && _candles[candleIdx].time == entryTime) {
          entryCm = _candles[candleIdx];
        } else {
          final idx = _candles.indexWhere((m) => m.time == entryTime);
          if (idx >= 0) entryCm = _candles[idx];
        }
        return {
          'option_type'  : t['option_type'],
          'strike'       : t['strike'],
          'entry_price'  : t['entry_price'],
          'exit_price'   : t['exit_price'],
          'tp_price'     : t['tp_price'],
          'sl_price'     : t['sl_price'],
          'pnl'          : t['pnl'],
          'pnl_total'    : t['pnl_total'],
          'status'       : t['status'],
          'exit_reason'  : t['exit_reason'],
          'entry_time'   : entryTime,
          'exit_time'    : t['exit_time'],
          'lots'         : t['lots'],
          'is_hedge'     : t['is_hedge'],
          'candle_index' : candleIdx,
          // snapshot of candle at entry for root-cause analysis (enriched)
          'entry_candle' : {
            'score'          : entryCm?.scoreBd.values.fold(0, (a, b) => a + b.abs()) ?? candle['score'],
            'zone'           : entryCm?.zone ?? candle['zone'],
            'trend'          : entryCm?.trend ?? candle['trend'],
            'vol_signal'     : entryCm?.volSignal ?? candle['vol_signal'],
            'oi_signal'      : entryCm?.oiSignal ?? candle['oi_signal'],
            'score_breakdown': entryCm?.scoreBd ?? {},
          },
        };
      }).toList();

      final payload = {
        'meta': {
          'symbol'  : _symbol,
          'exchange': _exchange,
          'interval': _interval,
          'date'    : dateStr,
          'exported': DateTime.now().toIso8601String(),
        },
        'stats': {
          'total_candles': _stepCandles.length,
          'total_trades' : stats['total'],
          'wins'         : stats['wins'],
          'losses'       : stats['losses'],
          'win_rate_pct' : (stats['winRate'] as double).toStringAsFixed(1),
          'total_pnl'    : _stepTotalPnl,
          'open_trades'  : stats['open'],
        },
        'candles': candlesList,
        'trades' : tradesList,
      };

      // Save to ~/Documents/trading_sessions/
      final home = Platform.environment['HOME'] ?? '';
      final dir  = Directory('$home/Documents/trading_sessions');
      if (!dir.existsSync()) dir.createSync(recursive: true);
      final ts   = DateTime.now().toIso8601String().replaceAll(':', '-').substring(0, 19);
      final path = '${dir.path}/${_symbol}_${dateStr}_$ts.json';
      File(path).writeAsStringSync(const JsonEncoder.withIndent('  ').convert(payload));
      _lastExportPath = path;
      _statusMsg = '✅ Session saved → $path';
    } catch (e) {
      _statusMsg = '❌ Export failed: $e';
    }
    _sessionExporting = false;
    notifyListeners();
    return _lastExportPath;
  }

  void stepNext({required double tpPct, required double slPct, required int lots, int minScore = 50, bool closeOnOpposite = false}) {
    if (!_stepperActive || _stepIndex >= _stepCandles.length - 1) return;
    _stepIndex++;

    final sc = _stepCandles[_stepIndex];
    final opts = (sc['options'] as Map?) ?? {};

    // Helper: get option prices for a specific strike key from options map
    Map<String, dynamic> _optPrices(String key) {
      final m = opts[key];
      if (m is Map) return Map<String, dynamic>.from(m);
      return {};
    }

    // ── Update P&L on open trades ──
    for (final t in _stepTrades) {
      if (t['status'] != 'OPEN') continue;
      final isHedge = t['is_hedge'] == true;
      final tradeKey = '${t['option_type']}_${t['strike']}';
      final op = _optPrices(tradeKey);
      final isProxy = (t['symbol'] as String).contains('proxy');

      double curPrice, hi, lo;
      if (op.isNotEmpty && !isProxy) {
        curPrice = (op['close'] as num?)?.toDouble() ?? 0.0;
        hi = (op['high'] as num?)?.toDouble() ?? 0.0;
        lo = (op['low'] as num?)?.toDouble() ?? 0.0;
      } else {
        curPrice = (sc['close'] as num?)?.toDouble() ?? 0.0;
        hi = (sc['high'] as num?)?.toDouble() ?? 0.0;
        lo = (sc['low'] as num?)?.toDouble() ?? 0.0;
      }
      final entry = (t['entry_price'] as num).toDouble();

      // Hedge trades: BUY P&L, no TP/SL
      if (isHedge) {
        t['current_price'] = curPrice;
        t['pnl'] = curPrice > 0 ? (((curPrice - entry) / entry * 100 * 100).round() / 100.0) : 0.0;
        t['pnl_total'] = ((curPrice - entry) * (t['qty'] as int) * 100).round() / 100.0;
        continue;
      }

      final tp = (t['tp_price'] as num).toDouble();
      var sl = (t['sl_price'] as num).toDouble();

      // ── Trailing SL: at 7% profit lock 1.5%, trail 5.5% below peak ──
      if (curPrice > 0 && entry > 0) {
        final profitPct = (entry - curPrice) / entry * 100;
        final prevMax = (t['max_profit_pct'] as num?)?.toDouble() ?? 0.0;
        final maxProfit = profitPct > prevMax ? profitPct : prevMax;
        t['max_profit_pct'] = maxProfit;
        if (maxProfit >= 7) {
          final trailPct = maxProfit - 5.5;
          if (trailPct > 0) {
            final trailSl = (entry * (1 - trailPct / 100) * 100).round() / 100.0;
            if (trailSl < sl) {
              t['sl_price'] = trailSl;
              t['sl_trailing'] = true;
              sl = trailSl;
            }
          }
        }
      }

      // SL hit (option price went above SL for sell)
      if (hi >= sl) {
        t['exit_price'] = sl;
        t['current_price'] = sl;
        t['pnl'] = ((entry - sl) / entry * 100 * 100).round() / 100.0;
        t['pnl_total'] = ((entry - sl) * (t['qty'] as int) * 100).round() / 100.0;
        t['status'] = 'CLOSED';
        t['exit_time'] = sc['time'];
        final isTrail = t['sl_trailing'] == true;
        t['exit_reason'] = isTrail ? 'TRAIL SL' : 'SL';
        // P5: hard SL (not trail) → impose 3-candle cooldown
        if (!isTrail) _slCooldownUntil = _stepIndex + 3;
        continue;
      }
      // TP hit (option price went below TP for sell)
      if (lo <= tp) {
        t['exit_price'] = tp;
        t['current_price'] = tp;
        t['pnl'] = ((entry - tp) / entry * 100 * 100).round() / 100.0;
        t['pnl_total'] = ((entry - tp) * (t['qty'] as int) * 100).round() / 100.0;
        t['status'] = 'CLOSED';
        t['exit_time'] = sc['time'];
        t['exit_reason'] = 'TP';
        continue;
      }
      t['current_price'] = curPrice;
      t['pnl'] = curPrice > 0 ? (((entry - curPrice) / entry * 100 * 100).round() / 100.0) : 0.0;
      t['pnl_total'] = ((entry - curPrice) * (t['qty'] as int) * 100).round() / 100.0;
    }

    // ── Check fib_signal for trade direction ──
    if (_stepIndex < _candles.length) {
      final candle = _candles[_stepIndex];
      final fib = candle.fibSignal;

      // Derive direction from fib_signal
      final isBuyFib  = fib.contains('Buy') && !fib.contains('Sell');
      final isSellFib = fib.contains('Sell') && !fib.contains('Buy');
      final isContinueFib = fib.contains('Continue');
      final isFlipFib     = fib.contains('Flip');

      String? wantType;
      if (isSellFib) {
        wantType = 'CE';
      } else if (isBuyFib) {
        wantType = 'PE';
      }

      // Close opposite trades on new signal or Flip (only if enabled)
      if (wantType != null && closeOnOpposite) {
        final oppositeType = wantType == 'CE' ? 'PE' : 'CE';
        for (final t in _stepTrades) {
          if (t['status'] == 'OPEN' && t['option_type'] == oppositeType && t['is_hedge'] != true) {
            final entry = (t['entry_price'] as num).toDouble();
            final cur = (t['current_price'] as num).toDouble();
            t['exit_price'] = cur;
            t['pnl'] = cur > 0 ? (((entry - cur) / entry * 100 * 100).round() / 100.0) : 0.0;
            t['pnl_total'] = ((entry - cur) * (t['qty'] as int) * 100).round() / 100.0;
            t['status'] = 'CLOSED';
            t['exit_time'] = sc['time'];
            t['exit_reason'] = isFlipFib ? 'S/R FLIP' : 'OPP SIGNAL';
          }
        }
      }

      // Only place new trades on actual Buy/Sell (not Continue)
      // Anti-pyramid: skip if same type trade already open or closed this step
      final hasSameOpen = wantType != null && _stepTrades.any(
        (t) => t['option_type'] == wantType &&
               (t['status'] == 'OPEN' || t['exit_time'] == sc['time']));

      if (wantType != null && !hasSameOpen && !isContinueFib) {
        // Dynamic strike from this candle
        final dynStrike = wantType == 'CE'
            ? (sc['ce_strike'] as num?)?.toInt() ?? 0
            : (sc['pe_strike'] as num?)?.toInt() ?? 0;
        final strikeKey = '${wantType}_$dynStrike';
        final op = _optPrices(strikeKey);
        final info = _strikesInfo[strikeKey] as Map?;
        final sym = info?['tradingsymbol'] ?? '';

        final optOpen = (op['open'] as num?)?.toDouble() ?? 0.0;
        final entryPrice = optOpen > 0 ? optOpen : (sc['close'] as num?)?.toDouble() ?? 0.0;
        final isAvail = optOpen > 0;

        if (entryPrice > 0) {
          final qty = lots * _stepLotSize;
          _stepTrades.add({
            'option_type': wantType,
            'symbol': isAvail ? sym : '${_symbol}_${wantType}(proxy)',
            'strike': dynStrike,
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
            'max_profit_pct': 0.0,
            'sl_trailing': false,
            'status': 'OPEN',
            'entry_time': sc['time'],
            'exit_time': null,
            'exit_reason': null,
            'action': 'SELL $dynStrike $wantType${isContinueFib ? " (Continue)" : ""}${isAvail ? '' : '*'}',
            'margin': 0.0,
          });
          if (isAvail && sym.isNotEmpty) _fetchMargin(sym, qty, entryPrice);
        }
      }
    }

    // Compute total P&L
    _stepTotalPnl = 0;
    for (final t in _stepTrades) {
      _stepTotalPnl += (t['pnl_total'] as num?)?.toDouble() ?? 0.0;
    }

    _statusMsg = 'Step ${_stepIndex + 1}/${_stepCandles.length}';
    _saveTrades();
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
      // Update margin on the matching SELL trade (not hedge)
      for (int i = _stepTrades.length - 1; i >= 0; i--) {
        final t = _stepTrades[i];
        if (t['symbol'] == tradingsymbol && t['is_hedge'] != true) {
          t['margin'] = _stepMargin;
          break;
        }
      }
      notifyListeners();
    } catch (_) {
      // Margin fetch is best-effort
    }
  }

  void closeTrade(int index) {
    if (index < 0 || index >= _stepTrades.length) return;
    final t = _stepTrades[index];
    if (t['status'] != 'OPEN') return;
    final curPrice = (t['current_price'] as num).toDouble();
    final entry = (t['entry_price'] as num).toDouble();
    t['exit_price'] = curPrice;
    final isHedge = t['is_hedge'] == true;
    if (isHedge) {
      // BUY P&L: (current - entry)
      t['pnl'] = curPrice > 0 ? (((curPrice - entry) / entry * 100 * 100).round() / 100.0) : 0.0;
      t['pnl_total'] = ((curPrice - entry) * (t['qty'] as int) * 100).round() / 100.0;
    } else {
      // SELL P&L: (entry - current)
      t['pnl'] = curPrice > 0 ? (((entry - curPrice) / entry * 100 * 100).round() / 100.0) : 0.0;
      t['pnl_total'] = ((entry - curPrice) * (t['qty'] as int) * 100).round() / 100.0;
    }
    t['status'] = 'CLOSED';
    t['exit_reason'] = 'MANUAL';
    if (_liveKiteOrders) _exitLiveKiteOrder(t, 'MANUAL');
    // Recompute total P&L
    _stepTotalPnl = 0;
    for (final tr in _stepTrades) {
      _stepTotalPnl += (tr['pnl_total'] as num?)?.toDouble() ?? 0.0;
    }
    _saveTrades();
    notifyListeners();
  }

  void resetStepper() {
    _stepperActive = false;
    _stepIndex = -1;
    _stepCandles = [];
    _stepTrades = [];
    _strikesInfo = {};
    _stepTotalPnl = 0;
    _stepMargin = 0;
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
