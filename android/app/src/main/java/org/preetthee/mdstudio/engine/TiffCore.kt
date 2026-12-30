package org.preetthee.mdstudio.engine

import java.io.ByteArrayOutputStream

/**
 * Shared TIFF/EXIF machinery for the built-in engine: reading and rebuilding
 * Exif TIFF blocks for JPEG, PNG and HEIC. Date tags:
 *   IFD0    0x0132 -> ModifyDate
 *   ExifIFD 0x9003 -> DateTimeOriginal
 *   ExifIFD 0x9004 -> CreateDate
 * Values are wall-clock ASCII strings with no timezone offset.
 */
internal object TiffCore {
    val DATE_TAGS: Map<String, Pair<Int, Int>> = linkedMapOf(
        "ModifyDate" to (0 to 0x0132),
        "DateTimeOriginal" to (0x8769 to 0x9003),
        "CreateDate" to (0x8769 to 0x9004),
    )

    internal val DATE_RE = Regex("^\\d{4}:\\d{2}:\\d{2} \\d{2}:\\d{2}")
    val SUBIFD_POINTERS: Set<Int> = setOf(0x8769, 0x8825, 0xA005)
    const val THUMBNAIL_TAG = 0x0201
}

internal data class TiffEntry(
    val tag: Int,
    val type: Int,
    val count: Long,
    val raw4: ByteArray,
)

internal class ParsedTiff(
    val bigEndian: Boolean,
    val ifd0: List<TiffEntry>,
    val subifds: LinkedHashMap<Int, List<TiffEntry>>,
    val source: ByteArray?,
) {
    fun readU16(b: ByteArray, o: Int): Int = if (bigEndian) be16(b, o) else le16(b, o)
    fun readU32(b: ByteArray, o: Int): Long = if (bigEndian) be32(b, o) else le32(b, o)
}

internal data class TiffPatch(val offset: Long, val value: ByteArray)

internal class TiffClassification(
    val patches: List<TiffPatch>,
    val updates: LinkedHashMap<Pair<Int, Int>, ByteArray>,
    val allPatchable: Boolean,
)

private fun ParsedTiff.parseEntries(tiff: ByteArray, offset: Long): List<TiffEntry>? {
    if (offset < 0 || offset + 2 > tiff.size) return null
    val off = offset.toInt()
    val count = readU16(tiff, off)
    val list = ArrayList<TiffEntry>(count)
    for (i in 0 until count) {
        val base = off + 2 + i * 12
        if (base.toLong() + 12 > tiff.size) return null
        list.add(
            TiffEntry(
                tag = readU16(tiff, base),
                type = readU16(tiff, base + 2),
                count = readU32(tiff, base + 4),
                raw4 = tiff.copyOfRange(base + 8, base + 12),
            ),
        )
    }
    return list
}

private fun findEntry(parsed: ParsedTiff, ifdKey: Int, tag: Int): TiffEntry? {
    val entries = if (ifdKey == 0) parsed.ifd0 else parsed.subifds[ifdKey]
    return entries?.firstOrNull { it.tag == tag }
}

private fun entryValue(tiff: ByteArray, parsed: ParsedTiff, entry: TiffEntry): ByteArray {
    val total = entry.count * 4
    if (total <= 4) {
        val n = total.coerceIn(0L, 4L).toInt()
        return entry.raw4.copyOfRange(0, n)
    }
    val off = parsed.readU32(entry.raw4, 0)
    return slice(tiff, off, off + entry.count)
}

internal fun parseTiff(tiff: ByteArray): ParsedTiff? {
    if (tiff.size < 8) return null
    val big = tiff[0] == 'M'.code.toByte() && tiff[1] == 'M'.code.toByte()
    val order = ParsedTiff(big, emptyList(), LinkedHashMap(), tiff)
    if (order.readU16(tiff, 2) != 42) return null
    val ifd0 = order.parseEntries(tiff, order.readU32(tiff, 4)) ?: return null
    val subifds = LinkedHashMap<Int, List<TiffEntry>>()
    for (entry in ifd0) {
        if (entry.tag in TiffCore.SUBIFD_POINTERS && entry.count == 1L) {
            val off = order.readU32(entry.raw4, 0)
            val entries = order.parseEntries(tiff, off)
            if (entries != null) subifds[entry.tag] = entries
        }
    }
    return ParsedTiff(big, ifd0, subifds, tiff)
}

