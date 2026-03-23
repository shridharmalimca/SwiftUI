class CandleModel {
  final String time;
  final double open;
  final double high;
  final double low;
  final double close;
  final int volume;
  final String zone;
  final String signal;
  final String strategy;
  final String reason;
  final String trend;
  final double rsi;
  final String rsiSignal;
  final String rsiTradeSignal;
  final String rsiDivergence;
  final String volSignal;
  final int buyPressure;
  final int sellPressure;
  final String flow;
  final String levelTag;
  final String levelSignal;
  final String oiSignal;
  final int? signalId;
  // Score breakdown: raw pts per factor (+ve = sell, -ve = buy)
  final Map<String, int> scoreBd;
  final String candlePattern;
  final String fibSignal;
  final String vwapSignal;
  final String emaSignal;
  final double ema1Val;
  final double ema2Val;
  final String bbSignal;
  final String stochRsiSignal;
  final String reversalSignal;

  const CandleModel({
    required this.time,
    required this.open,
    required this.high,
    required this.low,
    required this.close,
    required this.volume,
    this.zone = '',
    this.signal = '',
    this.strategy = '',
    this.reason = '',
    this.trend = '—',
    this.rsi = -1,
    this.rsiSignal = '',
    this.rsiTradeSignal = '',
    this.rsiDivergence = '',
    this.volSignal = '—',
    this.buyPressure = 50,
    this.sellPressure = 50,
    this.flow = '—',
    this.levelTag = '',
    this.levelSignal = '',
    this.oiSignal = '—',
    this.signalId,
    this.scoreBd = const {},
    this.candlePattern = '',
    this.fibSignal = '',
    this.vwapSignal = '',
    this.emaSignal = '',
    this.ema1Val = 0,
    this.ema2Val = 0,
    this.bbSignal = '',
    this.stochRsiSignal = '',
    this.reversalSignal = '',
  });

  factory CandleModel.fromJson(Map<String, dynamic> j) => CandleModel(
        time:         j['time'] ?? '',
        open:         (j['open'] ?? 0).toDouble(),
        high:         (j['high'] ?? 0).toDouble(),
        low:          (j['low'] ?? 0).toDouble(),
        close:        (j['close'] ?? 0).toDouble(),
        volume:       (j['volume'] ?? 0).toInt(),
        zone:         j['zone'] ?? '',
        signal:       j['signal'] ?? '',
        strategy:     j['strategy'] ?? '',
        reason:       j['reason'] ?? '',
        trend:        j['trend'] ?? '—',
        rsi:          (j['rsi'] ?? -1).toDouble(),
        rsiSignal:    j['rsi_signal'] ?? '',
        rsiTradeSignal: j['rsi_trade_signal'] ?? '',
        rsiDivergence: j['rsi_divergence'] ?? '',
        volSignal:    j['vol_signal'] ?? '—',
        buyPressure:  (j['buy_pressure'] ?? 50).toInt(),
        sellPressure: (j['sell_pressure'] ?? 50).toInt(),
        flow:         j['flow'] ?? '—',
        levelTag:     j['level_tag'] ?? '',
        levelSignal:  j['level_signal'] ?? '',
        oiSignal:     j['oi_signal'] ?? '—',
        signalId:     j['signal_id'],
        scoreBd:      (j['score_bd'] as Map?)?.map((k, v) => MapEntry(k.toString(), (v as num?)?.toInt() ?? 0)) ?? const {},
        candlePattern: j['candle_pattern'] ?? '',
        fibSignal:    j['fib_signal'] ?? '',
        vwapSignal:   j['vwap_signal'] ?? '',
        emaSignal:    j['ema_signal'] ?? '',
        ema1Val:      (j['ema1'] ?? 0).toDouble(),
        ema2Val:      (j['ema2'] ?? 0).toDouble(),
        bbSignal:     j['bb_signal'] ?? '',
        stochRsiSignal: j['stoch_rsi_signal'] ?? '',
        reversalSignal: j['reversal_signal'] ?? '',
      );
}

