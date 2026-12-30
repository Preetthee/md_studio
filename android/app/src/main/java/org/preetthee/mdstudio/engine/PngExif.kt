package org.preetthee.mdstudio.engine

import org.preetthee.mdstudio.core.formatExifDate
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.time.DateTimeException
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.time.format.ResolverStyle
import java.util.Locale
import java.util.zip.CRC32

/**
 * PNG date support for the built-in engine. Routing mirrors ExifTool:
 *   ModifyDate       -> tIME
 *   CreateDate       -> tEXt keyword "create-date" (ISO-8601 with offset)
 *   DateTimeOriginal -> eXIf chunk holding raw TIFF
 * Missing chunks are inserted before the first data chunk (or IEND), and the
 * IDAT payload is copied untouched.
 */
internal object PngExif {
    val DATE_TAGS: Map<String, String> = linkedMapOf(
        "ModifyDate" to "tIME",
        "CreateDate" to "tEXt",
        "DateTimeOriginal" to "eXIf",
    )

    private val PNG_MAGIC = byteArrayOf(
        0x89.toByte(), 'P'.code.toByte(), 'N'.code.toByte(), 'G'.code.toByte(),
        0x0D, 0x0A, 0x1A, 0x0A,
    )
    private val CREATE_KEYWORD = "create-date".toByteArray(Charsets.US_ASCII)
    private val DAT_CHUNKS = setOf("IDAT", "JDAT", "JDAA")
    private val EXIF_PREFIX = byteArrayOf(
        'E'.code.toByte(), 'x'.code.toByte(), 'i'.code.toByte(), 'f'.code.toByte(), 0, 0,
    )

    private val ISO_T = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss", Locale.US)
        .withResolverStyle(ResolverStyle.STRICT)
    private val ISO_SPACE = DateTimeFormatter.ofPattern("uuuu-MM-dd HH:mm:ss", Locale.US)
        .withResolverStyle(ResolverStyle.STRICT)
    private val OFFSET_RE = Regex("^[+-]\\d{2}:?\\d{2}$")

    private data class Chunk(val type: String, val payloadStart: Int, val payloadEnd: Int)

    private fun walkChunks(data: ByteArray): List<Chunk>? {
        for (i in PNG_MAGIC.indices) {
            if (i >= data.size || data[i] != PNG_MAGIC[i]) return null
        }
        val chunks = ArrayList<Chunk>()
        var pos = PNG_MAGIC.size
        val n = data.size
        while (pos + 8 <= n) {
            val length = be32(data, pos)
            val type = ascii(data, pos + 4, pos + 8)
            val payloadStart = pos.toLong() + 8
            val payloadEnd = payloadStart + length
            if (length < 0 || payloadEnd + 4 > n) return null
            chunks.add(Chunk(type, payloadStart.toInt(), payloadEnd.toInt()))
            pos = (payloadEnd + 4).toInt()
            if (type == "IEND") break
        }
        return chunks
    }

    private fun stripExifPrefix(payload: ByteArray): ByteArray {
        if (payload.size >= EXIF_PREFIX.size) {
            var matches = true
            for (i in EXIF_PREFIX.indices) {
                if (payload[i] != EXIF_PREFIX[i]) {
                    matches = false
                    break
                }
            }
            if (matches) return payload.copyOfRange(EXIF_PREFIX.size, payload.size)
        }
        return payload
    }

    private fun parseTextDate(raw: String): LocalDateTime? {
        val text = raw.trim()
        if (text.length >= 19) {
            val suffix = text.substring(19)
            if (suffix == "Z" || OFFSET_RE.matches(suffix)) {
                try {
                    return LocalDateTime.parse(text.substring(0, 19), ISO_T)
                } catch (_: DateTimeParseException) {
                    // fall through to other formats
                }
            }
            if (suffix.isEmpty()) {
                try {
                    return LocalDateTime.parse(text.substring(0, 19), ISO_T)
                } catch (_: DateTimeParseException) {
                    // fall through
                }
            }
        }
        for (formatter in listOf(ISO_T, ISO_SPACE)) {
            try {
                return LocalDateTime.parse(text, formatter)
            } catch (_: DateTimeParseException) {
                // try next
            }
        }
        return null
    }

