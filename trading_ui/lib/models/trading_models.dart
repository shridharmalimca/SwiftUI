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
  final int? signalId;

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
    this.signalId,
  });

  factory CandleModel.fromJson(Map<String, dynamic> j) => CandleModel(
        time:     j['time'] ?? '',
        open:     (j['open'] ?? 0).toDouble(),
        high:     (j['high'] ?? 0).toDouble(),
        low:      (j['low'] ?? 0).toDouble(),
        close:    (j['close'] ?? 0).toDouble(),
        volume:   (j['volume'] ?? 0).toInt(),
        zone:     j['zone'] ?? '',
        signal:   j['signal'] ?? '',
        strategy: j['strategy'] ?? '',
        reason:   j['reason'] ?? '',
        trend:    j['trend'] ?? '—',
        signalId: j['signal_id'],
      );
}

class LevelsModel {
  final String symbol;
  final String expiry;
  final Map<String, double> levels;
  final Map<String, double> prevDay;

  const LevelsModel({
    required this.symbol,
    required this.expiry,
    required this.levels,
    required this.prevDay,
  });

  factory LevelsModel.fromJson(Map<String, dynamic> j) => LevelsModel(
        symbol:  j['symbol'] ?? '',
        expiry:  j['expiry'] ?? '',
        levels:  Map<String, double>.from(
            (j['levels'] as Map? ?? {}).map((k, v) => MapEntry(k.toString(), v is num ? v.toDouble() : double.tryParse(v.toString()) ?? 0.0))),
        prevDay: Map<String, double>.from(
            (j['prev_day'] as Map? ?? {}).map((k, v) => MapEntry(k.toString(), v is num ? v.toDouble() : double.tryParse(v.toString()) ?? 0.0))),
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
