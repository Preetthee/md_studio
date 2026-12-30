package org.preetthee.mdstudio.core

import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.format.ResolverStyle
import java.util.Locale
import kotlin.math.abs

/**
 * Date parsing shared by metadata comparison and the engine. Values are
 * wall-clock strings like "2024:05:10 13:22:11", optionally followed by a
 * timezone offset ("+02:00" or "-0500"). Offsets are intentionally dropped:
 * both sides of a comparison are wall clocks, matching the Python engine.
 */
object DateValues {
    private val EXIF_FORMAT: DateTimeFormatter =
        DateTimeFormatter.ofPattern("uuuu:MM:dd HH:mm:ss", Locale.US).withResolverStyle(ResolverStyle.STRICT)

    private val OFFSET_RE = Regex("^[+-]\\d{2}:?\\d{2}$")

    /** Parse an ExifTool-style date string into a naive wall-clock value, or null. */
    fun parseExif(value: String?): LocalDateTime? {
        if (value == null) return null
        val text = value.trim()
        if (text.length < 19) return null
        val suffix = text.substring(19)
        if (suffix.isNotEmpty() && suffix != "Z" && !OFFSET_RE.matches(suffix)) return null
        return try {
            LocalDateTime.parse(text.substring(0, 19), EXIF_FORMAT)
        } catch (_: DateTimeParseException) {
            null
        }
    }

    /** True when two representations denote the same instant within one second. */
    fun valuesEquivalent(old: String?, new: String?): Boolean {
        if (old == new) return true
        if (old == null || new == null) return false
        val a = parseExif(old) ?: return false
        val b = parseExif(new) ?: return false
        val seconds = java.time.Duration.between(a, b).seconds
        return abs(seconds) <= 1
    }

    private val ENGINE_OFFSET_RE = Regex("^([+-])(\\d{2}):?(\\d{2})(?::?(\\d{2}))?$")

    /**
     * Engine-facing parser mirroring python_engine._parse_date: aware values
     * are converted to UTC wall clock before they are written (the Python
     * engine's `_as_naive`), unlike [parseExif] which drops offsets for
     * display/comparison.
     */
    fun parseEngineDate(value: String?): LocalDateTime? {
        if (value == null) return null
        val text = value.trim()
        if (text.length < 19) return null
        val base = try {
            LocalDateTime.parse(text.substring(0, 19), EXIF_FORMAT)
        } catch (_: DateTimeParseException) {
            return null
        }
        val suffix = text.substring(19)
        if (suffix.isEmpty()) return base
        if (suffix == "Z" || suffix == "z") return base
        val match = ENGINE_OFFSET_RE.matchEntire(suffix) ?: return null
        val sign = if (match.groupValues[1] == "-") -1 else 1
        val hour = match.groupValues[2].toIntOrNull() ?: return null
        val minute = match.groupValues[3].toIntOrNull() ?: return null
        val second = match.groupValues[4].takeIf { it.isNotEmpty() }?.toIntOrNull() ?: 0
        if (hour > 23 || minute > 59 || second > 59) return null
        val offsetSeconds = sign * (hour * 3600 + minute * 60 + second)
        return base.minusSeconds(offsetSeconds.toLong())
    }
}

/**
 * Normalize engine metadata into {field: value-or-None} for the four
 * canonical fields. Handles flat engine output and grouped ExifTool-shaped
 * maps, honoring PREFERRED_GROUPS and matching tag names case-insensitively
 * on their base name.
 */
fun getTimestampFields(meta: Map<String, Any?>?): Map<String, String?> {
    val found = LinkedHashMap<String, String?>()
    for (field in TIMESTAMP_FIELDS) found[field] = null
    if (meta == null) return found

    fun consider(rawName: String, value: Any?) {
        val base = rawName.substringAfterLast(':')
        val match = found.keys.firstOrNull { it.equals(base, ignoreCase = true) } ?: return
        if (found[match] == null && value != null && value.toString().isNotEmpty()) {
            found[match] = value.toString()
        }
    }

    val ordered = PREFERRED_GROUPS.filter { meta.containsKey(it) } + meta.keys.filter { it !in PREFERRED_GROUPS }
    for (group in ordered) {
        val content = meta[group]
        if (content is Map<*, *>) {
            for ((key, value) in content) consider(key.toString(), value)
        } else {
            consider(group, content)
        }
    }
    return found
}

/**
 * Compare embedded timestamps against the filesystem modify date. Both are
 * second-precision wall clocks; invalid or missing values yield null.
 */
fun compareTimestamps(modifiedMs: Long, timestamps: Map<String, String?>): Map<String, ComparisonEntry> {
    val fileDate = epochMsToLocalDateTime(modifiedMs).withNano(0)
    val result = LinkedHashMap<String, ComparisonEntry>()
    for ((field, value) in timestamps) {
        if (value == null) {
            result[field] = ComparisonEntry(null, null)
            continue
        }
        val parsed = DateValues.parseExif(value)
        result[field] = ComparisonEntry(value, parsed?.let { it == fileDate })
    }
    return result
}

/** Pick the embedded date shown on a row: the first present in display order. */
fun bestEmbeddedDate(timestamps: Map<String, String?>): String? =
    DISPLAY_ORDER.firstNotNullOfOrNull { timestamps[it]?.takeIf { v -> v.isNotEmpty() } }

/** Overall mismatch flag for a row, mirroring androidui/flow.py. */
fun mismatchFlag(comparison: Map<String, ComparisonEntry>): Boolean? {
    val flags = comparison.values.map { it.matchesFileModified }
    return when {
        flags.any { it == false } -> true
        flags.any { it == true } -> false
        else -> null
    }
}

// --- planning (mirrors core/processor.py) ------------------------------------

data class PlannedChange(val tag: String, val oldValue: String?, val newValue: String?) {
    val changesValue: Boolean get() = !DateValues.valuesEquivalent(oldValue, newValue)
}

data class FilePlan(
    val path: String,
    val sourceTag: String,
    val changes: List<PlannedChange> = emptyList(),
    val issues: List<String> = emptyList(),
) {
    val hasChanges: Boolean get() = changes.any { it.changesValue }
}

fun filesystemSourceValue(info: FileInfo, sourceTag: String): String =
    formatExifDate(epochMsToLocalDateTime(if (sourceTag == FILE_CREATE_SOURCE) info.createdMs else info.modifiedMs))

fun buildPlan(info: FileInfo, timestamps: Map<String, String?>, sourceTag: String, destinations: List<String>): FilePlan {
    val filesystemSources = listOf(FILE_MODIFY_SOURCE, FILE_CREATE_SOURCE)
    val sourceValue = if (sourceTag in filesystemSources) filesystemSourceValue(info, sourceTag) else timestamps[sourceTag]
    val issues = ArrayList<String>()
    if (sourceValue == null) issues.add("Source '$sourceTag' has no value in this file.")
    if (destinations.isEmpty()) issues.add("No destination tags selected.")
    if (sourceTag in destinations && sourceValue != null) {
        issues.add("'$sourceTag' is both source and destination (no-op).")
    }
    val changes = destinations.map { tag ->
        PlannedChange(tag = tag, oldValue = timestamps[tag], newValue = sourceValue)
    }
    return FilePlan(path = info.id, sourceTag = sourceTag, changes = changes, issues = issues)
}