    fun readDates(access: RandomAccess): Map<String, String> {
        val data = try {
            access.readAll()
        } catch (_: IOException) {
            return emptyMap()
        }
        val chunks = walkChunks(data) ?: return emptyMap()
        val meta = LinkedHashMap<String, String>()

        // Baseline: whatever the eXIf chunk carries.
        for (chunk in chunks) {
            if (chunk.type == "eXIf") {
                val payload = stripExifPrefix(slice(data, chunk.payloadStart.toLong(), chunk.payloadEnd.toLong()))
                meta.putAll(readTiffDates(payload))
            }
        }
        // tIME wins over the eXIf ModifyDate; the last tIME chunk wins.
        for (chunk in chunks) {
            if (chunk.type != "tIME") continue
            val payload = slice(data, chunk.payloadStart.toLong(), chunk.payloadEnd.toLong())
            if (payload.size != 7) continue
            val year = be16(payload, 0)
            val month = payload[2].toInt() and 0xFF
            val day = payload[3].toInt() and 0xFF
            val hour = payload[4].toInt() and 0xFF
            val minute = payload[5].toInt() and 0xFF
            val second = payload[6].toInt() and 0xFF
            val value = try {
                LocalDateTime.of(year, month, day, hour, minute, second)
            } catch (_: DateTimeException) {
                continue
            }
            meta["ModifyDate"] = formatExifDate(value)
        }
        // tEXt create-date wins over the eXIf CreateDate (last chunk wins).
        for (chunk in chunks) {
            if (chunk.type != "tEXt") continue
            val payload = slice(data, chunk.payloadStart.toLong(), chunk.payloadEnd.toLong())
            val nul = payload.indexOfNul()
            if (nul < 0) continue
            val keyword = payload.copyOfRange(0, nul)
            if (!keyword.contentEquals(CREATE_KEYWORD)) continue
            val text = String(payload, nul + 1, payload.size - nul - 1, Charsets.UTF_8).trim()
            val parsed = parseTextDate(text) ?: continue
            meta["CreateDate"] = formatExifDate(parsed)
        }
        return meta
    }

    private fun buildTimePayload(dt: LocalDateTime): ByteArray {
        val out = ByteArray(7)
        putBe16(out, 0, dt.year)
        out[2] = dt.monthValue.toByte()
        out[3] = dt.dayOfMonth.toByte()
        out[4] = dt.hour.toByte()
        out[5] = dt.minute.toByte()
        out[6] = dt.second.toByte()
        return out
    }

    private fun formatOffset(offsetSeconds: Int): String {
        val sign = if (offsetSeconds < 0) "-" else "+"
        var abs = kotlin.math.abs(offsetSeconds)
        val h = abs / 3600
        abs %= 3600
        val m = abs / 60
        val s = abs % 60
        return if (s != 0) String.format(Locale.US, "%s%02d%02d%02d", sign, h, m, s)
        else String.format(Locale.US, "%s%02d%02d", sign, h, m)
    }

    private fun buildTextPayload(dt: LocalDateTime): ByteArray {
        // Python: naive datetime.astimezone() attaches the local timezone
        // offset and formats "%Y-%m-%dT%H:%M:%S%z".
        val offsetSeconds = dt.atZone(ZoneId.systemDefault()).offset.totalSeconds
        val text = dt.format(ISO_T) + formatOffset(offsetSeconds)
        val out = ByteArrayOutputStream()
        out.write(CREATE_KEYWORD)
        out.write(0)
        out.write(text.toByteArray(Charsets.US_ASCII))
        return out.toByteArray()
    }

    private fun buildExifPayload(
        existing: ByteArray?,
        resolved: List<Pair<String, ByteArray>>,
    ): Pair<ByteArray?, String?> {
        if (existing == null) {
            val updates = LinkedHashMap<Pair<Int, Int>, ByteArray>()
            for ((tag, value) in resolved) {
                val (ifdKey, tagNo) = TiffCore.DATE_TAGS[tag] ?: continue
                updates[ifdKey to tagNo] = value + byteArrayOf(0)
            }
            return buildMinimalTiff(updates) to null
        }
        val parsed = parseTiff(existing) ?: return null to "eXIf"
        val classification = classifyTargets(parsed, resolved)
        if (classification.allPatchable) {
            val out = existing.copyOf()
            for (patch in classification.patches) {
                val off = patch.offset.toInt()
                if (off >= 0 && off + patch.value.size <= out.size) {
                    System.arraycopy(patch.value, 0, out, off, patch.value.size)
                }
            }
            return out to null
        }
        return serializeTiff(parsed, classification.updates) to null
    }