internal fun readTiffDates(tiff: ByteArray): Map<String, String> {
    val parsed = parseTiff(tiff) ?: return emptyMap()
    val meta = LinkedHashMap<String, String>()
    for ((name, location) in TiffCore.DATE_TAGS) {
        val (ifdKey, tag) = location
        val entry = findEntry(parsed, ifdKey, tag) ?: continue
        val bytes = entryValue(tiff, parsed, entry)
        val nul = bytes.indexOfNul()
        val text = String(if (nul >= 0) bytes.copyOfRange(0, nul) else bytes, Charsets.ISO_8859_1).trim()
        if (!TiffCore.DATE_RE.containsMatchIn(text) || text.startsWith("0000")) continue
        meta[name] = text.take(19)
    }
    return meta
}

internal fun classifyTargets(parsed: ParsedTiff, resolved: List<Pair<String, ByteArray>>): TiffClassification {
    val patches = ArrayList<TiffPatch>()
    val updates = LinkedHashMap<Pair<Int, Int>, ByteArray>()
    var allPatchable = true
    for ((tag, value) in resolved) {
        val location = TiffCore.DATE_TAGS[tag] ?: continue
        val (ifdKey, tagNo) = location
        val withNul = value + byteArrayOf(0)
        updates[ifdKey to tagNo] = withNul
        val entry = findEntry(parsed, ifdKey, tagNo)
        if (entry != null && entry.type == 2 && entry.count >= 20) {
            val off = parsed.readU32(entry.raw4, 0)
            patches.add(TiffPatch(off, withNul))
            continue
        }
        allPatchable = false
    }
    return TiffClassification(patches, updates, allPatchable)
}

/** Build a fresh TIFF carrying only the given updates (minimal Exif block). */
internal fun buildMinimalTiff(updates: Map<Pair<Int, Int>, ByteArray>): ByteArray {
    val ifd0 = listOf(TiffEntry(0x8769, 4, 1, ByteArray(4)))
    val subifds = LinkedHashMap<Int, List<TiffEntry>>()
    subifds[0x8769] = emptyList()
    val parsed = ParsedTiff(bigEndian = false, ifd0 = ifd0, subifds = subifds, source = null)
    return serializeTiff(parsed, updates)
}

private class FinalEntry(
    val tag: Int,
    val type: Int,
    val count: Long,
    val raw4: ByteArray?,
    val newValue: ByteArray?,
)

/**
 * Rebuild the TIFF with updates applied. Entries keep their type/count/data;
 * updated and new tags get ASCII type with the given value. Every offset is
 * recomputed. Sub-IFD pointers and the thumbnail pointer are relocated.
 */