class LevelsModel {
  final String symbol;
  final String expiry;
  final Map<String, double> levels;
  final Map<String, double> prevDay;
  final int ceStrike;
  final int peStrike;
  final String ceSymbol;
  final String peSymbol;
  final int ceToken;
  final int peToken;
  final double ceLtp;
  final double peLtp;
  final int lotSize;
  // Hedge strike info (far OTM for margin benefit)
  final Map<String, dynamic>? hedgeCe;
  final Map<String, dynamic>? hedgePe;

  const LevelsModel({
    required this.symbol,
    required this.expiry,
    required this.levels,
    required this.prevDay,
    this.ceStrike = 0,
    this.peStrike = 0,
    this.ceSymbol = '',
    this.peSymbol = '',
    this.ceToken = 0,
    this.peToken = 0,
    this.ceLtp = 0,
    this.peLtp = 0,
    this.lotSize = 1,
    this.hedgeCe,
    this.hedgePe,
  });

  factory LevelsModel.fromJson(Map<String, dynamic> j) => LevelsModel(
        symbol:  j['symbol'] ?? '',
        expiry:  j['expiry'] ?? '',
        levels:  Map<String, double>.from(
            (j['levels'] as Map? ?? {}).map((k, v) => MapEntry(k.toString(), v is num ? v.toDouble() : double.tryParse(v.toString()) ?? 0.0))),
        prevDay: Map<String, double>.from(
            (j['prev_day'] as Map? ?? {}).map((k, v) => MapEntry(k.toString(), v is num ? v.toDouble() : double.tryParse(v.toString()) ?? 0.0))),
        ceStrike: (j['ce_strike'] as num?)?.toInt() ?? 0,
        peStrike: (j['pe_strike'] as num?)?.toInt() ?? 0,
        ceSymbol: j['ce_symbol'] ?? '',
        peSymbol: j['pe_symbol'] ?? '',
        ceToken:  (j['ce_token'] as num?)?.toInt() ?? 0,
        peToken:  (j['pe_token'] as num?)?.toInt() ?? 0,
        ceLtp:    (j['ce_ltp'] as num?)?.toDouble() ?? 0,
        peLtp:    (j['pe_ltp'] as num?)?.toDouble() ?? 0,
        lotSize:  (j['lot_size'] as num?)?.toInt() ?? 1,
        hedgeCe:  j['hedge_ce'] as Map<String, dynamic>?,
        hedgePe:  j['hedge_pe'] as Map<String, dynamic>?,
      );
}

class SignalHistoryItem {
  final int id;
  final String timestamp;
  final String symbol;
  final double ltp;
  final String zone;
  final String signal;
  final String strategy;
  final double? entry;
  final double? target;
  final double? stopLoss;
  final String reasoning;
  final String? result;
  final double? pnlPoints;
  final String? notes;

  const SignalHistoryItem({
    required this.id,
    required this.timestamp,
    required this.symbol,
    required this.ltp,
    required this.zone,
    required this.signal,
    required this.strategy,
    this.entry,
    this.target,
    this.stopLoss,
    this.reasoning = '',
    this.result,
    this.pnlPoints,
    this.notes,
  });

  factory SignalHistoryItem.fromJson(Map<String, dynamic> j) => SignalHistoryItem(
        id:        j['id'] ?? 0,
        timestamp: j['timestamp'] ?? '',
        symbol:    j['symbol'] ?? '',
        ltp:       (j['ltp'] ?? 0).toDouble(),
        zone:      j['zone'] ?? '',
        signal:    j['signal'] ?? '',
        strategy:  j['strategy'] ?? '',
        entry:     j['entry'] != null ? (j['entry'] as num).toDouble() : null,
        target:    j['target'] != null ? (j['target'] as num).toDouble() : null,
        stopLoss:  j['stop_loss'] != null ? (j['stop_loss'] as num).toDouble() : null,
        reasoning: j['reasoning'] ?? '',
        result:    j['result'],
        pnlPoints: j['pnl_points'] != null ? (j['pnl_points'] as num).toDouble() : null,
        notes:     j['notes'],
      );
}


