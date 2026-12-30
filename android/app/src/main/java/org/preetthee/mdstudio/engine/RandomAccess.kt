package org.preetthee.mdstudio.engine

import org.preetthee.mdstudio.core.SavedTimes
import org.preetthee.mdstudio.core.msToSavedTimes
import org.preetthee.mdstudio.core.mtimeMs
import java.io.Closeable
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile

/**
 * Random-access byte store used by the metadata engine. Android supplies a
 * file-descriptor implementation (works for both raw paths and SAF
 * documents); JVM tests use [FileRandomAccess] or [MemoryRandomAccess].
 */
interface RandomAccess : Closeable {
    val size: Long

    /** Read up to [length] bytes at [offset]; returns fewer bytes at EOF. */
    fun read(offset: Long, length: Int): ByteArray

    fun write(offset: Long, bytes: ByteArray, srcOffset: Int = 0, length: Int = bytes.size)

    fun setLength(length: Long)

    /** Filesystem timestamps captured when the store was opened, if any. */
    fun savedTimes(): SavedTimes? = null

    /** Restore timestamps saved at open (the `-P` semantics). */
    fun restoreTimes(times: SavedTimes?): Boolean = false

    fun readAll(): ByteArray {
        if (size > Int.MAX_VALUE) throw IOException("File too large for in-memory read")
        if (size <= 0L) return ByteArray(0)
        val out = ByteArray(size.toInt())
        var done = 0
        while (done < out.size) {
            val chunk = read(done.toLong(), out.size - done)
            if (chunk.isEmpty()) throw IOException("Unexpected end of file")
            System.arraycopy(chunk, 0, out, done, chunk.size)
            done += chunk.size
        }
        return out
    }

    fun writeAll(bytes: ByteArray) {
        write(0, bytes)
        setLength(bytes.size.toLong())
    }
}

/**
 * Random access backed by RandomAccessFile. Uses only java.io so it runs on
 * every supported Android API level (24+) as well as plain JVMs.
 */
class FileRandomAccess(private val file: File, mode: String = "rw") : RandomAccess {
    private val raf = RandomAccessFile(file, mode)
    private val capturedTimes: SavedTimes? = runCatching {
        if (file.exists()) msToSavedTimes(file.lastModified()) else null
    }.getOrNull()

    override val size: Long get() = raf.length()

    override fun read(offset: Long, length: Int): ByteArray {
        if (length <= 0 || offset >= size) return ByteArray(0)
        val n = minOf(length.toLong(), size - offset).toInt()
        raf.seek(offset)
        val out = ByteArray(n)
        var done = 0
        while (done < n) {
            val r = raf.read(out, done, n - done)
            if (r < 0) break
            done += r
        }
        return if (done == n) out else out.copyOf(done)
    }

    override fun write(offset: Long, bytes: ByteArray, srcOffset: Int, length: Int) {
        if (length <= 0) return
        raf.seek(offset)
        raf.write(bytes, srcOffset, length)
    }

    override fun setLength(length: Long) {
        raf.setLength(length)
    }

    override fun savedTimes(): SavedTimes? = capturedTimes

    override fun restoreTimes(times: SavedTimes?): Boolean {
        if (times == null) return false
        return runCatching { file.setLastModified(times.mtimeMs()) }.getOrDefault(false)
    }

    override fun close() {
        raf.close()
    }
}

/** In-memory implementation, handy for tests. */
class MemoryRandomAccess(initial: ByteArray = ByteArray(0)) : RandomAccess {
    private var data = initial.copyOf()

    override val size: Long get() = data.size.toLong()

    override fun read(offset: Long, length: Int): ByteArray {
        if (length <= 0 || offset >= data.size) return ByteArray(0)
        val n = minOf(length.toLong(), data.size - offset).toInt()
        return data.copyOfRange(offset.toInt(), offset.toInt() + n)
    }

    override fun write(offset: Long, bytes: ByteArray, srcOffset: Int, length: Int) {
        if (length <= 0) return
        val end = offset + length
        if (end > data.size) data = data.copyOf(end.toInt())
        System.arraycopy(bytes, srcOffset, data, offset.toInt(), length)
    }

    override fun setLength(length: Long) {
        data = data.copyOf(length.toInt())
    }

    override fun close() = Unit

    fun bytes(): ByteArray = data.copyOf()
}

fun File.openReadAccess(): RandomAccess = FileRandomAccess(this, "r")
fun File.openWriteAccess(): RandomAccess = FileRandomAccess(this, "rw")
