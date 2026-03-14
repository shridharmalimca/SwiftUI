import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/trading_models.dart';
import '../viewmodels/strategy_viewmodel.dart';

class StrategyView extends StatefulWidget {
  const StrategyView({super.key});

  @override
  State<StrategyView> createState() => _StrategyViewState();
}

class _StrategyViewState extends State<StrategyView> {
  final _symbolCtrl = TextEditingController(text: 'NIFTY');
  int? _expandedIdx;

  @override
  void dispose() {
    _symbolCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<StrategyViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Column(
        children: [
          _buildConfigBar(vm),
          _buildStatusBar(vm),
          _buildLevelsRow(vm),
          Expanded(child: _buildCandleTable(vm)),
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
                () { vm.setSymbol(_symbolCtrl.text.trim()); vm.loadCandles(); }),
            const SizedBox(width: 8),
            // Analyse with AI button
            if (vm.candles.isNotEmpty && !vm.liveActive)
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: _actionBtn(
                  vm.analysing ? 'Analysing...' : 'AI Analyse',
                  Icons.psychology,
                  const Color(0xFF7B2DDB),
                  vm.analysing ? () {} : () => vm.analyseWithLLM(),
                ),
              ),
            if (vm.liveActive)
              _actionBtn('Stop Live', Icons.stop, Colors.red.shade700, vm.stopLive)
            else
              _actionBtn('Go Live', Icons.stream, const Color(0xFF00C897),
                  () { vm.setSymbol(_symbolCtrl.text.trim()); vm.startLive(); }),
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

  const cols = ['Time', 'O', 'H', 'L', 'C', 'Trend', 'Zone', 'Signal', 'Strategy', 'Reason'];
    return Column(
      children: [
        // Live candle banner (when live feed is active)
        if (vm.liveActive && vm.ltp > 0) _buildLiveCandle(vm),
        // LLM Signals Panel
        if (vm.llmSignals.isNotEmpty) _buildLLMSignalsPanel(vm),
        // Analysing indicator
        if (vm.analysing)
          const Padding(
            padding: EdgeInsets.all(8),
            child: LinearProgressIndicator(color: Color(0xFF7B2DDB), backgroundColor: Color(0xFF2A2A3E)),
          ),
        // Header
        _tableRow(cells: cols, header: true),
        const Divider(height: 1, color: Color(0xFF2D3561)),
        // Rows (newest first, tappable to expand)
        Expanded(
          child: ListView.builder(
            itemCount: vm.candles.length,
            itemBuilder: (_, i) {
              final realIdx = vm.candles.length - 1 - i;
              final c = vm.candles[realIdx];
              final isExpanded = _expandedIdx == realIdx;
              return Column(
                children: [
                  InkWell(
                    onTap: c.reason.isNotEmpty
                        ? () => setState(() => _expandedIdx = isExpanded ? null : realIdx)
                        : null,
                    child: _candleRow(c, highlight: isExpanded),
                  ),
                  if (isExpanded) _buildCandleDetail(c),
                ],
              );
            },
          ),
        ),
      ],
    );
  }

  // ── LLM Signals Panel ──────────────────────────────────────────────────────

