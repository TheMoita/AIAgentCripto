import 'package:ai_agent_cripto_app/models/app_release_info.dart';
import 'package:ai_agent_cripto_app/services/app_update_service.dart';

class FakeAppUpdateService implements AppUpdateService {
  FakeAppUpdateService({
    this.installedVersion = const InstalledAppVersion(
      versionName: '1.0.0',
      buildNumber: 1,
    ),
    this.latestRelease,
    this.hasUpdate = false,
    this.installStatus = ApkInstallStatus.launched,
    this.checkError,
    this.installError,
  });

  InstalledAppVersion installedVersion;
  AppReleaseInfo? latestRelease;
  bool hasUpdate;
  ApkInstallStatus installStatus;
  Object? checkError;
  Object? installError;
  AppReleaseInfo? lastInstalledRelease;

  @override
  Future<InstalledAppVersion> getInstalledVersion() async => installedVersion;

  @override
  Future<UpdateCheckResult> checkForUpdate() async {
    if (checkError != null) {
      throw checkError!;
    }
    return UpdateCheckResult(
      installedVersion: installedVersion,
      latestRelease: latestRelease,
      hasUpdate: hasUpdate,
    );
  }

  @override
  Future<ApkInstallStatus> downloadAndInstall(
    AppReleaseInfo release, {
    void Function(double? progress)? onProgress,
  }) async {
    onProgress?.call(0.5);
    if (installError != null) {
      throw installError!;
    }
    lastInstalledRelease = release;
    onProgress?.call(1.0);
    return installStatus;
  }
}
