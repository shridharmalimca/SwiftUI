import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/trading_models.dart';
import '../viewmodels/price_action_viewmodel.dart';

class PriceActionView extends StatefulWidget {
  const PriceActionView({super.key});

  @override
  State<PriceActionView> createState() => _PriceActionViewState();
}

class _PriceActionViewState extends State<PriceActionView> {
  int? _expandedIdx;
  bool _showCandles = false;

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<PriceActionViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Column(
        children: [
          _buildToolbar(vm),
          const Divider(height: 1, color: Color(0xFF2D3561)),
          if (vm.result != null) _buildSummaryBar(vm.result!),
          if (vm.result != null) _buildViewToggle(vm.result!),
          const Divider(height: 1, color: Color(0xFF2D3561)),
          if (vm.loading)
            const Expanded(
                child: Center(child: CircularProgressIndicator(color: Color(0xFF387ADF))))
          else if (vm.result == null)
            Expanded(
              child: Center(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.analytics_outlined, color: Colors.white24, size: 64),
                  const SizedBox(height: 16),
                  const Text('Price Action Analysis',
                      style: TextStyle(color: Colors.white38, fontSize: 16)),
                  const SizedBox(height: 8),
                  const Text('Tap "Analyse" to detect patterns at Camarilla levels',
                      style: TextStyle(color: Colors.white24, fontSize: 13)),
                ]),
              ),
            )
          else if (_showCandles)
            Expanded(child: _buildCandlesTable(vm.result!))
          else if (vm.result!.labels.isEmpty)
            const Expanded(
              child: Center(
                child: Text('No significant patterns detected',
                    style: TextStyle(color: Colors.white38, fontSize: 14)),
              ),
            )
          else
            Expanded(
              child: ListView.builder(
                itemCount: vm.result!.labels.length,
                itemBuilder: (_, i) => _labelCard(vm, vm.result!.labels[i], i),
              ),
            ),
          if (vm.result != null && vm.result!.zoneStats.isNotEmpty)
            _buildZoneStats(vm.result!),
          if (vm.error.isNotEmpty)
            Container(
              padding: const EdgeInsets.all(8),
              color: Colors.red.withOpacity(0.1),
              child: Text(vm.error,
                  style: const TextStyle(color: Colors.redAccent, fontSize: 12),
                  textAlign: TextAlign.center),
            ),
        ],
      ),
    );
  }

  // ── Toolbar ──────────────────────────────────────────────────────────────

  Widget _buildToolbar(PriceActionViewModel vm) => Container(
        color: const Color(0xFF16213E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            const Icon(Icons.candlestick_chart, color: Color(0xFF387ADF), size: 20),
            const SizedBox(width: 8),
            const Text('Price Action',
                style: TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.bold)),
            const SizedBox(width: 16),
            // Day presets
            _dayChip(vm, 1, '1D'),
            const SizedBox(width: 4),
            _dayChip(vm, 5, '5D'),
            const SizedBox(width: 4),
            _dayChip(vm, 15, '15D'),
            const SizedBox(width: 4),
            _dayChip(vm, 30, '30D'),
            const SizedBox(width: 8),
            // Date range picker button
            InkWell(
              onTap: () => _pickDateRange(vm),
              borderRadius: BorderRadius.circular(4),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: vm.fromDate != null
                      ? const Color(0xFF387ADF).withOpacity(0.2)
                      : const Color(0xFF2D3561).withOpacity(0.3),
                  borderRadius: BorderRadius.circular(4),
                  border: Border.all(
                    color: vm.fromDate != null
                        ? const Color(0xFF387ADF).withOpacity(0.5)
                        : const Color(0xFF2D3561),
                  ),
                ),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  Icon(Icons.date_range, size: 14,
                      color: vm.fromDate != null ? const Color(0xFF387ADF) : Colors.white38),
                  const SizedBox(width: 4),
                  Text(
                    vm.fromDate != null
                        ? '${_fmtDate(vm.fromDate!)} → ${_fmtDate(vm.toDate!)}'
                        : 'Custom Range',
                    style: TextStyle(
                      color: vm.fromDate != null ? const Color(0xFF387ADF) : Colors.white38,
                      fontSize: 10,
                    ),
                  ),
                  if (vm.fromDate != null) ...[
                    const SizedBox(width: 4),
                    InkWell(
                      onTap: () { vm.clearDateRange(); vm.setDays(5); },
                      child: const Icon(Icons.close, size: 12, color: Colors.white38),
                    ),
                  ],
                ]),
              ),
            ),
            const Spacer(),
            if (vm.result != null) ...[
              _infoChip('VWAP', vm.result!.vwap.toStringAsFixed(2), Colors.cyan),
              const SizedBox(width: 8),
              _infoChip('ATR', vm.result!.atr.toStringAsFixed(2), Colors.orange),
              const SizedBox(width: 12),
            ],
            ElevatedButton.icon(
              onPressed: vm.loading ? null : () => vm.analyse(),
              icon: const Icon(Icons.play_arrow, size: 16),
              label: Text(vm.loading ? 'Analysing...' : 'Analyse'),
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFF387ADF),
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
                textStyle: const TextStyle(fontSize: 12),
              ),
            ),
          ],
        ),
      );

  Widget _dayChip(PriceActionViewModel vm, int days, String label) {
    final isSelected = vm.fromDate == null && vm.days == days;
    return InkWell(
      onTap: () => vm.setDays(days),
      borderRadius: BorderRadius.circular(4),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: isSelected ? const Color(0xFF387ADF).withOpacity(0.2) : Colors.transparent,
          borderRadius: BorderRadius.circular(4),
          border: Border.all(
            color: isSelected ? const Color(0xFF387ADF) : const Color(0xFF2D3561),
          ),
        ),
        child: Text(label,
            style: TextStyle(
              color: isSelected ? const Color(0xFF387ADF) : Colors.white38,
              fontSize: 10,
              fontWeight: isSelected ? FontWeight.bold : FontWeight.normal,
            )),
      ),
    );
  }

  Future<void> _pickDateRange(PriceActionViewModel vm) async {
    final now = DateTime.now();
    final picked = await showDateRangePicker(
      context: context,
      firstDate: now.subtract(const Duration(days: 365)),
      lastDate: now,
      initialDateRange: vm.fromDate != null && vm.toDate != null
          ? DateTimeRange(start: vm.fromDate!, end: vm.toDate!)
          : DateTimeRange(start: now.subtract(const Duration(days: 5)), end: now),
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
      vm.setDateRange(picked.start, picked.end);
    }
  }

  String _fmtDate(DateTime d) =>
      '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}';

  Widget _infoChip(String label, String value, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        decoration: BoxDecoration(
          color: color.withOpacity(0.1),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withOpacity(0.3)),
        ),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Text('$label ', style: TextStyle(color: color.withOpacity(0.7), fontSize: 10)),
          Text(value, style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.bold)),
        ]),
      );

  // ── Summary Bar ──────────────────────────────────────────────────────────

  Widget _buildSummaryBar(PriceActionResult r) => Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        child: Row(
          children: [
            const Icon(Icons.summarize, color: Colors.white38, size: 14),
            const SizedBox(width: 8),
            Expanded(
              child: Text(r.summary,
                  style: const TextStyle(color: Colors.white54, fontSize: 11)),
            ),
          ],
        ),
      );

  // ── View Toggle (Patterns / Candles) ──────────────────────────────────────

  Widget _buildViewToggle(PriceActionResult r) => Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
        child: Row(
          children: [
            _toggleBtn('Patterns', Icons.pattern, !_showCandles,
                () => setState(() => _showCandles = false)),
            const SizedBox(width: 8),
            _toggleBtn('Candles (${r.candles.length})', Icons.candlestick_chart, _showCandles,
                () => setState(() => _showCandles = true)),
            const Spacer(),
            if (r.candles.isNotEmpty)
              Text('${r.candles.first.dateTime} → ${r.candles.last.dateTime}',
                  style: const TextStyle(color: Colors.white24, fontSize: 10)),
          ],
        ),
      );

  Widget _toggleBtn(String label, IconData icon, bool active, VoidCallback onTap) =>
      InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(4),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
          decoration: BoxDecoration(
            color: active ? const Color(0xFF387ADF).withOpacity(0.2) : Colors.transparent,
            borderRadius: BorderRadius.circular(4),
            border: Border.all(
              color: active ? const Color(0xFF387ADF) : const Color(0xFF2D3561),
            ),
          ),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            Icon(icon, size: 13, color: active ? const Color(0xFF387ADF) : Colors.white38),
            const SizedBox(width: 4),
            Text(label, style: TextStyle(
              color: active ? const Color(0xFF387ADF) : Colors.white38,
              fontSize: 11, fontWeight: active ? FontWeight.bold : FontWeight.normal,
            )),
          ]),
        ),
      );

  // ── Candles Table ─────────────────────────────────────────────────────────

  Widget _buildCandlesTable(PriceActionResult r) {
    if (r.candles.isEmpty) {
      return const Center(child: Text('No candle data', style: TextStyle(color: Colors.white38)));
    }
    return Column(children: [
      // Header
      Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
        child: Row(children: [
          _cCell('Date/Time', 130, header: true),
          _cCell('Open', 80, header: true),
          _cCell('High', 80, header: true),
          _cCell('Low', 80, header: true),
          _cCell('Close', 80, header: true),
          _cCell('Volume', 90, header: true),
          const Expanded(child: Text('Change', style: TextStyle(color: Colors.white70, fontSize: 11, fontWeight: FontWeight.bold))),
        ]),
      ),
      const Divider(height: 1, color: Color(0xFF2D3561)),
      Expanded(
        child: ListView.builder(
          itemCount: r.candles.length,
          itemBuilder: (_, i) {
            final idx = r.candles.length - 1 - i;
            final c = r.candles[idx];
            final prev = idx > 0 ? r.candles[idx - 1] : null;
            final change = prev != null ? c.close - prev.close : 0.0;
            final changePct = prev != null && prev.close != 0 ? change / prev.close * 100 : 0.0;
            final isGreen = c.close >= c.open;
            return Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                border: Border(bottom: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.2))),
              ),
              child: Row(children: [
                _cCell(c.dateTime, 130),
                _cCell(c.open.toStringAsFixed(2), 80),
                _cCell(c.high.toStringAsFixed(2), 80, color: const Color(0xFF00C897)),
                _cCell(c.low.toStringAsFixed(2), 80, color: const Color(0xFFFF5252)),
                _cCell(c.close.toStringAsFixed(2), 80, bold: true,
                    color: isGreen ? const Color(0xFF00C897) : const Color(0xFFFF5252)),
                _cCell(c.volume.toString(), 90, color: Colors.white54),
                Expanded(child: Text(
                  '${change >= 0 ? "+" : ""}${change.toStringAsFixed(2)} (${changePct.toStringAsFixed(1)}%)',
                  style: TextStyle(
                    color: change >= 0 ? const Color(0xFF00C897) : const Color(0xFFFF5252),
                    fontSize: 11,
                  ),
                )),
              ]),
            );
          },
        ),
      ),
    ]);
  }

  Widget _cCell(String text, double width, {bool header = false, Color? color, bool bold = false}) =>
      SizedBox(
        width: width,
        child: Text(text, style: TextStyle(
          color: color ?? (header ? Colors.white70 : Colors.white),
          fontSize: header ? 11 : 12,
          fontWeight: (header || bold) ? FontWeight.bold : FontWeight.normal,
        ), overflow: TextOverflow.ellipsis),
      );

  // ── Label Card ───────────────────────────────────────────────────────────

  Widget _labelCard(PriceActionViewModel vm, PriceActionLabel l, int idx) {
    final isExpanded = _expandedIdx == idx;
    final typeColor = _typeColor(l.type);
    final confPct = (l.confidence * 100).toStringAsFixed(0);

    return Column(
      children: [
        InkWell(
          onTap: () => setState(() => _expandedIdx = isExpanded ? null : idx),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: isExpanded ? const Color(0xFF16213E) : Colors.transparent,
              border: Border(
                  bottom: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.3))),
            ),
            child: Row(
              children: [
                // Type badge
                Container(
                  width: 110,
                  padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                  decoration: BoxDecoration(
                    color: typeColor.withOpacity(0.12),
                    borderRadius: BorderRadius.circular(4),
                    border: Border.all(color: typeColor.withOpacity(0.3)),
                  ),
                  child: Text(l.type.replaceAll('_', ' '),
                      style: TextStyle(color: typeColor, fontSize: 10, fontWeight: FontWeight.w600),
                      textAlign: TextAlign.center),
                ),
                const SizedBox(width: 8),
                // Level
                SizedBox(
                  width: 60,
                  child: Text(l.levelName,
                      style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.bold)),
                ),
                // Price
                SizedBox(
                  width: 80,
                  child: Text(l.levelPrice.toStringAsFixed(2),
                      style: const TextStyle(color: Colors.white70, fontSize: 11)),
                ),
                // Time
                SizedBox(
                  width: 120,
                  child: Text(l.candleTime,
                      style: const TextStyle(color: Colors.white38, fontSize: 11)),
                ),
                // Confidence
                SizedBox(
                  width: 50,
                  child: Text('$confPct%',
                      style: TextStyle(
                        color: l.confidence >= 0.7
                            ? const Color(0xFF00C897)
                            : l.confidence >= 0.5
                                ? Colors.orange
                                : Colors.white38,
                        fontSize: 11,
                        fontWeight: FontWeight.bold,
                      )),
                ),
                // Direction arrow
                if (l.direction.isNotEmpty)
                  Icon(
                    l.direction.contains('UP') || l.direction.contains('BULL')
                        ? Icons.arrow_upward
                        : l.direction.contains('DOWN') || l.direction.contains('BEAR')
                            ? Icons.arrow_downward
                            : Icons.remove,
                    size: 14,
                    color: l.direction.contains('UP') || l.direction.contains('BULL')
                        ? const Color(0xFF00C897)
                        : const Color(0xFFFF5252),
                  ),
                const Spacer(),
                // Confirmation status
                if (l.userConfirmed)
                  Icon(
                    l.userCorrect == true ? Icons.check_circle : Icons.cancel,
                    size: 16,
                    color: l.userCorrect == true ? const Color(0xFF00C897) : const Color(0xFFFF5252),
                  )
                else if (l.id != null) ...[
                  _confirmBtn('✓', const Color(0xFF00C897),
                      () => vm.confirmLabel(l.id!, true)),
                  const SizedBox(width: 4),
                  _confirmBtn('✗', const Color(0xFFFF5252),
                      () => vm.confirmLabel(l.id!, false)),
                ],
                const SizedBox(width: 4),
                Icon(isExpanded ? Icons.expand_less : Icons.expand_more,
                    color: Colors.white38, size: 16),
              ],
            ),
          ),
        ),
        if (isExpanded) _buildLabelDetail(l),
      ],
    );
  }

  Widget _confirmBtn(String label, Color color, VoidCallback onTap) =>
      InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(4),
        child: Container(
          width: 22, height: 22,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: color.withOpacity(0.1),
            borderRadius: BorderRadius.circular(4),
            border: Border.all(color: color.withOpacity(0.4)),
          ),
          child: Text(label, style: TextStyle(color: color, fontSize: 11)),
        ),
      );

  Widget _buildLabelDetail(PriceActionLabel l) => Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.fromLTRB(16, 10, 16, 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l.description,
                style: const TextStyle(color: Colors.white70, fontSize: 12, height: 1.5)),
            const SizedBox(height: 8),
            Row(
              children: [
                _detailChip('Level', '${l.levelName} @ ${l.levelPrice.toStringAsFixed(2)}'),
                const SizedBox(width: 12),
                _detailChip('Price', l.priceAtDetection.toStringAsFixed(2)),
                const SizedBox(width: 12),
                _detailChip('Confidence', '${(l.confidence * 100).toStringAsFixed(0)}%'),
                if (l.direction.isNotEmpty) ...[
                  const SizedBox(width: 12),
                  _detailChip('Direction', l.direction),
                ],
              ],
            ),
            if (l.userConfirmed) ...[
              const SizedBox(height: 8),
              Row(children: [
                Icon(
                  l.userCorrect == true ? Icons.check_circle_outline : Icons.cancel_outlined,
                  size: 14,
                  color: l.userCorrect == true ? const Color(0xFF00C897) : const Color(0xFFFF5252),
                ),
                const SizedBox(width: 4),
                Text(
                  l.userCorrect == true ? 'Confirmed correct' : 'Marked incorrect',
                  style: TextStyle(
                    color: l.userCorrect == true ? const Color(0xFF00C897) : const Color(0xFFFF5252),
                    fontSize: 11,
                  ),
                ),
                if (l.userNotes != null && l.userNotes!.isNotEmpty) ...[
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text('— ${l.userNotes}',
                        style: const TextStyle(color: Colors.white38, fontSize: 10),
                        overflow: TextOverflow.ellipsis),
                  ),
                ],
              ]),
            ] else ...[
              const SizedBox(height: 6),
              const Text(
                'Verify this pattern on your chart and mark ✓ (correct) or ✗ (incorrect)',
                style: TextStyle(color: Colors.white24, fontSize: 10, fontStyle: FontStyle.italic),
              ),
            ],
          ],
        ),
      );

  Widget _detailChip(String label, String value) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9)),
          Text(value, style: const TextStyle(color: Colors.white70, fontSize: 11, fontWeight: FontWeight.w600)),
        ],
      );

  // ── Zone Stats ───────────────────────────────────────────────────────────

  Widget _buildZoneStats(PriceActionResult r) => Container(
        color: const Color(0xFF16213E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('📊 Zone Statistics',
                style: TextStyle(color: Color(0xFF387ADF), fontSize: 11, fontWeight: FontWeight.bold)),
            const SizedBox(height: 4),
            Wrap(
              spacing: 12,
              runSpacing: 4,
              children: r.zoneStats.entries.map((e) {
                final stat = e.value as Map<String, dynamic>;
                final contRate = (stat['continuation_rate'] ?? 0).toDouble();
                return Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  decoration: BoxDecoration(
                    color: const Color(0xFF0F0F23),
                    borderRadius: BorderRadius.circular(4),
                  ),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(e.key,
                          style: const TextStyle(color: Colors.white70, fontSize: 10, fontWeight: FontWeight.bold)),
                      Text('${stat['touches']} touches',
                          style: const TextStyle(color: Colors.white38, fontSize: 9)),
                      Text('${contRate.toStringAsFixed(0)}% cont.',
                          style: TextStyle(
                            color: contRate > 60 ? const Color(0xFF00C897) : Colors.orange,
                            fontSize: 9,
                            fontWeight: FontWeight.w600,
                          )),
                    ],
                  ),
                );
              }).toList(),
            ),
          ],
        ),
      );

  // ── Helpers ──────────────────────────────────────────────────────────────

  Color _typeColor(String type) {
    switch (type) {
      case 'BREAKOUT':
        return const Color(0xFF00C897);
      case 'BREAKDOWN':
        return const Color(0xFFFF5252);
      case 'RETEST':
        return Colors.cyan;
      case 'FALSE_BREAKOUT':
      case 'FALSE_BREAKDOWN':
        return Colors.orange;
      case 'SR_FLIP':
        return Colors.purple;
      case 'CONSOLIDATION':
        return Colors.blueGrey;
      case 'PULLBACK':
        return Colors.amber;
      case 'TOUCH_REVERSAL':
        return Colors.deepPurple;
      case 'MOMENTUM_BREAK':
        return const Color(0xFFE91E63);
      default:
        return Colors.white38;
    }
  }
}
