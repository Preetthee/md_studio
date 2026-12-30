package org.preetthee.mdstudio.engine

import java.io.ByteArrayOutputStream

/** ISO-BMFF / HEIF container parsing used by [HeicExif]. */
internal data class HeicBox(val offset: Int, val type: String, val size: Int, val headerSize: Int)

internal class IinfInfo(
    val ver: Int,
    val items: LinkedHashMap<Int, String>,
    val countPos: Int,
    val countWidth: Int,
)

internal class IlocEntry(
    val constMeth: Int,
    val dataRef: Int,
    val base: Long,
    val extents: List<Pair<Long, Long>>,
    val extFields: List<Pair<Int, Int>>,
)

internal class IlocInfo(
    val ver: Int,
    val noff: Int,
    val nlen: Int,
    val nbas: Int,
    val nind: Int,
    val entries: LinkedHashMap<Int, IlocEntry>,
    val countPos: Int,
    val countWidth: Int,
)

internal class HeicContainer(
    val kind: String,
    val mpos: Int,
    val msize: Int,
    val mhdr: Int,
    val mdat: HeicBox?,
    val idat: HeicBox?,
    val idatStart: Int?,
    val iinfPos: Int,
    val iinfSize: Int,
    val iinfHdr: Int,
    val ilocPos: Int,
    val ilocSize: Int,
    val ilocHdr: Int,
    val iinf: IinfInfo,
    val iloc: IlocInfo,
    val exif: IlocEntry?,
)

internal data class HeicBoxSpan(val payloadStart: Int, val absStart: Int, val length: Int)

internal data class FoundTiff(val offset: Int, val tiff: ByteArray)

private val TIFF_MAGICS = listOf(
    byteArrayOf('I'.code.toByte(), 'I'.code.toByte(), 42, 0),
    byteArrayOf('M'.code.toByte(), 'M'.code.toByte(), 0, 42),
)
private val EXIF_PREFIX = byteArrayOf(
    'E'.code.toByte(), 'x'.code.toByte(), 'i'.code.toByte(), 'f'.code.toByte(), 0, 0,
)

internal fun iterHeicBoxes(data: ByteArray, start: Int, end: Int): List<HeicBox> {
    val boxes = ArrayList<HeicBox>()
    var pos = start.toLong()
    val limit = end.toLong()
    while (pos + 8 <= limit) {
        val posInt = pos.toInt()
        var size = be32(data, posInt)
        var header = 8
        if (size == 1L) {
            if (pos + 16 > limit) return boxes
            size = be64(data, posInt + 8)
            header = 16
        } else if (size == 0L) {
            size = limit - pos
        }
        if (size < header || size < 0 || pos + size > limit) return boxes
        val type = ascii(data, posInt + 4, posInt + 8)
        boxes.add(HeicBox(posInt, type, size.toInt(), header))
        pos += size
    }
    return boxes
}

internal fun findHeicBox(data: ByteArray, start: Int, end: Int, wanted: String): HeicBox? =
    iterHeicBoxes(data, start, end).firstOrNull { it.type == wanted }

private fun firstBytesMatch(b: ByteArray, magic: ByteArray): Boolean {
    if (b.size < magic.size) return false
    for (i in magic.indices) if (b[i] != magic[i]) return false
    return true
}

private fun parseIinf(data: ByteArray, box: HeicBox): IinfInfo {
    val payload = slice(data, box.offset + 8L, box.offset.toLong() + box.size)
    val items = LinkedHashMap<Int, String>()
    var version = 0
    var countWidth = 2
    if (payload.size >= 8) {
        version = payload[0].toInt() and 0xFF
        val ip0: Int
        if (version == 0) {
            countWidth = 2
            ip0 = 6
        } else {
            countWidth = 4
            ip0 = 8
        }
        var ip = ip0
        val end = payload.size
        while (ip + 8 <= end) {
            val bsize = be32(payload, ip)
            if (bsize < 8 || ip + bsize > end) break
            if (ascii(payload, ip + 4, ip + 8) == "infe") {
                val ver = if (ip + 8 < payload.size) payload[ip + 8].toInt() and 0xFF else -1
                var itemId = -1
                var itemType = ""
                when (ver) {
                    0, 1 -> if (ip + 14 <= payload.size) itemId = be16(payload, ip + 12)
                    2 -> if (ip + 16 <= payload.size) {
                        itemId = be16(payload, ip + 12)
                        itemType = ascii(payload, ip + 16, ip + 20)
                    }
                    3 -> if (ip + 16 <= payload.size) {
                        itemId = be32(payload, ip + 12).toInt()
                        itemType = ascii(payload, ip + 18, ip + 22)
                    }
                }
                if (itemId >= 0) items[itemId] = itemType
            }
            ip += bsize.toInt()
        }
    }
    return IinfInfo(version, items, box.offset + 12, countWidth)
}

