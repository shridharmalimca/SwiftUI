import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../viewmodels/model_viewmodel.dart';

class ModelView extends StatefulWidget {
  const ModelView({super.key});

  @override
  State<ModelView> createState() => _ModelViewState();
}

class _ModelViewState extends State<ModelView> {
  final _hostCtrl  = TextEditingController();
  final _modelCtrl = TextEditingController();
  late final ModelViewModel _vm;

  @override
  void initState() {
    super.initState();
    _vm = context.read<ModelViewModel>();
    _hostCtrl.text  = _vm.ollamaHost;
    _modelCtrl.text = _vm.ollamaModel;
    _vm.addListener(_syncFields);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _vm.loadConfig();
    });
  }

  void _syncFields() {
    if (!mounted) return;
    if (_vm.loading) return;
    if (_hostCtrl.text.isEmpty && _vm.ollamaHost.isNotEmpty) {
      _hostCtrl.text = _vm.ollamaHost;
    }
    if (_modelCtrl.text.isEmpty && _vm.ollamaModel.isNotEmpty) {
      _modelCtrl.text = _vm.ollamaModel;
    }
  }

  @override
  void dispose() {
    _vm.removeListener(_syncFields);
    _hostCtrl.dispose();
    _modelCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<ModelViewModel>();

    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      body: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 440),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                _buildHeader(),
                const SizedBox(height: 32),

                _buildCard(children: [
                  _buildLabel('Ollama Host'),
                  _buildInput(_hostCtrl, 'http://localhost:11434'),
                  const SizedBox(height: 16),
                  _buildLabel('Ollama Model'),
                  _buildInput(_modelCtrl, 'llama3'),
                  const SizedBox(height: 20),
                  _buildButton(
                    label: 'Save Model Config',
                    icon: Icons.save_outlined,
                    color: const Color(0xFF2D5BE3),
                    onTap: vm.loading
                        ? null
                        : () => vm.saveConfig(
                              _hostCtrl.text.trim(),
                              _modelCtrl.text.trim(),
                            ),
                  ),
                ]),

                const SizedBox(height: 24),

                // Fine-tune section
                _buildCard(children: [
                  Row(children: [
                    const Icon(Icons.model_training, color: Color(0xFF7B2DDB), size: 22),
                    const SizedBox(width: 8),
                    const Text('Fine-Tune Model',
                        style: TextStyle(color: Colors.white, fontSize: 16,
                            fontWeight: FontWeight.bold)),
                  ]),
                  const SizedBox(height: 8),
                  const Text(
                    'Build a custom Ollama model with confirmed training patterns baked in. '
                    'This creates a new model variant that remembers your patterns without needing prompt injection.',
                    style: TextStyle(color: Colors.white38, fontSize: 12, height: 1.4),
                  ),
                  const SizedBox(height: 16),
                  // Stats row
                  Row(children: [
                    _statChip('Training Data', '${vm.ftExamples}', Colors.white70),
                    const SizedBox(width: 12),
                    _statChip('Correct', '${vm.ftCorrect}', const Color(0xFF00C897)),
                    const SizedBox(width: 12),
                    _statChip('Incorrect', '${vm.ftIncorrect}', const Color(0xFFFF5252)),
                  ]),
                  const SizedBox(height: 16),
                  _buildButton(
                    label: vm.finetuning ? 'Building Model...' : 'Fine-Tune Now',
                    icon: Icons.auto_fix_high,
                    color: const Color(0xFF7B2DDB),
                    onTap: (vm.finetuning || vm.ftExamples == 0)
                        ? null
                        : () => vm.fineTune(),
                  ),
                  if (vm.ftExamples == 0)
                    const Padding(
                      padding: EdgeInsets.only(top: 8),
                      child: Text(
                        'No confirmed training labels yet. Go to Training tab and mark patterns as correct/incorrect first.',
                        style: TextStyle(color: Colors.orange, fontSize: 11),
                      ),
                    ),
                ]),

                if (vm.ftMessage.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  _buildMessage(vm.ftMessage),
                ],

                if (vm.message.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  _buildMessage(vm.message),
                ],

                if (vm.loading || vm.finetuning) ...[
                  const SizedBox(height: 24),
                  const LinearProgressIndicator(
                      color: Color(0xFF387ADF),
                      backgroundColor: Color(0xFF2A2A3E)),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  // ── Widgets ────────────────────────────────────────────────────────────────

  Widget _buildHeader() => Column(
        children: [
          Container(
            width: 64,
            height: 64,
            decoration: BoxDecoration(
              color: const Color(0xFF7B2DDB),
              borderRadius: BorderRadius.circular(16),
            ),
            child: const Icon(Icons.smart_toy, color: Colors.white, size: 36),
          ),
          const SizedBox(height: 16),
          const Text('Model Config',
              style: TextStyle(
                  color: Colors.white,
                  fontSize: 26,
                  fontWeight: FontWeight.bold,
                  letterSpacing: 0.5)),
          const SizedBox(height: 4),
          const Text('Ollama LLM Settings',
              style: TextStyle(color: Colors.white54, fontSize: 14)),
        ],
      );

  Widget _buildCard({required List<Widget> children}) => Container(
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(
          color: const Color(0xFF16213E),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: const Color(0xFF2D3561).withOpacity(0.6)),
        ),
        child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
      );

  Widget _buildLabel(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(text,
            style: const TextStyle(
                color: Colors.white70,
                fontSize: 13,
                fontWeight: FontWeight.w500)),
      );

  Widget _buildInput(TextEditingController ctrl, String hint) => TextField(
        controller: ctrl,
        style: const TextStyle(color: Colors.white, fontSize: 14),
        decoration: InputDecoration(
          hintText: hint,
          hintStyle: const TextStyle(color: Colors.white30, fontSize: 14),
          filled: true,
          fillColor: const Color(0xFF0F0F1E),
          contentPadding:
              const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
              borderSide: const BorderSide(color: Color(0xFF2D3561))),
          enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
              borderSide: const BorderSide(color: Color(0xFF2D3561))),
          focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
              borderSide: const BorderSide(color: Color(0xFF387ADF))),
        ),
      );

  Widget _buildButton({
    required String label,
    required IconData icon,
    required Color color,
    VoidCallback? onTap,
  }) =>
      ElevatedButton.icon(
        onPressed: onTap,
        icon: Icon(icon, size: 18),
        label: Text(label, style: const TextStyle(fontWeight: FontWeight.w600)),
        style: ElevatedButton.styleFrom(
          backgroundColor: color,
          foregroundColor: Colors.white,
          padding: const EdgeInsets.symmetric(vertical: 14),
          shape:
              RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
          disabledBackgroundColor: color.withOpacity(0.4),
        ),
      );

  Widget _buildMessage(String msg) {
    final isError = msg.toLowerCase().contains('error') ||
        msg.toLowerCase().contains('fail');
    final color = isError ? Colors.redAccent : const Color(0xFF00C897);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: color.withOpacity(0.1),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withOpacity(0.3)),
      ),
      child: Text(msg,
          style: TextStyle(color: color, fontSize: 13),
          textAlign: TextAlign.center),
    );
  }

  Widget _statChip(String label, String value, Color color) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
        decoration: BoxDecoration(
          color: color.withOpacity(0.08),
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: color.withOpacity(0.2)),
        ),
        child: Column(children: [
          Text(value,
              style: TextStyle(color: color, fontSize: 16, fontWeight: FontWeight.bold)),
          const SizedBox(height: 2),
          Text(label, style: TextStyle(color: color.withOpacity(0.7), fontSize: 10)),
        ]),
      );
}
