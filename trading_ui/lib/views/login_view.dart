import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../viewmodels/login_viewmodel.dart';

class LoginView extends StatefulWidget {
  const LoginView({super.key});

  @override
  State<LoginView> createState() => _LoginViewState();
}

class _LoginViewState extends State<LoginView> {
  final _apiKeyCtrl    = TextEditingController();
  final _secretCtrl    = TextEditingController();
  final _tokenCtrl     = TextEditingController();
  final _reqTokenCtrl  = TextEditingController();
  bool _secretVisible  = false;
  bool _tokenVisible   = false;

  @override
  void initState() {
    super.initState();
    // Sync fields after first frame (ViewModel may already have data)
    WidgetsBinding.instance.addPostFrameCallback((_) => _syncFields());
    // Also listen for future updates (e.g., init completes after widget created)
    context.read<LoginViewModel>().addListener(_syncFields);
  }

  void _syncFields() {
    if (!mounted) return;
    final vm = context.read<LoginViewModel>();
    if (vm.loading) return;
    // Only update if fields are still empty and ViewModel has data
    if (_apiKeyCtrl.text.isEmpty && vm.auth.apiKey.isNotEmpty) {
      _apiKeyCtrl.text = vm.auth.apiKey;
    }
    if (_secretCtrl.text.isEmpty && vm.auth.apiSecret.isNotEmpty) {
      _secretCtrl.text = vm.auth.apiSecret;
    }
    if (_tokenCtrl.text.isEmpty && vm.auth.accessToken.isNotEmpty) {
      _tokenCtrl.text = vm.auth.accessToken;
    }
  }

