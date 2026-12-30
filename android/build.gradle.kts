// MD Studio Android — native Kotlin + Jetpack Compose rewrite (v2).
//
// The Python/Kivy Android app in the repository root (androidui/, buildozer)
// stays in place until this app reaches feature parity and is verified on a
// device. This project is self-contained: it shares no runtime with the
// Python desktop app, so changes here never affect the Python or Rust builds.
//
// AGP 9 ships built-in Kotlin support, so the Kotlin Android plugin is not
// applied separately; only the Compose compiler plugin is declared here.
plugins {
    id("com.android.application") version "9.5.3" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.5.0" apply false
}
