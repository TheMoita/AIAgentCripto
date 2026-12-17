import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:http/http.dart' as http;
import 'package:package_info_plus/package_info_plus.dart';
import 'package:path_provider/path_provider.dart';

import '../models/app_release_info.dart';

class UpdateException implements Exception {
  const UpdateException(this.message);

  final String message;

  @override
  String toString() => message;
}

abstract class ApkInstallerPlatform {
  Future<InstalledAppVersion> getInstalledVersion();
  Future<ApkInstallStatus> installApk(String filePath);
}

class MethodChannelApkInstaller implements ApkInstallerPlatform {
  MethodChannelApkInstaller({MethodChannel? channel})
      : _channel = channel ?? const MethodChannel('com.aiagentcripto/app_updater');

  final MethodChannel _channel;

  @override
  Future<InstalledAppVersion> getInstalledVersion() async {
    try {
      final info = await PackageInfo.fromPlatform();
      final versionName = info.version.trim().isEmpty ? '1.0.0' : info.version.trim();
      final buildNumber = int.tryParse(info.buildNumber.trim()) ?? 1;
      return InstalledAppVersion(
        versionName: versionName,
        buildNumber: buildNumber,
      );
    } on MissingPluginException {
      // Fallback to native updater channel when PackageInfo plugin isn't registered.
    } catch (_) {
      // Fall through to method channel fallback.
    }

    try {
      final raw = await _channel.invokeMapMethod<String, dynamic>('getAppVersion');
      if (raw == null) {
        return const InstalledAppVersion(versionName: '1.0.0', buildNumber: 1);
      }
      return InstalledAppVersion(
        versionName: (raw['versionName'] ?? '1.0.0').toString(),
        buildNumber: (raw['buildNumber'] ?? raw['versionCode'] as num?)?.toInt() ?? 1,
      );
    } on MissingPluginException {
      return const InstalledAppVersion(versionName: '1.0.0', buildNumber: 1);
    } on PlatformException catch (exc) {
      throw UpdateException(exc.message ?? 'Erro ao ler versão instalada.');
    }
  }

  @override
  Future<ApkInstallStatus> installApk(String filePath) async {
    try {
      final status = await _channel.invokeMethod<String>(
        'installApk',
        <String, dynamic>{'path': filePath},
      );
      return switch (status) {
        'launched' => ApkInstallStatus.launched,
        'permission_required' => ApkInstallStatus.permissionRequired,
        _ => ApkInstallStatus.unsupported,
      };
    } on MissingPluginException {
      return ApkInstallStatus.unsupported;
    } on PlatformException catch (exc) {
      throw UpdateException(
        exc.message ?? 'Falha ao iniciar o instalador Android.',
      );
    }
  }
}

abstract class AppUpdateService {
  Future<InstalledAppVersion> getInstalledVersion();
  Future<UpdateCheckResult> checkForUpdate();
  Future<ApkInstallStatus> downloadAndInstall(
    AppReleaseInfo release, {
    void Function(double? progress)? onProgress,
  });
}

class GitHubAppUpdateService implements AppUpdateService {
  GitHubAppUpdateService({
    this.repository = defaultRepository,
    this._httpClient,
    ApkInstallerPlatform? installer,
    Future<Directory> Function()? tempDirectoryProvider,
    this._timeout = const Duration(seconds: 15),
  })  : _installer = installer ?? MethodChannelApkInstaller(),
        _tempDirectoryProvider = tempDirectoryProvider ?? getTemporaryDirectory;

  static const String defaultRepository = 'TheMoita/AIAgentCripto';

  final String repository;
  final http.Client? _httpClient;
  final ApkInstallerPlatform _installer;
  final Future<Directory> Function() _tempDirectoryProvider;
  final Duration _timeout;

  http.Client _client() => _httpClient ?? http.Client();

  @override
  Future<InstalledAppVersion> getInstalledVersion() {
    return _installer.getInstalledVersion();
  }