// ── Price Action Label ──────────────────────────────────────────────────────

class PriceActionLabel {
  final int? id;
  final String type;
  final String levelName;
  final double levelPrice;
  final String candleTime;
  final double priceAtDetection;
  final double confidence;
  final String direction;
  final String description;
  final bool userConfirmed;
  final bool? userCorrect;
  final String? userNotes;

  const PriceActionLabel({
    this.id,
    required this.type,
    required this.levelName,
    required this.levelPrice,
    this.candleTime = '',
    this.priceAtDetection = 0,
    this.confidence = 0,
    this.direction = '',
    this.description = '',
    this.userConfirmed = false,
    this.userCorrect,
    this.userNotes,
  });

  factory PriceActionLabel.fromJson(Map<String, dynamic> j) => PriceActionLabel(
        id: j['id'],
        type: j['type'] ?? j['label_type'] ?? '',
        levelName: j['level_name'] ?? '',
        levelPrice: (j['level_price'] ?? 0).toDouble(),
        candleTime: j['candle_time'] ?? '',
        priceAtDetection: (j['price_at_detection'] ?? j['price_at_detect'] ?? 0).toDouble(),
        confidence: (j['confidence'] ?? 0).toDouble(),
        direction: j['direction'] ?? '',
        description: j['description'] ?? '',
        userConfirmed: (j['user_confirmed'] ?? 0) == 1,
        userCorrect: j['user_correct'] == null ? null : j['user_correct'] == 1,
        userNotes: j['user_notes'],
      );
}


class PriceActionResult {
  final List<PriceActionLabel> labels;
  final Map<String, dynamic> zoneStats;
  final double vwap;
  final double atr;
  final String summary;
  final List<HistoricalCandle> candles;

  const PriceActionResult({
    this.labels = const [],
    this.zoneStats = const {},
    this.vwap = 0,
    this.atr = 0,
    this.summary = '',
    this.candles = const [],
  });

  factory PriceActionResult.fromJson(Map<String, dynamic> j) {
    final labelsList = (j['labels'] as List? ?? [])
        .map((l) => PriceActionLabel.fromJson(l as Map<String, dynamic>))
        .toList();
    final candlesList = (j['candles'] as List? ?? [])
        .map((c) => HistoricalCandle.fromJson(c as Map<String, dynamic>))
        .toList();
    return PriceActionResult(
      labels: labelsList,
      zoneStats: j['zone_stats'] as Map<String, dynamic>? ?? {},
      vwap: (j['vwap'] ?? 0).toDouble(),
      atr: (j['atr'] ?? 0).toDouble(),
      summary: j['summary'] ?? '',
      candles: candlesList,
    );
  }
}


class HistoricalCandle {
  final String date;
  final String time;
  final double open;
  final double high;
  final double low;
  final double close;
  final int volume;

  const HistoricalCandle({
    this.date = '',
    this.time = '',
    this.open = 0,
    this.high = 0,
    this.low = 0,
    this.close = 0,
    this.volume = 0,
  });

  String get dateTime => date.isNotEmpty && time.isNotEmpty ? '$date $time' : (date.isNotEmpty ? date : time);

  factory HistoricalCandle.fromJson(Map<String, dynamic> j) => HistoricalCandle(
        date: j['date'] ?? '',
        time: j['time'] ?? '',
        open: (j['open'] ?? 0).toDouble(),
        high: (j['high'] ?? 0).toDouble(),
        low: (j['low'] ?? 0).toDouble(),
        close: (j['close'] ?? 0).toDouble(),
        volume: (j['volume'] ?? 0).toInt(),
      );
}
