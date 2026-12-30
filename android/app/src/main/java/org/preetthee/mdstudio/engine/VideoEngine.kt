package org.preetthee.mdstudio.engine

import org.preetthee.mdstudio.core.formatExifDate
import java.io.IOException
import java.time.Duration
import java.time.LocalDateTime

/**
 * ISO-BMFF (MP4/MOV/M4V) timestamp reader/writer. Walks only box headers and
 * patches fixed-size mvhd/tkhd/mdhd time fields in place; media payloads are
 * skipped with random-access reads. Seconds are since 1904-01-01 carrying the
 * wall clock as given.
 */
internal object VideoEngine {
    val MP4_EXTENSIONS = setOf(".mp4", ".mov", ".m4v")

    private val QT_EPOCH: LocalDateTime = LocalDateTime.of(1904, 1, 1, 0, 0, 0)
    private val DATE_BOXES = setOf("mvhd", "tkhd", "mdhd")
    private val CONTAINER_BOXES = setOf("moov", "trak", "mdia", "minf")

    val TAG_MAP: Map<String, Pair<String, String>> = linkedMapOf(
        "CreateDate" to ("mvhd" to "creation"),
        "ModifyDate" to ("mvhd" to "modification"),
        "DateTimeOriginal" to ("mvhd" to "creation"),
        "TrackCreateDate" to ("tkhd" to "creation"),
        "TrackModifyDate" to ("tkhd" to "modification"),
        "MediaCreateDate" to ("mdhd" to "creation"),
        "MediaModifyDate" to ("mdhd" to "modification"),
    )

    private val BOX_TAG_NAMES = mapOf(
        "mvhd" to listOf("CreateDate", "ModifyDate"),
        "tkhd" to listOf("TrackCreateDate", "TrackModifyDate"),
        "mdhd" to listOf("MediaCreateDate", "MediaModifyDate"),
    )

    private data class Box(val offset: Long, val type: String, val length: Long, val headerSize: Int)

    private fun iterBoxes(access: RandomAccess, start: Long, end: Long): List<Box> {
        val boxes = ArrayList<Box>()
        var pos = start
        while (pos + 8 <= end) {
            val header = access.read(pos, 8)
            if (header.size < 8) break
            var length = be32(header, 0)
            val type = String(header, 4, 4, Charsets.ISO_8859_1)
            var headerSize = 8
            if (length == 1L) {
                val ext = access.read(pos + 8, 8)
                if (ext.size < 8) break
                length = be64(ext, 0)
                headerSize = 16
            } else if (length == 0L) {
                length = end - pos
            }
            if (length < headerSize || length < 0 || pos + length > end) break
            boxes.add(Box(pos, type, length, headerSize))
            pos += length
        }
        return boxes
    }

    private fun findDateBoxes(access: RandomAccess, size: Long): List<Pair<Long, String>> {
        val found = ArrayList<Pair<Long, String>>()

        fun walk(start: Long, end: Long) {
            for (box in iterBoxes(access, start, end)) {
                if (box.type in DATE_BOXES) {
                    found.add(box.offset to box.type)
                } else if (box.type in CONTAINER_BOXES && box.length > box.headerSize) {
                    walk(box.offset + box.headerSize, box.offset + box.length)
                }
            }
        }
        walk(0, size)
        return found
    }

    private fun unpackTime(raw: ByteArray, offset: Int, width: Int): Long? {
        val value = if (width == 8) be64(raw, offset) else be32(raw, offset)
        if (value == 0L) return null
        if (width == 8 && value == -1L) return null
        if (value < 0) return null
        return value
    }

    private fun formatQt(value: Long): String? = try {
        formatExifDate(QT_EPOCH.plus(Duration.ofSeconds(value)))
    } catch (_: Exception) {
        null
    }

    private fun qtSeconds(dt: LocalDateTime): Long {
        // Both sides are naive wall clocks, matching python_engine._qt_seconds.
        return Duration.between(QT_EPOCH, dt).seconds
    }

    fun readMetadata(access: RandomAccess): Map<String, Any?> {
        return try {
            val size = access.size
            val meta = LinkedHashMap<String, Any?>()
            for ((offset, boxType) in findDateBoxes(access, size)) {
                val raw = access.read(offset, 28)
                if (raw.size < 28) continue
                val version = raw[8].toInt() and 0xFF
                val creation = if (version == 1) unpackTime(raw, 12, 8) else unpackTime(raw, 12, 4)
                val modification = if (version == 1) unpackTime(raw, 20, 8) else unpackTime(raw, 16, 4)
                val names = BOX_TAG_NAMES[boxType] ?: continue
                val values = listOf(creation, modification)
                for (i in names.indices) {
                    val value = values[i]
                    val name = names[i]
                    if (value == null || meta.containsKey(name)) continue
                    val formatted = formatQt(value) ?: continue
                    meta[name] = formatted
                }
            }
            if (meta.containsKey("CreateDate")) {
                meta["DateTimeOriginal"] = meta["CreateDate"]
            }
            meta
        } catch (_: Exception) {
            emptyMap()
        }
    }

    fun writeDates(
        access: RandomAccess,
        fileName: String,
        targets: List<Pair<String, LocalDateTime>>,
    ): List<String> {
        for ((tag, _) in targets) {
            if (tag !in TAG_MAP) {
                return listOf("Error: Unknown tag '$tag' ($fileName)")
            }
        }
        val errors = ArrayList<String>()
        try {
            val size = access.size
            val offsets = LinkedHashMap<String, MutableList<Long>>()
            for ((offset, boxType) in findDateBoxes(access, size)) {
                offsets.getOrPut(boxType) { ArrayList() }.add(offset)
            }
            for ((tag, dt) in targets) {
                val (boxType, which) = TAG_MAP[tag] ?: continue
                val seconds = qtSeconds(dt)
                val boxes = offsets[boxType]
                if (boxes.isNullOrEmpty()) {
                    errors.add("Error: $tag: file has no $boxType box ($fileName)")
                    continue
                }
                for (offset in boxes) {
                    val head = access.read(offset, 13)
                    if (head.size < 13) {
                        errors.add("Error: $tag: truncated $boxType box ($fileName)")
                        continue
                    }
                    val version = head[8].toInt() and 0xFF
                    val wide = version == 1
                    val fieldOffset = offset + 12 + when {
                        which == "creation" -> 0
                        wide -> 8
                        else -> 4
                    }
                    val packed = fixedBe(seconds, if (wide) 8 else 4)
                    if (packed == null) {
                        errors.add("Error: $tag: $seconds does not fit a 32-bit time field ($fileName)")
                        continue
                    }
                    access.write(fieldOffset, packed)
                }
            }
        } catch (e: IOException) {
            errors.add("Error: ${e.message ?: e} ($fileName)")
        } catch (e: Exception) {
            errors.add("Error: ${e.message ?: e} ($fileName)")
        }
        return errors
    }
}