internal fun serializeTiff(parsed: ParsedTiff, updates: Map<Pair<Int, Int>, ByteArray>): ByteArray {
    val out = ByteArrayOutputStream()
    val tiff = parsed.source ?: ByteArray(0)
    val big = parsed.bigEndian

    fun writeU16(v: Int) {
        if (big) {
            out.write((v ushr 8) and 0xFF)
            out.write(v and 0xFF)
        } else {
            out.write(v and 0xFF)
            out.write((v ushr 8) and 0xFF)
        }
    }

    fun writeU32(v: Long) {
        if (big) {
            out.write(((v ushr 24) and 0xFF).toInt())
            out.write(((v ushr 16) and 0xFF).toInt())
            out.write(((v ushr 8) and 0xFF).toInt())
            out.write((v and 0xFF).toInt())
        } else {
            out.write((v and 0xFF).toInt())
            out.write(((v ushr 8) and 0xFF).toInt())
            out.write(((v ushr 16) and 0xFF).toInt())
            out.write(((v ushr 24) and 0xFF).toInt())
        }
    }

    fun finalEntries(entries: List<TiffEntry>, ifdKey: Int): List<FinalEntry> {
        val result = ArrayList<FinalEntry>()
        val seen = HashSet<Int>()
        for (entry in entries) {
            val upd = updates[ifdKey to entry.tag]
            if (upd != null) {
                result.add(FinalEntry(entry.tag, 2, upd.size.toLong(), null, upd))
                seen.add(entry.tag)
            } else {
                result.add(FinalEntry(entry.tag, entry.type, entry.count, entry.raw4, null))
            }
        }
        for ((key, value) in updates) {
            if (key.first == ifdKey && key.second !in seen) {
                result.add(FinalEntry(key.second, 2, value.size.toLong(), null, value))
            }
        }
        // Python's list.sort is stable, matching sortedBy.
        return result.sortedBy { it.tag }
    }

    val ifd0Out = finalEntries(parsed.ifd0, 0)
    val subKeys = parsed.subifds.keys.sorted()
    val subsOut = LinkedHashMap<Int, List<FinalEntry>>()
    for (key in subKeys) {
        subsOut[key] = finalEntries(parsed.subifds[key] ?: emptyList(), key)
    }

    val ifd0Size = 2 + 12 * ifd0Out.size + 4
    val subOffs = HashMap<Int, Int>()
    var blobBase = 8 + ifd0Size
    for (key in subKeys) {
        subOffs[key] = blobBase
        blobBase += 2 + 12 * (subsOut[key]?.size ?: 0) + 4
    }

    var thumbPayload = ByteArray(0)
    for (entry in parsed.ifd0) {
        if (entry.tag == TiffCore.THUMBNAIL_TAG) {
            val off = parsed.readU32(entry.raw4, 0)
            thumbPayload = slice(tiff, off, tiff.size.toLong())
            break
        }
    }

    val blobOffsets = HashMap<Pair<Int, Int>, Int>()
    var cursor = blobBase

    fun assign(entries: List<FinalEntry>, ifdKey: Int) {
        for ((idx, entry) in entries.withIndex()) {
            when {
                entry.newValue != null -> {
                    blobOffsets[ifdKey to idx] = cursor
                    cursor += entry.newValue.size
                }
                entry.tag == TiffCore.THUMBNAIL_TAG -> {
                    blobOffsets[ifdKey to idx] = cursor
                    cursor += thumbPayload.size
                }
                entry.tag in TiffCore.SUBIFD_POINTERS -> Unit
                entry.count * 4 <= 4 -> Unit
                else -> {
                    val raw = entry.raw4 ?: ByteArray(4)
                    val off = parsed.readU32(raw, 0)
                    blobOffsets[ifdKey to idx] = cursor
                    cursor += if (tiff.isNotEmpty()) {
                        slice(tiff, off, off + entry.count).size
                    } else {
                        entry.count.coerceAtMost(Int.MAX_VALUE.toLong()).toInt()
                    }
                }
            }
        }
    }

    assign(ifd0Out, 0)
    for (key in subKeys) assign(subsOut[key] ?: emptyList(), key)

    fun blobData(entry: FinalEntry): ByteArray {
        entry.newValue?.let { return it }
        if (entry.tag == TiffCore.THUMBNAIL_TAG) return thumbPayload
        val raw = entry.raw4 ?: ByteArray(4)
        return if (tiff.isNotEmpty()) {
            val off = parsed.readU32(raw, 0)
            slice(tiff, off, off + entry.count)
        } else {
            ByteArray(0)
        }
    }

    fun appendIfd(entries: List<FinalEntry>, ifdKey: Int) {
        writeU16(entries.size)
        for ((idx, entry) in entries.withIndex()) {
            writeU16(entry.tag)
            when {
                entry.newValue != null -> {
                    writeU16(2)
                    writeU32(entry.count)
                    writeU32((blobOffsets[ifdKey to idx] ?: 0).toLong())
                }
                entry.tag in TiffCore.SUBIFD_POINTERS && entry.type == 4 && entry.count == 1L -> {
                    writeU16(entry.type)
                    writeU32(1)
                    writeU32((subOffs[entry.tag] ?: 0).toLong())
                }
                entry.tag == TiffCore.THUMBNAIL_TAG -> {
                    writeU16(entry.type)
                    writeU32(entry.count)
                    writeU32((blobOffsets[ifdKey to idx] ?: 0).toLong())
                }
                entry.count * 4 <= 4 -> {
                    writeU16(entry.type)
                    writeU32(entry.count)
                    val raw = entry.raw4 ?: ByteArray(4)
                    out.write(raw, 0, 4)
                }
                else -> {
                    writeU16(entry.type)
                    writeU32(entry.count)
                    writeU32((blobOffsets[ifdKey to idx] ?: 0).toLong())
                }
            }
        }
        writeU32(0)
    }

    if (big) {
        out.write('M'.code)
        out.write('M'.code)
    } else {
        out.write('I'.code)
        out.write('I'.code)
    }
    writeU16(42)
    writeU32(8)
    appendIfd(ifd0Out, 0)
    for (key in subKeys) appendIfd(subsOut[key] ?: emptyList(), key)

    val blobChunks = ArrayList<Pair<Int, ByteArray>>()
    for ((ifdKey, entries) in listOf(0 to ifd0Out) + subKeys.map { it to (subsOut[it] ?: emptyList()) }) {
        for ((idx, entry) in entries.withIndex()) {
            val offset = blobOffsets[ifdKey to idx] ?: continue
            blobChunks.add(offset to blobData(entry))
        }
    }
    blobChunks.sortBy { it.first }
    for ((_, chunk) in blobChunks) out.write(chunk)

    return out.toByteArray()
}
