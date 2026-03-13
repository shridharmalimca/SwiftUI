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

  Stream<CandleModel>           get candleStream  => _candleController.stream;
  Stream<Map<String, dynamic>>  get ltpStream     => _ltpController.stream;
  Stream<LevelsModel>           get levelsStream  => _levelsController.stream;
  Stream<String>                get errorStream   => _errorController.stream;

  bool get isConnected => _channel != null;

  void setPort(int port) => _port = port;

  void connect(String symbol, {String exchange = 'NFO', int interval = 15}) {
    disconnect();
    final uri = Uri.parse(
        'ws://127.0.0.1:$_port/ws/live/$symbol?exchange=$exchange&interval=$interval');
    try {
      final ch = WebSocketChannel.connect(uri);
      _channel = ch;

      // Wait for the underlying connection to complete before listening
      ch.ready.then((_) {
        ch.stream.listen(
          (data) => _handle(data as String),
          onError: (e) {
            _errorController.add(e.toString());
            _channel = null;
          },
          onDone: () => _channel = null,
        );
      }).catchError((e) {
        _errorController.add('WebSocket connection failed: $e');
        _channel = null;
      });
    } catch (e) {
      _errorController.add('WebSocket connection failed: $e');
      _channel = null;
    }
  }

  void disconnect() {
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
      case 'error':
        _errorController.add(msg['message'] ?? 'WebSocket error');
        break;
    }
  }

  void dispose() {
    disconnect();
    _candleController.close();
    _ltpController.close();
    _levelsController.close();
    _errorController.close();
  }
}