private fun parseIloc(data: ByteArray, box: HeicBox): IlocInfo {
    val valBytes = slice(data, box.offset + 8L, box.offset.toLong() + box.size)
    val entries = LinkedHashMap<Int, IlocEntry>()
    if (valBytes.size < 8) {
        return IlocInfo(0, 0, 0, 0, 0, entries, box.offset + 14, 2)
    }
    val ver = valBytes[0].toInt() and 0xFF
    val siz = be16(valBytes, 4)
    val noff = siz ushr 12
    val nlen = (siz ushr 8) and 0xF
    val nbas = (siz ushr 4) and 0xF
    val nind = siz and 0xF
    val countWidth: Int
    val num: Long
    var p: Int
    if (ver < 2) {
        countWidth = 2
        if (valBytes.size < 8) {
            return IlocInfo(ver, noff, nlen, nbas, nind, entries, box.offset + 14, countWidth)
        }
        num = be16(valBytes, 6).toLong()
        p = 8
    } else {
        countWidth = 4
        if (valBytes.size < 10) {
            return IlocInfo(ver, noff, nlen, nbas, nind, entries, box.offset + 14, countWidth)
        }
        num = be32(valBytes, 6)
        p = 10
    }

    fun varint(width: Int): Long? {
        if (width == 0) return 0L
        if (width > 8 || p + width > valBytes.size) {
            p = valBytes.size + 1
            return null
        }
        var v = 0L
        for (i in 0 until width) {
            v = (v shl 8) or (valBytes[p].toLong() and 0xFF)
            p++
        }
        return v
    }

    var itemIndex = 0L
    entriesLoop@ while (itemIndex < num) {
        if (p + 2 > valBytes.size) break
        val itemId: Int
        if (ver < 2) {
            itemId = be16(valBytes, p)
            p += 2
        } else {
            if (p + 4 > valBytes.size) break
            itemId = be32(valBytes, p).toInt()
            p += 4
        }
        var constMeth = 0
        if (ver == 1 || ver == 2) {
            if (p + 2 > valBytes.size) break
            constMeth = be16(valBytes, p) and 0xF
            p += 2
        }
        if (p + 2 > valBytes.size) break
        val dataRef = be16(valBytes, p)
        p += 2
        val base = varint(nbas) ?: break
        if (p + 2 > valBytes.size) break
        val extNum = be16(valBytes, p)
        p += 2
        val extents = ArrayList<Pair<Long, Long>>()
        val extFields = ArrayList<Pair<Int, Int>>()
        var ok = true
        var ei = 0
        while (ei < extNum) {
            if (ver == 1 || ver == 2) {
                if (varint(nind) == null) {
                    ok = false
                    break
                }
            }
            val offPos = box.offset + 8 + p
            val off = varint(noff)
            if (off == null) {
                ok = false
                break
            }
            val lenPos = box.offset + 8 + p
            val ln = varint(nlen)
            if (ln == null) {
                ok = false
                break
            }
            extents.add(off to ln)
            extFields.add(offPos to lenPos)
            if (nlen == 0) break
            ei++
        }
        if (!ok) break
        if (extents.isNotEmpty()) {
            entries[itemId] = IlocEntry(constMeth, dataRef, base, extents, extFields)
        }
        itemIndex++
    }
    return IlocInfo(ver, noff, nlen, nbas, nind, entries, box.offset + 14, countWidth)
}