  @override
  Future<UpdateCheckResult> checkForUpdate() async {
    final installed = await _installer.getInstalledVersion();
    final uri = Uri.parse(
      'https://api.github.com/repos/$repository/releases/latest',
    );

    final http.Response response;
    try {
      response = await _client().get(
        uri,
        headers: const {
          'Accept': 'application/vnd.github+json',
          'User-Agent': 'CAIA-Android',
        },
      ).timeout(_timeout);
    } on TimeoutException {
      throw const UpdateException(
        'Tempo limite esgotado ao verificar atualizações no GitHub.',
      );
    } on SocketException catch (exc) {
      throw UpdateException(
        'Sem ligação ao GitHub para verificar atualizações: ${exc.message}',
      );
    } catch (exc) {
      throw UpdateException('Erro ao verificar atualizações: $exc');
    }

    if (response.statusCode == 404) {
      throw UpdateException(
        'GitHub devolveu HTTP 404 para $repository: repositório privado ou sem release pública marcada como Latest (verifica Draft/Pre-release).',
      );
    }
    if (response.statusCode == 403) {
      final remaining = response.headers['x-ratelimit-remaining'];
      final lowerBody = response.body.toLowerCase();
      if (remaining == '0' || lowerBody.contains('rate limit')) {
        throw const UpdateException(
          'GitHub devolveu HTTP 403: limite de pedidos da API excedido. Tenta novamente mais tarde.',
        );
      }
      throw const UpdateException(
        'GitHub devolveu HTTP 403: acesso negado à API de releases.',
      );
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final apiMessage = _extractGitHubErrorMessage(response.body);
      final suffix = apiMessage == null ? '' : ' ($apiMessage)';
      throw UpdateException(
        'GitHub Releases devolveu HTTP ${response.statusCode}$suffix.',
      );
    }

    final decoded = jsonDecode(response.body);
    if (decoded is! Map<String, dynamic>) {
      throw const UpdateException('Resposta inválida do GitHub Releases.');
    }

    final tagName = (decoded['tag_name'] ?? '').toString().trim();
    if (tagName.isEmpty) {
      throw const UpdateException(
        'A release obtida do GitHub não tem tag_name válido.',
      );
    }

    final assets = (decoded['assets'] as List<dynamic>? ?? const [])
        .whereType<Map<String, dynamic>>()
        .toList();

    final apkAsset = selectApkAsset(assets);
    if (apkAsset == null) {
      throw UpdateException(
        'Release $tagName encontrada no GitHub, mas não tem nenhum ficheiro .apk anexado.',
      );
    }

    final apkName = (apkAsset['name'] ?? 'app-release.apk').toString();
    final apkUrl = (apkAsset['browser_download_url'] ?? '').toString();
    if (apkUrl.isEmpty) {
      throw const UpdateException('URL do APK ausente na release do GitHub.');
    }

    String? sha256Url;
    for (final asset in assets) {
      final name = (asset['name'] ?? '').toString();
      if (name == '$apkName.sha256' || name.toLowerCase().endsWith('.sha256')) {
        sha256Url = asset['browser_download_url']?.toString();
        break;
      }
    }

    final parsedRemote = parseSemVer(tagName);
    final normalizedVersion =
        '${parsedRemote.major}.${parsedRemote.minor}.${parsedRemote.patch}'
        '${parsedRemote.build != null ? '+${parsedRemote.build}' : ''}';
    final release = AppReleaseInfo(
      tagName: tagName,
      version: normalizedVersion,
      releaseNotes: (decoded['body'] ?? '').toString().trim(),
      apkName: apkName,
      apkDownloadUrl: apkUrl,
      apkSizeBytes: (apkAsset['size'] as num?)?.toInt() ?? 0,
      sha256AssetUrl: sha256Url,
      publishedAt: decoded['published_at'] != null
          ? DateTime.tryParse(decoded['published_at'].toString())
          : null,
    );

    final hasUpdate = isNewerVersion(
      tagName,
      installed.versionName,
      currentBuildNumber: installed.buildNumber,
    );
    debugPrint(
      '[AppUpdate] local=${installed.displayLabel} remote=${release.tagName} hasUpdate=$hasUpdate',
    );
    return UpdateCheckResult(
      installedVersion: installed,
      latestRelease: release,
      hasUpdate: hasUpdate,
    );
  }

