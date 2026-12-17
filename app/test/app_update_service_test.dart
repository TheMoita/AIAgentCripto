import 'dart:convert';
import 'dart:io';

import 'package:ai_agent_cripto_app/app.dart';
import 'package:ai_agent_cripto_app/models/app_release_info.dart';
import 'package:ai_agent_cripto_app/screens/settings_screen.dart';
import 'package:ai_agent_cripto_app/services/app_update_service.dart';
import 'package:ai_agent_cripto_app/services/config_storage.dart';
import 'package:ai_agent_cripto_app/state/app_controller.dart';
import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'fakes/fake_app_update_service.dart';
import 'fakes/fake_trading_api_service.dart';

class _FakeInstallerPlatform implements ApkInstallerPlatform {
  String? installedApkPath;

  @override
  Future<InstalledAppVersion> getInstalledVersion() async =>
      const InstalledAppVersion(versionName: '1.0.0', buildNumber: 1);

  @override
  Future<ApkInstallStatus> installApk(String filePath) async {
    installedApkPath = filePath;
    return ApkInstallStatus.launched;
  }
}

void main() {
  group('SemVer comparison & asset selection', () {
    test('compares major, minor, patch and build numbers numerically', () {
      expect(isNewerVersion('v1.0.10', '1.0.2'), isTrue);
      expect(isNewerVersion('1.0.2', 'v1.0.10'), isFalse);
      expect(isNewerVersion('v1.0.1', '1.0.0'), isTrue);
      expect(isNewerVersion(' V2.0.0 ', '1.9.9'), isTrue);
      expect(isNewerVersion('2.0.0+15', '1.9.9'), isTrue);
      expect(isNewerVersion('1.2.0+5', '1.2.0'), isTrue);
      expect(
        isNewerVersion('v1.2.0+6', '1.2.0', currentBuildNumber: 5),
        isTrue,
      );
      expect(
        isNewerVersion('v1.2.0+5', '1.2.0', currentBuildNumber: 5),
        isFalse,
      );
      expect(isNewerVersion('v1.0.0', '1.0.0'), isFalse);
      expect(isNewerVersion('0.9.9', '1.0.0'), isFalse);
    });

    test('selects APK asset resiliently by content_type or extension', () {
      final selectedByMime = selectApkAsset([
        {
          'name': 'release-manifest.json',
          'content_type': 'application/json',
          'browser_download_url': 'https://example.com/manifest.json',
        },
        {
          'name': 'caia-android.apk.sha256',
          'content_type': 'text/plain',
          'browser_download_url': 'https://example.com/caia.apk.sha256',
        },
        {
          'name': 'caia-v1.0.10-universal',
          'content_type': 'application/vnd.android.package-archive',
          'browser_download_url': 'https://example.com/caia-v1.0.10.apk',
        },
      ]);
      expect(selectedByMime?['name'], 'caia-v1.0.10-universal');

      final none = selectApkAsset([
        {
          'name': 'source.zip',
          'content_type': 'application/zip',
          'browser_download_url': 'https://example.com/source.zip',
        },
      ]);
      expect(none, isNull);
    });
  });

  group('GitHubAppUpdateService', () {
    test('surfaces clear UpdateException on 404, 403 rate limit, and missing APK', () async {
      final installer = _FakeInstallerPlatform();

      final service404 = GitHubAppUpdateService(
        installer: installer,
        httpClient: MockClient(
          (_) async => http.Response('{"message":"Not Found"}', 404),
        ),
      );
      await expectLater(
        service404.checkForUpdate(),
        throwsA(
          isA<UpdateException>().having(
            (e) => e.message,
            'message',
            allOf(contains('HTTP 404'), contains('Draft/Pre-release')),
          ),
        ),
      );

      final service403 = GitHubAppUpdateService(
        installer: installer,
        httpClient: MockClient(
          (_) async => http.Response(
            '{"message":"API rate limit exceeded"}',
            403,
            headers: {'x-ratelimit-remaining': '0'},
          ),
        ),
      );
      await expectLater(
        service403.checkForUpdate(),
        throwsA(
          isA<UpdateException>().having(
            (e) => e.message,
            'message',
            contains('HTTP 403'),
          ),
        ),
      );

      final serviceNoApk = GitHubAppUpdateService(
        installer: installer,
        httpClient: MockClient(
          (_) async => http.Response(
            jsonEncode({
              'tag_name': 'v1.0.9',
              'assets': [
                {
                  'name': 'notes.txt',
                  'browser_download_url': 'https://example.com/notes.txt',
                }
              ],
            }),
            200,
          ),
        ),
      );
      await expectLater(
        serviceNoApk.checkForUpdate(),
        throwsA(
          isA<UpdateException>().having(
            (e) => e.message,
            'message',
            contains('.apk'),
          ),
        ),
      );
    });
    test('checks latest release, verifies SHA-256, and installs APK', () async {
      final tmpDir = await Directory.systemTemp.createTemp('apk_update_ok_');
      addTearDown(() async {
        if (await tmpDir.exists()) {
          await tmpDir.delete(recursive: true);
        }
      });

      final apkBytes = utf8.encode('fake-apk-binary-payload-v1.0.2');
      final apkSha = sha256.convert(apkBytes).toString();
      final installer = _FakeInstallerPlatform();

      final mockClient = MockClient((request) async {
        if (request.url.path.endsWith('/releases/latest')) {
          return http.Response(
            jsonEncode({
              'tag_name': 'v1.0.2',
              'body': 'Correções de UI e otimizações.',
              'published_at': '2026-12-08T18:00:00Z',
              'assets': [
                {
                  'name': 'aiagentcripto-v1.0.2.apk',
                  'size': apkBytes.length,
                  'browser_download_url':
                      'https://github.com/TheMoita/AIAgentCripto/releases/download/v1.0.2/aiagentcripto-v1.0.2.apk',
                },
                {
                  'name': 'aiagentcripto-v1.0.2.apk.sha256',
                  'size': 64,
                  'browser_download_url':
                      'https://github.com/TheMoita/AIAgentCripto/releases/download/v1.0.2/aiagentcripto-v1.0.2.apk.sha256',
                },
              ],
            }),
            200,
          );
        }
        if (request.url.path.endsWith('.apk')) {
          return http.Response.bytes(apkBytes, 200);
        }
        if (request.url.path.endsWith('.sha256')) {
          return http.Response('$apkSha  aiagentcripto-v1.0.2.apk\n', 200);
        }
        return http.Response('Not Found', 404);
      });

      final service = GitHubAppUpdateService(
        httpClient: mockClient,
        installer: installer,
        tempDirectoryProvider: () async => tmpDir,
      );

      final check = await service.checkForUpdate();
      expect(check.hasUpdate, isTrue);
      expect(check.latestRelease?.tagName, 'v1.0.2');
      expect(check.latestRelease?.sha256AssetUrl, isNotNull);

      final progressEvents = <double?>[];
      final status = await service.downloadAndInstall(
        check.latestRelease!,
        onProgress: progressEvents.add,
      );
      expect(status, ApkInstallStatus.launched);
      expect(installer.installedApkPath, isNotNull);
      expect(File(installer.installedApkPath!).existsSync(), isTrue);
      expect(progressEvents.last, 1.0);
    });

    test('aborts and deletes APK if SHA-256 verification fails', () async {
      final tmpDir = await Directory.systemTemp.createTemp('apk_update_bad_');
      addTearDown(() async {
        if (await tmpDir.exists()) {
          await tmpDir.delete(recursive: true);
        }
      });

      final apkBytes = utf8.encode('corrupted-apk-bytes');
      final installer = _FakeInstallerPlatform();

      final mockClient = MockClient((request) async {
        if (request.url.path.endsWith('.apk')) {
          return http.Response.bytes(apkBytes, 200);
        }
        if (request.url.path.endsWith('.sha256')) {
          return http.Response('${'0' * 64}  app.apk\n', 200);
        }
        return http.Response('Not Found', 404);
      });

      final service = GitHubAppUpdateService(
        httpClient: mockClient,
        installer: installer,
        tempDirectoryProvider: () async => tmpDir,
      );

      const release = AppReleaseInfo(
        tagName: 'v1.0.2',
        version: '1.0.2',
        releaseNotes: '',
        apkName: 'app.apk',
        apkDownloadUrl: 'https://example.com/app.apk',
        apkSizeBytes: 19,
        sha256AssetUrl: 'https://example.com/app.apk.sha256',
      );

      await expectLater(
        service.downloadAndInstall(release),
        throwsA(
          isA<UpdateException>().having(
            (e) => e.message,
            'message',
            contains('SHA-256'),
          ),
        ),
      );
      expect(installer.installedApkPath, isNull);
      expect(File('${tmpDir.path}/updates/app.apk').existsSync(), isFalse);
    });
  });

  testWidgets(
    'SettingsScreen checks update, shows new release, and triggers install at 360x800',
    (WidgetTester tester) async {
      await tester.binding.setSurfaceSize(const Size(360, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));

      final updateService = FakeAppUpdateService(
        hasUpdate: true,
        installStatus: ApkInstallStatus.permissionRequired,
        latestRelease: const AppReleaseInfo(
          tagName: 'v1.1.0',
          version: '1.1.0',
          releaseNotes: 'Atualização OTA via app.',
          apkName: 'aiagentcripto-v1.1.0.apk',
          apkDownloadUrl: 'https://example.com/aiagentcripto-v1.1.0.apk',
          apkSizeBytes: 1024,
        ),
      );

      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);
      await storage.save(
        baseUrl: 'http://10.0.2.2:8000',
        apiToken: 'token-ok',
      );
      final controller = AppController(
        storage: storage,
        apiService: FakeTradingApiService(),
        updateService: updateService,
      );
      await controller.initialize();

      await tester.pumpWidget(AIAgentCriptoApp(controller: controller));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('nav_tab_settings')));
      await tester.pumpAndSettle();

      final settingsScrollable = find
          .descendant(
            of: find.byType(SettingsScreen),
            matching: find.byType(Scrollable),
          )
          .first;
      await tester.scrollUntilVisible(
        find.byKey(const Key('check_update_button')),
        200,
        scrollable: settingsScrollable,
      );
      await tester.tap(find.byKey(const Key('check_update_button')));
      await tester.pumpAndSettle();

      expect(find.text('Nova versão v1.1.0'), findsOneWidget);
      await tester.scrollUntilVisible(
        find.byKey(const Key('install_update_button')),
        200,
        scrollable: settingsScrollable,
      );
      await tester.tap(find.byKey(const Key('install_update_button')));
      await tester.pumpAndSettle();

      expect(updateService.lastInstalledRelease?.tagName, 'v1.1.0');
      expect(
        find.textContaining('Instalar apps desconhecidas'),
        findsWidgets,
      );
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'SettingsScreen shows explicit error on failed release check and local vs remote when up-to-date',
    (WidgetTester tester) async {
      final updateService = FakeAppUpdateService(
        installedVersion: const InstalledAppVersion(
          versionName: '1.0.8',
          buildNumber: 8,
        ),
        hasUpdate: false,
        checkError: const UpdateException(
          'GitHub devolveu HTTP 404 para TheMoita/AIAgentCripto.',
        ),
      );

      final store = InMemoryStringStore();
      final storage = ConfigStorage(secureStore: store, localStore: store);
      await storage.save(
        baseUrl: 'http://192.168.1.50:8000',
        apiToken: 'token-ok',
      );
      final controller = AppController(
        storage: storage,
        apiService: FakeTradingApiService(),
        updateService: updateService,
      );
      addTearDown(controller.dispose);
      await controller.initialize();

      await tester.pumpWidget(AIAgentCriptoApp(controller: controller));
      await tester.pumpAndSettle();

      await tester.tap(find.byKey(const Key('nav_tab_settings')));
      await tester.pumpAndSettle();

      final settingsScrollable = find
          .descendant(
            of: find.byType(SettingsScreen),
            matching: find.byType(Scrollable),
          )
          .first;
      await tester.scrollUntilVisible(
        find.byKey(const Key('check_update_button')),
        200,
        scrollable: settingsScrollable,
      );

      // 1. Error check surfaces in red error box
      await tester.tap(find.byKey(const Key('check_update_button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('update_check_error_box')), findsOneWidget);
      expect(
        find.textContaining('HTTP 404'),
        findsWidgets,
      );

      // 2. Up-to-date check displays both local and remote versions
      updateService.checkError = null;
      updateService.latestRelease = const AppReleaseInfo(
        tagName: 'v1.0.8',
        version: '1.0.8',
        releaseNotes: '',
        apkName: 'aiagentcripto-v1.0.8.apk',
        apkDownloadUrl: 'https://example.com/v1.0.8.apk',
        apkSizeBytes: 1024,
      );
      await tester.tap(find.byKey(const Key('check_update_button')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('update_check_error_box')), findsNothing);
      expect(
        find.textContaining('local: v1.0.8 (build 8) · remota: v1.0.8'),
        findsWidgets,
      );
    },
  );

  test('ConfigStorage preserves baseUrl when secure store throws on read', () async {
    final localStore = InMemoryStringStore();
    await localStore.setString(
      ConfigStorage.baseUrlKey,
      'https://vps.example.com:8000',
    );
    final failingSecureStore = _ThrowingSecureStore();
    final storage = ConfigStorage(
      secureStore: failingSecureStore,
      localStore: localStore,
    );

    final loaded = await storage.load();
    expect(loaded.baseUrl, 'https://vps.example.com:8000');
    expect(loaded.apiToken, '');
    expect(
      await localStore.getString(ConfigStorage.baseUrlKey),
      'https://vps.example.com:8000',
    );
  });
}

class _ThrowingSecureStore implements SecureStringStore {
  @override
  Future<void> delete(String key) async {}

  @override
  Future<String?> read(String key) async {
    throw PlatformException(code: 'DECRYPT_ERROR', message: 'Keystore changed');
  }

  @override
  Future<void> write(String key, String value) async {}
}
