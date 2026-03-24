import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/trading_models.dart';
import '../models/trade_models.dart';
import '../viewmodels/strategy_viewmodel.dart';
import '../viewmodels/trade_viewmodel.dart';

class StrategyView extends StatefulWidget {
  const StrategyView({super.key});

  @override
  State<StrategyView> createState() => _StrategyViewState();
}

class _StrategyViewState extends State<StrategyView> {
  final _symbolCtrl = TextEditingController(text: 'NIFTY');
  final _tpCtrl = TextEditingController(text: '20');
  final _slCtrl = TextEditingController(text: '12');
  final _lotsCtrl = TextEditingController(text: '1');
  final _minScoreCtrl = TextEditingController(text: '50');
  int? _expandedIdx;
  final _hScrollCtrl = ScrollController();
  final _ema1Ctrl = TextEditingController(text: '5');
  final _ema2Ctrl = TextEditingController(text: '15');

  @override
  void dispose() {
    _symbolCtrl.dispose();
    _tpCtrl.dispose();
    _slCtrl.dispose();
    _lotsCtrl.dispose();
    _minScoreCtrl.dispose();
    _hScrollCtrl.dispose();
    _ema1Ctrl.dispose();
    _ema2Ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<StrategyViewModel>();
    // Select only layout-affecting fields from TradeViewModel to avoid
    // full rebuilds on every PnL tick
    final tvmHasPos = context.select<TradeViewModel, bool>((t) => t.positions.isNotEmpty);
    final tvmError = context.select<TradeViewModel, String>((t) => t.error);
    final tvmMessage = context.select<TradeViewModel, String>((t) => t.message);
    final tvmPlacing = context.select<TradeViewModel, bool>((t) => t.placingTrade);
    final tvm = context.read<TradeViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Column(
        children: [
          // 1. Trade config card (horizontal)
          _buildTradeConfigCard(tvm),
          // 2. Positions card (collapsible) or step trades
          if (vm.stepTrades.isNotEmpty)
            _buildStepTradesCard(vm)
          else if (tvmHasPos)
            Consumer<TradeViewModel>(
              builder: (_, t, __) => _buildPositionsCard(t),
            ),
          // 3. Stepper controls
          if (vm.stepperActive)
            _buildStepperBar(vm, tvm),
          // 4. Strategy config + signals
          _buildConfigBar(vm),
          _buildStatusBar(vm),
          _buildLevelsRow(vm),
          Expanded(child: _buildCandleTable(vm)),
          // Trade messages
          if (tvmError.isNotEmpty) _buildTradeMsg(tvmError, true),
          if (tvmMessage.isNotEmpty) _buildTradeMsg(tvmMessage, false),
          if (tvmPlacing)
            const LinearProgressIndicator(
                color: Color(0xFF387ADF),
                backgroundColor: Color(0xFF2A2A3E)),
        ],
      ),
    );
  }

  Future<void> _pickDate(StrategyViewModel vm) async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: vm.selectedDate ?? now,
      firstDate: now.subtract(const Duration(days: 365)),
      lastDate: now,
      builder: (context, child) => Theme(
        data: ThemeData.dark().copyWith(
          colorScheme: const ColorScheme.dark(
            primary: Color(0xFF387ADF),
            surface: Color(0xFF16213E),
          ),
        ),
        child: child!,
      ),
    );
    if (picked != null) {
      vm.setDate(picked);
      vm.loadCandles();
    }
  }

  // ── Config Bar ─────────────────────────────────────────────────────────────

  Widget _buildConfigBar(StrategyViewModel vm) => Container(
        color: const Color(0xFF16213E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            // Symbol
            SizedBox(
              width: 120,
              child: TextField(
                controller: _symbolCtrl,
                style: const TextStyle(color: Colors.white, fontSize: 14),
                decoration: _inputDeco('Symbol'),
                onSubmitted: (v) => vm.setSymbol(v),
              ),
            ),
            const SizedBox(width: 8),
            // Exchange
            _dropdown<String>(
              value: vm.exchange,
              items: const ['NFO', 'NSE', 'BSE'],
              label: 'Exchange',
              onChanged: (v) => vm.setExchange(v!),
            ),
            const SizedBox(width: 8),
            // Interval
            _dropdown<int>(
              value: vm.interval,
              items: const [1, 3, 5, 15, 30, 60],
              label: 'Interval',
              onChanged: (v) => vm.setInterval(v!),
              display: (v) => '${v}m',
            ),
            const SizedBox(width: 8),
            // EMA periods
            SizedBox(
              width: 52,
              child: TextField(
                controller: _ema1Ctrl,
                style: const TextStyle(color: Colors.white, fontSize: 14),
                decoration: _inputDeco('EMA1'),
                keyboardType: TextInputType.number,
                onSubmitted: (v) { final n = int.tryParse(v); if (n != null && n > 0) vm.setEma1(n); },
              ),
            ),
            const SizedBox(width: 4),
            SizedBox(
              width: 52,
              child: TextField(
                controller: _ema2Ctrl,
                style: const TextStyle(color: Colors.white, fontSize: 14),
                decoration: _inputDeco('EMA2'),
                keyboardType: TextInputType.number,
                onSubmitted: (v) { final n = int.tryParse(v); if (n != null && n > 0) vm.setEma2(n); },
              ),
            ),
            const SizedBox(width: 8),
            // Date picker for historical candles
            InkWell(
              onTap: () => _pickDate(vm),
              borderRadius: BorderRadius.circular(8),
              child: Container(
                height: 36,
                padding: const EdgeInsets.symmetric(horizontal: 10),
                decoration: BoxDecoration(
                  color: const Color(0xFF0F0F1E),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: vm.selectedDate != null
                        ? const Color(0xFF387ADF)
                        : const Color(0xFF2D3561),
                  ),
                ),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  Icon(Icons.calendar_today, size: 14,
                      color: vm.selectedDate != null ? const Color(0xFF387ADF) : Colors.white54),
                  const SizedBox(width: 6),
                  Text(
                    vm.selectedDate != null
                        ? '${vm.selectedDate!.year}-${vm.selectedDate!.month.toString().padLeft(2, '0')}-${vm.selectedDate!.day.toString().padLeft(2, '0')}'
                        : 'Today',
                    style: TextStyle(
                      color: vm.selectedDate != null ? const Color(0xFF387ADF) : Colors.white,
                      fontSize: 13,
                    ),
                  ),
                  if (vm.selectedDate != null) ...[
                    const SizedBox(width: 4),
                    InkWell(
                      onTap: () { vm.clearDate(); vm.loadCandles(); },
                      child: const Icon(Icons.close, size: 14, color: Colors.white38),
                    ),
                  ],
                ]),
              ),
            ),
            const Spacer(),
            // Action buttons
            _actionBtn('Load', Icons.refresh, const Color(0xFF387ADF),
                () {
                  vm.setSymbol(_symbolCtrl.text.trim());
                  vm.loadCandles();
                  context.read<TradeViewModel>().setIndex(_symbolCtrl.text.trim().toUpperCase());
                }),
            const SizedBox(width: 8),
            if (vm.liveActive)
              _actionBtn('Stop Live', Icons.stop, Colors.red.shade700, vm.stopLive)
            else
              _actionBtn('Go Live', Icons.stream, const Color(0xFF00C897),
                  () { final t = context.read<TradeViewModel>(); vm.setSymbol(_symbolCtrl.text.trim()); vm.clearDate(); vm.startLive(tpPct: t.tpPct, slPct: t.slPct, lots: t.lots, minScore: t.minScore, closeOnOpposite: t.closeOnOpposite); }),
          ],
        ),
      );

  // ── Status Bar ─────────────────────────────────────────────────────────────

  Widget _buildStatusBar(StrategyViewModel vm) => Container(
        color: const Color(0xFF0F0F1E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
        child: Row(
          children: [
            if (vm.liveActive)
              const Padding(
                padding: EdgeInsets.only(right: 8),
                child: SizedBox(width: 10, height: 10,
                    child: CircularProgressIndicator(strokeWidth: 2, color: Color(0xFF00C897))),
              ),
            Expanded(
              child: Text(vm.statusMsg,
                  style: const TextStyle(color: Colors.white54, fontSize: 12)),
            ),
            if (vm.ltp > 0) ...[
              Text('LTP: ',
                  style: const TextStyle(color: Colors.white38, fontSize: 12)),
              Text(vm.ltp.toStringAsFixed(2),
                  style: const TextStyle(color: Colors.white, fontSize: 14,
                      fontWeight: FontWeight.bold)),
              const SizedBox(width: 8),
              _zoneBadge(vm.ltpZone, small: true),
            ],
          ],
        ),
      );

  // ── Camarilla Levels Row ───────────────────────────────────────────────────

  Widget _buildLevelsRow(StrategyViewModel vm) {
    final lv = vm.levels;
    if (lv == null) return const SizedBox.shrink();

    final levels = lv.levels;
    final keyOrder = ['H7', 'H6', 'H5', 'H4', 'H3', 'PP', 'TC', 'BC', 'S3', 'S4', 'S5', 'S6', 'S7'];
    final bullColor = const Color(0xFF00C897);
    final bearColor = const Color(0xFFFF5252);
    final neutColor = Colors.white54;

    Color levelColor(String k) {
      if (k.startsWith('H')) return bullColor;
      if (k.startsWith('S')) return bearColor;
      return neutColor;
    }

    return Container(
      color: const Color(0xFF16213E),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text('${lv.symbol}  Camarilla Levels',
                  style: const TextStyle(color: Colors.white70, fontSize: 12,
                      fontWeight: FontWeight.w600)),
              if (lv.expiry.isNotEmpty) ...[
                const SizedBox(width: 8),
                Text('Exp: ${lv.expiry}',
                    style: const TextStyle(color: Colors.white38, fontSize: 11)),
              ],
            ],
          ),
          const SizedBox(height: 6),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: keyOrder
                  .where((k) => levels.containsKey(k))
                  .map((k) => Padding(
                        padding: const EdgeInsets.only(right: 12),
                        child: Column(children: [
                          Text(k,
                              style: TextStyle(color: levelColor(k),
                                  fontSize: 11, fontWeight: FontWeight.bold)),
                          const SizedBox(height: 2),
                          Text(levels[k]!.toStringAsFixed(2),
                              style: const TextStyle(color: Colors.white, fontSize: 13)),
                        ]),
                      ))
                  .toList(),
            ),
          ),
        ],
      ),
    );
  }

  // ── Candle Table ───────────────────────────────────────────────────────────

  Widget _buildCandleTable(StrategyViewModel vm) {
    if (vm.loading) {
      return const Center(
          child: CircularProgressIndicator(color: Color(0xFF387ADF)));
    }
    if (vm.candles.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.bar_chart, color: Colors.white24, size: 64),
            const SizedBox(height: 16),
            const Text('No candles loaded',
                style: TextStyle(color: Colors.white38, fontSize: 16)),
            const SizedBox(height: 8),
            const Text('Press Load or Go Live to start',
                style: TextStyle(color: Colors.white24, fontSize: 13)),
          ],
        ),
      );
    }

  final cols = ['Time', 'Close', 'Vol', 'Level', 'OI Activity', 'Zone', 'Signal', 'PA', 'L.Signal', 'VWAP\u03c3', 'StochRSI', 'Reversal', 'Fib', 'E${vm.ema1}/E${vm.ema2}', 'VWAP', 'EMA', 'Reason'];
    return Column(
      children: [
        // Live candle banner (when live feed is active)
        if (vm.liveActive && vm.ltp > 0) _buildLiveCandle(vm),
        // Scrollable header + rows
        Expanded(
          child: Scrollbar(
            controller: _hScrollCtrl,
            thumbVisibility: true,
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              controller: _hScrollCtrl,
              child: SizedBox(
                width: 2085,
              child: Column(
                children: [
                  _tableRow(cells: cols, header: true),
                  const Divider(height: 1, color: Color(0xFF2D3561)),
                  Expanded(
                    child: ListView.builder(
            addAutomaticKeepAlives: false,
            addRepaintBoundaries: true,
            itemCount: vm.candles.length + (vm.liveActive && vm.liveCurrentCandle != null ? 1 : 0),
            itemBuilder: (_, i) {
              final hasLiveCandle = vm.liveActive && vm.liveCurrentCandle != null;
              // First row is the live forming candle
              if (hasLiveCandle && i == 0) {
                final c = vm.liveCurrentCandle!;
                return RepaintBoundary(
                  child: _candleRow(c, isLive: true),
                );
              }
              final adjustedI = hasLiveCandle ? i - 1 : i;
              final realIdx = vm.candles.length - 1 - adjustedI;
              final c = vm.candles[realIdx];
              final isExpanded = _expandedIdx == realIdx;
              final isStep = vm.stepperActive && realIdx == vm.stepIndex;
              final isFuture = vm.stepperActive && realIdx > vm.stepIndex && vm.stepIndex >= 0;
              return RepaintBoundary(
                child: Column(
                  children: [
                    Opacity(
                      opacity: isFuture ? 0.25 : 1.0,
                      child: InkWell(
                        onTap: c.reason.isNotEmpty
                            ? () => setState(() => _expandedIdx = isExpanded ? null : realIdx)
                            : null,
                        child: Container(
                          decoration: isStep ? BoxDecoration(
                            border: Border.all(color: const Color(0xFF387ADF), width: 1.5),
                            borderRadius: BorderRadius.circular(2),
                          ) : null,
                          child: _candleRow(c, highlight: isExpanded || isStep),
                        ),
                      ),
                    ),
                    if (isExpanded) _buildCandleDetail(c),
                  ],
                ),
              );
            },
          ),
        ),
                ],
              ),
            ),
          ),
          ),
        ),
      ],
    );
  }

  // ── Live Candle Banner ────────────────────────────────────────────────────

  Widget _buildLiveCandle(StrategyViewModel vm) {
    final lastCandle = vm.candles.isNotEmpty ? vm.candles.last : null;
    return Container(
      color: const Color(0xFF1A2744),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      child: Row(
        children: [
          Container(
            width: 8, height: 8,
            decoration: BoxDecoration(
              color: const Color(0xFF00C897),
              shape: BoxShape.circle,
              boxShadow: [BoxShadow(color: const Color(0xFF00C897).withOpacity(0.5), blurRadius: 4)],
            ),
          ),
          const SizedBox(width: 8),
          const Text('LIVE', style: TextStyle(color: Color(0xFF00C897), fontSize: 10,
              fontWeight: FontWeight.bold, letterSpacing: 1)),
          const SizedBox(width: 12),
          Text('LTP: ${vm.ltp.toStringAsFixed(2)}',
              style: const TextStyle(color: Colors.white, fontSize: 13, fontWeight: FontWeight.bold)),
          const SizedBox(width: 16),
          if (vm.ltpZone.isNotEmpty) ...[
            _zoneBadge(vm.ltpZone, small: true),
            const SizedBox(width: 16),
          ],
          if (lastCandle != null) ...[
            Text('Last: ${lastCandle.time}',
                style: const TextStyle(color: Colors.white38, fontSize: 11)),
            const SizedBox(width: 8),
            Text('O:${lastCandle.open.toStringAsFixed(0)} H:${lastCandle.high.toStringAsFixed(0)} '
                'L:${lastCandle.low.toStringAsFixed(0)} C:${lastCandle.close.toStringAsFixed(0)}',
                style: const TextStyle(color: Colors.white54, fontSize: 11)),
          ],
          if (lastCandle != null && lastCandle.signal.isNotEmpty) ...[
            const SizedBox(width: 12),
            Text(lastCandle.signal,
                style: TextStyle(
                    color: _signalColor(lastCandle.signal),
                    fontSize: 12, fontWeight: FontWeight.bold)),
          ],
          // Show live trades count
          if (vm.stepTrades.any((t) => t['status'] == 'OPEN')) ...[
            const SizedBox(width: 16),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              decoration: BoxDecoration(
                color: Colors.amber.withOpacity(0.2),
                borderRadius: BorderRadius.circular(4),
              ),
              child: Text('${vm.stepTrades.where((t) => t['status'] == 'OPEN').length} OPEN',
                  style: const TextStyle(color: Colors.amber, fontSize: 10, fontWeight: FontWeight.bold)),
            ),
          ],
          // Show live CE/PE strikes + option prices
          if (vm.liveCeStrike > 0) ...[
            const SizedBox(width: 16),
            Text('CE ${vm.liveCeStrike}: ₹${vm.liveCeLtp.toStringAsFixed(1)}',
                style: const TextStyle(color: Color(0xFF00C897), fontSize: 10, fontWeight: FontWeight.bold)),
          ],
          if (vm.livePeStrike > 0) ...[
            const SizedBox(width: 10),
            Text('PE ${vm.livePeStrike}: ₹${vm.livePeLtp.toStringAsFixed(1)}',
                style: const TextStyle(color: Color(0xFFFF5252), fontSize: 10, fontWeight: FontWeight.bold)),
          ],
        ],
      ),
    );
  }

  // ── Expanded Candle Detail ────────────────────────────────────────────────

  Widget _buildCandleDetail(CandleModel c) {
    final vm = context.read<StrategyViewModel>();
    return Container(
      color: const Color(0xFF0F0F23),
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            const Text('Zone: ', style: TextStyle(color: Colors.white38, fontSize: 11)),
            _zoneBadge(c.zone),
            const SizedBox(width: 16),
            const Text('Signal: ', style: TextStyle(color: Colors.white38, fontSize: 11)),
            Text(c.signal,
                style: TextStyle(color: _signalColor(c.signal), fontSize: 12,
                    fontWeight: FontWeight.bold)),
            const SizedBox(width: 16),
            const Text('Strategy: ', style: TextStyle(color: Colors.white38, fontSize: 11)),
            Text(c.strategy, style: const TextStyle(color: Colors.white70, fontSize: 12)),
          ]),
          const SizedBox(height: 8),
          const Text('📋 Signal Condition',
              style: TextStyle(color: Color(0xFF387ADF), fontSize: 11, fontWeight: FontWeight.bold)),
          const SizedBox(height: 4),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: const Color(0xFF1A1A2E),
              borderRadius: BorderRadius.circular(6),
              border: Border.all(color: const Color(0xFF2D3561).withOpacity(0.5)),
            ),
            child: SelectableText(c.reason,
                style: const TextStyle(color: Colors.white60, fontSize: 12, height: 1.4)),
          ),
          if (c.signal == 'BUY' || c.signal == 'SELL') ...[
            const SizedBox(height: 8),
            const Text('📝 Mark Outcome',
                style: TextStyle(color: Color(0xFF387ADF), fontSize: 11, fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            Row(children: [
              _outcomeBtn('✓ Hit Target', const Color(0xFF00C897), () {
                if (c.signalId != null) vm.recordOutcome(c.signalId!, 'hit_target');
              }),
              const SizedBox(width: 8),
              _outcomeBtn('✗ Hit Stop', const Color(0xFFFF5252), () {
                if (c.signalId != null) vm.recordOutcome(c.signalId!, 'hit_stop');
              }),
              const SizedBox(width: 8),
              _outcomeBtn('⏱ Expired', Colors.orange, () {
                if (c.signalId != null) vm.recordOutcome(c.signalId!, 'expired');
              }),
              if (c.signalId == null) ...[
                const SizedBox(width: 12),
                const Text('(rule-based signal, not logged to DB)',
                    style: TextStyle(color: Colors.white24, fontSize: 10)),
              ],
            ]),
          ],
        ],
      ),
    );
  }

  Widget _outcomeBtn(String label, Color color, VoidCallback onTap) =>
      OutlinedButton(
        onPressed: onTap,
        style: OutlinedButton.styleFrom(
          foregroundColor: color,
          side: BorderSide(color: color.withOpacity(0.5)),
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
          minimumSize: Size.zero,
          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
        ),
        child: Text(label, style: const TextStyle(fontSize: 11)),
      );

  Widget _tableRow({required List<String> cells, bool header = false}) => Container(
          color: header ? const Color(0xFF0F0F23) : Colors.transparent,
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
          child: Row(
            children: [
              _cell(cells[0], 130,  header: header),   // Time
              _cell(cells[1], 72,   header: header),   // Close
              _cell(cells[2], 120,  header: header),   // Vol
              _cell(cells[3], 150,  header: header),   // Level
              _cell(cells[4], 150,  header: header),   // OI Activity
              _cell(cells[5], 120,  header: header),   // Zone
              _cell(cells[6], 80,   header: header),   // Signal
              _cell(cells[7], 90,   header: header),   // PA
              _cell(cells[8], 170,  header: header),   // L.Signal
              _cell(cells[9], 130,  header: header),   // VWAPσ
              _cell(cells[10], 80,   header: header),  // StochRSI
              _cell(cells[11], 80,  header: header),   // Reversal
              _cell(cells[12], 120,  header: header),  // Fib
              _cell(cells[13], 110, header: header),   // EMA Val
              _cell(cells[14], 100, header: header),   // VWAP
              _cell(cells[15], 100, header: header),   // EMA
              SizedBox(width: 200, child: Text(cells[16],
                  style: TextStyle(
                      color: header ? Colors.white70 : Colors.white54,
                      fontSize: header ? 11 : 12,
                      fontWeight: header ? FontWeight.bold : FontWeight.normal))),
            ],
          ),
        );

  Widget _candleRow(CandleModel c, {bool highlight = false, bool isLive = false}) {
    final sigColor = _signalColor(c.signal);
    final volColor = c.volSignal.contains('BUY')
        ? const Color(0xFF00C897)
        : c.volSignal.contains('SELL')
            ? const Color(0xFFFF5252)
            : c.volSignal.contains('LOW')
                ? Colors.white24
                : Colors.white38;
    final oiColor = c.oiSignal.contains('Long Build') || c.oiSignal.contains('Short Cover')
        ? const Color(0xFF00C897)
        : c.oiSignal.contains('Short Build') || c.oiSignal.contains('Long Unwind')
            ? const Color(0xFFFF5252)
            : Colors.white38;
    final lsColor = c.levelSignal.contains('SELL') || c.levelSignal.contains('Breakdown')
        ? const Color(0xFFFF5252)
        : c.levelSignal.contains('BUY') || c.levelSignal.contains('Breakout')
            ? const Color(0xFF00C897)
            : Colors.white54;
    return Container(
        decoration: BoxDecoration(
          color: highlight ? const Color(0xFF16213E) : Colors.transparent,
          border: Border(bottom: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.3))),
        ),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
        child: Row(
          children: [
            _cell(isLive ? '🔄 ${c.time}' : c.time, 130, color: isLive ? const Color(0xFF00C897) : null),
            _cell(c.close.toStringAsFixed(2),    72, bold: true),
            _bdCell(c.volSignal != '—' ? c.volSignal : c.volume > 0 ? _fmtVol(c.volume) : '—', 120, c.scoreBd, 'volume', color: volColor),
            _bdCell2(c.levelTag,                 150, c.scoreBd, 'lvl_brk', 'flip', color: c.levelTag.contains('Fresh') ? const Color(0xFF00C897) : c.levelTag.contains('Flip') ? Colors.amber : c.levelTag.contains('Weak') ? const Color(0xFFFF5252) : Colors.white54, bold: c.levelTag.isNotEmpty),
            _bdCell(c.oiSignal,                  150, c.scoreBd, 'oi', color: oiColor, bold: !c.oiSignal.contains('—')),
            _bdZoneCell(c.zone,                  120, c.scoreBd),
            _bdSignalCell(c.signal, sigColor,     80, c.scoreBd),
            _paCell(c.paSignal, 90),
            _bdCell(c.levelSignal,               170, c.scoreBd, 'lvl_sig', color: lsColor, bold: c.levelSignal.isNotEmpty),
            _vwapBandCell(c.vwapBandSignal, 130),
            _stochRsiCell(c.stochRsiSignal, 80),
            _reversalCell(c.reversalSignal, 80),
            _fibCell(c.fibSignal, 120),
            _emaValCell(c.ema1Val, c.ema2Val, 110),
            _vwapCell(c.vwapSignal, 100),
            _emaCell(c.emaSignal, 100),
            SizedBox(width: 200, child: Text(c.reason,
                style: const TextStyle(color: Colors.white54, fontSize: 11),
                overflow: TextOverflow.ellipsis)),
          ],
        ),
    );
  }

  // Fibonacci golden-level signal badge — only show actual Buy/Sell signals
  Widget _fibCell(String text, double w) {
    if (text.isEmpty) return SizedBox(width: w);
    final isCont  = text.contains('Continue');
    final isConsol= text.contains('Consolidation');
    // Show only actual Buy/Sell/Flip signals, hide Continue & Consolidation
    if (isCont || isConsol) return SizedBox(width: w);
    final isBuy   = text.contains('Buy');
    final isFlip  = text.contains('Flip');
    final Color fg = isBuy
            ? const Color(0xFF00C897)
            : const Color(0xFFFF5252);
    final double alpha = isFlip ? 0.25 : 0.12;
    return SizedBox(
      width: w,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
        decoration: BoxDecoration(
          color: fg.withValues(alpha: alpha),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: fg.withValues(alpha: isFlip ? 0.8 : 0.5)),
        ),
        child: Text(text,
            style: TextStyle(color: fg, fontSize: 10,
                fontWeight: isFlip ? FontWeight.bold : FontWeight.w500),
            overflow: TextOverflow.ellipsis),
      ),
    );
  }

  // VWAP signal badge — breakout / breakdown / near / above / below
  Widget _vwapCell(String text, double w) {
    if (text.isEmpty) return SizedBox(width: w);
    final isBo   = text.contains('BO');
    final isBd   = text.contains('BD');
    final isNear  = text.contains('Near');
    final isAbove = text == 'Above';
    final isBelow = text == 'Below';
    // Subdued text for mere position (Above/Below)
    if (isAbove || isBelow) {
      return SizedBox(
        width: w,
        child: Text(text,
            style: TextStyle(color: isAbove ? Colors.green.shade300 : Colors.red.shade300,
                fontSize: 10),
            overflow: TextOverflow.ellipsis),
      );
    }
    final Color fg = isBo
        ? const Color(0xFF00C897)
        : isBd
            ? const Color(0xFFFF5252)
            : const Color(0xFFFFD740);
    return SizedBox(
      width: w,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
        decoration: BoxDecoration(
          color: fg.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: fg.withValues(alpha: 0.5)),
        ),
        child: Text(text,
            style: TextStyle(color: fg, fontSize: 10, fontWeight: FontWeight.w500),
            overflow: TextOverflow.ellipsis),
      ),
    );
  }

  // EMA band position — Above/Below EMA<N>, In Band, Above/Below Band
  Widget _emaValCell(double ema1, double ema2, double w) {
    if (ema1 == 0 && ema2 == 0) return SizedBox(width: w);
    final e1 = ema1.toStringAsFixed(1);
    final e2 = ema2.toStringAsFixed(1);
    return SizedBox(
      width: w,
      child: RichText(
        overflow: TextOverflow.ellipsis,
        text: TextSpan(children: [
          TextSpan(text: e1, style: const TextStyle(color: Colors.green, fontSize: 10)),
          const TextSpan(text: ' / ', style: TextStyle(color: Colors.white38, fontSize: 10)),
          TextSpan(text: e2, style: const TextStyle(color: Colors.red, fontSize: 10)),
        ]),
      ),
    );
  }

  Widget _emaCell(String text, double w) {
    if (text.isEmpty) return SizedBox(width: w);
    final isTouch  = text.contains('EMA') && !text.contains('Band');
    final isInBand = text == 'In Band';
    final isAboveBand = text == 'Above Band';
    final isBelowBand = text == 'Below Band';
    final isAboveEma = isTouch && text.startsWith('Above');
    final isBelowEma = isTouch && text.startsWith('Below');
    if (isAboveBand || isBelowBand) {
      return SizedBox(
        width: w,
        child: Text(text,
            style: TextStyle(color: isAboveBand ? Colors.green.shade300 : Colors.red.shade300,
                fontSize: 10),
            overflow: TextOverflow.ellipsis),
      );
    }
    final Color fg = isAboveEma
        ? const Color(0xFF66BB6A)   // green for above EMA touch
        : isBelowEma
            ? const Color(0xFFEF5350)  // red for below EMA touch
            : isInBand
                ? const Color(0xFF64B5F6)
                : Colors.white38;
    return SizedBox(
      width: w,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
        decoration: BoxDecoration(
          color: fg.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: fg.withValues(alpha: 0.5)),
        ),
        child: Text(text,
            style: TextStyle(color: fg, fontSize: 10, fontWeight: FontWeight.w500),
            overflow: TextOverflow.ellipsis),
      ),
    );
  }

  // Breakdown-aware cell: shows "value (±pts)" with colored pts suffix
  Widget _bdCell(String text, double w, Map<String, int> bd, String key,
      {Color? color, bool bold = false}) {
    final v = bd[key] ?? 0;
    if (v == 0) return _cell(text, w, color: color, bold: bold);
    final ptColor = v > 0 ? const Color(0xFFFF5252) : const Color(0xFF00C897);
    final ptText = v > 0 ? '($v)' : '($v)';
    return SizedBox(
      width: w,
      child: RichText(
        overflow: TextOverflow.ellipsis,
        text: TextSpan(children: [
          TextSpan(text: text, style: TextStyle(color: color ?? Colors.white54, fontSize: 12,
              fontWeight: bold ? FontWeight.bold : FontWeight.normal)),
          TextSpan(text: ' $ptText', style: TextStyle(color: ptColor, fontSize: 9, fontWeight: FontWeight.bold)),
        ]),
      ),
    );
  }

  // Breakdown cell combining two keys (e.g. lvl_brk + flip)
  Widget _bdCell2(String text, double w, Map<String, int> bd, String k1, String k2,
      {Color? color, bool bold = false}) {
    final v = (bd[k1] ?? 0) + (bd[k2] ?? 0);
    if (v == 0) return _cell(text, w, color: color, bold: bold);
    final ptColor = v > 0 ? const Color(0xFFFF5252) : const Color(0xFF00C897);
    return SizedBox(
      width: w,
      child: RichText(
        overflow: TextOverflow.ellipsis,
        text: TextSpan(children: [
          TextSpan(text: text, style: TextStyle(color: color ?? Colors.white54, fontSize: 12,
              fontWeight: bold ? FontWeight.bold : FontWeight.normal)),
          TextSpan(text: ' ($v)', style: TextStyle(color: ptColor, fontSize: 9, fontWeight: FontWeight.bold)),
        ]),
      ),
    );
  }

  // Stochastic RSI signal cell
  Widget _stochRsiCell(String signal, double w) {
    if (signal.isEmpty) return SizedBox(width: w, child: const Text('—', style: TextStyle(color: Colors.white24, fontSize: 11)));
    final Color color;
    if (signal.contains('Buy')) {
      color = const Color(0xFF00C897);
    } else if (signal.contains('Sell')) {
      color = const Color(0xFFFF5252);
    } else if (signal.contains('Oversold')) {
      color = const Color(0xFF81C784);
    } else if (signal.contains('Overbought')) {
      color = const Color(0xFFEF9A9A);
    } else {
      color = Colors.white54;
    }
    final label = signal.replaceAll('🟢 ', '').replaceAll('🔴 ', '');
    return SizedBox(
      width: w,
      child: Text(label,
        style: TextStyle(color: color, fontSize: 11, fontWeight: signal.contains('Buy') || signal.contains('Sell') ? FontWeight.bold : FontWeight.normal),
        overflow: TextOverflow.ellipsis),
    );
  }

  // Reversal confluence signal cell — only shows Buy/Sell when high-probability reversal detected
  Widget _reversalCell(String signal, double w) {
    if (signal.isEmpty) return SizedBox(width: w);
    final isBuy = signal.contains('Buy');
    final color = isBuy ? const Color(0xFF00C897) : const Color(0xFFFF5252);
    final label = isBuy ? 'Buy' : 'Sell';
    return SizedBox(
      width: w,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(
          color: color.withOpacity(0.15),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withOpacity(0.5)),
        ),
        child: Text(label,
          style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.bold),
          textAlign: TextAlign.center),
      ),
    );
  }

  // Price Action structure cell
  Widget _paCell(String signal, double w) {
    if (signal.isEmpty) return SizedBox(width: w, child: const Text('—', style: TextStyle(color: Colors.white38, fontSize: 11)));
    final Color color;
    final bool bold;
    if (signal.contains('BOS Buy') || signal.contains('Rev Buy')) {
      color = const Color(0xFF00C897);
      bold = true;
    } else if (signal.contains('BOS Sell') || signal.contains('Rev Sell')) {
      color = const Color(0xFFFF5252);
      bold = true;
    } else if (signal.contains('Cont Buy')) {
      color = const Color(0xFF81C784);
      bold = true;
    } else if (signal.contains('Cont Sell')) {
      color = const Color(0xFFEF9A9A);
      bold = true;
    } else if (signal.contains('PB Buy')) {
      color = const Color(0xFF81C784);
      bold = false;
    } else if (signal.contains('PB Sell')) {
      color = const Color(0xFFEF9A9A);
      bold = false;
    } else {
      color = Colors.white54;
      bold = false;
    }
    final label = signal.replaceAll('🟢 ', '').replaceAll('🔴 ', '');
    return SizedBox(
      width: w,
      child: Text(label, style: TextStyle(color: color, fontSize: 11, fontWeight: bold ? FontWeight.bold : FontWeight.normal),
        overflow: TextOverflow.ellipsis),
    );
  }

  // VWAP σ band signal cell
  Widget _vwapBandCell(String signal, double w) {
    if (signal.isEmpty) return SizedBox(width: w, child: const Text('—', style: TextStyle(color: Colors.white38, fontSize: 11)));
    final Color color;
    if (signal.contains('(Sell)') || signal.contains('Rev Sell')) {
      color = const Color(0xFFFF5252);
    } else if (signal.contains('(Buy)') || signal.contains('Rev Buy')) {
      color = const Color(0xFF00C897);
    } else {
      color = Colors.white54;
    }
    final label = signal.replaceAll('🟢 ', '').replaceAll('🔴 ', '');
    return SizedBox(
      width: w,
      child: Text(label,
        style: TextStyle(color: color, fontSize: 11, fontWeight: signal.contains('Rev') || signal.contains('Ride') || signal.contains('Reject') ? FontWeight.bold : FontWeight.normal),
        overflow: TextOverflow.ellipsis),
    );
  }

  // Zone cell with breakdown
  Widget _bdZoneCell(String zone, double w, Map<String, int> bd) {
    final v = bd['zone'] ?? 0;
    if (v == 0) return SizedBox(width: w, child: _zoneBadge(zone, small: true));
    final ptColor = v > 0 ? const Color(0xFFFF5252) : const Color(0xFF00C897);
    return SizedBox(
      width: w,
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        _zoneBadge(zone, small: true),
        const SizedBox(width: 2),
        Text('($v)', style: TextStyle(color: ptColor, fontSize: 9, fontWeight: FontWeight.bold)),
      ]),
    );
  }

  // Signal cell with breakdown
  Widget _bdSignalCell(String signal, Color sigColor, double w, Map<String, int> bd) {
    final v = bd['strat'] ?? 0;
    if (v == 0) return SizedBox(width: w, child: Text(signal, style: TextStyle(color: sigColor, fontSize: 12, fontWeight: FontWeight.bold)));
    final ptColor = v > 0 ? const Color(0xFFFF5252) : const Color(0xFF00C897);
    return SizedBox(
      width: w,
      child: RichText(text: TextSpan(children: [
        TextSpan(text: signal, style: TextStyle(color: sigColor, fontSize: 12, fontWeight: FontWeight.bold)),
        TextSpan(text: ' ($v)', style: TextStyle(color: ptColor, fontSize: 9, fontWeight: FontWeight.bold)),
      ])),
    );
  }

  // Candle pattern cell with color coding
  Widget _patternCell(String pattern, double w) {
    if (pattern.isEmpty) return SizedBox(width: w);
    final isBull = pattern.contains('Bull') || pattern.contains('Hammer');
    final color = isBull ? const Color(0xFF00C897) : const Color(0xFFFF5252);
    return SizedBox(
      width: w,
      child: Text(pattern,
          style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.bold),
          overflow: TextOverflow.ellipsis),
    );
  }

  String _fmtVol(int v) {
    if (v >= 1000000) return '${(v / 1000000).toStringAsFixed(1)}M';
    if (v >= 1000) return '${(v ~/ 1000)}K';
    return '$v';
  }

  Widget _cell(String text, double width, {bool header = false, Color? color, bool bold = false}) =>
      SizedBox(
        width: width,
        child: Text(
          text,
          style: TextStyle(
            color: color ?? (header ? Colors.white70 : Colors.white),
            fontSize: header ? 11 : 12,
            fontWeight: (header || bold) ? FontWeight.bold : FontWeight.normal,
          ),
          overflow: TextOverflow.ellipsis,
        ),
      );

  // ── Helpers ────────────────────────────────────────────────────────────────

  Widget _zoneBadge(String zone, {bool small = false}) {
    if (zone.isEmpty) return const SizedBox.shrink();
    final color = zone.startsWith('H') || zone == 'ABOVE_H7'
        ? const Color(0xFF00C897)
        : zone.startsWith('S') || zone == 'BELOW_S7'
            ? const Color(0xFFFF5252)
            : Colors.white38;
    final text = zone.replaceAll('_', ' ');
    return Container(
      padding: EdgeInsets.symmetric(horizontal: small ? 4 : 6, vertical: small ? 2 : 3),
      decoration: BoxDecoration(
        color: color.withOpacity(0.12),
        borderRadius: BorderRadius.circular(4),
        border: Border.all(color: color.withOpacity(0.3)),
      ),
      child: Text(text,
          style: TextStyle(color: color, fontSize: small ? 9 : 11,
              fontWeight: FontWeight.w600),
          overflow: TextOverflow.ellipsis),
    );
  }

  Color _signalColor(String signal) {
    switch (signal) {
      case 'BUY':  return const Color(0xFF00C897);
      case 'SELL': return const Color(0xFFFF5252);
      default:     return Colors.white38;
    }
  }

  InputDecoration _inputDeco(String label) => InputDecoration(
        labelText: label,
        labelStyle: const TextStyle(color: Colors.white54, fontSize: 12),
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
        filled: true,
        fillColor: const Color(0xFF0F0F1E),
        border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(8),
            borderSide: const BorderSide(color: Color(0xFF2D3561))),
        enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(8),
            borderSide: const BorderSide(color: Color(0xFF2D3561))),
        focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(8),
            borderSide: const BorderSide(color: Color(0xFF387ADF))),
      );

  Widget _dropdown<T>({
    required T value,
    required List<T> items,
    required String label,
    required ValueChanged<T?> onChanged,
    String Function(T)? display,
  }) =>
      Container(
        height: 36,
        padding: const EdgeInsets.symmetric(horizontal: 8),
        decoration: BoxDecoration(
          color: const Color(0xFF0F0F1E),
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: const Color(0xFF2D3561)),
        ),
        child: DropdownButtonHideUnderline(
          child: DropdownButton<T>(
            value: value,
            dropdownColor: const Color(0xFF16213E),
            style: const TextStyle(color: Colors.white, fontSize: 13),
            items: items
                .map((v) => DropdownMenuItem<T>(
                    value: v,
                    child: Text(display != null ? display(v) : v.toString())))
                .toList(),
            onChanged: onChanged,
          ),
        ),
      );

  Widget _actionBtn(String label, IconData icon, Color color, VoidCallback onTap) =>
      ElevatedButton.icon(
        onPressed: onTap,
        icon: Icon(icon, size: 16),
        label: Text(label, style: const TextStyle(fontSize: 13)),
        style: ElevatedButton.styleFrom(
          backgroundColor: color,
          foregroundColor: Colors.white,
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
          minimumSize: Size.zero,
          tapTargetSize: MaterialTapTargetSize.shrinkWrap,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
        ),
      );

  // ── Trade Config Card ─────────────────────────────────────────────────────

  Widget _buildTradeConfigCard(TradeViewModel tvm) {
    final cfg = tvm.config;
    final vm = context.read<StrategyViewModel>();
    // Sync trade index with strategy symbol
    if (tvm.selectedIndex != vm.symbol) {
      WidgetsBinding.instance.addPostFrameCallback((_) => tvm.setIndex(vm.symbol));
    }
    return Container(
      color: const Color(0xFF0F0F1E),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          children: [
            const Icon(Icons.swap_vert, color: Color(0xFF387ADF), size: 16),
            const SizedBox(width: 8),
            // Show current symbol (read-only chip)
            _tradeChip(vm.symbol, const Color(0xFF387ADF)),
            const SizedBox(width: 10),
            // Expiry
            _tradeDropdown(
              label: 'Expiry',
              value: tvm.selectedExpiry.isNotEmpty ? tvm.selectedExpiry : null,
              items: cfg?.expiries ?? [],
              onChanged: (v) => tvm.setExpiry(v!),
            ),
            const SizedBox(width: 10),
            // OTM
            _tradeDropdown(
              label: 'OTM',
              value: tvm.otmLevel.toString(),
              items: List.generate(10, (i) => '${i + 1}'),
              onChanged: (v) => tvm.setOtmLevel(int.parse(v!)),
            ),
            const SizedBox(width: 10),
            // Lots
            _tradeField('Lots', _lotsCtrl, 50,
                (v) { final n = int.tryParse(v) ?? 1; tvm.setLots(n); vm.updateLiveLots(n); }),
            const SizedBox(width: 10),
            // TP%
            _tradeField('TP%', _tpCtrl, 50,
                (v) { final n = double.tryParse(v) ?? 50; tvm.setTpPct(n); vm.updateLiveTpPct(n); }),
            const SizedBox(width: 10),
            // SL%
            _tradeField('SL%', _slCtrl, 50,
                (v) { final n = double.tryParse(v) ?? 12; tvm.setSlPct(n); vm.updateLiveSlPct(n); }),
            const SizedBox(width: 10),
            // Min Score
            _tradeField('Min Score', _minScoreCtrl, 65,
                (v) => tvm.setMinScore(int.tryParse(v) ?? 50)),
            const SizedBox(width: 10),
            // Close on opposite signal
            Row(mainAxisSize: MainAxisSize.min, children: [
              SizedBox(width: 16, height: 16, child: Checkbox(
                value: tvm.closeOnOpposite,
                onChanged: (v) { tvm.setCloseOnOpposite(v ?? false); vm.updateLiveCloseOnOpp(v ?? false); },
                activeColor: const Color(0xFF387ADF),
                side: const BorderSide(color: Colors.white38),
              )),
              const SizedBox(width: 4),
              const Text('Close Opp', style: TextStyle(color: Colors.white54, fontSize: 10)),
            ]),
            const SizedBox(width: 10),
            // Paper / Live Kite toggle
            Row(mainAxisSize: MainAxisSize.min, children: [
              SizedBox(width: 16, height: 16, child: Checkbox(
                value: vm.liveKiteOrders,
                onChanged: (v) => vm.updateLiveKiteOrders(v ?? false),
                activeColor: Colors.orange,
                side: const BorderSide(color: Colors.white38),
              )),
              const SizedBox(width: 4),
              Text(vm.liveKiteOrders ? 'LIVE KITE' : 'Paper',
                style: TextStyle(
                  color: vm.liveKiteOrders ? Colors.orange : Colors.white54,
                  fontSize: 10,
                  fontWeight: vm.liveKiteOrders ? FontWeight.bold : FontWeight.normal)),
            ]),
            const SizedBox(width: 10),
            // Dynamic info
            if (cfg != null)
              _tradeChip('Lot: ${cfg.lotSize}', Colors.white54),
            const SizedBox(width: 6),
            if (tvm.spot > 0)
              _tradeChip('Spot: ${tvm.spot.toStringAsFixed(1)}', const Color(0xFF00C897)),
            const SizedBox(width: 10),
            // Sell buttons
            if (tvm.ceStrikes.isNotEmpty)
              _tradeSellBtn(tvm, tvm.ceStrikes.last, 'CE'),
            const SizedBox(width: 6),
            if (tvm.peStrikes.isNotEmpty)
              _tradeSellBtn(tvm, tvm.peStrikes.last, 'PE'),
            const SizedBox(width: 10),
            // Simulate using strategy date
            if (tvm.ceStrikes.isNotEmpty)
              _tradeSimBtn(tvm, tvm.ceStrikes.last, 'CE'),
            const SizedBox(width: 4),
            if (tvm.peStrikes.isNotEmpty)
              _tradeSimBtn(tvm, tvm.peStrikes.last, 'PE'),
            const SizedBox(width: 10),
            // Step-through button — always show when candles are loaded
            if (vm.candles.isNotEmpty && !vm.stepperActive)
              _stepStartBtn(vm, tvm),
            if (vm.stepperActive)
              InkWell(
                onTap: () => vm.resetStepper(),
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  decoration: BoxDecoration(
                    color: Colors.red.withOpacity(0.15),
                    borderRadius: BorderRadius.circular(4),
                    border: Border.all(color: Colors.red.withOpacity(0.4)),
                  ),
                  child: const Text('Stop Step', style: TextStyle(color: Colors.red, fontSize: 10, fontWeight: FontWeight.bold)),
                ),
              ),
          ],
        ),
      ),
    );
  }

  Widget _tradeDropdown({
    required String label,
    String? value,
    required List<String> items,
    required ValueChanged<String?> onChanged,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9)),
        Container(
          height: 28,
          padding: const EdgeInsets.symmetric(horizontal: 6),
          decoration: BoxDecoration(
            color: const Color(0xFF16213E),
            borderRadius: BorderRadius.circular(4),
            border: Border.all(color: const Color(0xFF2D3561)),
          ),
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              value: items.contains(value) ? value : null,
              isDense: true,
              dropdownColor: const Color(0xFF16213E),
              style: const TextStyle(color: Colors.white, fontSize: 11),
              items: items.map((e) => DropdownMenuItem(
                    value: e,
                    child: Text(e.length > 12 ? '${e.substring(0, 12)}…' : e,
                        style: const TextStyle(fontSize: 10)),
                  )).toList(),
              onChanged: onChanged,
            ),
          ),
        ),
      ],
    );
  }

  Widget _tradeField(String label, TextEditingController ctrl, double w,
      ValueChanged<String> onChanged) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9)),
        SizedBox(
          width: w, height: 28,
          child: TextField(
            controller: ctrl,
            onChanged: onChanged,
            style: const TextStyle(color: Colors.white, fontSize: 11),
            decoration: InputDecoration(
              filled: true,
              fillColor: const Color(0xFF16213E),
              contentPadding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(4),
                  borderSide: const BorderSide(color: Color(0xFF2D3561))),
              enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(4),
                  borderSide: const BorderSide(color: Color(0xFF2D3561))),
            ),
          ),
        ),
      ],
    );
  }

  Widget _tradeChip(String text, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
        decoration: BoxDecoration(
          color: color.withOpacity(0.1),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withOpacity(0.3)),
        ),
        child: Text(text, style: TextStyle(color: color, fontSize: 10, fontWeight: FontWeight.w600)),
      );

  Widget _tradeSellBtn(TradeViewModel tvm, StrikeInfo si, String type) {
    final color = type == 'CE' ? Colors.red : const Color(0xFF00C897);
    return InkWell(
      onTap: tvm.placingTrade ? null : () => tvm.sellOption(si.strike, type),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: color.withOpacity(0.15),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withOpacity(0.4)),
        ),
        child: Text('Sell ${si.strike} $type ₹${si.ltp.toStringAsFixed(0)}',
            style: TextStyle(color: color, fontSize: 10, fontWeight: FontWeight.w600)),
      ),
    );
  }

  Widget _tradeSimBtn(TradeViewModel tvm, StrikeInfo si, String type) {
    final vm = context.read<StrategyViewModel>();
    final dateStr = vm.selectedDate != null
        ? '${vm.selectedDate!.year}-${vm.selectedDate!.month.toString().padLeft(2, '0')}-${vm.selectedDate!.day.toString().padLeft(2, '0')}'
        : '';
    return InkWell(
      onTap: tvm.placingTrade
          ? null
          : () => tvm.simulateTrade(si.strike, type, date: dateStr),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 3),
        decoration: BoxDecoration(
          color: Colors.orange.withOpacity(0.12),
          borderRadius: BorderRadius.circular(3),
          border: Border.all(color: Colors.orange.withOpacity(0.3)),
        ),
        child: Text('Sim $type', style: const TextStyle(color: Colors.orange, fontSize: 9)),
      ),
    );
  }

  Widget _stepStartBtn(StrategyViewModel vm, TradeViewModel tvm) {
    return InkWell(
      onTap: vm.loading ? null : () {
        // Use loaded strikes if available, otherwise let backend auto-detect
        int strikeCe = 0, strikePe = 0;
        if (tvm.ceStrikes.isNotEmpty && tvm.peStrikes.isNotEmpty) {
          final ceIdx = tvm.otmLevel - 1 < tvm.ceStrikes.length ? tvm.otmLevel - 1 : tvm.ceStrikes.length - 1;
          final peIdx = tvm.otmLevel - 1 < tvm.peStrikes.length ? tvm.otmLevel - 1 : tvm.peStrikes.length - 1;
          strikeCe = tvm.ceStrikes[ceIdx].strike;
          strikePe = tvm.peStrikes[peIdx].strike;
        }
        vm.startStepper(
          expiry: tvm.selectedExpiry,
          strikeCe: strikeCe,
          strikePe: strikePe,
          lots: tvm.lots,
          tpPct: tvm.tpPct,
          slPct: tvm.slPct,
          otmLevel: tvm.otmLevel,
        );
      },
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: const Color(0xFF387ADF).withOpacity(0.15),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: const Color(0xFF387ADF).withOpacity(0.4)),
        ),
        child: const Text('▶ Step', style: TextStyle(color: Color(0xFF387ADF), fontSize: 10, fontWeight: FontWeight.bold)),
      ),
    );
  }

  Widget _buildStepperBar(StrategyViewModel vm, TradeViewModel tvm) {
    final pnlColor = vm.stepTotalPnl > 0
        ? const Color(0xFF00C897)
        : (vm.stepTotalPnl < 0 ? Colors.redAccent : Colors.white54);
    final openTrades = vm.stepTrades.where((t) => t['status'] == 'OPEN').length;
    final closedTrades = vm.stepTrades.where((t) => t['status'] != 'OPEN').length;
    return Container(
      color: const Color(0xFF16213E),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: Row(
        children: [
          const Icon(Icons.skip_next, color: Color(0xFF387ADF), size: 16),
          const SizedBox(width: 6),
          Text('Step ${vm.stepIndex + 1}/${vm.stepTotal}',
              style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.bold)),
          const SizedBox(width: 12),
          // Next button
          InkWell(
            onTap: vm.stepIndex < vm.stepTotal - 1
                ? () => vm.stepNext(tpPct: tvm.tpPct, slPct: tvm.slPct, lots: tvm.lots, minScore: tvm.minScore, closeOnOpposite: tvm.closeOnOpposite)
                : null,
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: const Color(0xFF387ADF).withOpacity(0.2),
                borderRadius: BorderRadius.circular(4),
                border: Border.all(color: const Color(0xFF387ADF).withOpacity(0.5)),
              ),
              child: Text('Next ▶', style: TextStyle(
                  color: vm.stepIndex < vm.stepTotal - 1 ? const Color(0xFF387ADF) : Colors.white24,
                  fontSize: 11, fontWeight: FontWeight.bold)),
            ),
          ),
          const SizedBox(width: 16),
          // Expiry & strikes info
          if (vm.stepExpiry.isNotEmpty) ...[
            _tradeChip('Exp: ${vm.stepExpiry}', const Color(0xFF387ADF)),
            const SizedBox(width: 6),
            _tradeChip('CE: ${vm.stepStrikeCe}', Colors.redAccent),
            const SizedBox(width: 4),
            _tradeChip('PE: ${vm.stepStrikePe}', const Color(0xFF00C897)),
            const SizedBox(width: 6),
          ],
          // Margin
          if (vm.stepMargin > 0) ...[
            _tradeChip('Margin: ₹${vm.stepMargin.toStringAsFixed(0)}', Colors.amber),
            const SizedBox(width: 6),
          ],
          // Trade stats
          _tradeChip('Open: $openTrades', Colors.orange),
          const SizedBox(width: 6),
          _tradeChip('Closed: $closedTrades', Colors.white54),
          const SizedBox(width: 6),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
            decoration: BoxDecoration(
              color: pnlColor.withOpacity(0.1),
              borderRadius: BorderRadius.circular(4),
              border: Border.all(color: pnlColor.withOpacity(0.3)),
            ),
            child: Text(
              'P&L: ${vm.stepTotalPnl >= 0 ? "+" : ""}₹${vm.stepTotalPnl.toStringAsFixed(0)}',
              style: TextStyle(color: pnlColor, fontSize: 11, fontWeight: FontWeight.bold),
            ),
          ),
          const SizedBox(width: 8),
          // Export Session button
          InkWell(
            onTap: vm.sessionExporting || vm.stepTrades.isEmpty ? null : () async {
              final path = await vm.exportSession();
              if (path.isNotEmpty && mounted) {
                ScaffoldMessenger.of(context).showSnackBar(SnackBar(
                  backgroundColor: const Color(0xFF1E2A4A),
                  duration: const Duration(seconds: 5),
                  content: Row(children: [
                    const Text('💾 Saved: ', style: TextStyle(color: Colors.white70, fontSize: 11)),
                    Expanded(child: Text(path,
                        style: const TextStyle(color: Color(0xFF00C897), fontSize: 10),
                        overflow: TextOverflow.ellipsis)),
                  ]),
                ));
              }
            },
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: Colors.teal.withOpacity(0.15),
                borderRadius: BorderRadius.circular(4),
                border: Border.all(color: Colors.teal.withOpacity(0.4)),
              ),
              child: vm.sessionExporting
                  ? const SizedBox(width: 10, height: 10,
                      child: CircularProgressIndicator(strokeWidth: 1.5, color: Colors.teal))
                  : const Text('💾 Export', style: TextStyle(color: Colors.teal, fontSize: 10, fontWeight: FontWeight.bold)),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildStepTradesCard(StrategyViewModel vm) {
    return Container(
      constraints: const BoxConstraints(maxHeight: 180),
      color: const Color(0xFF16213E),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 0),
            child: Row(
              children: [
                const Icon(Icons.receipt_long, color: Color(0xFF387ADF), size: 14),
                const SizedBox(width: 6),
                Text('Step Trades (${vm.stepTrades.length})',
                    style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.bold)),
                const SizedBox(width: 12),
                // Win rate stats
                Builder(builder: (_) {
                  final s = vm.tradeStats;
                  final w = s['wins'] as int;
                  final l = s['losses'] as int;
                  final o = s['open'] as int;
                  final wr = s['winRate'] as double;
                  final wrColor = wr >= 60 ? const Color(0xFF00C897) : (wr >= 40 ? Colors.amber : Colors.redAccent);
                  return Row(children: [
                    Text('W:$w', style: const TextStyle(color: Color(0xFF00C897), fontSize: 11, fontWeight: FontWeight.bold)),
                    const SizedBox(width: 4),
                    Text('L:$l', style: const TextStyle(color: Colors.redAccent, fontSize: 11, fontWeight: FontWeight.bold)),
                    const SizedBox(width: 4),
                    Text('O:$o', style: const TextStyle(color: Colors.amber, fontSize: 11)),
                    const SizedBox(width: 6),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                      decoration: BoxDecoration(
                        color: wrColor.withValues(alpha: 0.15),
                        borderRadius: BorderRadius.circular(3),
                        border: Border.all(color: wrColor.withValues(alpha: 0.4)),
                      ),
                      child: Text('${wr.toStringAsFixed(0)}% WR',
                          style: TextStyle(color: wrColor, fontSize: 10, fontWeight: FontWeight.bold)),
                    ),
                  ]);
                }),
                const Spacer(),
                // Clear all trades button
                GestureDetector(
                  onTap: () => vm.clearAllTrades(),
                  child: Container(
                    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                    decoration: BoxDecoration(
                      color: Colors.red.withValues(alpha: 0.15),
                      borderRadius: BorderRadius.circular(4),
                      border: Border.all(color: Colors.red.withValues(alpha: 0.4)),
                    ),
                    child: const Row(mainAxisSize: MainAxisSize.min, children: [
                      Icon(Icons.delete_outline, color: Colors.redAccent, size: 12),
                      SizedBox(width: 3),
                      Text('Clear', style: TextStyle(color: Colors.redAccent, fontSize: 10, fontWeight: FontWeight.bold)),
                    ]),
                  ),
                ),
                const SizedBox(width: 10),
                // Total P&L
                Text('Total: ${vm.stepTotalPnl >= 0 ? "+" : ""}₹${vm.stepTotalPnl.toStringAsFixed(0)}',
                    style: TextStyle(
                      color: vm.stepTotalPnl > 0 ? const Color(0xFF00C897) : (vm.stepTotalPnl < 0 ? Colors.redAccent : Colors.white54),
                      fontSize: 11, fontWeight: FontWeight.bold)),
              ],
            ),
          ),
          const Divider(color: Color(0xFF2D3561), height: 6, thickness: 0.5),
          Flexible(
            child: SingleChildScrollView(
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: DataTable(
                  columnSpacing: 14,
                  headingRowHeight: 26,
                  dataRowMinHeight: 30,
                  dataRowMaxHeight: 30,
                  headingTextStyle: const TextStyle(color: Colors.white54, fontSize: 11, fontWeight: FontWeight.w600),
                  columns: const [
                    DataColumn(label: Text('Action')),
                    DataColumn(label: Text('Qty')),
                    DataColumn(label: Text('Entry')),
                    DataColumn(label: Text('Current')),
                    DataColumn(label: Text('TP')),
                    DataColumn(label: Text('SL')),
                    DataColumn(label: Text('Margin')),
                    DataColumn(label: Text('P&L')),
                    DataColumn(label: Text('P&L ₹')),
                    DataColumn(label: Text('Kite')),
                    DataColumn(label: Text('Status')),
                    DataColumn(label: Text('Exit')),
                  ],
                  rows: vm.stepTrades.asMap().entries.toList().reversed.map((entry) {
                    final idx = entry.key;
                    final t = entry.value;
                    final pnl = (t['pnl'] as num?)?.toDouble() ?? 0.0;
                    final pnlTotal = (t['pnl_total'] as num?)?.toDouble() ?? 0.0;
                    final margin = (t['margin'] as num?)?.toDouble() ?? 0.0;
                    final entryPrice = (t['entry_price'] as num?)?.toDouble() ?? 0.0;
                    final curPrice = (t['current_price'] as num?)?.toDouble() ?? 0.0;
                    final tpPrice = (t['tp_price'] as num?)?.toDouble() ?? 0.0;
                    final slPrice = (t['sl_price'] as num?)?.toDouble() ?? 0.0;
                    final isHedge = t['is_hedge'] == true;
                    final pnlColor = pnl > 0
                        ? const Color(0xFF00C897)
                        : (pnl < 0 ? Colors.redAccent : Colors.white54);
                    final isOpen = t['status'] == 'OPEN';
                    final actionColor = isHedge
                        ? Colors.amber
                        : (t['action'] as String).contains('CE')
                            ? Colors.redAccent
                            : const Color(0xFF00C897);
                    final qty = (t['qty'] as num?)?.toInt() ?? 1;
                    final lotsVal = (t['lots'] as num?)?.toInt() ?? 1;
                    return DataRow(
                      color: isHedge ? WidgetStateProperty.all(Colors.amber.withOpacity(0.05)) : null,
                      cells: [
                      DataCell(Text(t['action'] ?? '', style: TextStyle(color: actionColor, fontSize: 11, fontWeight: FontWeight.bold))),
                      DataCell(Text('${qty}(${lotsVal}L)', style: const TextStyle(color: Colors.white70, fontSize: 11))),
                      DataCell(Text('₹${entryPrice.toStringAsFixed(1)}', style: const TextStyle(color: Colors.white70, fontSize: 11))),
                      DataCell(Text('₹${curPrice.toStringAsFixed(1)}', style: TextStyle(color: pnlColor, fontSize: 11))),
                      DataCell(Text(isHedge ? '—' : '₹${tpPrice.toStringAsFixed(1)}', style: const TextStyle(color: Color(0xFF00C897), fontSize: 11))),
                      DataCell(Text(isHedge ? '—' : '₹${slPrice.toStringAsFixed(1)}', style: const TextStyle(color: Colors.redAccent, fontSize: 11))),
                      DataCell(Text(margin > 0 ? '₹${margin.toStringAsFixed(0)}' : '—', style: const TextStyle(color: Colors.amber, fontSize: 11))),
                      DataCell(Text('${pnl >= 0 ? "+" : ""}${pnl.toStringAsFixed(1)}%', style: TextStyle(color: pnlColor, fontSize: 11, fontWeight: FontWeight.w600))),
                      DataCell(Text('${pnlTotal >= 0 ? "+" : ""}₹${pnlTotal.toStringAsFixed(0)}', style: TextStyle(color: pnlColor, fontSize: 11, fontWeight: FontWeight.bold))),
                      // Kite order status
                      DataCell(() {
                        final orderId = t['order_id'] as String? ?? '';
                        final slOrderId = t['sl_order_id'] as String? ?? '';
                        if (orderId.isNotEmpty) {
                          return Row(mainAxisSize: MainAxisSize.min, children: [
                            const Text('✓', style: TextStyle(color: Color(0xFF00C897), fontSize: 11)),
                            if (slOrderId.isNotEmpty)
                              const Text(' SL', style: TextStyle(color: Colors.orange, fontSize: 9)),
                          ]);
                        }
                        return Text(vm.liveKiteOrders ? '—' : 'Paper',
                          style: const TextStyle(color: Colors.white38, fontSize: 10));
                      }()),
                      DataCell(isOpen
                        ? (isHedge
                            ? const Text('HEDGE', style: TextStyle(color: Colors.amber, fontSize: 10, fontWeight: FontWeight.bold))
                            : InkWell(
                                onTap: () => vm.closeTrade(idx),
                                child: Container(
                                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                  decoration: BoxDecoration(
                                    color: Colors.redAccent.withOpacity(0.15),
                                    borderRadius: BorderRadius.circular(3),
                                    border: Border.all(color: Colors.redAccent.withOpacity(0.4)),
                                  ),
                                  child: const Text('✕ Close', style: TextStyle(color: Colors.redAccent, fontSize: 10, fontWeight: FontWeight.bold)),
                                ),
                              ))
                        : Text('CLOSED', style: const TextStyle(color: Colors.white54, fontSize: 11))),
                      DataCell(Text(
                        t['exit_reason'] != null
                            ? '${t['exit_reason']} ${pnl >= 0 ? "+" : ""}${pnl.toStringAsFixed(1)}%'
                            : '—',
                        style: TextStyle(
                          color: t['exit_reason'] == null
                              ? Colors.white54
                              : (pnl >= 0 ? const Color(0xFF00C897) : Colors.redAccent),
                          fontSize: 11,
                          fontWeight: t['exit_reason'] != null ? FontWeight.w600 : FontWeight.normal,
                        ),
                      )),
                    ]);
                  }).toList(),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  // ── Positions Card ────────────────────────────────────────────────────────

  Widget _buildPositionsCard(TradeViewModel tvm) {
    final all = tvm.positions;
    double totalPnl = 0;
    for (final p in all) {
      totalPnl += p.pnlTotal;
    }
    final pnlColor = totalPnl > 0
        ? const Color(0xFF00C897)
        : (totalPnl < 0 ? Colors.redAccent : Colors.white54);

    return Container(
      constraints: const BoxConstraints(maxHeight: 160),
      color: const Color(0xFF16213E),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          // Header
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 6, 12, 0),
            child: Row(
              children: [
                const Icon(Icons.receipt_long, color: Color(0xFF387ADF), size: 14),
                const SizedBox(width: 6),
                Text('Positions (${all.length})',
                    style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.bold)),
                const Spacer(),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                  decoration: BoxDecoration(
                    color: pnlColor.withOpacity(0.1),
                    borderRadius: BorderRadius.circular(4),
                    border: Border.all(color: pnlColor.withOpacity(0.3)),
                  ),
                  child: Text(
                    'Total: ${totalPnl >= 0 ? "+" : ""}₹${totalPnl.toStringAsFixed(0)}',
                    style: TextStyle(color: pnlColor, fontSize: 11, fontWeight: FontWeight.bold),
                  ),
                ),
              ],
            ),
          ),
          const Divider(color: Color(0xFF2D3561), height: 8, thickness: 0.5),
          // Scrollable rows
          Flexible(
            child: SingleChildScrollView(
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: DataTable(
                  columnSpacing: 12,
                  headingRowHeight: 24,
                  dataRowMinHeight: 28,
                  dataRowMaxHeight: 28,
                  headingTextStyle: const TextStyle(
                      color: Colors.white54, fontSize: 10, fontWeight: FontWeight.w600),
                  columns: const [
                    DataColumn(label: Text('Time')),
                    DataColumn(label: Text('Strike')),
                    DataColumn(label: Text('Entry')),
                    DataColumn(label: Text('Current')),
                    DataColumn(label: Text('Exit')),
                    DataColumn(label: Text('P&L')),
                    DataColumn(label: Text('P&L ₹')),
                    DataColumn(label: Text('TP%')),
                    DataColumn(label: Text('SL%')),
                    DataColumn(label: Text('Status')),
                    DataColumn(label: Text('Reason')),
                    DataColumn(label: Text('Action')),
                  ],
                  rows: all.map((p) => _posRow(tvm, p)).toList(),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  DataRow _posRow(TradeViewModel tvm, TradePosition p) {
    final pnlColor = p.pnl > 0
        ? const Color(0xFF00C897)
        : (p.pnl < 0 ? Colors.redAccent : Colors.white54);
    final statusColor = p.isOpen
        ? Colors.orange
        : (p.pnl >= 0 ? const Color(0xFF00C897) : Colors.redAccent);
    final time = p.entryTime.length > 16
        ? p.entryTime.substring(11, 16)
        : p.entryTime;

    return DataRow(cells: [
      DataCell(Text(time, style: const TextStyle(color: Colors.white70, fontSize: 10))),
      DataCell(Text('${p.strike} ${p.optionType}',
          style: const TextStyle(color: Colors.white, fontSize: 10, fontWeight: FontWeight.w600))),
      DataCell(Text('₹${p.entryPrice.toStringAsFixed(1)}',
          style: const TextStyle(color: Colors.white70, fontSize: 10))),
      DataCell(Text('₹${p.currentPrice.toStringAsFixed(1)}',
          style: TextStyle(color: pnlColor, fontSize: 10))),
      DataCell(Text(p.exitPrice != null ? '₹${p.exitPrice!.toStringAsFixed(1)}' : '—',
          style: const TextStyle(color: Colors.white54, fontSize: 10))),
      DataCell(Text('${p.pnl >= 0 ? "+" : ""}${p.pnl.toStringAsFixed(1)}',
          style: TextStyle(color: pnlColor, fontSize: 10, fontWeight: FontWeight.w600))),
      DataCell(Text('${p.pnlTotal >= 0 ? "+" : ""}₹${p.pnlTotal.toStringAsFixed(0)}',
          style: TextStyle(color: pnlColor, fontSize: 10, fontWeight: FontWeight.bold))),
      DataCell(Text('${p.tpPct.toStringAsFixed(0)}%',
          style: const TextStyle(color: Colors.white54, fontSize: 10))),
      DataCell(Text('${p.slPct.toStringAsFixed(0)}%',
          style: const TextStyle(color: Colors.white54, fontSize: 10))),
      DataCell(Container(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 1),
        decoration: BoxDecoration(
          color: statusColor.withOpacity(0.15),
          borderRadius: BorderRadius.circular(3),
        ),
        child: Text(p.status,
            style: TextStyle(color: statusColor, fontSize: 9, fontWeight: FontWeight.w600)),
      )),
      DataCell(Text(
          p.exitReason != null
              ? '${p.exitReason} ${p.pnl >= 0 ? "+" : ""}${p.pnl.toStringAsFixed(1)}%'
              : '—',
          style: TextStyle(
            color: p.exitReason == null
                ? Colors.white54
                : (p.pnl >= 0 ? const Color(0xFF00C897) : Colors.redAccent),
            fontSize: 10,
            fontWeight: p.exitReason != null ? FontWeight.w600 : FontWeight.normal,
          ))),
      DataCell(p.isOpen
          ? InkWell(
              onTap: () => tvm.closePosition(p.id),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: Colors.red.withOpacity(0.15),
                  borderRadius: BorderRadius.circular(3),
                  border: Border.all(color: Colors.red.withOpacity(0.3)),
                ),
                child: const Text('Close',
                    style: TextStyle(color: Colors.redAccent, fontSize: 9, fontWeight: FontWeight.w600)),
              ),
            )
          : const SizedBox()),
    ]);
  }

  Color _reasonColor(String? reason) {
    switch (reason) {
      case 'TP': return const Color(0xFF00C897);
      case 'SL': return Colors.redAccent;
      case 'SL_TRAIL': return Colors.orange;
      case 'EOD': return Colors.white54;
      case 'MANUAL': return const Color(0xFF387ADF);
      default: return Colors.white38;
    }
  }

  Widget _buildTradeMsg(String msg, bool isError) {
    final color = isError ? Colors.redAccent : const Color(0xFF00C897);
    return Container(
      color: color.withOpacity(0.08),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      child: Text(msg, style: TextStyle(color: color, fontSize: 11), textAlign: TextAlign.center),
    );
  }
}