  String? _extractGitHubErrorMessage(String body) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map<String, dynamic>) {
        final msg = decoded['message']?.toString().trim();
        if (msg != null && msg.isNotEmpty) {
          return msg;
        }
      }
    } catch (_) {
      // Ignore non-JSON error bodies.
    }
    return null;
  }

  @override
  Future<ApkInstallStatus> downloadAndInstall(
    AppReleaseInfo release, {
    void Function(double? progress)? onProgress,
  }) async {
    final baseTempDir = await _tempDirectoryProvider();
    final updatesDir = Directory('${baseTempDir.path}/updates');
    if (!await updatesDir.exists()) {
      await updatesDir.create(recursive: true);
    }

    final safeFilename = release.apkName.replaceAll(RegExp(r'[^a-zA-Z0-9._-]'), '_');
    final apkFile = File('${updatesDir.path}/$safeFilename');

    try {
      onProgress?.call(0.0);
      final request = http.Request('GET', Uri.parse(release.apkDownloadUrl))
        ..headers['User-Agent'] = 'AIAgentCripto-Android';
      final streamedResponse = await _client().send(request).timeout(
            const Duration(seconds: 60),
          );

      if (streamedResponse.statusCode < 200 ||
          streamedResponse.statusCode >= 300) {
        throw UpdateException(
          'Falha ao transferir APK (HTTP ${streamedResponse.statusCode}).',
        );
      }

      final totalBytes =
          streamedResponse.contentLength ?? release.apkSizeBytes;
      final sink = apkFile.openWrite();
      var received = 0;
      try {
        await for (final chunk in streamedResponse.stream) {
          sink.add(chunk);
          received += chunk.length;
          if (totalBytes > 0) {
            onProgress?.call((received / totalBytes).clamp(0.0, 1.0));
          } else {
            onProgress?.call(null);
          }
        }
      } finally {
        await sink.flush();
        await sink.close();
      }

      if (release.sha256AssetUrl != null &&
          release.sha256AssetUrl!.isNotEmpty) {
        final expectedHex = await _fetchExpectedSha256(release.sha256AssetUrl!);
        final fileBytes = await apkFile.readAsBytes();
        final actualHex = sha256.convert(fileBytes).toString().toLowerCase();
        if (actualHex != expectedHex) {
          if (await apkFile.exists()) {
            await apkFile.delete();
          }
          throw const UpdateException(
            'Verificação SHA-256 falhou: o APK transferido está corrompido ou adulterado.',
          );
        }
      }

      onProgress?.call(1.0);
      return await _installer.installApk(apkFile.path);
    } on UpdateException {
      rethrow;
    } on TimeoutException {
      throw const UpdateException('Tempo limite esgotado ao transferir o APK.');
    } on SocketException catch (exc) {
      throw UpdateException('Erro de rede ao transferir o APK: ${exc.message}');
    } catch (exc) {
      throw UpdateException('Falha ao atualizar APK: $exc');
    }
  }

  Future<String> _fetchExpectedSha256(String shaUrl) async {
    final resp = await _client().get(
      Uri.parse(shaUrl),
      headers: const {'User-Agent': 'AIAgentCripto-Android'},
    ).timeout(_timeout);
    if (resp.statusCode < 200 || resp.statusCode >= 300) {
      throw UpdateException(
        'Não foi possível transferir o ficheiro SHA-256 (HTTP ${resp.statusCode}).',
      );
    }
    final match = RegExp(r'([a-fA-F0-9]{64})').firstMatch(resp.body);
    if (match == null) {
      throw const UpdateException('Formato inválido no ficheiro SHA-256.');
    }
    return match.group(1)!.toLowerCase();
  }
}
