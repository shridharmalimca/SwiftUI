class OptionsConfig {
  final String underlying;
  final List<String> expiries;
  final int lotSize;
  final int strikeGap;
  final List<String> availableIndices;

  OptionsConfig({
    required this.underlying,
    required this.expiries,
    required this.lotSize,
    required this.strikeGap,
    required this.availableIndices,
  });

  factory OptionsConfig.fromJson(Map<String, dynamic> j) => OptionsConfig(
        underlying: j['underlying'] ?? 'NIFTY',
        expiries: List<String>.from(j['expiries'] ?? []),
        lotSize: j['lot_size'] ?? 1,
        strikeGap: j['strike_gap'] ?? 50,
        availableIndices: List<String>.from(j['available_indices'] ?? ['NIFTY']),
      );
}

class StrikeInfo {
  final int strike;
  final String type;
  final String symbol;
  final int token;
  final double ltp;
  final int oi;
  final int volume;

  StrikeInfo({
    required this.strike,
    required this.type,
    required this.symbol,
    required this.token,
    required this.ltp,
    required this.oi,
    required this.volume,
  });

  factory StrikeInfo.fromJson(Map<String, dynamic> j) => StrikeInfo(
        strike: j['strike'] ?? 0,
        type: j['type'] ?? '',
        symbol: j['symbol'] ?? '',
        token: j['token'] ?? 0,
        ltp: (j['ltp'] ?? 0).toDouble(),
        oi: j['oi'] ?? 0,
        volume: j['volume'] ?? 0,
      );
}

class TradePosition {
  final int id;
  final String underlying;
  final String symbol;
  final int token;
  final int strike;
  final String optionType;
  final int lots;
  final int lotSize;
  final int qty;
  final double entryPrice;
  double currentPrice;
  double? exitPrice;
  double pnl;
  double pnlTotal;
  final double tpPct;
  final double slPct;
  final double tpPrice;
  final double slPrice;
  String status;
  final String entryTime;
  String? exitTime;
  String? exitReason;
  final String orderId;

  TradePosition({
    required this.id,
    required this.underlying,
    required this.symbol,
    required this.token,
    required this.strike,
    required this.optionType,
    required this.lots,
    required this.lotSize,
    required this.qty,
    required this.entryPrice,
    required this.currentPrice,
    this.exitPrice,
    required this.pnl,
    required this.pnlTotal,
    required this.tpPct,
    required this.slPct,
    required this.tpPrice,
    required this.slPrice,
    required this.status,
    required this.entryTime,
    this.exitTime,
    this.exitReason,
    required this.orderId,
  });

  factory TradePosition.fromJson(Map<String, dynamic> j) => TradePosition(
        id: j['id'] ?? 0,
        underlying: j['underlying'] ?? '',
        symbol: j['symbol'] ?? '',
        token: j['token'] ?? 0,
        strike: j['strike'] ?? 0,
        optionType: j['option_type'] ?? '',
        lots: j['lots'] ?? 1,
        lotSize: j['lot_size'] ?? 1,
        qty: j['qty'] ?? 0,
        entryPrice: (j['entry_price'] ?? 0).toDouble(),
        currentPrice: (j['current_price'] ?? 0).toDouble(),
        exitPrice: j['exit_price']?.toDouble(),
        pnl: (j['pnl'] ?? 0).toDouble(),
        pnlTotal: (j['pnl_total'] ?? 0).toDouble(),
        tpPct: (j['tp_pct'] ?? 20).toDouble(),
        slPct: (j['sl_pct'] ?? 20).toDouble(),
        tpPrice: (j['tp_price'] ?? 0).toDouble(),
        slPrice: (j['sl_price'] ?? 0).toDouble(),
        status: j['status'] ?? 'OPEN',
        entryTime: j['entry_time'] ?? '',
        exitTime: j['exit_time'],
        exitReason: j['exit_reason'],
        orderId: j['order_id'] ?? '',
      );

  bool get isOpen => status == 'OPEN';
  bool get isProfit => pnl > 0;
}
