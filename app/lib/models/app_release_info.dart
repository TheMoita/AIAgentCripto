enum ApkInstallStatus {
  launched,
  permissionRequired,
  unsupported,
}

class InstalledAppVersion {
  const InstalledAppVersion({
    required this.versionName,
    required this.buildNumber,
  });

  final String versionName;
  final int buildNumber;

  String get displayLabel => 'v$versionName (build $buildNumber)';
}

class ParsedVersion {
  const ParsedVersion({
    required this.major,
    required this.minor,
    required this.patch,
    this.build,
  });

  final int major;
  final int minor;
  final int patch;
  final int? build;
}

class AppReleaseInfo {
  const AppReleaseInfo({
    required this.tagName,
    required this.version,
    required this.releaseNotes,
    required this.apkName,
    required this.apkDownloadUrl,
    required this.apkSizeBytes,
    this.sha256AssetUrl,
    this.publishedAt,
  });

  final String tagName;
  final String version;
  final String releaseNotes;
  final String apkName;
  final String apkDownloadUrl;
  final int apkSizeBytes;
  final String? sha256AssetUrl;
  final DateTime? publishedAt;
}

class UpdateCheckResult {
  const UpdateCheckResult({
    required this.installedVersion,
    required this.latestRelease,
    required this.hasUpdate,
  });

  final InstalledAppVersion installedVersion;
  final AppReleaseInfo? latestRelease;
  final bool hasUpdate;
}

ParsedVersion parseSemVer(String raw) {
  var cleaned = raw.trim();
  if (cleaned.startsWith('v') || cleaned.startsWith('V')) {
    cleaned = cleaned.substring(1).trim();
  }

  int? build;
  final plusIdx = cleaned.indexOf('+');
  if (plusIdx != -1) {
    final buildPart = cleaned.substring(plusIdx + 1).trim();
    build = int.tryParse(buildPart);
    cleaned = cleaned.substring(0, plusIdx).trim();
  }

  final dashIdx = cleaned.indexOf('-');
  if (dashIdx != -1) {
    cleaned = cleaned.substring(0, dashIdx).trim();
  }

  final parts = cleaned.split('.');
  int partAt(int index) {
    if (index >= parts.length) {
      return 0;
    }
    return int.tryParse(parts[index].trim()) ?? 0;
  }

  return ParsedVersion(
    major: partAt(0),
    minor: partAt(1),
    patch: partAt(2),
    build: build,
  );
}

/// Compares semantic versions numerically (e.g. "v1.0.10" > "1.0.2", "1.2.0+5" > "1.2.0").
bool isNewerVersion(
  String candidate,
  String current, {
  int? currentBuildNumber,
}) {
  final a = parseSemVer(candidate);
  final b = parseSemVer(current);

  if (a.major != b.major) return a.major > b.major;
  if (a.minor != b.minor) return a.minor > b.minor;
  if (a.patch != b.patch) return a.patch > b.patch;

  if (a.build != null) {
    final effectiveCurrentBuild = b.build ?? currentBuildNumber ?? 0;
    return a.build! > effectiveCurrentBuild;
  }
  return false;
}

/// Selects the Android APK asset from a GitHub Release `assets` JSON array.
Map<String, dynamic>? selectApkAsset(List<Map<String, dynamic>> assets) {
  for (final asset in assets) {
    final name = (asset['name'] ?? '').toString().trim().toLowerCase();
    final contentType =
        (asset['content_type'] ?? '').toString().trim().toLowerCase();
    if (name.endsWith('.sha256') ||
        name.endsWith('.asc') ||
        name.endsWith('.sig') ||
        name.endsWith('.json')) {
      continue;
    }
    if (contentType == 'application/vnd.android.package-archive' ||
        name.endsWith('.apk')) {
      return asset;
    }
  }
  return null;
}
