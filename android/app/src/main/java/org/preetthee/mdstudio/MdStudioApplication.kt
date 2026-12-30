package org.preetthee.mdstudio

import android.app.Application
import android.util.Log
import coil3.ImageLoader
import coil3.PlatformContext
import coil3.SingletonImageLoader
import coil3.video.VideoFrameDecoder
import io.sentry.Sentry
import io.sentry.android.core.SentryAndroid

/**
 * MD Studio application entry point.
 *
 * Sentry is configured the same way as the Python/Android app: the DSN is a
 * public client key baked in by Preetthee, release names keep the
 * `md-studio-android@<version>` convention, and traces sample at 10% in
 * production (100% in debug). Coil is configured once with the video frame
 * decoder so grid thumbnails (including MP4/MOV) are decoded off the main
 * thread with automatic downsampling and caching.
 */
class MdStudioApplication : Application(), SingletonImageLoader.Factory {

    override fun onCreate() {
        super.onCreate()

        // Telemetry must never stop the app from starting: if the SDK fails
        // to initialize we log the failure and keep going.
        try {
            SentryAndroid.init(this) { options ->
                options.dsn = BuildConfig.SENTRY_DSN
                options.release = "md-studio-android@${BuildConfig.VERSION_NAME}"
                options.environment = if (BuildConfig.DEBUG) "development" else "production"
                options.tracesSampleRate = if (BuildConfig.DEBUG) 1.0 else 0.1
                options.isDebug = BuildConfig.DEBUG
                options.isAttachThreads = true
                options.isAttachStacktrace = true
                options.isEnableUncaughtExceptionHandler = true
                options.setTag("component", "android")
            }
            Log.i(TAG, "Sentry enabled=${Sentry.isEnabled()} release=md-studio-android@${BuildConfig.VERSION_NAME}")
        } catch (t: Throwable) {
            Log.e(TAG, "Sentry init failed", t)
        }
    }

    private companion object {
        const val TAG = "MDStudio"
    }

    override fun newImageLoader(context: PlatformContext): ImageLoader {
        return ImageLoader.Builder(context)
            .components {
                add(VideoFrameDecoder.Factory())
            }
            .build()
    }
}
