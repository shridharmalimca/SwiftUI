import 'dart:convert';
import 'dart:io';
import 'package:http/http.dart' as http;

class ApiService {
  int _port = 8000;
  static const _defaultTimeout = Duration(seconds: 15);

  String get _base => 'http://127.0.0.1:$_port';

  void setPort(int port) => _port = port;

  // ── Auth ────────────────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getCredentials() async {
    final r = await http.get(Uri.parse('$_base/auth/credentials'))
        .timeout(const Duration(seconds: 5));
    return _parse(r);
  }

  Future<Map<String, dynamic>> saveCredentials(String apiKey, String secret, {String? accessToken}) async {
    final body = {'api_key': apiKey, 'api_secret': secret};
    if (accessToken != null) body['access_token'] = accessToken;
    final r = await http.post(Uri.parse('$_base/auth/credentials'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(body));
    return _parse(r);
  }

  Future<Map<String, dynamic>> openLogin() async {
    final r = await http.post(Uri.parse('$_base/auth/login'))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<Map<String, dynamic>> completeLogin(String requestToken) async {
    final r = await http.post(Uri.parse('$_base/auth/complete'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'request_token': requestToken}))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<Map<String, dynamic>> getAuthStatus() async {
    final r = await http.get(Uri.parse('$_base/auth/status'))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  Future<Map<String, dynamic>> logout() async {
    final r = await http.post(Uri.parse('$_base/auth/logout'))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  // ── Market Data ─────────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getLevels(String symbol, {String exchange = 'NFO'}) async {
    final r = await http.get(Uri.parse('$_base/levels/$symbol?exchange=$exchange'))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<Map<String, dynamic>> getCandles(String symbol,
      {String exchange = 'NFO', int interval = 15, String? date, int ema1 = 5, int ema2 = 15}) async {
    var url = '$_base/candles/$symbol?exchange=$exchange&interval=$interval&ema1=$ema1&ema2=$ema2';
    if (date != null) url += '&date=$date';
    final r = await http.get(Uri.parse(url))
        .timeout(const Duration(seconds: 30));
    return _parse(r);
  }

  // ── Signal History ───────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getSignalHistory() async {
    final r = await http.get(Uri.parse('$_base/signals/history'))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<void> recordOutcome(int signalId, String result, {double? pnlPoints, String? notes}) async {
    await http.post(Uri.parse('$_base/signals/$signalId/outcome'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'result': result, 'pnl_points': pnlPoints, 'notes': notes}))
        .timeout(_defaultTimeout);
  }

  Future<void> updateOutcome(int signalId, String result, {double? pnlPoints, String? notes}) async {
    await http.put(Uri.parse('$_base/signals/$signalId/outcome'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'result': result, 'pnl_points': pnlPoints, 'notes': notes}))
        .timeout(_defaultTimeout);
  }

  // ── Trade / Options ──────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getOptionsConfig(String underlying) async {
    final r = await http.get(Uri.parse('$_base/options/config?underlying=$underlying'))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  Future<Map<String, dynamic>> getOptionsStrikes(String underlying,
      String expiry, {int otmCount = 6}) async {
    final r = await http.get(Uri.parse(
            '$_base/options/strikes/$underlying?expiry=$expiry&otm_count=$otmCount'))
        .timeout(const Duration(seconds: 15));
    return _parse(r);
  }

  Future<Map<String, dynamic>> getLiveStrikes(String underlying, {int otm = 3}) async {
    final r = await http.get(Uri.parse(
            '$_base/options/live-strikes/$underlying?otm=$otm'))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  Future<Map<String, dynamic>> placeTrade({
    required String underlying,
    required String expiry,
    required int strike,
    required String optionType,
    int lots = 1,
    double tpPct = 20,
    double slPct = 20,
  }) async {
    final r = await http.post(Uri.parse('$_base/trade/place'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'underlying': underlying,
          'expiry': expiry,
          'strike': strike,
          'option_type': optionType,
          'lots': lots,
          'tp_pct': tpPct,
          'sl_pct': slPct,
        }))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<Map<String, dynamic>> closeTrade(int tradeId, {String exitReason = 'MANUAL'}) async {
    final r = await http.post(Uri.parse('$_base/trade/close/$tradeId'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'exit_reason': exitReason}))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  // ── Live Kite order methods ──────────────────────────────────────────────

  Future<Map<String, dynamic>> placeLiveOrder({
    required String symbol,
    String transactionType = 'SELL',
    required int qty,
    double slPrice = 0,
  }) async {
    final r = await http.post(Uri.parse('$_base/trade/place-live'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'symbol': symbol,
          'transaction_type': transactionType,
          'qty': qty,
          'sl_price': slPrice,
        }))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<Map<String, dynamic>> exitLiveOrder({
    required String symbol,
    required int qty,
    String slOrderId = '',
    String exitReason = 'MANUAL',
  }) async {
    final r = await http.post(Uri.parse('$_base/trade/exit-live'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'symbol': symbol,
          'qty': qty,
          'sl_order_id': slOrderId,
          'exit_reason': exitReason,
        }))
        .timeout(_defaultTimeout);
    return _parse(r);
  }

  Future<Map<String, dynamic>> getPositions({String status = ''}) async {
    var url = '$_base/trade/positions';
    if (status.isNotEmpty) url += '?status=$status';
    final r = await http.get(Uri.parse(url))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  Future<Map<String, dynamic>> simulateTrade({
    required String underlying,
    required String expiry,
    required int strike,
    required String optionType,
    int lots = 1,
    double tpPct = 20,
    double slPct = 20,
    String date = '',
  }) async {
    var url = '$_base/trade/simulate';
    if (date.isNotEmpty) url += '?date=$date';
    final r = await http.post(Uri.parse(url),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'underlying': underlying,
          'expiry': expiry,
          'strike': strike,
          'option_type': optionType,
          'lots': lots,
          'tp_pct': tpPct,
          'sl_pct': slPct,
        }))
        .timeout(const Duration(seconds: 30));
    return _parse(r);
  }

  Future<Map<String, dynamic>> getStepTrades({
    required String symbol,
    required String expiry,
    required int strikeCe,
    required int strikePe,
    String exchange = 'NFO',
    int interval = 15,
    String? date,
    int lots = 1,
    double tpPct = 20,
    double slPct = 20,
    int otmLevel = 3,
  }) async {
    final body = <String, dynamic>{
      'underlying': symbol,
      'strike_ce': strikeCe,
      'strike_pe': strikePe,
      'exchange': exchange,
      'interval': interval,
      'date': date,
      'lots': lots,
      'tp_pct': tpPct,
      'sl_pct': slPct,
      'otm_level': otmLevel,
    };
    if (expiry.isNotEmpty) body['expiry'] = expiry;
    final r = await http.post(Uri.parse('$_base/candles/$symbol/step-trades'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(body))
        .timeout(const Duration(seconds: 30));
    return _parse(r);
  }

  // ── Margins ─────────────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getOrderMargin({
    required String tradingsymbol,
    String exchange = 'NFO',
    String transactionType = 'SELL',
    int quantity = 1,
    double price = 0,
  }) async {
    final r = await http.post(Uri.parse('$_base/margins/order'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'tradingsymbol': tradingsymbol,
          'exchange': exchange,
          'transaction_type': transactionType,
          'quantity': quantity,
          'price': price,
          'product': 'MIS',
        }))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  // ── Health ───────────────────────────────────────────────────────────────────

  Future<bool> isServerReady() async {
    try {
      final r = await http.get(Uri.parse('$_base/')).timeout(const Duration(seconds: 2));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  // ── Helpers ──────────────────────────────────────────────────────────────────

  Map<String, dynamic> _parse(http.Response r) {
    final body = jsonDecode(r.body) as Map<String, dynamic>;
    if (r.statusCode >= 400) {
      throw Exception(body['detail'] ?? 'Server error ${r.statusCode}');
    }
    return body;
  }
}
