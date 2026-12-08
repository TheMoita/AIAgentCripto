import 'package:flutter/material.dart';

import 'app.dart';
import 'core/network/api_client.dart';
import 'services/config_storage.dart';
import 'services/trading_api_service.dart';
import 'state/app_controller.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final storage = ConfigStorage();
  final apiClient = ApiClient();
  final apiService = HttpTradingApiService(apiClient: apiClient);
  final controller = AppController(storage: storage, apiService: apiService);
  await controller.initialize();

  runApp(AIAgentCriptoApp(controller: controller));
}
