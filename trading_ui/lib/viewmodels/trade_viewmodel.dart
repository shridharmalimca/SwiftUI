import 'dart:async';
import 'package:flutter/foundation.dart';
import '../models/trade_models.dart';
import '../services/api_service.dart';
import '../services/websocket_service.dart';

class TradeViewModel extends ChangeNotifier {
  final ApiService _api;
  final WebSocketService _ws;

  // Throttle for position PnL updates (avoid per-tick rebuilds)
  Timer? _posThrottleTimer;
  bool _posDirty = false;
  static const _posThrottleMs = 500;

  // Config state
  OptionsConfig? _config;
  String _selectedIndex = 'NIFTY';
  String _selectedExpiry = '';
  int _otmLevel = 3;
  int _lots = 1;
  double _tpPct = 20.0;
  double _slPct = 12.0;
  int _minScore = 50;
  bool _closeOnOpposite = false;

  // Strikes
  List<StrikeInfo> _ceStrikes = [];
  List<StrikeInfo> _peStrikes = [];
  double _spot = 0;
  int _atm = 0;

  // Positions
  List<TradePosition> _positions = [];

  // UI state
  bool _loading = false;
  bool _placingTrade = false;
  String _message = '';
  String _error = '';

  // Subscriptions
  StreamSubscription? _posSub;
  StreamSubscription? _posClosedSub;

  // Getters
  OptionsConfig? get config => _config;
  String get selectedIndex => _selectedIndex;
  String get selectedExpiry => _selectedExpiry;
  int get otmLevel => _otmLevel;
  int get lots => _lots;
  double get tpPct => _tpPct;
  double get slPct => _slPct;
  int get minScore => _minScore;
  bool get closeOnOpposite => _closeOnOpposite;
  List<StrikeInfo> get ceStrikes => _ceStrikes;
  List<StrikeInfo> get peStrikes => _peStrikes;
  double get spot => _spot;
  int get atm => _atm;
  List<TradePosition> get positions => _positions;
  List<TradePosition> get openPositions =>
      _positions.where((p) => p.isOpen).toList();
  List<TradePosition> get closedPositions =>
      _positions.where((p) => !p.isOpen).toList();
  bool get loading => _loading;
  bool get placingTrade => _placingTrade;
  String get message => _message;
  String get error => _error;

  TradeViewModel(this._api, this._ws) {
    _listenWs();
  }

  void _listenWs() {
    _posSub = _ws.positionStream.listen((msg) {
      final id = msg['id'] as int?;
      if (id == null) return;
      for (final p in _positions) {
        if (p.id == id) {
          p.currentPrice = (msg['current_price'] ?? p.currentPrice).toDouble();
          p.pnl = (msg['pnl'] ?? p.pnl).toDouble();
          p.pnlTotal = (msg['pnl_total'] ?? p.pnlTotal).toDouble();
          break;
        }
      }
      // Throttle PnL updates to avoid per-tick rebuilds during resize
      _posDirty = true;
      _posThrottleTimer ??= Timer(
        const Duration(milliseconds: _posThrottleMs),
        _flushPosUpdate,
      );
    });
    _posClosedSub = _ws.posClosedStream.listen((msg) {
      final pos = msg['position'] as Map<String, dynamic>?;
      if (pos == null) return;
      final id = pos['id'] as int?;
      if (id == null) return;
      for (final p in _positions) {
        if (p.id == id) {
          p.status = 'CLOSED';
          p.exitPrice = (pos['exit_price'] ?? 0).toDouble();
          p.currentPrice = p.exitPrice!;
          p.pnl = (pos['pnl'] ?? p.pnl).toDouble();
          p.pnlTotal = (pos['pnl_total'] ?? p.pnlTotal).toDouble();
          p.exitTime = pos['exit_time'];
          p.exitReason = pos['exit_reason'];
          break;
        }
      }
      notifyListeners();
    });
  }

  Future<void> loadConfig() async {
    _loading = true;
    _error = '';
    notifyListeners();
    try {
      final data = await _api.getOptionsConfig(_selectedIndex);
      _config = OptionsConfig.fromJson(data);
      if (_config!.expiries.isNotEmpty && _selectedExpiry.isEmpty) {
        _selectedExpiry = _config!.expiries.first;
      }
      await _loadStrikes();
    } catch (e) {
      _error = 'Failed to load config: $e';
    }
    _loading = false;
    notifyListeners();
  }

