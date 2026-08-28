plugins {
    id("com.android.application")
    id("kotlin-android")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

val applicationIdFromProperty = providers.gradleProperty("androidApplicationId")
    .orNull
    ?.trim()
    ?.takeIf { it.isNotEmpty() }
val applicationIdFromEnvironment = System.getenv("ANDROID_APPLICATION_ID")
    ?.trim()
    ?.takeIf { it.isNotEmpty() }
val configuredApplicationId =
    applicationIdFromProperty ?: applicationIdFromEnvironment
    ?: "com.cortexresearch.client"
val hasExplicitApplicationId =
    applicationIdFromProperty != null || applicationIdFromEnvironment != null

val releaseKeystorePath = providers.gradleProperty("androidKeystorePath")
    .orNull
    ?.trim()
    ?.takeIf { it.isNotEmpty() }
    ?: System.getenv("ANDROID_KEYSTORE_PATH")?.trim()?.takeIf { it.isNotEmpty() }
val releaseKeystorePassword = providers.gradleProperty("androidKeystorePassword")
    .orNull
    ?.takeIf { it.isNotEmpty() }
    ?: System.getenv("ANDROID_KEYSTORE_PASSWORD")?.takeIf { it.isNotEmpty() }
val releaseKeyAlias = providers.gradleProperty("androidKeyAlias")
    .orNull
    ?.trim()
    ?.takeIf { it.isNotEmpty() }
    ?: System.getenv("ANDROID_KEY_ALIAS")?.trim()?.takeIf { it.isNotEmpty() }
val releaseKeyPassword = providers.gradleProperty("androidKeyPassword")
    .orNull
    ?.takeIf { it.isNotEmpty() }
    ?: System.getenv("ANDROID_KEY_PASSWORD")?.takeIf { it.isNotEmpty() }
val hasReleaseSigning = listOf(
    releaseKeystorePath,
    releaseKeystorePassword,
    releaseKeyAlias,
    releaseKeyPassword,
).all { it != null }

android {
    namespace = "com.cortexresearch.client"
    compileSdk = flutter.compileSdkVersion
    // Plugins in the production client currently require this compatible
    // NDK version; keep the Docker release image and Gradle project aligned.
    ndkVersion = "27.0.12077973"

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }

    kotlinOptions {
        jvmTarget = JavaVersion.VERSION_11.toString()
    }

    defaultConfig {
        applicationId = configuredApplicationId
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
    }

    if (hasReleaseSigning) {
        signingConfigs {
            create("release") {
                storeFile = file(releaseKeystorePath!!)
                storePassword = releaseKeystorePassword
                keyAlias = releaseKeyAlias
                keyPassword = releaseKeyPassword
            }
        }
    }

    buildTypes {
        release {
            if (hasReleaseSigning) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }
}

flutter {
    source = "../.."
}

gradle.taskGraph.whenReady {
    val releaseRequested = allTasks.any {
        it.name.equals("assembleRelease", ignoreCase = true) ||
            it.name.equals("bundleRelease", ignoreCase = true)
    }
    if (releaseRequested && (!hasExplicitApplicationId || !hasReleaseSigning)) {
        throw GradleException(
            "Release build requires ANDROID_APPLICATION_ID and the " +
                "four ANDROID_* signing variables; debug signing is disabled.",
        )
    }
}
