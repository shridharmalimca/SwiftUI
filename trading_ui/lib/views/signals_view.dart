import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/trading_models.dart';
import '../viewmodels/signals_viewmodel.dart';

class SignalsView extends StatefulWidget {
  const SignalsView({super.key});

  @override
  State<SignalsView> createState() => _SignalsViewState();
}

class _SignalsViewState extends State<SignalsView> {
  int? _expandedId;
  late final SignalsViewModel _vm;
  final Map<int, TextEditingController> _pnlCtrls = {};
  final Map<int, TextEditingController> _notesCtrls = {};

  @override
  void initState() {
    super.initState();
    _vm = context.read<SignalsViewModel>();
    WidgetsBinding.instance.addPostFrameCallback((_) => _vm.loadSignals());
  }

  @override
  void dispose() {
    for (final c in _pnlCtrls.values) c.dispose();
    for (final c in _notesCtrls.values) c.dispose();
    super.dispose();
  }

  TextEditingController _pnlCtrl(SignalHistoryItem s) =>
      _pnlCtrls.putIfAbsent(s.id, () => TextEditingController(
          text: s.pnlPoints != null ? s.pnlPoints!.toStringAsFixed(1) : ''));

  TextEditingController _notesCtrl(SignalHistoryItem s) =>
      _notesCtrls.putIfAbsent(s.id, () => TextEditingController(text: s.notes ?? ''));

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<SignalsViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Column(
        children: [
          _buildStatsRow(vm),
          const Divider(height: 1, color: Color(0xFF2D3561)),
          _buildHeader(),
          const Divider(height: 1, color: Color(0xFF2D3561)),
          if (vm.loading)
            const Expanded(
                child: Center(child: CircularProgressIndicator(color: Color(0xFF387ADF))))
          else if (vm.signals.isEmpty)
            Expanded(
              child: Center(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.history, color: Colors.white24, size: 64),
                  const SizedBox(height: 16),
                  const Text('No signals yet',
                      style: TextStyle(color: Colors.white38, fontSize: 16)),
                  const SizedBox(height: 8),
                  const Text('Signals are logged when the model generates trading calls',
                      style: TextStyle(color: Colors.white24, fontSize: 13)),
                  const SizedBox(height: 16),
                  ElevatedButton.icon(
                    onPressed: vm.loadSignals,
                    icon: const Icon(Icons.refresh, size: 16),
                    label: const Text('Refresh'),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: const Color(0xFF387ADF),
                      foregroundColor: Colors.white,
                    ),
                  ),
                ]),
              ),
            )
          else
            Expanded(
              child: RefreshIndicator(
                onRefresh: vm.loadSignals,
                child: ListView.builder(
                  itemCount: vm.signals.length,
                  itemBuilder: (_, i) => _signalCard(vm, vm.signals[i]),
                ),
              ),
            ),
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

  // ── Stats Row ─────────────────────────────────────────────────────────────

  Widget _buildStatsRow(SignalsViewModel vm) => Container(
        color: const Color(0xFF16213E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            _statChip('Total', '${vm.totalSignals}', Colors.white70),
            const SizedBox(width: 12),
            _statChip('Reviewed', '${vm.withOutcomes}', const Color(0xFF387ADF)),
            const SizedBox(width: 12),
            _statChip('Wins', '${vm.wins}', const Color(0xFF00C897)),
            const SizedBox(width: 12),
            _statChip('Losses', '${vm.losses}', const Color(0xFFFF5252)),
            const SizedBox(width: 12),
            _statChip('Win Rate', '${vm.winRate.toStringAsFixed(0)}%',
                vm.winRate >= 50 ? const Color(0xFF00C897) : const Color(0xFFFF5252)),
            const Spacer(),
            IconButton(
              icon: const Icon(Icons.refresh, color: Colors.white54, size: 20),
              onPressed: vm.loadSignals,
              tooltip: 'Refresh',
            ),
          ],
        ),
      );

  Widget _statChip(String label, String value, Color color) => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(value,
              style: TextStyle(color: color, fontSize: 16, fontWeight: FontWeight.bold)),
          const SizedBox(height: 2),
          Text(label,
              style: const TextStyle(color: Colors.white38, fontSize: 10)),
        ],
      );

  // ── Header ────────────────────────────────────────────────────────────────

  Widget _buildHeader() => Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: const Row(
          children: [
            SizedBox(width: 50, child: Text('ID', style: _headerStyle)),
            SizedBox(width: 130, child: Text('Time', style: _headerStyle)),
            SizedBox(width: 80, child: Text('Symbol', style: _headerStyle)),
            SizedBox(width: 70, child: Text('Signal', style: _headerStyle)),
            SizedBox(width: 80, child: Text('Strategy', style: _headerStyle)),
            SizedBox(width: 80, child: Text('LTP', style: _headerStyle)),
            SizedBox(width: 80, child: Text('Outcome', style: _headerStyle)),
            Expanded(child: Text('Actions', style: _headerStyle)),
          ],
        ),
      );

  static const _headerStyle = TextStyle(
      color: Colors.white70, fontSize: 11, fontWeight: FontWeight.bold);

  // ── Signal Card ──────────────────────────────────────────────────────────

  Widget _signalCard(SignalsViewModel vm, SignalHistoryItem s) {
    final isExpanded = _expandedId == s.id;
    final sigColor = s.signal == 'BUY'
        ? const Color(0xFF00C897)
        : s.signal == 'SELL'
            ? const Color(0xFFFF5252)
            : Colors.white38;
    final outcomeColor = s.result == 'hit_target'
        ? const Color(0xFF00C897)
        : s.result == 'hit_stop'
            ? const Color(0xFFFF5252)
            : s.result == 'expired'
                ? Colors.orange
                : Colors.white24;

    return Column(
      children: [
        InkWell(
          onTap: () => setState(() => _expandedId = isExpanded ? null : s.id),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: BoxDecoration(
              color: isExpanded ? const Color(0xFF16213E) : Colors.transparent,
              border: Border(
                  bottom: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.3))),
            ),
            child: Row(
              children: [
                SizedBox(
                    width: 50,
                    child: Text('#${s.id}',
                        style: const TextStyle(color: Colors.white38, fontSize: 12))),
                SizedBox(
                    width: 130,
                    child: Text(s.timestamp.length > 16 ? s.timestamp.substring(0, 16) : s.timestamp,
                        style: const TextStyle(color: Colors.white54, fontSize: 11))),
                SizedBox(
                    width: 80,
                    child: Text(s.symbol,
                        style: const TextStyle(color: Colors.white, fontSize: 12))),
                SizedBox(
                  width: 70,
                  child: Text(s.signal,
                      style: TextStyle(
                          color: sigColor, fontSize: 12, fontWeight: FontWeight.bold)),
                ),
                SizedBox(
                    width: 80,
                    child: Text(s.strategy,
                        style: TextStyle(color: sigColor.withOpacity(0.7), fontSize: 11))),
                SizedBox(
                    width: 80,
                    child: Text(s.ltp.toStringAsFixed(2),
                        style: const TextStyle(color: Colors.white, fontSize: 12))),
                SizedBox(
                  width: 80,
                  child: s.result != null
                      ? _tappableOutcomeBadge(vm, s)
                      : const Text('—', style: TextStyle(color: Colors.white24, fontSize: 12)),
                ),
                Expanded(
                  child: Row(
                    children: [
                      Icon(isExpanded ? Icons.expand_less : Icons.expand_more,
                          color: Colors.white38, size: 18),
                      if (s.result == null) ...[
                        const SizedBox(width: 4),
                        _outcomeBtn('✓', const Color(0xFF00C897),
                            () => vm.recordOutcome(s.id, 'hit_target')),
                        const SizedBox(width: 4),
                        _outcomeBtn('✗', const Color(0xFFFF5252),
                            () => vm.recordOutcome(s.id, 'hit_stop')),
                        const SizedBox(width: 4),
                        _outcomeBtn('⏱', Colors.orange,
                            () => vm.recordOutcome(s.id, 'expired')),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        // Expanded detail: LLM reasoning + trade levels
        if (isExpanded) _buildDetail(s),
      ],
    );
  }

  Widget _outcomeBadge(String result, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(
          color: color.withOpacity(0.12),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withOpacity(0.3)),
        ),
        child: Text(result.replaceAll('_', ' '),
            style: TextStyle(color: color, fontSize: 9, fontWeight: FontWeight.w600)),
      );

  Widget _tappableOutcomeBadge(SignalsViewModel vm, SignalHistoryItem s) {
    final color = s.result == 'hit_target'
        ? const Color(0xFF00C897)
        : s.result == 'hit_stop'
            ? const Color(0xFFFF5252)
            : Colors.orange;
    return PopupMenuButton<String>(
      padding: EdgeInsets.zero,
      tooltip: 'Tap to change outcome',
      onSelected: (val) => vm.updateOutcome(s.id, val),
      itemBuilder: (_) => const [
        PopupMenuItem(value: 'hit_target', child: Text('✓ Hit Target')),
        PopupMenuItem(value: 'hit_stop', child: Text('✗ Hit Stop')),
        PopupMenuItem(value: 'expired', child: Text('⏱ Expired')),
        PopupMenuItem(value: 'partial_target', child: Text('◐ Partial Target')),
      ],
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(
          color: color.withOpacity(0.12),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: color.withOpacity(0.3)),
        ),
        child: Row(mainAxisSize: MainAxisSize.min, children: [
          Text(s.result!.replaceAll('_', ' '),
              style: TextStyle(color: color, fontSize: 9, fontWeight: FontWeight.w600)),
          const SizedBox(width: 2),
          Icon(Icons.edit, size: 9, color: color.withOpacity(0.6)),
        ]),
      ),
    );
  }

  Widget _outcomeBtn(String label, Color color, VoidCallback onTap) =>
      InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(4),
        child: Container(
          width: 24, height: 24,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: color.withOpacity(0.1),
            borderRadius: BorderRadius.circular(4),
            border: Border.all(color: color.withOpacity(0.4)),
          ),
          child: Text(label, style: TextStyle(color: color, fontSize: 12)),
        ),
      );

  // ── Expanded Detail: LLM Reasoning + Trade Levels ─────────────────────────

  Widget _buildDetail(SignalHistoryItem s) {
    final vm = context.read<SignalsViewModel>();
    final pnlCtrl = _pnlCtrl(s);
    final notesCtrl = _notesCtrl(s);
    final hasOutcome = s.result != null;

    return Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // Trade levels row
            Row(
              children: [
                if (s.entry != null) _levelChip('Entry', s.entry!, Colors.white),
                if (s.target != null) _levelChip('Target', s.target!, const Color(0xFF00C897)),
                if (s.stopLoss != null) _levelChip('Stop', s.stopLoss!, const Color(0xFFFF5252)),
                _levelChip('LTP', s.ltp, Colors.white70),
              ],
            ),
            const SizedBox(height: 8),
            // Zone
            Row(children: [
              const Text('Zone: ',
                  style: TextStyle(color: Colors.white38, fontSize: 11)),
              Text(s.zone,
                  style: const TextStyle(color: Colors.white70, fontSize: 11, fontWeight: FontWeight.w600)),
            ]),
            const SizedBox(height: 12),
            // LLM Reasoning
            const Text('🤖 LLM Reasoning',
                style: TextStyle(color: Color(0xFF387ADF), fontSize: 12, fontWeight: FontWeight.bold)),
            const SizedBox(height: 6),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFF1A1A2E),
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: const Color(0xFF2D3561).withOpacity(0.5)),
              ),
              child: SelectableText(
                s.reasoning.isNotEmpty ? s.reasoning : 'No reasoning recorded for this signal.',
                style: const TextStyle(color: Colors.white60, fontSize: 12, height: 1.5),
              ),
            ),
            const SizedBox(height: 12),
            // ── PnL & Notes section ──
            const Text('📊 Outcome Details',
                style: TextStyle(color: Color(0xFF387ADF), fontSize: 12, fontWeight: FontWeight.bold)),
            const SizedBox(height: 8),
            Row(
              children: [
                // PnL input
                SizedBox(
                  width: 120,
                  child: TextField(
                    controller: pnlCtrl,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
                    style: const TextStyle(color: Colors.white, fontSize: 12),
                    decoration: InputDecoration(
                      labelText: 'PnL Points',
                      labelStyle: const TextStyle(color: Colors.white38, fontSize: 11),
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(6),
                        borderSide: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.5)),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(6),
                        borderSide: const BorderSide(color: Color(0xFF387ADF)),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                // Notes input
                Expanded(
                  child: TextField(
                    controller: notesCtrl,
                    style: const TextStyle(color: Colors.white, fontSize: 12),
                    decoration: InputDecoration(
                      labelText: 'Notes (e.g. "Exited early due to volatility")',
                      labelStyle: const TextStyle(color: Colors.white38, fontSize: 11),
                      isDense: true,
                      contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(6),
                        borderSide: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.5)),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(6),
                        borderSide: const BorderSide(color: Color(0xFF387ADF)),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                // Save button
                if (hasOutcome)
                  ElevatedButton.icon(
                    onPressed: () {
                      final pnl = double.tryParse(pnlCtrl.text);
                      vm.updateOutcome(s.id, s.result!,
                          pnlPoints: pnl, notes: notesCtrl.text);
                    },
                    icon: const Icon(Icons.save, size: 14),
                    label: const Text('Save'),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: const Color(0xFF387ADF),
                      foregroundColor: Colors.white,
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                      textStyle: const TextStyle(fontSize: 11),
                    ),
                  ),
              ],
            ),
            // Outcome recording hint
            if (!hasOutcome) ...[
              const SizedBox(height: 10),
              const Text(
                'Mark outcome above: ✓ = Hit Target  ✗ = Hit Stop  ⏱ = Expired',
                style: TextStyle(color: Colors.white24, fontSize: 10),
              ),
              const Text(
                'Outcomes improve future signals via few-shot learning.',
                style: TextStyle(color: Colors.white24, fontSize: 10, fontStyle: FontStyle.italic),
              ),
            ],
            if (hasOutcome && (s.pnlPoints != null || (s.notes ?? '').isNotEmpty)) ...[
              const SizedBox(height: 6),
              Row(children: [
                if (s.pnlPoints != null)
                  Text('Saved PnL: ${s.pnlPoints!.toStringAsFixed(1)} pts  ',
                      style: TextStyle(
                        color: s.pnlPoints! >= 0 ? const Color(0xFF00C897) : const Color(0xFFFF5252),
                        fontSize: 10, fontWeight: FontWeight.w600)),
                if ((s.notes ?? '').isNotEmpty)
                  Flexible(
                    child: Text('Note: ${s.notes}',
                        style: const TextStyle(color: Colors.white38, fontSize: 10),
                        overflow: TextOverflow.ellipsis)),
              ]),
            ],
          ],
        ),
      );
  }

  Widget _levelChip(String label, double value, Color color) => Padding(
        padding: const EdgeInsets.only(right: 16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label, style: const TextStyle(color: Colors.white38, fontSize: 10)),
            Text(value.toStringAsFixed(2),
                style: TextStyle(color: color, fontSize: 13, fontWeight: FontWeight.w600)),
          ],
        ),
      );
}
