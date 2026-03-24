import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'services/api_service.dart';
import 'services/backend_service.dart';
import 'services/websocket_service.dart';
import 'viewmodels/login_viewmodel.dart';
import 'viewmodels/strategy_viewmodel.dart';
import 'viewmodels/trade_viewmodel.dart';
import 'views/login_view.dart';
import 'views/strategy_view.dart';

void main() {
  runApp(const TradingApp());
}

class TradingApp extends StatelessWidget {
  const TradingApp({super.key});

  @override
  Widget build(BuildContext context) {
    final apiService     = ApiService();
    final backendService = BackendService();
    final wsService      = WebSocketService();
    final tradeVm        = TradeViewModel(apiService, wsService);

    return MultiProvider(
      providers: [
        ChangeNotifierProvider(
            create: (_) => LoginViewModel(apiService, backendService,
                ws: wsService)),
        ChangeNotifierProvider(
            create: (_) => StrategyViewModel(apiService, wsService)),
        ChangeNotifierProvider.value(value: tradeVm),
      ],
      child: MaterialApp(
        title: 'Trading LLM',
        debugShowCheckedModeBanner: false,
        theme: ThemeData.dark().copyWith(
          scaffoldBackgroundColor: const Color(0xFF1A1A2E),
          colorScheme: ColorScheme.dark(
            primary:   const Color(0xFF387ADF),
            secondary: const Color(0xFF00C897),
            surface:   const Color(0xFF16213E),
          ),
          tabBarTheme: const TabBarThemeData(
            labelColor:          Color(0xFF387ADF),
            unselectedLabelColor: Colors.white54,
            indicatorColor:      Color(0xFF387ADF),
          ),
        ),
        home: const MainShell(),
      ),
    );
  }
}

class MainShell extends StatefulWidget {
  const MainShell({super.key});

  @override
  State<MainShell> createState() => _MainShellState();
}

class _MainShellState extends State<MainShell> with SingleTickerProviderStateMixin, WidgetsBindingObserver {
  late TabController _tabs;

  @override
  void initState() {
    super.initState();
    _tabs = TabController(length: 2, vsync: this);
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _tabs.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final vm = context.read<StrategyViewModel>();
    // Only pause when fully hidden/paused, NOT on 'inactive' (which fires
    // during window resize, focus change, etc. on macOS)
    final shouldPause = state == AppLifecycleState.paused ||
                        state == AppLifecycleState.hidden;
    vm.setPaused(shouldPause);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFF1A1A2E),
      appBar: AppBar(
        backgroundColor: const Color(0xFF0F0F1E),
        elevation: 0,
        title: Row(
          children: [
            Container(
              width: 30, height: 30,
              decoration: BoxDecoration(
                color: const Color(0xFF2D5BE3),
                borderRadius: BorderRadius.circular(8),
              ),
              child: const Icon(Icons.candlestick_chart, color: Colors.white, size: 18),
            ),
            const SizedBox(width: 10),
            const Text('Trading LLM',
                style: TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.bold)),
          ],
        ),
        bottom: TabBar(
          controller: _tabs,
          tabs: const [
            Tab(icon: Icon(Icons.lock_outline, size: 18), text: 'Login'),
            Tab(icon: Icon(Icons.analytics_outlined, size: 18), text: 'Strategy'),
          ],
        ),
      ),
      body: TabBarView(
        controller: _tabs,
        children: const [
          LoginView(),
          StrategyView(),
        ],
      ),
    );
  }
}