  Widget _buildLLMSignalsPanel(StrategyViewModel vm) {
    final signals = vm.llmSignals;
    return Container(
      margin: const EdgeInsets.all(8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xFF0F0F23),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: const Color(0xFF7B2DDB).withOpacity(0.4)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(children: [
            const Icon(Icons.psychology, color: Color(0xFF7B2DDB), size: 18),
            const SizedBox(width: 8),
            Text('Ollama LLM Analysis — ${signals.length} signal(s)',
                style: const TextStyle(color: Color(0xFF7B2DDB), fontSize: 13,
                    fontWeight: FontWeight.bold)),
            const Spacer(),
            InkWell(
              onTap: () => setState(() => vm.llmSignals.clear()),
              child: const Icon(Icons.close, color: Colors.white38, size: 16),
            ),
          ]),
          const SizedBox(height: 8),
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 180),
            child: ListView.separated(
              shrinkWrap: true,
              itemCount: signals.length,
              separatorBuilder: (_, __) => const Divider(height: 1, color: Color(0xFF2D3561)),
              itemBuilder: (_, i) {
                final s = signals[i];
                final hasError = s.containsKey('error');
                final sigStr = s['llm_signal'] ?? s['signal'] ?? '';
                final color = sigStr == 'BUY' ? const Color(0xFF00C897)
                    : sigStr == 'SELL' ? const Color(0xFFFF5252) : Colors.white38;
                return Padding(
                  padding: const EdgeInsets.symmetric(vertical: 6),
                  child: hasError
                      ? Text('${s["candle_time"]} — Error: ${s["error"]}',
                          style: const TextStyle(color: Colors.redAccent, fontSize: 11))
                      : Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(children: [
                              Text(s['candle_time'] ?? '', style: const TextStyle(color: Colors.white70, fontSize: 11)),
                              const SizedBox(width: 8),
                              Text('Close: ${(s['close'] as num?)?.toStringAsFixed(2) ?? ''}',
                                  style: const TextStyle(color: Colors.white54, fontSize: 11)),
                              const SizedBox(width: 12),
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: color.withOpacity(0.15),
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text(sigStr,
                                    style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.bold)),
                              ),
                              const SizedBox(width: 8),
                              Text(s['strategy'] ?? '', style: const TextStyle(color: Colors.white54, fontSize: 10)),
                              const SizedBox(width: 8),
                              Text('Conf: ${((s['confidence'] ?? 0) * 100).toStringAsFixed(0)}%',
                                  style: const TextStyle(color: Colors.white38, fontSize: 10)),
                            ]),
                            if (s['entry'] != null || s['target'] != null || s['stop_loss'] != null)
                              Padding(
                                padding: const EdgeInsets.only(top: 4),
                                child: Text(
                                  'Entry: ${s['entry'] ?? '-'} → Target: ${s['target'] ?? '-'} | SL: ${s['stop_loss'] ?? '-'} | R:R ${s['risk_reward'] ?? '-'}',
                                  style: const TextStyle(color: Colors.white38, fontSize: 10),
                                ),
                              ),
                            if ((s['reasoning'] ?? '').isNotEmpty)
                              Padding(
                                padding: const EdgeInsets.only(top: 3),
                                child: Text(s['reasoning'],
                                    style: const TextStyle(color: Colors.white30, fontSize: 10),
                                    maxLines: 2, overflow: TextOverflow.ellipsis),
                              ),
                          ],
                        ),
                );
              },
            ),
          ),
        ],
      ),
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
            _cell(cells[0], 130,  header: header),   // Time (date+time)
            _cell(cells[1], 72,  header: header),   // O
            _cell(cells[2], 72,  header: header),   // H
            _cell(cells[3], 72,  header: header),   // L
            _cell(cells[4], 72,  header: header),   // C
            _cell(cells[5], 52,  header: header),   // Trend
            _cell(cells[6], 100, header: header),   // Zone
            _cell(cells[7], 60,  header: header),   // Signal
            _cell(cells[8], 88,  header: header),   // Strategy
            Expanded(child: Text(cells[9],
                style: TextStyle(
                    color: header ? Colors.white70 : Colors.white54,
                    fontSize: header ? 11 : 12,
                    fontWeight: header ? FontWeight.bold : FontWeight.normal))),
          ],
        ),
      );

  Widget _candleRow(CandleModel c, {bool highlight = false}) {
    final sigColor = _signalColor(c.signal);
    final trendIcon = c.trend == 'UP' ? '▲' : c.trend == 'DOWN' ? '▼' : '—';
    final trendColor = c.trend == 'UP'
        ? const Color(0xFF00C897)
        : c.trend == 'DOWN'
            ? const Color(0xFFFF5252)
            : Colors.white38;
    return Container(
      decoration: BoxDecoration(
        color: highlight ? const Color(0xFF16213E) : Colors.transparent,
        border: Border(bottom: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.3))),
      ),
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
      child: Row(
        children: [
          _cell(c.time,                        130),
          _cell(c.open.toStringAsFixed(2),     72),
          _cell(c.high.toStringAsFixed(2),     72, color: const Color(0xFF00C897)),
          _cell(c.low.toStringAsFixed(2),      72, color: const Color(0xFFFF5252)),
          _cell(c.close.toStringAsFixed(2),    72, bold: true),
          SizedBox(width: 52, child: Text(trendIcon,
              style: TextStyle(color: trendColor, fontSize: 13))),
          SizedBox(width: 100, child: _zoneBadge(c.zone, small: true)),
          SizedBox(width: 60, child: Text(c.signal,
              style: TextStyle(color: sigColor, fontSize: 12, fontWeight: FontWeight.bold))),
          _cell(c.strategy, 88, color: sigColor.withOpacity(0.8)),
          Expanded(child: Text(c.reason,
              style: const TextStyle(color: Colors.white54, fontSize: 11),
              overflow: TextOverflow.ellipsis)),
        ],
      ),
    );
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
}