    private fun chunk(type: String, payload: ByteArray): ByteArray {
        val typeBytes = type.toByteArray(Charsets.ISO_8859_1)
        val out = ByteArray(8 + payload.size + 4)
        putBe32(out, 0, payload.size.toLong())
        System.arraycopy(typeBytes, 0, out, 4, 4)
        System.arraycopy(payload, 0, out, 8, payload.size)
        val crc = CRC32()
        crc.update(typeBytes)
        crc.update(payload)
        val value = crc.value
        out[8 + payload.size] = ((value ushr 24) and 0xFF).toByte()
        out[8 + payload.size + 1] = ((value ushr 16) and 0xFF).toByte()
        out[8 + payload.size + 2] = ((value ushr 8) and 0xFF).toByte()
        out[8 + payload.size + 3] = (value and 0xFF).toByte()
        return out
    }

    private fun firstTextPart(payload: ByteArray): ByteArray {
        val nul = payload.indexOfNul()
        return if (nul >= 0) payload.copyOfRange(0, nul) else payload
    }

    fun writeDates(
        access: RandomAccess,
        fileName: String,
        targets: List<Pair<String, LocalDateTime>>,
    ): List<String> {
        for ((tag, _) in targets) {
            if (tag !in DATE_TAGS) {
                return listOf("Error: Unknown tag '$tag' ($fileName)")
            }
        }
        val data = try {
            access.readAll()
        } catch (e: IOException) {
            return listOf("Error: ${e.message ?: e} ($fileName)")
        }
        val chunks = walkChunks(data)
            ?: return listOf("Error: Not a valid PNG ($fileName)")

        var timePayload: ByteArray? = null
        var textPayload: ByteArray? = null
        var exifPayload: ByteArray? = null
        var exifError: String? = null
        for ((tag, dt) in targets) {
            when (tag) {
                "ModifyDate" -> timePayload = buildTimePayload(dt)
                "CreateDate" -> textPayload = buildTextPayload(dt)
                "DateTimeOriginal" -> {
                    val value = formatExifDate(dt).toByteArray(Charsets.US_ASCII)
                    var existing: ByteArray? = null
                    for (chunk in chunks) {
                        if (chunk.type == "eXIf") {
                            existing = stripExifPrefix(
                                slice(data, chunk.payloadStart.toLong(), chunk.payloadEnd.toLong()),
                            )
                            break
                        }
                    }
                    val result = buildExifPayload(existing, listOf("DateTimeOriginal" to value))
                    exifPayload = result.first
                    exifError = result.second
                }
            }
        }
        if (exifError != null) {
            return listOf("Error: Cannot parse the eXIf chunk ($fileName)")
        }

        val present = chunks.map { it.type }.toHashSet()
        val hasCreateText = chunks.any { chunk ->
            chunk.type == "tEXt" &&
                firstTextPart(slice(data, chunk.payloadStart.toLong(), chunk.payloadEnd.toLong()))
                    .contentEquals(CREATE_KEYWORD)
        }
        val newChunks = ByteArrayOutputStream()
        val exifBytes = exifPayload
        val textBytes = textPayload
        val timeBytes = timePayload
        if (exifBytes != null && "eXIf" !in present) newChunks.write(chunk("eXIf", exifBytes))
        if (textBytes != null && !hasCreateText) newChunks.write(chunk("tEXt", textBytes))
        if (timeBytes != null && "tIME" !in present) newChunks.write(chunk("tIME", timeBytes))
        val newChunksBytes = newChunks.toByteArray()

        val out = ByteArrayOutputStream(data.size + newChunksBytes.size + 256)
        out.write(data, 0, PNG_MAGIC.size)
        var inserted = false
        var replacedTime = false
        var replacedText = false
        var replacedExif = false
        for (chunk in chunks) {
            if (!inserted && (chunk.type in DAT_CHUNKS || chunk.type == "IEND")) {
                out.write(newChunksBytes)
                inserted = true
            }
            val payload = slice(data, chunk.payloadStart.toLong(), chunk.payloadEnd.toLong())
            val isCreateText = chunk.type == "tEXt" && firstTextPart(payload).contentEquals(CREATE_KEYWORD)
            when {
                chunk.type == "tIME" && timeBytes != null && !replacedTime -> {
                    out.write(chunk("tIME", timeBytes))
                    replacedTime = true
                }
                chunk.type == "tEXt" && textBytes != null && !replacedText && isCreateText -> {
                    out.write(chunk("tEXt", textBytes))
                    replacedText = true
                }
                chunk.type == "eXIf" && exifBytes != null && !replacedExif -> {
                    out.write(chunk("eXIf", exifBytes))
                    replacedExif = true
                }
                else -> {
                    out.write(data, chunk.payloadStart - 8, chunk.payloadEnd + 4 - (chunk.payloadStart - 8))
                }
            }
        }
        if (!inserted) out.write(newChunksBytes)

        return try {
            access.writeAll(out.toByteArray())
            emptyList()
        } catch (e: IOException) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        }
    }
}
