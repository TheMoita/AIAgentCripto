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

/// Compares semantic versions like "v1.2.0+5" vs "1.1.9".
bool isNewerVersion(String candidate, String current) {
  final a = _parseSemVer(candidate);
  final b = _parseSemVer(current);
  for (var i = 0; i < 3; i++) {
    if (a[i] > b[i]) {
      return true;
    }
    if (a[i] < b[i]) {
      return false;
    }
  }
  return false;
}

List<int> _parseSemVer(String raw) {
  var cleaned = raw.trim();
  if (cleaned.startsWith('v') || cleaned.startsWith('V')) {
    cleaned = cleaned.substring(1);
  }
  final plusIdx = cleaned.indexOf('+');
  if (plusIdx != -1) {
    cleaned = cleaned.substring(0, plusIdx);
  }
  final dashIdx = cleaned.indexOf('-');
  if (dashIdx != -1) {
    cleaned = cleaned.substring(0, dashIdx);
  }
  final parts = cleaned.split('.');
  return List<int>.generate(3, (index) {
    if (index >= parts.length) {
      return 0;
    }
    return int.tryParse(parts[index].trim()) ?? 0;
  });
}
