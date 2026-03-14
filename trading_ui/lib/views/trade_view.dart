import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../models/trade_models.dart';
import '../viewmodels/trade_viewmodel.dart';

class TradeView extends StatefulWidget {
  const TradeView({super.key});

  @override
  State<TradeView> createState() => _TradeViewState();
}

class _TradeViewState extends State<TradeView> {
  final _tpCtrl = TextEditingController(text: '50');
  final _slCtrl = TextEditingController(text: '30');
  final _lotsCtrl = TextEditingController(text: '1');
  final _dateCtrl = TextEditingController();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<TradeViewModel>().loadConfig();
    });
  }

  @override
  void dispose() {
    _tpCtrl.dispose();
    _slCtrl.dispose();
    _lotsCtrl.dispose();
    _dateCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<TradeViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Column(
        children: [
          // Config card (horizontal)
          _buildConfigCard(vm),
          // Positions card
          Expanded(child: _buildPositionsCard(vm)),
          // Messages
          if (vm.error.isNotEmpty) _buildMsg(vm.error, true),
          if (vm.message.isNotEmpty) _buildMsg(vm.message, false),
          if (vm.loading || vm.placingTrade)
            const LinearProgressIndicator(
                color: Color(0xFF387ADF),
                backgroundColor: Color(0xFF2A2A3E)),
        ],
      ),
    );
  }

  Widget _buildConfigCard(TradeViewModel vm) {
    final cfg = vm.config;
    return Container(
      margin: const EdgeInsets.all(12),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: BoxDecoration(
        color: const Color(0xFF16213E),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: const Color(0xFF2D3561).withOpacity(0.6)),
      ),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          children: [
            // Index selector
            _configDropdown(
              label: 'Index',
              value: vm.selectedIndex,
              items: cfg?.availableIndices ?? ['NIFTY'],
              onChanged: (v) => vm.setIndex(v!),
            ),
            const SizedBox(width: 12),
            // Expiry selector
            _configDropdown(
              label: 'Expiry',
              value: vm.selectedExpiry.isNotEmpty ? vm.selectedExpiry : null,
              items: cfg?.expiries ?? [],
              onChanged: (v) => vm.setExpiry(v!),
            ),
            const SizedBox(width: 12),
            // OTM level
            _configDropdown(
              label: 'OTM',
              value: vm.otmLevel.toString(),
              items: List.generate(10, (i) => '${i + 1}'),
              onChanged: (v) => vm.setOtmLevel(int.parse(v!)),
            ),
            const SizedBox(width: 12),
            // Lots
            _configField(label: 'Lots', ctrl: _lotsCtrl, width: 60,
                onChanged: (v) => vm.setLots(int.tryParse(v) ?? 1)),
            const SizedBox(width: 12),
            // TP %
            _configField(label: 'TP%', ctrl: _tpCtrl, width: 60,
                onChanged: (v) => vm.setTpPct(double.tryParse(v) ?? 50)),
            const SizedBox(width: 12),
            // SL %
            _configField(label: 'SL%', ctrl: _slCtrl, width: 60,
                onChanged: (v) => vm.setSlPct(double.tryParse(v) ?? 30)),
            const SizedBox(width: 12),
            // Lot size info
            if (cfg != null)
              _infoChip('Lot: ${cfg.lotSize}', Colors.white54),
            const SizedBox(width: 8),
            if (vm.spot > 0)
              _infoChip('Spot: ${vm.spot.toStringAsFixed(1)}', const Color(0xFF00C897)),
            const SizedBox(width: 12),
            // Sell CE / Sell PE buttons
            if (vm.ceStrikes.isNotEmpty) ...[
              _sellButton(vm, vm.ceStrikes.last, 'CE'),
              const SizedBox(width: 8),
            ],
            if (vm.peStrikes.isNotEmpty)
              _sellButton(vm, vm.peStrikes.last, 'PE'),
            const SizedBox(width: 12),
            // Simulate section
            SizedBox(
              width: 100,
              height: 32,
              child: TextField(
                controller: _dateCtrl,
                style: const TextStyle(color: Colors.white, fontSize: 11),
                decoration: InputDecoration(
                  hintText: 'YYYY-MM-DD',
                  hintStyle: const TextStyle(color: Colors.white30, fontSize: 11),
                  filled: true,
                  fillColor: const Color(0xFF0F0F1E),
                  contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(6),
                      borderSide: const BorderSide(color: Color(0xFF2D3561))),
                  enabledBorder: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(6),
                      borderSide: const BorderSide(color: Color(0xFF2D3561))),
                ),
              ),
            ),
            const SizedBox(width: 8),
            if (vm.ceStrikes.isNotEmpty)
              _simButton(vm, vm.ceStrikes.last, 'CE'),
            const SizedBox(width: 4),
            if (vm.peStrikes.isNotEmpty)
              _simButton(vm, vm.peStrikes.last, 'PE'),
          ],
        ),
      ),
    );
  }

  Widget _sellButton(TradeViewModel vm, StrikeInfo si, String type) {
    final color = type == 'CE' ? Colors.red : const Color(0xFF00C897);
    return ElevatedButton(
      onPressed: vm.placingTrade
          ? null
          : () => vm.sellOption(si.strike, type),
      style: ElevatedButton.styleFrom(
        backgroundColor: color.withOpacity(0.2),
        foregroundColor: color,
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
        minimumSize: Size.zero,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
      ),
      child: Text('Sell ${si.strike} $type\n₹${si.ltp.toStringAsFixed(1)}',
          textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w600)),
    );
  }

  Widget _simButton(TradeViewModel vm, StrikeInfo si, String type) {
    return InkWell(
      onTap: vm.placingTrade
          ? null
          : () => vm.simulateTrade(si.strike, type, date: _dateCtrl.text.trim()),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
        decoration: BoxDecoration(
          color: Colors.orange.withOpacity(0.15),
          borderRadius: BorderRadius.circular(4),
          border: Border.all(color: Colors.orange.withOpacity(0.3)),
        ),
        child: Text('Sim $type', style: const TextStyle(color: Colors.orange, fontSize: 10)),
      ),
    );
  }

  Widget _configDropdown({
    required String label,
    String? value,
    required List<String> items,
    required ValueChanged<String?> onChanged,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(label, style: const TextStyle(color: Colors.white38, fontSize: 10)),
        const SizedBox(height: 2),
        Container(
          height: 32,
          padding: const EdgeInsets.symmetric(horizontal: 8),
          decoration: BoxDecoration(
            color: const Color(0xFF0F0F1E),
            borderRadius: BorderRadius.circular(6),
            border: Border.all(color: const Color(0xFF2D3561)),
          ),
          child: DropdownButtonHideUnderline(
            child: DropdownButton<String>(
              value: items.contains(value) ? value : null,
              isDense: true,
              dropdownColor: const Color(0xFF16213E),
              style: const TextStyle(color: Colors.white, fontSize: 12),
              items: items.map((e) => DropdownMenuItem(
                    value: e,
                    child: Text(e.length > 12 ? '${e.substring(0, 12)}…' : e,
                        style: const TextStyle(fontSize: 11)),
                  )).toList(),
              onChanged: onChanged,
            ),
          ),
        ),
      ],
    );
  }

  Widget _configField({
    required String label,
    required TextEditingController ctrl,
    required double width,
    required ValueChanged<String> onChanged,
  }) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(label, style: const TextStyle(color: Colors.white38, fontSize: 10)),
        const SizedBox(height: 2),
        SizedBox(
          width: width,
          height: 32,
          child: TextField(
            controller: ctrl,
            onChanged: onChanged,
            style: const TextStyle(color: Colors.white, fontSize: 12),
            decoration: InputDecoration(
              filled: true,
              fillColor: const Color(0xFF0F0F1E),
              contentPadding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(6),
                  borderSide: const BorderSide(color: Color(0xFF2D3561))),
              enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(6),
                  borderSide: const BorderSide(color: Color(0xFF2D3561))),
            ),
          ),
        ),
      ],
    );
  }

  Widget _infoChip(String text, Color color) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
      decoration: BoxDecoration(
        color: color.withOpacity(0.1),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: color.withOpacity(0.3)),
      ),
      child: Text(text, style: TextStyle(color: color, fontSize: 11, fontWeight: FontWeight.w600)),
    );
  }

  // ── Positions Card ─────────────────────────────────────────────────────────

  Widget _buildPositionsCard(TradeViewModel vm) {
    final all = vm.positions;
    if (all.isEmpty && !vm.loading) {
      return const Center(
        child: Text('No positions yet. Sell an option or run a simulation.',
            style: TextStyle(color: Colors.white38, fontSize: 13)),
      );
    }

    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 12),
      decoration: BoxDecoration(
        color: const Color(0xFF16213E),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: const Color(0xFF2D3561).withOpacity(0.6)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // Header
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 10, 12, 0),
            child: Row(
              children: [
                const Icon(Icons.receipt_long, color: Color(0xFF387ADF), size: 18),
                const SizedBox(width: 8),
                Text('Positions (${all.length})',
                    style: const TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.bold)),
                const Spacer(),
                _pnlSummary(all),
              ],
            ),
          ),
          const Divider(color: Color(0xFF2D3561), height: 16),
          // Scrollable table
          Expanded(
            child: SingleChildScrollView(
              child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                child: DataTable(
                  columnSpacing: 14,
                  headingRowHeight: 32,
                  dataRowMinHeight: 36,
                  dataRowMaxHeight: 36,
                  headingTextStyle: const TextStyle(
                      color: Colors.white54, fontSize: 11, fontWeight: FontWeight.w600),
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
                    DataColumn(label: Text('Exit Reason')),
                    DataColumn(label: Text('Action')),
                  ],
                  rows: all.map((p) => _positionRow(vm, p)).toList(),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  DataRow _positionRow(TradeViewModel vm, TradePosition p) {
    final pnlColor = p.pnl > 0 ? const Color(0xFF00C897) : (p.pnl < 0 ? Colors.redAccent : Colors.white54);
    final statusColor = p.isOpen ? Colors.orange : (p.pnl >= 0 ? const Color(0xFF00C897) : Colors.redAccent);
    final time = p.entryTime.length > 16 ? p.entryTime.substring(11, 16) : p.entryTime;

    return DataRow(cells: [
      DataCell(Text(time, style: const TextStyle(color: Colors.white70, fontSize: 11))),
      DataCell(Text('${p.strike} ${p.optionType}',
          style: const TextStyle(color: Colors.white, fontSize: 11, fontWeight: FontWeight.w600))),
      DataCell(Text('₹${p.entryPrice.toStringAsFixed(1)}',
          style: const TextStyle(color: Colors.white70, fontSize: 11))),
      DataCell(Text('₹${p.currentPrice.toStringAsFixed(1)}',
          style: TextStyle(color: pnlColor, fontSize: 11))),
      DataCell(Text(p.exitPrice != null ? '₹${p.exitPrice!.toStringAsFixed(1)}' : '—',
          style: const TextStyle(color: Colors.white54, fontSize: 11))),
      DataCell(Text('${p.pnl >= 0 ? "+" : ""}${p.pnl.toStringAsFixed(1)}',
          style: TextStyle(color: pnlColor, fontSize: 11, fontWeight: FontWeight.w600))),
      DataCell(Text('${p.pnlTotal >= 0 ? "+" : ""}₹${p.pnlTotal.toStringAsFixed(0)}',
          style: TextStyle(color: pnlColor, fontSize: 11, fontWeight: FontWeight.bold))),
      DataCell(Text('${p.tpPct.toStringAsFixed(0)}%',
          style: const TextStyle(color: Colors.white54, fontSize: 11))),
      DataCell(Text('${p.slPct.toStringAsFixed(0)}%',
          style: const TextStyle(color: Colors.white54, fontSize: 11))),
      DataCell(Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
        decoration: BoxDecoration(
          color: statusColor.withOpacity(0.15),
          borderRadius: BorderRadius.circular(4),
        ),
        child: Text(p.status,
            style: TextStyle(color: statusColor, fontSize: 10, fontWeight: FontWeight.w600)),
      )),
      DataCell(Text(p.exitReason ?? '—',
          style: TextStyle(
            color: _exitReasonColor(p.exitReason),
            fontSize: 11,
            fontWeight: FontWeight.w500,
          ))),
      DataCell(p.isOpen
          ? InkWell(
              onTap: () => vm.closePosition(p.id),
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: Colors.red.withOpacity(0.2),
                  borderRadius: BorderRadius.circular(4),
                  border: Border.all(color: Colors.red.withOpacity(0.4)),
                ),
                child: const Text('Close',
                    style: TextStyle(color: Colors.redAccent, fontSize: 10, fontWeight: FontWeight.w600)),
              ),
            )
          : const SizedBox()),
    ]);
  }

  Color _exitReasonColor(String? reason) {
    switch (reason) {
      case 'TP': return const Color(0xFF00C897);
      case 'SL': return Colors.redAccent;
      case 'SL_TRAIL': return Colors.orange;
      case 'EOD': return Colors.white54;
      case 'MANUAL': return const Color(0xFF387ADF);
      default: return Colors.white38;
    }
  }

  Widget _pnlSummary(List<TradePosition> positions) {
    double total = 0;
    for (final p in positions) {
      total += p.pnlTotal;
    }
    final color = total > 0 ? const Color(0xFF00C897) : (total < 0 ? Colors.redAccent : Colors.white54);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: color.withOpacity(0.1),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: color.withOpacity(0.3)),
      ),
      child: Text(
        'Total: ${total >= 0 ? "+" : ""}₹${total.toStringAsFixed(0)}',
        style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.bold),
      ),
    );
  }

  Widget _buildMsg(String msg, bool isError) {
    final color = isError ? Colors.redAccent : const Color(0xFF00C897);
    return Container(
      margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
      decoration: BoxDecoration(
        color: color.withOpacity(0.1),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withOpacity(0.3)),
      ),
      child: Text(msg, style: TextStyle(color: color, fontSize: 12), textAlign: TextAlign.center),
    );
  }
}
