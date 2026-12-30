package org.preetthee.mdstudio.storage

import android.os.ParcelFileDescriptor
import android.system.ErrnoException
import android.system.Os
import org.preetthee.mdstudio.core.SavedTimes
import org.preetthee.mdstudio.engine.RandomAccess
import java.io.IOException
import java.io.InterruptedIOException

/**
 * Random access over a SAF/content-provider file descriptor using pread /
 * pwrite / ftruncate, so metadata patches stay in place without loading the
 * media payload. Timestamps cannot be set through SAF, so restoreTimes is a
 * no-op (direct-path mode restores mtime via File.setLastModified).
 */
class PfdRandomAccess(
    private val pfd: ParcelFileDescriptor,
    private val times: SavedTimes?,
) : RandomAccess {
    private val fd = pfd.fileDescriptor
    private var currentSize: Long = try {
        Os.fstat(fd).st_size
    } catch (_: Exception) {
        pfd.statSize
    }

    private fun wrapIo(block: () -> Unit) {
        try {
            block()
        } catch (e: ErrnoException) {
            throw IOException(e.message ?: "I/O error", e)
        } catch (e: InterruptedIOException) {
            throw IOException(e.message ?: "I/O interrupted", e)
        }
    }

    override val size: Long get() = currentSize

    override fun read(offset: Long, length: Int): ByteArray {
        if (length <= 0 || offset < 0 || offset >= currentSize) return ByteArray(0)
        val n = minOf(length.toLong(), currentSize - offset).toInt()
        val out = ByteArray(n)
        var done = 0
        wrapIo {
            while (done < n) {
                val r = Os.pread(fd, out, done, n - done, offset + done)
                if (r <= 0) break
                done += r
            }
        }
        return if (done == n) out else out.copyOf(done)
    }

    override fun write(offset: Long, bytes: ByteArray, srcOffset: Int, length: Int) {
        if (length <= 0) return
        if (offset < 0 || srcOffset < 0 || srcOffset + length > bytes.size) {
            throw IOException("Invalid write range")
        }
        var written = 0
        wrapIo {
            while (written < length) {
                val w = Os.pwrite(fd, bytes, srcOffset + written, length - written, offset + written)
                if (w <= 0) throw IOException("Short write")
                written += w
            }
        }
        if (offset + length > currentSize) currentSize = offset + length
    }

    override fun setLength(length: Long) {
        if (length < 0) throw IOException("Negative length")
        wrapIo { Os.ftruncate(fd, length) }
        currentSize = length
    }

    override fun savedTimes(): SavedTimes? = times

    override fun restoreTimes(times: SavedTimes?): Boolean = false

    override fun close() {
        pfd.close()
    }
}
