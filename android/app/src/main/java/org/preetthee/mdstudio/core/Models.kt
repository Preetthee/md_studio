package org.preetthee.mdstudio.core

import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import kotlin.math.roundToLong

/** The four canonical timestamp fields MD Studio cares about. */
val TIMESTAMP_FIELDS = listOf("DateTimeOriginal", "CreateDate", "ModifyDate", "MediaCreateDate")

/** Tag groups searched first, in this precedence order. */
val PREFERRED_GROUPS = listOf("EXIF", "QuickTime", "XMP")

/** Display order: the first embedded date found is what a row shows. */
val DISPLAY_ORDER = listOf("DateTimeOriginal", "CreateDate", "ModifyDate", "MediaCreateDate")

/** Source option representing the filesystem modification timestamp. */
const val FILE_MODIFY_SOURCE = "FileModifyDate (filesystem)"

/** Source option representing the filesystem creation timestamp. */
const val FILE_CREATE_SOURCE = "FileCreateDate (filesystem)"

const val COMPLETED = "completed"
const val FAILED = "failed"
const val SKIPPED = "skipped"

val IMAGE_EXTENSIONS = setOf(
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".bmp",
    ".tif", ".tiff", ".webp", ".gif",
)
val VIDEO_EXTENSIONS = setOf(
    ".mp4", ".mov", ".mkv", ".avi", ".m4v",
    ".mts", ".m2ts", ".3gp", ".webm",
)
val SUPPORTED_EXTENSIONS: Set<String> = IMAGE_EXTENSIONS + VIDEO_EXTENSIONS

/** Common Android shared-storage folders offered as one-tap shortcuts. */
val QUICK_FOLDER_NAMES = listOf("DCIM", "Pictures", "Movies", "Download", "Documents", "Screenshots")

/** Tags that cannot be written per file extension; missing key = all writable. */
private val UNWRITABLE_TAGS = mapOf(
    ".png" to setOf("MediaCreateDate"),
    ".jpg" to setOf("MediaCreateDate"),
    ".jpeg" to setOf("MediaCreateDate"),
    ".heic" to setOf("MediaCreateDate"),
    ".heif" to setOf("MediaCreateDate"),
)

fun writableTimestampTags(extension: String): Set<String> =
    TIMESTAMP_FIELDS.toSet() - UNWRITABLE_TAGS[extension.lowercase()].orEmpty()

fun formatLabel(extension: String): String =
    extension.trimStart('.').uppercase(Locale.US).ifEmpty { "UNKNOWN" }

/** Lower-case extension including the leading dot, e.g. ".jpg". */
fun extensionOf(name: String): String {
    val dot = name.lastIndexOf('.')
    if (dot < 0) return ""
    return name.substring(dot).lowercase(Locale.US)
}

fun kindForExtension(extension: String): String {
    val ext = extension.lowercase(Locale.US)
    return when (ext) {
        in IMAGE_EXTENSIONS -> "image"
        in VIDEO_EXTENSIONS -> "video"
        else -> "other"
    }
}

fun mediaBadge(kind: String): String = when (kind) {
    "image" -> "IMG"
    "video" -> "VID"
    else -> "FILE"
}

/** Human-readable file size ("1.4 MB") for row details. */
fun formatSize(sizeBytes: Long): String {
    var value = sizeBytes.toDouble()
    for (unit in listOf("B", "KB", "MB", "GB", "TB")) {
        if (value < 1024 || unit == "TB") {
            return if (unit == "B") "${value.toLong()} $unit"
            else String.format(Locale.US, "%.1f %s", value, unit)
        }
        value /= 1024.0
    }
    return "$sizeBytes B"
}

private val ROW_DATE_FORMAT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm", Locale.US)
private val DETAIL_DATE_FORMAT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss", Locale.US)
private val EXIF_DATE_FORMAT = DateTimeFormatter.ofPattern("yyyy:MM:dd HH:mm:ss", Locale.US)

fun formatRowDate(epochMs: Long): String =
    Instant.ofEpochMilli(epochMs).atZone(ZoneId.systemDefault()).format(ROW_DATE_FORMAT)

fun formatDetailDate(epochMs: Long): String =
    Instant.ofEpochMilli(epochMs).atZone(ZoneId.systemDefault()).format(DETAIL_DATE_FORMAT)

fun formatExifDate(date: LocalDateTime): String = date.format(EXIF_DATE_FORMAT)

fun epochMsToLocalDateTime(epochMs: Long): LocalDateTime =
    Instant.ofEpochMilli(epochMs).atZone(ZoneId.systemDefault()).toLocalDateTime()

fun localDateTimeToEpochMs(date: LocalDateTime): Long =
    date.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()

/** Basic facts about one media file, gathered from storage. */
data class FileInfo(
    val id: String,
    val name: String,
    val sizeBytes: Long,
    val modifiedMs: Long,
    val createdMs: Long,
    val extension: String,
    val kind: String,
    /** "direct" for filesystem paths, "saf" for Storage Access Framework. */
    val storageKind: String = "direct",
    /** Direct parent path or SAF parent document URI, for .bak siblings. */
    val parentId: String? = null,
)

data class ComparisonEntry(val value: String?, val matchesFileModified: Boolean?)

/** One row in the Files list from the Kivy app, now backed by the shared engine. */
data class RowData(
    val info: FileInfo,
    val embeddedDate: String? = null,
    val mismatch: Boolean? = null,
    val fields: Map<String, String?> = emptyMap(),
    val comparison: Map<String, ComparisonEntry> = emptyMap(),
)

enum class FilterMode(val label: String) {
    ALL("All"),
    MISMATCHED("Mismatched"),
    MATCHED("Matched"),
    NODATE("No dates"),
}

fun filterRows(rows: List<RowData>, query: String, mode: FilterMode): List<RowData> {
    val needle = query.trim().lowercase(Locale.ROOT)
    return rows.filter { row ->
        when (mode) {
            FilterMode.MISMATCHED -> row.mismatch == true
            FilterMode.MATCHED -> row.mismatch == false
            FilterMode.NODATE -> row.mismatch == null
            FilterMode.ALL -> true
        } && (needle.isEmpty() || row.info.name.lowercase(Locale.ROOT).contains(needle))
    }
}

data class SavedTimes(val atimeSec: Long, val atimeNsec: Long, val mtimeSec: Long, val mtimeNsec: Long)

fun msToSavedTimes(ms: Long): SavedTimes {
    val sec = Math.floorDiv(ms, 1000L)
    val nsec = Math.floorMod(ms, 1000L) * 1_000_000L
    return SavedTimes(sec, nsec, sec, nsec)
}

fun SavedTimes.mtimeMs(): Long = mtimeSec * 1000L + mtimeNsec / 1_000_000L

fun elapsedTenths(ms: Long): Double = (ms / 100.0).roundToLong() / 10.0

/**
 * Format elapsed seconds the way Python's str(float/int) does in the
 * history card: restore jobs store 0 -> "0", batches store e.g. 1.2 -> "1.2"
 * or 2.0 -> "2.0". The caller appends the trailing "s".
 */
fun formatElapsedText(elapsed: Double): String {
    if (elapsed == 0.0) return "0"
    return elapsed.toString()
}
