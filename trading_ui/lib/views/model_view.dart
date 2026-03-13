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

  @override
  void initState() {
    super.initState();
    final vm = context.read<ModelViewModel>();
    _hostCtrl.text  = vm.ollamaHost;
    _modelCtrl.text = vm.ollamaModel;
    vm.addListener(_syncFields);
    // Load config on first display (backend should be ready by now)
    WidgetsBinding.instance.addPostFrameCallback((_) {
      context.read<ModelViewModel>().loadConfig();
    });
  }

  void _syncFields() {
    if (!mounted) return;
    final vm = context.read<ModelViewModel>();
    if (vm.loading) return;
    if (_hostCtrl.text.isEmpty && vm.ollamaHost.isNotEmpty) {
      _hostCtrl.text = vm.ollamaHost;
    }
    if (_modelCtrl.text.isEmpty && vm.ollamaModel.isNotEmpty) {
      _modelCtrl.text = vm.ollamaModel;
    }
  }

  @override
  void dispose() {
    context.read<ModelViewModel>().removeListener(_syncFields);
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

                if (vm.message.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  _buildMessage(vm.message),
                ],

                if (vm.loading) ...[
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
}
