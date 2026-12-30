package org.preetthee.mdstudio.engine

internal fun be16(b: ByteArray, o: Int): Int =
    ((b[o].toInt() and 0xFF) shl 8) or (b[o + 1].toInt() and 0xFF)

internal fun be32(b: ByteArray, o: Int): Long =
    ((b[o].toLong() and 0xFF) shl 24) or
        ((b[o + 1].toLong() and 0xFF) shl 16) or
        ((b[o + 2].toLong() and 0xFF) shl 8) or
        (b[o + 3].toLong() and 0xFF)

internal fun be64(b: ByteArray, o: Int): Long =
    (be32(b, o) shl 32) or be32(b, o + 4)

internal fun le16(b: ByteArray, o: Int): Int =
    (b[o].toInt() and 0xFF) or ((b[o + 1].toInt() and 0xFF) shl 8)

internal fun le32(b: ByteArray, o: Int): Long =
    (b[o].toLong() and 0xFF) or
        ((b[o + 1].toLong() and 0xFF) shl 8) or
        ((b[o + 2].toLong() and 0xFF) shl 16) or
        ((b[o + 3].toLong() and 0xFF) shl 24)

internal fun putBe16(b: ByteArray, o: Int, v: Int) {
    b[o] = ((v ushr 8) and 0xFF).toByte()
    b[o + 1] = (v and 0xFF).toByte()
}

internal fun putBe32(b: ByteArray, o: Int, v: Long) {
    b[o] = ((v ushr 24) and 0xFF).toByte()
    b[o + 1] = ((v ushr 16) and 0xFF).toByte()
    b[o + 2] = ((v ushr 8) and 0xFF).toByte()
    b[o + 3] = (v and 0xFF).toByte()
}

internal fun putBe64(b: ByteArray, o: Int, v: Long) {
    putBe32(b, o, v ushr 32)
    putBe32(b, o + 4, v)
}

internal fun putLe16(b: ByteArray, o: Int, v: Int) {
    b[o] = (v and 0xFF).toByte()
    b[o + 1] = ((v ushr 8) and 0xFF).toByte()
}

internal fun putLe32(b: ByteArray, o: Int, v: Long) {
    b[o] = (v and 0xFF).toByte()
    b[o + 1] = ((v ushr 8) and 0xFF).toByte()
    b[o + 2] = ((v ushr 16) and 0xFF).toByte()
    b[o + 3] = ((v ushr 24) and 0xFF).toByte()
}

/**
 * Python slicing semantics: `b[start:end]` clamps to the array and returns
 * an empty array when the range is empty or invalid.
 */
internal fun slice(b: ByteArray, start: Long, end: Long): ByteArray {
    val len = b.size.toLong()
    val s = start.coerceIn(0L, len)
    val e = end.coerceIn(0L, len)
    if (e <= s) return ByteArray(0)
    return b.copyOfRange(s.toInt(), e.toInt())
}

internal fun ascii(b: ByteArray, start: Int, end: Int): String {
    if (start < 0 || start >= b.size || end <= start) return ""
    val e = end.coerceAtMost(b.size)
    return String(b, start, e - start, Charsets.ISO_8859_1)
}

internal fun ByteArray.startsWithAscii(prefix: String): Boolean {
    if (size < prefix.length) return false
    for (i in prefix.indices) if (this[i] != prefix[i].code.toByte()) return false
    return true
}

internal fun ByteArray.indexOfNul(from: Int = 0): Int {
    for (i in from until size) if (this[i] == 0.toByte()) return i
    return -1
}

/** Encode `value` big-endian in `width` bytes; null when it does not fit. */
internal fun fixedBe(value: Long, width: Int): ByteArray? {
    if (width < 0 || width > 8) return null
    if (width == 0) return if (value == 0L) ByteArray(0) else null
    if (value < 0) return null
    if (width < 8 && value >= (1L shl (width * 8))) return null
    val out = ByteArray(width)
    for (i in 0 until width) {
        out[width - 1 - i] = ((value ushr (8 * i)) and 0xFF).toByte()
    }
    return out
}

/**
 * Encode a non-negative value big-endian in any width (ISO-BMFF iloc field
 * widths are nibbles and may legally exceed 8). Throws when negative/too big.
 */
internal fun beBytes(value: Long, width: Int): ByteArray {
    require(width >= 0)
    require(value >= 0)
    val out = ByteArray(width)
    var v = value
    for (i in width - 1 downTo 0) {
        out[i] = (v and 0xFF).toByte()
        v = v ushr 8
    }
    require(v == 0L) { "$value does not fit in $width bytes" }
    return out
}

internal fun readBeLong(b: ByteArray, offset: Int, width: Int): Long {
    var v = 0L
    for (i in 0 until width) {
        val idx = offset + i
        val byte = if (idx in b.indices) (b[idx].toLong() and 0xFF) else 0L
        v = (v shl 8) or byte
    }
    return v
}

internal fun writeBe(buf: ByteArray, offset: Int, width: Int, value: Long) {
    val bytes = beBytes(value, width)
    for (i in 0 until width) {
        val idx = offset + i
        if (idx in buf.indices) buf[idx] = bytes[i]
    }
}
