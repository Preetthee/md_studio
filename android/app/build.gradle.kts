plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "org.preetthee.mdstudio"
    compileSdk = 37
    compileSdkMinor = 1

    defaultConfig {
        applicationId = "org.preetthee.mdstudio"
        minSdk = 24
        targetSdk = 36
        // The old buildozer APK reported versionCode 102410601; this starts
        // the native rewrite well above it so the new app installs in place
        // over v1.6.1 when signed with the same stable keystore. The last
        // digit is bumped for the Android 7/8 (API 24/25) desugaring fix.
        versionCode = 200000001
        versionName = "2.0.0"

        vectorDrawables { useSupportLibrary = true }

        buildConfigField(
            "String",
            "SENTRY_DSN",
            "\"https://76592c3b05b3bcd22065dd928768adfc@o4512673035714560.ingest.us.sentry.io/4512673208729600\"",
        )
    }

    // Stable keystore shared with v1.6.1 so every build (debug and release)
    // installs in place over the old Kivy APK. Passwords can be overridden
    // by environment variables in CI; the committed defaults are the
    // long-standing MD Studio debug keystore credentials.
    signingConfigs {
        create("stable") {
            storeFile = rootProject.file("../mdstudio-debug.keystore")
            storePassword = System.getenv("MDSTUDIO_KEYSTORE_PASSWORD") ?: "mdstudio"
            keyAlias = System.getenv("MDSTUDIO_KEY_ALIAS") ?: "mdstudio"
            keyPassword = System.getenv("MDSTUDIO_KEY_PASSWORD") ?: "mdstudio"
        }
    }

    buildTypes {
        debug {
            signingConfig = signingConfigs.getByName("stable")
        }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("stable")
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
        }
    }

    compileOptions {
        // java.time is used throughout (core days, history, engines) and is
        // only in the platform from API 26; desugaring keeps minSdk 24 working.
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2026.12.00")
    implementation(composeBom)
    debugImplementation(composeBom)

    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.activity:activity-compose:1.13.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.11.1")

    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3:1.5.0")
    implementation("androidx.compose.material:material-icons-extended")
    debugImplementation("androidx.compose.ui:ui-tooling")

    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.5")

    implementation("androidx.exifinterface:exifinterface:1.4.2")
    implementation("io.coil-kt.coil3:coil-compose:3.7.0")
    implementation("io.coil-kt.coil3:coil-video:3.7.0")
    implementation("io.sentry:sentry-android:8.54.0")

    testImplementation("junit:junit:4.13.2")
    // Real org.json for JVM unit tests (android.jar's copy is a stub).
    testImplementation("org.json:json:20240303")
}
