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
      {String exchange = 'NFO', int interval = 15, String? date}) async {
    var url = '$_base/candles/$symbol?exchange=$exchange&interval=$interval';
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

  // ── Model Config ──────────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getModelConfig() async {
    final r = await http.get(Uri.parse('$_base/model/config'))
        .timeout(const Duration(seconds: 5));
    return _parse(r);
  }

  Future<Map<String, dynamic>> saveModelConfig(String ollamaHost, String ollamaModel) async {
    final r = await http.post(Uri.parse('$_base/model/config'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'ollama_host': ollamaHost, 'ollama_model': ollamaModel}));
    return _parse(r);
  }

  Future<Map<String, dynamic>> analyseWithLLM(String symbol,
      {String exchange = 'NFO', int interval = 15, String? date,
       List<int>? candleIndices}) async {
    final body = <String, dynamic>{
      'exchange': exchange, 'interval': interval,
    };
    if (date != null) body['date'] = date;
    if (candleIndices != null) body['candle_indices'] = candleIndices;
    final r = await http.post(Uri.parse('$_base/candles/$symbol/analyse'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(body))
        .timeout(const Duration(seconds: 600));
    return _parse(r);
  }

  Future<Map<String, dynamic>> analyseBatchWithLLM(String symbol,
      {String exchange = 'NFO', int interval = 15, String? date}) async {
    final body = <String, dynamic>{
      'exchange': exchange, 'interval': interval,
    };
    if (date != null) body['date'] = date;
    final r = await http.post(Uri.parse('$_base/candles/$symbol/analyse-batch'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(body))
        .timeout(const Duration(seconds: 600));
    return _parse(r);
  }

  Future<Map<String, dynamic>> fineTuneModel({String? baseModel, String? modelName}) async {
    final body = <String, dynamic>{};
    if (baseModel != null) body['base_model'] = baseModel;
    if (modelName != null) body['model_name'] = modelName;
    final r = await http.post(Uri.parse('$_base/model/fine-tune'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(body))
        .timeout(const Duration(seconds: 600));
    return _parse(r);
  }

  Future<Map<String, dynamic>> fineTunePreview() async {
    final r = await http.get(Uri.parse('$_base/model/fine-tune/preview'))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  // ── Price Action ────────────────────────────────────────────────────────────

  Future<Map<String, dynamic>> getPriceAction(String symbol,
      {String exchange = 'NFO', int interval = 15, int days = 5,
       String? fromDate, String? toDate}) async {
    var url = '$_base/price-action/$symbol?exchange=$exchange&interval=$interval&days=$days';
    if (fromDate != null) url += '&from_date=$fromDate';
    if (toDate != null) url += '&to_date=$toDate';
    final r = await http.get(Uri.parse(url))
        .timeout(const Duration(seconds: 60));
    return _parse(r);
  }

  Future<Map<String, dynamic>> getPriceActionLabels(String symbol) async {
    final r = await http.get(Uri.parse('$_base/price-action/$symbol/labels'))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  Future<void> confirmLabel(int labelId, bool correct, {String notes = ''}) async {
    await http.post(Uri.parse('$_base/price-action/labels/$labelId/confirm'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'correct': correct, 'notes': notes}))
        .timeout(_defaultTimeout);
  }

  Future<Map<String, dynamic>> getAllLabels({String symbol = '',
      bool confirmedOnly = false, String labelType = '', int limit = 200}) async {
    var url = '$_base/price-action/labels/all?limit=$limit';
    if (symbol.isNotEmpty) url += '&symbol=$symbol';
    if (confirmedOnly) url += '&confirmed_only=true';
    if (labelType.isNotEmpty) url += '&label_type=$labelType';
    final r = await http.get(Uri.parse(url))
        .timeout(const Duration(seconds: 10));
    return _parse(r);
  }

  Future<void> updateLabel(int labelId, {String? labelType, double? confidence,
      String? direction, String? description, bool? userCorrect, String? userNotes}) async {
    final body = <String, dynamic>{};
    if (labelType != null) body['label_type'] = labelType;
    if (confidence != null) body['confidence'] = confidence;
    if (direction != null) body['direction'] = direction;
    if (description != null) body['description'] = description;
    if (userCorrect != null) body['user_correct'] = userCorrect;
    if (userNotes != null) body['user_notes'] = userNotes;
    await http.put(Uri.parse('$_base/price-action/labels/$labelId'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode(body))
        .timeout(_defaultTimeout);
  }

  Future<void> deleteLabel(int labelId) async {
    await http.delete(Uri.parse('$_base/price-action/labels/$labelId'))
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
    double tpPct = 50,
    double slPct = 30,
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
    double tpPct = 50,
    double slPct = 30,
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
    double tpPct = 50,
    double slPct = 30,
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
