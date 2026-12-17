import java.io.FileInputStream
import java.util.Properties
import org.gradle.api.GradleException

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val keystoreProperties = Properties()
val keystorePropertiesFile = rootProject.file("key.properties")
if (keystorePropertiesFile.exists()) {
    FileInputStream(keystorePropertiesFile).use { keystoreProperties.load(it) }
}

fun resolveSigningValue(envKeys: List<String>, propKey: String): String? {
    for (key in envKeys) {
        val value = System.getenv(key)?.trim()
        if (!value.isNullOrEmpty()) {
            return value
        }
    }
    return keystoreProperties.getProperty(propKey)?.trim()?.takeIf { it.isNotEmpty() }
}

val envKeystorePath = resolveSigningValue(
    listOf("KEYSTORE_PATH", "ANDROID_KEYSTORE_PATH"),
    "storeFile",
)
val storePasswordVal = resolveSigningValue(
    listOf("KEYSTORE_PASSWORD", "ANDROID_KEYSTORE_PASSWORD"),
    "storePassword",
)
val keyAliasVal = resolveSigningValue(
    listOf("KEY_ALIAS", "ANDROID_KEY_ALIAS"),
    "keyAlias",
)
val keyPasswordVal = resolveSigningValue(
    listOf("KEY_PASSWORD", "ANDROID_KEY_PASSWORD"),
    "keyPassword",
)

val releaseKeystoreFile = envKeystorePath?.let { file(it) }
val hasReleaseSigning = releaseKeystoreFile != null &&
    releaseKeystoreFile.exists() &&
    !storePasswordVal.isNullOrEmpty() &&
    !keyAliasVal.isNullOrEmpty() &&
    !keyPasswordVal.isNullOrEmpty()

val isCiRelease = System.getenv("CI")?.equals("true", ignoreCase = true) == true &&
    gradle.startParameter.taskNames.any { it.contains("Release", ignoreCase = true) }

if (isCiRelease && !hasReleaseSigning) {
    throw GradleException(
        "Assinatura de release em falta no CI! Configura KEYSTORE_BASE64, KEYSTORE_PASSWORD, KEY_ALIAS e KEY_PASSWORD (ou ANDROID_KEYSTORE_*) ou android/key.properties para preservar definições em updates."
    )
}

android {
    namespace = "com.aiagentcripto.ai_agent_cripto_app"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "com.aiagentcripto.ai_agent_cripto_app"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    signingConfigs {
        if (hasReleaseSigning) {
            create("release") {
                storeFile = releaseKeystoreFile
                storePassword = storePasswordVal
                keyAlias = keyAliasVal
                keyPassword = keyPasswordVal
            }
        }
    }

    buildTypes {
        release {
            signingConfig = if (hasReleaseSigning) {
                signingConfigs.getByName("release")
            } else {
                signingConfigs.getByName("debug")
            }
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
