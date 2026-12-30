package org.preetthee.mdstudio.engine

import org.preetthee.mdstudio.core.formatLabel
import java.time.LocalDateTime
import java.util.Locale

/**
 * Built-in Kotlin port of MD Studio's pure-Python metadata engine. Supports
 * MP4/MOV/M4V, JPEG, PNG and HEIC/HEIF; other supported media extensions read
 * as no metadata and return the same unsupported-format error on write.
 */
object MetadataEngine {
    const val NAME = "python"
    const val LABEL = "Python (built-in)"
    const val VERSION = "1.0"

    private val JPEG_EXTENSIONS = setOf(".jpg", ".jpeg")
    private val HEIC_EXTENSIONS = setOf(".heic", ".heif")
    private val PNG_EXTENSIONS = setOf(".png")
    private val ENGINE_EXTENSIONS: Set<String> =
        JPEG_EXTENSIONS + HEIC_EXTENSIONS + PNG_EXTENSIONS + VideoEngine.MP4_EXTENSIONS

    /** Read timestamps as a flat {tag: value} map; empty on failure/unsupported. */
    fun readMetadata(access: RandomAccess, extension: String): Map<String, Any?> {
        val ext = extension.lowercase(Locale.ROOT)
        return try {
            when (ext) {
                in JPEG_EXTENSIONS -> JpegExif.readDates(access)
                in HEIC_EXTENSIONS -> HeicExif.readDates(access)
                in PNG_EXTENSIONS -> PngExif.readDates(access)
                in VideoEngine.MP4_EXTENSIONS -> VideoEngine.readMetadata(access)
                else -> emptyMap()
            }
        } catch (_: Exception) {
            emptyMap()
        }
    }

    /**
     * Write resolved (tag, datetime) pairs. Never throws; returns error
     * strings. On success the file mtime captured at open is restored (-P),
     * when the backing store supports it.
     */
    fun writeTimestamps(
        access: RandomAccess,
        extension: String,
        fileName: String,
        targets: List<Pair<String, LocalDateTime>>,
        preserveTimes: Boolean = true,
    ): List<String> {
        val ext = extension.lowercase(Locale.ROOT)
        if (ext !in ENGINE_EXTENSIONS) {
            return listOf(
                "Error: Unsupported format '$extension' - the built-in engine handles " +
                    "MP4, MOV, M4V, JPEG, HEIC and PNG ($fileName)",
            )
        }
        val saved = if (preserveTimes) access.savedTimes() else null
        val errors = try {
            when (ext) {
                in JPEG_EXTENSIONS -> JpegExif.writeDates(access, fileName, targets)
                in HEIC_EXTENSIONS -> HeicExif.writeDates(access, fileName, targets)
                in PNG_EXTENSIONS -> PngExif.writeDates(access, fileName, targets)
                else -> VideoEngine.writeDates(access, fileName, targets)
            }
        } catch (e: Exception) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        }
        if (errors.isEmpty() && preserveTimes && saved != null) {
            access.restoreTimes(saved)
        }
        return errors
    }

    fun handles(extension: String): Boolean = extension.lowercase(Locale.ROOT) in ENGINE_EXTENSIONS

    fun descriptionFor(extension: String): String =
        if (extension.isBlank()) formatLabel(extension) else formatLabel(extension)
}