  Future<void> _loadStrikes() async {
    if (_selectedExpiry.isEmpty) return;
    try {
      final data = await _api.getOptionsStrikes(
          _selectedIndex, _selectedExpiry, otmCount: _otmLevel);
      _spot = (data['spot'] ?? 0).toDouble();
      _atm = data['atm'] ?? 0;
      final strikes = (data['strikes'] as List? ?? [])
          .map((s) => StrikeInfo.fromJson(s as Map<String, dynamic>))
          .toList();
      _ceStrikes = strikes.where((s) => s.type == 'CE').toList();
      _peStrikes = strikes.where((s) => s.type == 'PE').toList();
    } catch (e) {
      _error = 'Failed to load strikes: $e';
    }
  }

  void setIndex(String index) {
    _selectedIndex = index;
    _selectedExpiry = '';
    _ceStrikes = [];
    _peStrikes = [];
    notifyListeners();
    loadConfig();
  }

  void setExpiry(String expiry) {
    _selectedExpiry = expiry;
    notifyListeners();
    _refreshStrikes();
  }

  void setOtmLevel(int level) {
    _otmLevel = level;
    notifyListeners();
    _refreshStrikes();
  }

  void setLots(int lots) {
    _lots = lots;
    notifyListeners();
  }

  void setTpPct(double pct) {
    _tpPct = pct;
    notifyListeners();
  }

  void setSlPct(double pct) {
    _slPct = pct;
    notifyListeners();
  }

  void setMinScore(int score) {
    _minScore = score;
    notifyListeners();
  }

  void setCloseOnOpposite(bool val) {
    _closeOnOpposite = val;
    notifyListeners();
  }

  Future<void> _refreshStrikes() async {
    _loading = true;
    notifyListeners();
    await _loadStrikes();
    _loading = false;
    notifyListeners();
  }

  Future<void> sellOption(int strike, String optionType) async {
    _placingTrade = true;
    _message = '';
    _error = '';
    notifyListeners();
    try {
      final data = await _api.placeTrade(
        underlying: _selectedIndex,
        expiry: _selectedExpiry,
        strike: strike,
        optionType: optionType,
        lots: _lots,
        tpPct: _tpPct,
        slPct: _slPct,
      );
      final pos = TradePosition.fromJson(data);
      _positions.insert(0, pos);
      _message = 'Sold ${pos.symbol} @ ₹${pos.entryPrice.toStringAsFixed(2)}';
    } catch (e) {
      _error = 'Trade failed: $e';
    }
    _placingTrade = false;
    notifyListeners();
  }

  Future<void> closePosition(int tradeId, {String reason = 'MANUAL'}) async {
    _error = '';
    notifyListeners();
    try {
      final data = await _api.closeTrade(tradeId, exitReason: reason);
      final updated = TradePosition.fromJson(data);
      for (int i = 0; i < _positions.length; i++) {
        if (_positions[i].id == tradeId) {
          _positions[i] = updated;
          break;
        }
      }
      _message = 'Closed ${updated.symbol} — P&L: ₹${updated.pnlTotal.toStringAsFixed(2)}';
    } catch (e) {
      _error = 'Close failed: $e';
    }
    notifyListeners();
  }

  Future<void> loadPositions() async {
    try {
      final data = await _api.getPositions();
      final list = (data['positions'] as List? ?? [])
          .map((p) => TradePosition.fromJson(p as Map<String, dynamic>))
          .toList();
      _positions = list;
      notifyListeners();
    } catch (_) {}
  }

  Future<void> simulateTrade(int strike, String optionType, {String date = ''}) async {
    _placingTrade = true;
    _message = '';
    _error = '';
    notifyListeners();
    try {
      final data = await _api.simulateTrade(
        underlying: _selectedIndex,
        expiry: _selectedExpiry,
        strike: strike,
        optionType: optionType,
        lots: _lots,
        tpPct: _tpPct,
        slPct: _slPct,
        date: date,
      );
      final list = (data['positions'] as List? ?? [])
          .map((p) => TradePosition.fromJson(p as Map<String, dynamic>))
          .toList();
      _positions = [...list, ..._positions];
      if (list.isNotEmpty) {
        final p = list.first;
        _message = 'Simulated ${p.symbol}: ${p.exitReason} — P&L: ₹${p.pnlTotal.toStringAsFixed(2)}';
      }
    } catch (e) {
      _error = 'Simulation failed: $e';
    }
    _placingTrade = false;
    notifyListeners();
  }

  void _flushPosUpdate() {
    _posThrottleTimer = null;
    if (_posDirty) {
      _posDirty = false;
      notifyListeners();
    }
  }

  @override
  void dispose() {
    _posSub?.cancel();
    _posClosedSub?.cancel();
    _posThrottleTimer?.cancel();
    super.dispose();
  }
}
