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
  final Map<int, TextEditingController> _notesCtrls = {};
  final Map<int, TextEditingController> _descCtrls = {};
  final _symbolCtrl = TextEditingController(text: 'NIFTY');

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<SignalsViewModel>().loadLabels();
    });
  }

  @override
  void dispose() {
    for (final c in _notesCtrls.values) c.dispose();
    for (final c in _descCtrls.values) c.dispose();
    _symbolCtrl.dispose();
    super.dispose();
  }

  TextEditingController _notesCtrl(PriceActionLabel l) =>
      _notesCtrls.putIfAbsent(l.id ?? 0, () => TextEditingController(text: l.userNotes ?? ''));

  TextEditingController _descCtrl(PriceActionLabel l) =>
      _descCtrls.putIfAbsent(l.id ?? 0, () => TextEditingController(text: l.description));

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<SignalsViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Column(
        children: [
          _buildAnalyseBar(vm),
          if (vm.analysing)
            const LinearProgressIndicator(color: Color(0xFF7B2DDB), backgroundColor: Color(0xFF2A2A3E)),
          if (vm.analyseMsg.isNotEmpty)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 5),
              color: const Color(0xFF0F0F23),
              child: Text(vm.analyseMsg,
                  style: const TextStyle(color: Colors.white54, fontSize: 11)),
            ),
          _buildStatsRow(vm),
          _buildFilterRow(vm),
          const Divider(height: 1, color: Color(0xFF2D3561)),
          _buildHeader(),
          const Divider(height: 1, color: Color(0xFF2D3561)),
          if (vm.loading)
            const Expanded(
                child: Center(child: CircularProgressIndicator(color: Color(0xFF387ADF))))
          else if (vm.labels.isEmpty)
            Expanded(
              child: Center(
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  const Icon(Icons.school_outlined, color: Colors.white24, size: 64),
                  const SizedBox(height: 16),
                  const Text('No training patterns yet',
                      style: TextStyle(color: Colors.white38, fontSize: 16)),
                  const SizedBox(height: 8),
                  const Text('Run Price Action analysis to detect patterns',
                      style: TextStyle(color: Colors.white24, fontSize: 13)),
                  const SizedBox(height: 16),
                  ElevatedButton.icon(
                    onPressed: vm.loadLabels,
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
              child: ListView.builder(
                itemCount: vm.labels.length,
                itemBuilder: (_, i) => _labelCard(vm, vm.labels[i]),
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

  // ── Analyse Bar (date picker + symbol config) ──────────────────────────────

  Future<void> _pickDate(SignalsViewModel vm) async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: vm.selectedDate ?? now,
      firstDate: now.subtract(const Duration(days: 365)),
      lastDate: now,
      builder: (context, child) => Theme(
        data: ThemeData.dark().copyWith(
          colorScheme: const ColorScheme.dark(
            primary: Color(0xFF7B2DDB),
            surface: Color(0xFF16213E),
          ),
        ),
        child: child!,
      ),
    );
    if (picked != null) vm.setSelectedDate(picked);
  }

  Widget _buildAnalyseBar(SignalsViewModel vm) => Container(
        color: const Color(0xFF16213E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
        child: Row(
          children: [
            // Symbol
            SizedBox(
              width: 100,
              child: TextField(
                controller: _symbolCtrl,
                style: const TextStyle(color: Colors.white, fontSize: 13),
                decoration: _inputDeco('Symbol'),
                onSubmitted: (v) => vm.setSymbol(v),
              ),
            ),
            const SizedBox(width: 8),
            // Exchange dropdown
            _configDropdown<String>(
              value: vm.exchange,
              items: const ['NFO', 'NSE', 'BSE'],
              onChanged: (v) => vm.setExchange(v!),
            ),
            const SizedBox(width: 8),
            // Interval dropdown
            _configDropdown<int>(
              value: vm.interval,
              items: const [1, 3, 5, 15, 30, 60],
              onChanged: (v) => vm.setInterval(v!),
              display: (v) => '${v}m',
            ),
            const SizedBox(width: 8),
            // Date picker
            InkWell(
              onTap: () => _pickDate(vm),
              borderRadius: BorderRadius.circular(8),
              child: Container(
                height: 34,
                padding: const EdgeInsets.symmetric(horizontal: 10),
                decoration: BoxDecoration(
                  color: const Color(0xFF0F0F1E),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: vm.selectedDate != null
                        ? const Color(0xFF7B2DDB)
                        : const Color(0xFF2D3561),
                  ),
                ),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  Icon(Icons.calendar_today, size: 14,
                      color: vm.selectedDate != null ? const Color(0xFF7B2DDB) : Colors.white54),
                  const SizedBox(width: 6),
                  Text(
                    vm.selectedDate != null
                        ? '${vm.selectedDate!.year}-${vm.selectedDate!.month.toString().padLeft(2, '0')}-${vm.selectedDate!.day.toString().padLeft(2, '0')}'
                        : 'Select Date',
                    style: TextStyle(
                      color: vm.selectedDate != null ? const Color(0xFF7B2DDB) : Colors.white54,
                      fontSize: 12,
                    ),
                  ),
                  if (vm.selectedDate != null) ...[
                    const SizedBox(width: 4),
                    InkWell(
                      onTap: () => vm.setSelectedDate(null),
                      child: const Icon(Icons.close, size: 14, color: Colors.white38),
                    ),
                  ],
                ]),
              ),
            ),
            const SizedBox(width: 12),
            // Analyse button
            ElevatedButton.icon(
              onPressed: vm.analysing || vm.selectedDate == null
                  ? null
                  : () { vm.setSymbol(_symbolCtrl.text.trim()); vm.analyseDate(); },
              icon: const Icon(Icons.psychology, size: 16),
              label: Text(vm.analysing ? 'Analysing...' : 'Analyse Date',
                  style: const TextStyle(fontSize: 12)),
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFF7B2DDB),
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
                minimumSize: Size.zero,
                disabledBackgroundColor: const Color(0xFF7B2DDB).withOpacity(0.3),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
              ),
            ),
            const Spacer(),
            // Load all labels (no date filter)
            ElevatedButton.icon(
              onPressed: vm.loading ? null : () {
                vm.setSymbol(_symbolCtrl.text.trim());
                vm.loadLabels();
              },
              icon: const Icon(Icons.list_alt, size: 14),
              label: const Text('Load All', style: TextStyle(fontSize: 11)),
              style: ElevatedButton.styleFrom(
                backgroundColor: const Color(0xFF387ADF),
                foregroundColor: Colors.white,
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                minimumSize: Size.zero,
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
              ),
            ),
          ],
        ),
      );

  Widget _configDropdown<T>({
    required T value,
    required List<T> items,
    required ValueChanged<T?> onChanged,
    String Function(T)? display,
  }) =>
      Container(
        height: 34,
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
            style: const TextStyle(color: Colors.white, fontSize: 12),
            items: items
                .map((v) => DropdownMenuItem<T>(
                    value: v,
                    child: Text(display != null ? display(v) : v.toString())))
                .toList(),
            onChanged: onChanged,
          ),
        ),
      );

  // ── Stats Row ─────────────────────────────────────────────────────────────

  Widget _buildStatsRow(SignalsViewModel vm) => Container(
        color: const Color(0xFF16213E),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
        child: Row(
          children: [
            const Icon(Icons.school, color: Color(0xFF387ADF), size: 18),
            const SizedBox(width: 8),
            const Text('Training Data',
                style: TextStyle(color: Colors.white, fontSize: 14, fontWeight: FontWeight.bold)),
            const SizedBox(width: 16),
            _statChip('Total', '${vm.total}', Colors.white70),
            const SizedBox(width: 12),
            _statChip('Reviewed', '${vm.confirmed}', const Color(0xFF387ADF)),
            const SizedBox(width: 12),
            _statChip('Correct', '${vm.correct}', const Color(0xFF00C897)),
            const SizedBox(width: 12),
            _statChip('Incorrect', '${vm.incorrect}', const Color(0xFFFF5252)),
            const SizedBox(width: 12),
            _statChip('Accuracy', '${vm.accuracy.toStringAsFixed(0)}%',
                vm.accuracy >= 70 ? const Color(0xFF00C897) : Colors.orange),
            const Spacer(),
            IconButton(
              icon: const Icon(Icons.refresh, color: Colors.white54, size: 20),
              onPressed: vm.loadLabels,
              tooltip: 'Refresh',
            ),
          ],
        ),
      );

  Widget _statChip(String label, String value, Color color) => Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(value,
              style: TextStyle(color: color, fontSize: 14, fontWeight: FontWeight.bold)),
          const SizedBox(height: 2),
          Text(label, style: const TextStyle(color: Colors.white38, fontSize: 9)),
        ],
      );

  // ── Filter Row ────────────────────────────────────────────────────────────

  Widget _buildFilterRow(SignalsViewModel vm) => Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
        child: Row(
          children: [
            const Text('Filter: ', style: TextStyle(color: Colors.white38, fontSize: 11)),
            const SizedBox(width: 8),
            _filterChip(vm, '', 'All'),
            const SizedBox(width: 4),
            _filterChip(vm, 'BREAKOUT', 'Breakout'),
            const SizedBox(width: 4),
            _filterChip(vm, 'BREAKDOWN', 'Breakdown'),
            const SizedBox(width: 4),
            _filterChip(vm, 'RETEST', 'Retest'),
            const SizedBox(width: 4),
            _filterChip(vm, 'FALSE_BREAKOUT', 'False BO'),
            const SizedBox(width: 4),
            _filterChip(vm, 'SR_FLIP', 'S/R Flip'),
            const SizedBox(width: 4),
            _filterChip(vm, 'CONSOLIDATION', 'Consol'),
            const SizedBox(width: 4),
            _filterChip(vm, 'PULLBACK', 'Pullback'),
            const SizedBox(width: 4),
            _filterChip(vm, 'TOUCH_REVERSAL', 'Touch Rev'),
            const Spacer(),
            // Confirmed only toggle
            InkWell(
              onTap: () => vm.setConfirmedOnly(!vm.confirmedOnly),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                Icon(
                  vm.confirmedOnly ? Icons.check_box : Icons.check_box_outline_blank,
                  size: 16,
                  color: vm.confirmedOnly ? const Color(0xFF387ADF) : Colors.white38,
                ),
                const SizedBox(width: 4),
                Text('Reviewed only',
                    style: TextStyle(
                      color: vm.confirmedOnly ? const Color(0xFF387ADF) : Colors.white38,
                      fontSize: 10,
                    )),
              ]),
            ),
          ],
        ),
      );

  Widget _filterChip(SignalsViewModel vm, String type, String label) {
    final isActive = vm.filterType == type;
    return InkWell(
      onTap: () => vm.setFilter(type),
      borderRadius: BorderRadius.circular(4),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
        decoration: BoxDecoration(
          color: isActive ? const Color(0xFF387ADF).withOpacity(0.2) : Colors.transparent,
          borderRadius: BorderRadius.circular(4),
          border: Border.all(
            color: isActive ? const Color(0xFF387ADF) : const Color(0xFF2D3561),
          ),
        ),
        child: Text(label,
            style: TextStyle(
              color: isActive ? const Color(0xFF387ADF) : Colors.white38,
              fontSize: 9,
              fontWeight: isActive ? FontWeight.bold : FontWeight.normal,
            )),
      ),
    );
  }

  // ── Header ────────────────────────────────────────────────────────────────

  Widget _buildHeader() => Container(
        color: const Color(0xFF0F0F23),
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: const Row(
          children: [
            SizedBox(width: 40, child: Text('ID', style: _headerStyle)),
            SizedBox(width: 110, child: Text('Type', style: _headerStyle)),
            SizedBox(width: 60, child: Text('Level', style: _headerStyle)),
            SizedBox(width: 80, child: Text('Price', style: _headerStyle)),
            SizedBox(width: 130, child: Text('Date/Time', style: _headerStyle)),
            SizedBox(width: 50, child: Text('Conf.', style: _headerStyle)),
            SizedBox(width: 60, child: Text('Status', style: _headerStyle)),
            Expanded(child: Text('Actions', style: _headerStyle)),
          ],
        ),
      );

  static const _headerStyle = TextStyle(
      color: Colors.white70, fontSize: 11, fontWeight: FontWeight.bold);

  // ── Label Card ──────────────────────────────────────────────────────────

  Widget _labelCard(SignalsViewModel vm, PriceActionLabel l) {
    final isExpanded = _expandedId == l.id;
    final typeColor = _typeColor(l.type);
    final confPct = (l.confidence * 100).toStringAsFixed(0);

    return Column(
      children: [
        InkWell(
          onTap: () => setState(() => _expandedId = isExpanded ? null : l.id),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
            decoration: BoxDecoration(
              color: isExpanded ? const Color(0xFF16213E) : Colors.transparent,
              border: Border(
                  bottom: BorderSide(color: const Color(0xFF2D3561).withOpacity(0.3))),
            ),
            child: Row(
              children: [
                SizedBox(width: 40, child: Text('#${l.id ?? ""}',
                    style: const TextStyle(color: Colors.white38, fontSize: 11))),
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
                const SizedBox(width: 4),
                SizedBox(width: 60, child: Text(l.levelName,
                    style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.bold))),
                SizedBox(width: 80, child: Text(l.levelPrice.toStringAsFixed(2),
                    style: const TextStyle(color: Colors.white70, fontSize: 11))),
                SizedBox(width: 130, child: Text(l.candleTime,
                    style: const TextStyle(color: Colors.white38, fontSize: 10))),
                SizedBox(width: 50, child: Text('$confPct%',
                    style: TextStyle(
                      color: l.confidence >= 0.7
                          ? const Color(0xFF00C897)
                          : l.confidence >= 0.5 ? Colors.orange : Colors.white38,
                      fontSize: 11, fontWeight: FontWeight.bold))),
                // Status
                SizedBox(width: 60, child: _statusBadge(l)),
                // Actions
                Expanded(child: Row(children: [
                  if (!l.userConfirmed) ...[
                    _smallBtn('✓', const Color(0xFF00C897),
                        () => vm.confirmLabel(l.id!, true)),
                    const SizedBox(width: 4),
                    _smallBtn('✗', const Color(0xFFFF5252),
                        () => vm.confirmLabel(l.id!, false)),
                    const SizedBox(width: 4),
                  ],
                  _smallBtn('🗑', Colors.white24, () => _confirmDelete(vm, l)),
                  const Spacer(),
                  Icon(isExpanded ? Icons.expand_less : Icons.expand_more,
                      color: Colors.white38, size: 16),
                ])),
              ],
            ),
          ),
        ),
        if (isExpanded) _buildEditPanel(vm, l),
      ],
    );
  }

  Widget _statusBadge(PriceActionLabel l) {
    if (!l.userConfirmed) {
      return const Text('Pending', style: TextStyle(color: Colors.white24, fontSize: 10));
    }
    final isCorrect = l.userCorrect == true;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 2),
      decoration: BoxDecoration(
        color: (isCorrect ? const Color(0xFF00C897) : const Color(0xFFFF5252)).withOpacity(0.12),
        borderRadius: BorderRadius.circular(3),
      ),
      child: Text(isCorrect ? '✓ Correct' : '✗ Wrong',
          style: TextStyle(
            color: isCorrect ? const Color(0xFF00C897) : const Color(0xFFFF5252),
            fontSize: 9, fontWeight: FontWeight.w600)),
    );
  }

  Widget _smallBtn(String label, Color color, VoidCallback onTap) => InkWell(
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

  void _confirmDelete(SignalsViewModel vm, PriceActionLabel l) {
    showDialog(
      context: context,
      builder: (_) => AlertDialog(
        backgroundColor: const Color(0xFF16213E),
        title: const Text('Delete Pattern', style: TextStyle(color: Colors.white)),
        content: Text('Delete "${l.type.replaceAll('_', ' ')}" at ${l.levelName}?',
            style: const TextStyle(color: Colors.white70)),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () { Navigator.pop(context); vm.deleteLabel(l.id!); },
            child: const Text('Delete', style: TextStyle(color: Colors.red)),
          ),
        ],
      ),
    );
  }

  // ── Edit Panel ──────────────────────────────────────────────────────────

  Widget _buildEditPanel(SignalsViewModel vm, PriceActionLabel l) {
    final notesCtrl = _notesCtrl(l);
    final descCtrl = _descCtrl(l);

    return Container(
      color: const Color(0xFF0F0F23),
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Info row
          Row(children: [
            _detailChip('Level', '${l.levelName} @ ${l.levelPrice.toStringAsFixed(2)}'),
            const SizedBox(width: 16),
            _detailChip('Price at Detection', l.priceAtDetection.toStringAsFixed(2)),
            const SizedBox(width: 16),
            _detailChip('Confidence', '${(l.confidence * 100).toStringAsFixed(0)}%'),
            if (l.direction.isNotEmpty) ...[
              const SizedBox(width: 16),
              _detailChip('Direction', l.direction),
            ],
          ]),
          const SizedBox(height: 12),
          // Editable type
          const Text('✏️ Edit Pattern',
              style: TextStyle(color: Color(0xFF387ADF), fontSize: 12, fontWeight: FontWeight.bold)),
          const SizedBox(height: 8),
          Row(children: [
            // Type dropdown
            const Text('Type: ', style: TextStyle(color: Colors.white38, fontSize: 11)),
            _typeDropdown(vm, l),
            const SizedBox(width: 16),
            // Correctness toggle
            const Text('Correct: ', style: TextStyle(color: Colors.white38, fontSize: 11)),
            _correctnessToggle(vm, l),
          ]),
          const SizedBox(height: 10),
          // Description editor
          TextField(
            controller: descCtrl,
            style: const TextStyle(color: Colors.white, fontSize: 12),
            maxLines: 2,
            decoration: _inputDeco('Description (editable — this feeds the model)'),
          ),
          const SizedBox(height: 8),
          // Notes editor
          Row(children: [
            Expanded(
              child: TextField(
                controller: notesCtrl,
                style: const TextStyle(color: Colors.white, fontSize: 12),
                decoration: _inputDeco('Your notes (e.g. "Level held well on retest")'),
              ),
            ),
            const SizedBox(width: 8),
            ElevatedButton.icon(
              onPressed: () {
                vm.updateLabel(l.id!,
                    description: descCtrl.text,
                    userNotes: notesCtrl.text);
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
          ]),
          const SizedBox(height: 8),
          const Text(
            'Edits here refine what the model learns. Confirmed patterns with accurate descriptions improve signal quality.',
            style: TextStyle(color: Colors.white24, fontSize: 10, fontStyle: FontStyle.italic),
          ),
        ],
      ),
    );
  }

  Widget _typeDropdown(SignalsViewModel vm, PriceActionLabel l) {
    const types = ['BREAKOUT', 'BREAKDOWN', 'RETEST', 'FALSE_BREAKOUT',
        'FALSE_BREAKDOWN', 'SR_FLIP', 'CONSOLIDATION', 'PULLBACK', 'TOUCH_REVERSAL'];
    return Container(
      height: 30,
      padding: const EdgeInsets.symmetric(horizontal: 8),
      decoration: BoxDecoration(
        color: const Color(0xFF1A1A2E),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: const Color(0xFF2D3561)),
      ),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<String>(
          value: types.contains(l.type) ? l.type : types.first,
          dropdownColor: const Color(0xFF16213E),
          style: const TextStyle(color: Colors.white, fontSize: 11),
          items: types.map((t) => DropdownMenuItem(
              value: t,
              child: Text(t.replaceAll('_', ' '), style: TextStyle(color: _typeColor(t))))).toList(),
          onChanged: (v) {
            if (v != null && v != l.type) {
              vm.updateLabel(l.id!, labelType: v);
            }
          },
        ),
      ),
    );
  }

  Widget _correctnessToggle(SignalsViewModel vm, PriceActionLabel l) {
    return Row(mainAxisSize: MainAxisSize.min, children: [
      _toggleBtn('✓', const Color(0xFF00C897), l.userCorrect == true,
          () => vm.updateLabel(l.id!, userCorrect: true)),
      const SizedBox(width: 4),
      _toggleBtn('✗', const Color(0xFFFF5252), l.userConfirmed && l.userCorrect != true,
          () => vm.updateLabel(l.id!, userCorrect: false)),
      const SizedBox(width: 4),
      _toggleBtn('?', Colors.white38, !l.userConfirmed, null),
    ]);
  }

  Widget _toggleBtn(String label, Color color, bool active, VoidCallback? onTap) => InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(4),
        child: Container(
          width: 26, height: 26,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color: active ? color.withOpacity(0.2) : Colors.transparent,
            borderRadius: BorderRadius.circular(4),
            border: Border.all(color: active ? color : const Color(0xFF2D3561)),
          ),
          child: Text(label, style: TextStyle(
            color: active ? color : Colors.white24, fontSize: 12, fontWeight: FontWeight.bold)),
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

  InputDecoration _inputDeco(String label) => InputDecoration(
        labelText: label,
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
      );

  Color _typeColor(String type) {
    switch (type) {
      case 'BREAKOUT': return const Color(0xFF00C897);
      case 'BREAKDOWN': return const Color(0xFFFF5252);
      case 'RETEST': return Colors.cyan;
      case 'FALSE_BREAKOUT':
      case 'FALSE_BREAKDOWN': return Colors.orange;
      case 'SR_FLIP': return Colors.purple;
      case 'CONSOLIDATION': return Colors.blueGrey;
      case 'PULLBACK': return Colors.amber;
      case 'TOUCH_REVERSAL': return const Color(0xFFE040FB);
      default: return Colors.white38;
    }
  }
}