  @override
  void dispose() {
    context.read<LoginViewModel>().removeListener(_syncFields);
    _apiKeyCtrl.dispose();
    _secretCtrl.dispose();
    _tokenCtrl.dispose();
    _reqTokenCtrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final vm = context.watch<LoginViewModel>();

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
                // Header
                _buildHeader(),
                const SizedBox(height: 32),

                // Backend status
                _buildBackendBadge(vm),
                const SizedBox(height: 24),

                if (!vm.backendReady && !vm.loading)
                  _buildBackendError()
                else ...[
                  // Credentials card
                  _buildCard(children: [
                    _buildLabel('API Key'),
                    _buildInput(_apiKeyCtrl, 'Enter your Kite API Key', obscure: false),
                    const SizedBox(height: 16),
                    _buildLabel('API Secret'),
                    _buildInput(_secretCtrl, 'Enter your Kite API Secret',
                        obscure: !_secretVisible,
                        suffix: IconButton(
                          icon: Icon(_secretVisible ? Icons.visibility_off : Icons.visibility,
                              color: Colors.white54, size: 20),
                          onPressed: () => setState(() => _secretVisible = !_secretVisible),
                        )),
                    const SizedBox(height: 16),
                    _buildLabel('Access Token'),
                    _buildInput(_tokenCtrl, 'Auto-filled after login or paste manually',
                        obscure: !_tokenVisible,
                        suffix: IconButton(
                          icon: Icon(_tokenVisible ? Icons.visibility_off : Icons.visibility,
                              color: Colors.white54, size: 20),
                          onPressed: () => setState(() => _tokenVisible = !_tokenVisible),
                        )),
                    const SizedBox(height: 20),
                    _buildButton(
                      label: 'Save Credentials',
                      icon: Icons.save_outlined,
                      color: const Color(0xFF2D5BE3),
                      onTap: vm.loading ? null : () => vm.saveCredentials(
                          _apiKeyCtrl.text.trim(), _secretCtrl.text.trim(),
                          accessToken: _tokenCtrl.text.trim().isEmpty
                              ? null : _tokenCtrl.text.trim()),
                    ),
                  ]),
                  const SizedBox(height: 16),

                  // Login flow
                  if (vm.step == LoginStep.loggedIn)
                    _buildLoggedInCard(vm)
                  else ...[
                    _buildCard(children: [
                      _buildButton(
                        label: 'Open Kite Login',
                        icon: Icons.open_in_browser,
                        color: const Color(0xFF387ADF),
                        onTap: vm.loading ? null : vm.openKiteLogin,
                      ),
                      if (vm.step == LoginStep.requestToken) ...[
                        const SizedBox(height: 20),
                        _buildLabel('Request Token'),
                        _buildSubtext(
                            'After login, copy the request_token from the redirect URL and paste it here.'),
                        const SizedBox(height: 8),
                        _buildInput(_reqTokenCtrl, 'Paste request_token here', obscure: false),
                        const SizedBox(height: 16),
                        _buildButton(
                          label: 'Complete Login',
                          icon: Icons.check_circle_outline,
                          color: const Color(0xFF00C897),
                          onTap: vm.loading ? null : () =>
                              vm.completeLogin(_reqTokenCtrl.text.trim()),
                        ),
                      ],
                    ]),
                  ],
                ],

                // Message
                if (vm.error.isNotEmpty) ...[
                  const SizedBox(height: 16),
                  _buildMessage(vm.error),
                ],

                // Loading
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
            width: 64, height: 64,
            decoration: BoxDecoration(
              color: const Color(0xFF2D5BE3),
              borderRadius: BorderRadius.circular(16),
            ),
            child: const Icon(Icons.candlestick_chart, color: Colors.white, size: 36),
          ),
          const SizedBox(height: 16),
          const Text('Trading LLM',
              style: TextStyle(color: Colors.white, fontSize: 26,
                  fontWeight: FontWeight.bold, letterSpacing: 0.5)),
          const SizedBox(height: 4),
          const Text('Kite Connect Authentication',
              style: TextStyle(color: Colors.white54, fontSize: 14)),
        ],
      );

  Widget _buildBackendBadge(LoginViewModel vm) {
    final ready  = vm.backendReady;
    final color  = vm.loading ? Colors.orange : (ready ? const Color(0xFF00C897) : Colors.red);
    final label  = vm.loading ? 'Starting backend…' : (ready ? 'Backend running :${vm.backendPort}' : 'Backend offline');
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      decoration: BoxDecoration(
        color: color.withOpacity(0.15),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: color.withOpacity(0.4)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          CircleAvatar(radius: 4, backgroundColor: color),
          const SizedBox(width: 8),
          Text(label, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }

  Widget _buildBackendError() {
    final vm = context.read<LoginViewModel>();
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.red.withOpacity(0.1),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: Colors.red.withOpacity(0.3)),
      ),
      child: Column(children: [
        const Text(
          'Backend server could not start. Tried ports 8000–8020.',
          style: TextStyle(color: Colors.redAccent, fontSize: 13),
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 12),
        _buildButton(
          label: 'Retry Connection',
          icon: Icons.refresh,
          color: Colors.orange.shade700,
          onTap: vm.loading ? null : vm.retryBackend,
        ),
      ]),
    );
  }

  Widget _buildLoggedInCard(LoginViewModel vm) => _buildCard(children: [
        Row(
          children: [
            const CircleAvatar(
                backgroundColor: Color(0xFF00C897),
                child: Icon(Icons.person, color: Colors.white, size: 20)),
            const SizedBox(width: 12),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Logged in', style: TextStyle(color: Color(0xFF00C897), fontSize: 12)),
                Text(vm.auth.userName,
                    style: const TextStyle(color: Colors.white, fontSize: 16,
                        fontWeight: FontWeight.w600)),
              ]),
            ),
          ],
        ),
        const SizedBox(height: 20),
        _buildButton(
          label: 'Logout',
          icon: Icons.logout,
          color: Colors.red.shade700,
          onTap: vm.loading ? null : vm.logout,
        ),
      ]);

  Widget _buildCard({required List<Widget> children}) => Container(
        padding: const EdgeInsets.all(20),
        decoration: BoxDecoration(
          color: const Color(0xFF16213E),
          borderRadius: BorderRadius.circular(16),
          border: Border.all(color: const Color(0xFF2D3561).withOpacity(0.6)),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
      );

  Widget _buildLabel(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(text,
            style: const TextStyle(color: Colors.white70, fontSize: 13, fontWeight: FontWeight.w500)),
      );

  Widget _buildSubtext(String text) => Text(text,
      style: const TextStyle(color: Colors.white38, fontSize: 12));

  Widget _buildInput(TextEditingController ctrl, String hint,
      {required bool obscure, Widget? suffix}) =>
      TextField(
        controller: ctrl,
        obscureText: obscure,
        style: const TextStyle(color: Colors.white, fontSize: 14),
        decoration: InputDecoration(
          hintText: hint,
          hintStyle: const TextStyle(color: Colors.white30, fontSize: 14),
          filled: true,
          fillColor: const Color(0xFF0F0F1E),
          contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
              borderSide: const BorderSide(color: Color(0xFF2D3561))),
          enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
              borderSide: const BorderSide(color: Color(0xFF2D3561))),
          focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(10),
              borderSide: const BorderSide(color: Color(0xFF387ADF))),
          suffixIcon: suffix,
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
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
          disabledBackgroundColor: color.withOpacity(0.4),
        ),
      );

  Widget _buildMessage(String msg) {
    final isError = msg.toLowerCase().contains('error') ||
        msg.toLowerCase().contains('fail') ||
        msg.toLowerCase().contains('invalid');
    final color = isError ? Colors.redAccent : const Color(0xFF00C897);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: color.withOpacity(0.1),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withOpacity(0.3)),
      ),
      child: Text(msg, style: TextStyle(color: color, fontSize: 13), textAlign: TextAlign.center),
    );
  }
}