internal fun parseHeicContainer(data: ByteArray): HeicContainer? {
    val size = data.size
    val meta = findHeicBox(data, 0, size, "meta") ?: return null
    val mstart = meta.offset + 12
    val mend = meta.offset + meta.size
    if (mstart + 4 > mend) return null
    val iinf = findHeicBox(data, mstart, mend, "iinf") ?: return null
    val iloc = findHeicBox(data, mstart, mend, "iloc") ?: return null
    val idat = findHeicBox(data, mstart, mend, "idat")
    val mdat = findHeicBox(data, 0, size, "mdat")
    val iinfInfo = parseIinf(data, iinf)
    val ilocInfo = parseIloc(data, iloc)
    val idatStart = idat?.let { it.offset + it.headerSize }
    var exifId: Int? = null
    for ((itemId, type) in iinfInfo.items) {
        if (type == "Exif") exifId = itemId
    }
    val exif = if (exifId != null) ilocInfo.entries[exifId] else null
    return HeicContainer(
        kind = if (exif != null) "item" else "missing",
        mpos = meta.offset, msize = meta.size, mhdr = meta.headerSize,
        mdat = mdat, idat = idat, idatStart = idatStart,
        iinfPos = iinf.offset, iinfSize = iinf.size, iinfHdr = iinf.headerSize,
        ilocPos = iloc.offset, ilocSize = iloc.size, ilocHdr = iloc.headerSize,
        iinf = iinfInfo, iloc = ilocInfo, exif = exif,
    )
}

internal fun extentAbs(info: HeicContainer, entry: IlocEntry, idx: Int): Long? {
    if (idx !in entry.extents.indices) return null
    val off = entry.extents[idx].first
    var start = off + entry.base
    if (entry.constMeth == 1) {
        val ids = info.idatStart ?: return null
        start += ids
    } else if (entry.constMeth > 1) {
        return null
    }
    return start
}

internal fun findTiffInPayload(payload: ByteArray): FoundTiff? {
    if (payload.size >= 8 && TIFF_MAGICS.any { firstBytesMatch(payload, it) }) {
        return FoundTiff(0, payload)
    }
    if (payload.size >= 14 && firstBytesMatch(payload, EXIF_PREFIX)) {
        return FoundTiff(6, payload.copyOfRange(6, payload.size))
    }
    if (payload.size >= 8) {
        val n = be32(payload, 0)
        if (n >= 4 && n <= Int.MAX_VALUE && payload.size.toLong() >= 4L + n) {
            val restStart = (4L + n).toInt()
            val rest = payload.copyOfRange(restStart, payload.size)
            if (rest.size >= 8 && TIFF_MAGICS.any { firstBytesMatch(rest, it) }) {
                return FoundTiff(restStart, rest)
            }
            if (rest.size >= 14 && firstBytesMatch(rest, EXIF_PREFIX)) {
                return FoundTiff(restStart + 6, rest.copyOfRange(6, rest.size))
            }
        }
    }
    return null
}

internal fun readExifTiff(data: ByteArray, info: HeicContainer): ByteArray? {
    val entry = info.exif ?: return null
    if (entry.dataRef != 0) return null
    if (entry.constMeth > 1) return null
    if (info.iloc.noff == 0 || info.iloc.nlen == 0) return null
    val payload = ByteArrayOutputStream()
    for (idx in entry.extents.indices) {
        val absStart = extentAbs(info, entry, idx) ?: return null
        val ln = entry.extents[idx].second
        if (absStart < 0 || ln < 0 || absStart + ln > data.size.toLong()) return null
        payload.write(data, absStart.toInt(), ln.toInt())
    }
    val found = findTiffInPayload(payload.toByteArray()) ?: return null
    return found.tiff
}

internal fun payloadAbsPos(spans: List<HeicBoxSpan>, rel: Int, width: Int = 20): Int? {
    for (span in spans) {
        if (span.payloadStart <= rel && rel + width <= span.payloadStart + span.length) {
            return span.absStart + (rel - span.payloadStart)
        }
    }
    return null
}
