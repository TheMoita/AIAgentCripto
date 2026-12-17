import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

class AppConnectionConfig {
  const AppConnectionConfig({
    required this.baseUrl,
    required this.apiToken,
  });

  static const String defaultBaseUrl = 'http://10.0.2.2:8000';

  final String baseUrl;
  final String apiToken;

  bool get hasToken => apiToken.trim().isNotEmpty;
}

abstract class SecureStringStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
}

abstract class LocalStringStore {
  Future<String?> getString(String key);
  Future<void> setString(String key, String value);
}

class FlutterSecureStringStore implements SecureStringStore {
  FlutterSecureStringStore({FlutterSecureStorage? storage})
      : _storage = storage ??
            const FlutterSecureStorage(
              aOptions: AndroidOptions(encryptedSharedPreferences: true),
            );

  final FlutterSecureStorage _storage;

  @override
  Future<String?> read(String key) => _storage.read(key: key);

  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);

  @override
  Future<void> delete(String key) => _storage.delete(key: key);
}

class SharedPrefsStringStore implements LocalStringStore {
  @override
  Future<String?> getString(String key) async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(key);
  }

  @override
  Future<void> setString(String key, String value) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(key, value);
  }
}

class InMemoryStringStore implements SecureStringStore, LocalStringStore {
  final Map<String, String> _data = {};

  @override
  Future<void> delete(String key) async => _data.remove(key);

  @override
  Future<String?> getString(String key) async => _data[key];

  @override
  Future<String?> read(String key) async => _data[key];

  @override
  Future<void> setString(String key, String value) async {
    _data[key] = value;
  }

  @override
  Future<void> write(String key, String value) async {
    _data[key] = value;
  }
}

/// Persists backend Base URL locally and the API Bearer Token securely.
class ConfigStorage {
  ConfigStorage({
    SecureStringStore? secureStore,
    LocalStringStore? localStore,
  })  : _secureStore = secureStore ?? FlutterSecureStringStore(),
        _localStore = localStore ?? SharedPrefsStringStore();

  static const String baseUrlKey = 'backend_base_url';
  static const String apiTokenKey = 'api_auth_token';

  final SecureStringStore _secureStore;
  final LocalStringStore _localStore;

  Future<AppConnectionConfig> load() async {
    final rawUrl = await _localStore.getString(baseUrlKey);
    String? rawToken;
    try {
      rawToken = await _secureStore.read(apiTokenKey);
    } catch (exc) {
      debugPrint(
        '[ConfigStorage] Failed to read secure token (preserving baseUrl): $exc',
      );
      rawToken = null;
    }
    final normalizedUrl = _normalizeUrl(rawUrl);
    return AppConnectionConfig(
      baseUrl: normalizedUrl,
      apiToken: (rawToken ?? '').trim(),
    );
  }

  Future<AppConnectionConfig> save({
    required String baseUrl,
    required String apiToken,
  }) async {
    final normalizedUrl = _normalizeUrl(baseUrl);
    final trimmedToken = apiToken.trim();
    await _localStore.setString(baseUrlKey, normalizedUrl);
    if (trimmedToken.isEmpty) {
      await _secureStore.delete(apiTokenKey);
    } else {
      await _secureStore.write(apiTokenKey, trimmedToken);
    }
    return AppConnectionConfig(
      baseUrl: normalizedUrl,
      apiToken: trimmedToken,
    );
  }

  static String _normalizeUrl(String? raw) {
    final trimmed = (raw ?? '').trim();
    if (trimmed.isEmpty) {
      return AppConnectionConfig.defaultBaseUrl;
    }
    return trimmed.replaceFirst(RegExp(r'/+$'), '');
  }
}
