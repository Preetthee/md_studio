package org.preetthee.mdstudio.engine

import org.preetthee.mdstudio.core.formatExifDate
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.time.LocalDateTime

/**
 * JPEG EXIF date support for the built-in engine. The payload-agnostic TIFF
 * machinery lives in [TiffCore]; this file handles APP1 discovery and the
 * JPEG write policy:
 *
 *  - Every target tag exists with a 20+ byte ASCII slot -> patch in place.
 *  - Otherwise rebuild the Exif segment (or create a minimal one after SOI).
 *
 * The compressed scan is never touched; only headers are inspected.
 */
internal object JpegExif {
    private val EXIF_HEADER = byteArrayOf(
        'E'.code.toByte(), 'x'.code.toByte(), 'i'.code.toByte(), 'f'.code.toByte(), 0, 0,
    )

    private fun findExifApp1(data: ByteArray): Pair<ByteArray, Int>? {
        val n = data.size
        var pos = 2
        while (pos + 1 < n) {
            if ((data[pos].toInt() and 0xFF) != 0xFF) return null
            while (pos < n && (data[pos].toInt() and 0xFF) == 0xFF) pos++
            if (pos + 1 >= n) return null
            val marker = data[pos].toInt() and 0xFF
            pos++
            if (marker == 0x01 || marker == 0xD8 || marker == 0xD9 || marker in 0xD0..0xD7) {
                continue
            }
            if (pos + 2 > n) return null
            val length = be16(data, pos)
            pos += 2
            if (marker == 0xE1) {
                if (length >= 8 && pos + 6 <= n) {
                    var matches = true
                    for (i in EXIF_HEADER.indices) {
                        if (data[pos + i] != EXIF_HEADER[i]) {
                            matches = false
                            break
                        }
                    }
                    if (matches) {
                        val start = pos + 6
                        val end = minOf(pos + length - 2, n)
                        val tiff = if (start <= end) data.copyOfRange(start, end) else ByteArray(0)
                        return tiff to start
                    }
                }
            } else if (marker == 0xDA) {
                return null
            }
            if (length < 2) return null
            pos += length - 2
        }
        return null
    }

    fun readDates(access: RandomAccess): Map<String, String> {
        val data = try {
            access.readAll()
        } catch (_: IOException) {
            return emptyMap()
        }
        val found = findExifApp1(data) ?: return emptyMap()
        return readTiffDates(found.first)
    }

    fun writeDates(
        access: RandomAccess,
        fileName: String,
        targets: List<Pair<String, LocalDateTime>>,
    ): List<String> {
        for ((tag, _) in targets) {
            if (tag !in TiffCore.DATE_TAGS) {
                return listOf("Error: Unknown tag '$tag' ($fileName)")
            }
        }
        val data = try {
            access.readAll()
        } catch (e: IOException) {
            return listOf("Error: ${e.message ?: e} ($fileName)")
        }
        val resolved = targets.map { (tag, dt) ->
            tag to formatExifDate(dt).toByteArray(Charsets.US_ASCII)
        }
        val found = findExifApp1(data)
        if (found == null) return writeNewSegment(access, data, resolved, fileName)

        val (tiff, tiffStart) = found
        val parsed = parseTiff(tiff)
            ?: return listOf("Error: Cannot parse the Exif segment ($fileName)")
        val classification = classifyTargets(parsed, resolved)
        return try {
            if (classification.allPatchable) {
                for (patch in classification.patches) {
                    access.write(tiffStart + patch.offset, patch.value)
                }
            } else {
                val newTiff = serializeTiff(parsed, classification.updates)
                val newSegment = buildApp1(newTiff)
                    ?: return listOf("Error: Exif segment too large ($fileName)")
                val segmentStart = tiffStart - 10
                val tailStart = tiffStart + tiff.size
                val out = ByteArray(segmentStart + newSegment.size + (data.size - tailStart))
                var p = 0
                System.arraycopy(data, 0, out, p, segmentStart)
                p += segmentStart
                System.arraycopy(newSegment, 0, out, p, newSegment.size)
                p += newSegment.size
                if (tailStart < data.size) {
                    System.arraycopy(data, tailStart, out, p, data.size - tailStart)
                }
                access.writeAll(out)
            }
            emptyList()
        } catch (e: IOException) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        } catch (e: IllegalArgumentException) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        }
    }

    private fun buildApp1(tiff: ByteArray): ByteArray? {
        if (tiff.size + 8 > 0xFFFF) return null
        val out = ByteArrayOutputStream(tiff.size + 10)
        out.write(0xFF)
        out.write(0xE1)
        out.write((((tiff.size + 8) ushr 8) and 0xFF))
        out.write(((tiff.size + 8) and 0xFF))
        out.write(EXIF_HEADER)
        out.write(tiff)
        return out.toByteArray()
    }

    private fun writeNewSegment(
        access: RandomAccess,
        data: ByteArray,
        resolved: List<Pair<String, ByteArray>>,
        fileName: String,
    ): List<String> {
        val updates = LinkedHashMap<Pair<Int, Int>, ByteArray>()
        for ((tag, value) in resolved) {
            val (ifdKey, tagNo) = TiffCore.DATE_TAGS[tag] ?: continue
            updates[ifdKey to tagNo] = value + byteArrayOf(0)
        }
        val newTiff = buildMinimalTiff(updates)
        val segment = buildApp1(newTiff)
            ?: return listOf("Error: Exif segment too large ($fileName)")
        return try {
            // Insert right after SOI; APP1 before any other segment is valid.
            val out = ByteArray(data.size + segment.size)
            System.arraycopy(data, 0, out, 0, minOf(2, data.size))
            System.arraycopy(segment, 0, out, minOf(2, data.size), segment.size)
            if (data.size > 2) {
                System.arraycopy(data, 2, out, 2 + segment.size, data.size - 2)
            }
            access.writeAll(out)
            emptyList()
        } catch (e: IOException) {
            listOf("Error: ${e.message ?: e} ($fileName)")
        }
    }
}
