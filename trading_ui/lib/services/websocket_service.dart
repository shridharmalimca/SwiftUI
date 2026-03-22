import 'dart:async';
import 'dart:convert';
import 'package:web_socket_channel/web_socket_channel.dart';
import '../models/trading_models.dart';

class WebSocketService {
  WebSocketChannel? _channel;
  int _port = 8000;
  final _candleController  = StreamController<CandleModel>.broadcast();
  final _ltpController     = StreamController<Map<String, dynamic>>.broadcast();
  final _levelsController  = StreamController<LevelsModel>.broadcast();
  final _errorController   = StreamController<String>.broadcast();
  final _positionController = StreamController<Map<String, dynamic>>.broadcast();
  final _posClosedController = StreamController<Map<String, dynamic>>.broadcast();

  // Reconnect state
  String? _lastSymbol;
  String  _lastExchange = 'NFO';
  int     _lastInterval = 15;
  int     _lastEma1     = 5;
  int     _lastEma2     = 15;
  int     _reconnectAttempts = 0;
  Timer?  _reconnectTimer;
  static const _maxReconnectAttempts = 5;
  static const _reconnectBaseDelay = Duration(seconds: 3);

  Stream<CandleModel>           get candleStream  => _candleController.stream;
  Stream<Map<String, dynamic>>  get ltpStream     => _ltpController.stream;
  Stream<LevelsModel>           get levelsStream  => _levelsController.stream;
  Stream<String>                get errorStream   => _errorController.stream;
  Stream<Map<String, dynamic>>  get positionStream => _positionController.stream;
  Stream<Map<String, dynamic>>  get posClosedStream => _posClosedController.stream;

  bool get isConnected => _channel != null;

  void setPort(int port) => _port = port;

  void connect(String symbol, {String exchange = 'NFO', int interval = 15, int ema1 = 5, int ema2 = 15}) {
    _lastSymbol   = symbol;
    _lastExchange = exchange;
    _lastInterval = interval;
    _lastEma1     = ema1;
    _lastEma2     = ema2;
    _reconnectAttempts = 0;
    _reconnectTimer?.cancel();
    _doConnect(symbol, exchange: exchange, interval: interval, ema1: ema1, ema2: ema2);
  }

  void _doConnect(String symbol, {String exchange = 'NFO', int interval = 15, int ema1 = 5, int ema2 = 15}) {
    disconnect(shouldReconnect: false);
    final uri = Uri.parse(
        'ws://127.0.0.1:$_port/ws/live/$symbol?exchange=$exchange&interval=$interval&ema1=$ema1&ema2=$ema2');
    try {
      final ch = WebSocketChannel.connect(uri);
      _channel = ch;

      ch.ready.then((_) {
        _reconnectAttempts = 0;
        ch.stream.listen(
          (data) => _handle(data as String),
          onError: (e) {
            _errorController.add(e.toString());
            _channel = null;
            _scheduleReconnect();
          },
          onDone: () {
            _channel = null;
            _scheduleReconnect();
          },
        );
      }).catchError((e) {
        _errorController.add('WebSocket connection failed: $e');
        _channel = null;
        _scheduleReconnect();
      });
    } catch (e) {
      _errorController.add('WebSocket connection failed: $e');
      _channel = null;
      _scheduleReconnect();
    }
  }

  void _scheduleReconnect() {
    if (_lastSymbol == null) return;
    if (_reconnectAttempts >= _maxReconnectAttempts) {
      _errorController.add('WebSocket: max reconnect attempts reached');
      return;
    }
    _reconnectAttempts++;
    final delay = _reconnectBaseDelay * _reconnectAttempts;
    _reconnectTimer?.cancel();
    _reconnectTimer = Timer(delay, () {
      if (_lastSymbol != null && _channel == null) {
        _doConnect(_lastSymbol!, exchange: _lastExchange, interval: _lastInterval, ema1: _lastEma1, ema2: _lastEma2);
      }
    });
  }

  void disconnect({bool shouldReconnect = true}) {
    if (!shouldReconnect) {
      _lastSymbol = null;
      _reconnectTimer?.cancel();
    }
    _channel?.sink.close();
    _channel = null;
  }

  void _handle(String raw) {
    final Map<String, dynamic> msg = jsonDecode(raw);
    switch (msg['type']) {
      case 'init':
        final levels = LevelsModel.fromJson(msg);
        _levelsController.add(levels);
        break;
      case 'candle_close':
        final candle = CandleModel.fromJson(msg['candle'] as Map<String, dynamic>);
        _candleController.add(candle);
        break;
      case 'ltp':
        _ltpController.add(msg);
        break;
      case 'position_update':
        _positionController.add(msg);
        break;
      case 'position_closed':
        _posClosedController.add(msg);
        break;
      case 'ping':
        // Respond to server ping to keep connection alive
        try { _channel?.sink.add(jsonEncode({'type': 'pong'})); } catch (_) {}
        break;
      case 'error':
        _errorController.add(msg['message'] ?? 'WebSocket error');
        break;
    }
  }

  void dispose() {
    disconnect(shouldReconnect: false);
    _reconnectTimer?.cancel();
    _candleController.close();
    _ltpController.close();
    _levelsController.close();
    _errorController.close();
    _positionController.close();
    _posClosedController.close();
  }
}
