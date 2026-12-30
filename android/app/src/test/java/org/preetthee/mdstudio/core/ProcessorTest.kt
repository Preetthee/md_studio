package org.preetthee.mdstudio.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.preetthee.mdstudio.data.HistoryJobRecord
import org.preetthee.mdstudio.data.HistoryStore
import org.preetthee.mdstudio.data.JobCounts
import org.preetthee.mdstudio.engine.MemoryRandomAccess
import org.preetthee.mdstudio.engine.MetadataEngine
import org.preetthee.mdstudio.engine.RandomAccess
import java.io.FileNotFoundException
import java.io.IOException
import java.time.LocalDateTime
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.CRC32

/**
 * Batch-processor parity tests using an in-memory file provider so the full
 * plan -> backup -> engine write -> verify cycle runs on the JVM.
 */
class ProcessorTest {

    private val dt = LocalDateTime.of(2021, 3, 4, 5, 6, 7)
    private val exifDt = "2021:03:04 05:06:07"

    // --- fixtures ------------------------------------------------------------

    private class MapAccess(
        private val id: String,
        initial: ByteArray,
        private val files: MutableMap<String, ByteArray>,
        private val writable: Boolean,
    ) : RandomAccess {
        private val mem = MemoryRandomAccess(initial)
        override val size: Long get() = mem.size
        override fun read(offset: Long, length: Int): ByteArray = mem.read(offset, length)
        override fun write(offset: Long, bytes: ByteArray, srcOffset: Int, length: Int) {
            mem.write(offset, bytes, srcOffset, length)
        }

        override fun setLength(length: Long) {
            mem.setLength(length)
        }

        override fun close() {
            if (writable) files[id] = mem.bytes()
        }
    }

    private class FakeProvider(initial: Map<String, ByteArray>) : FileAccessProvider {
        val files = LinkedHashMap(initial)
        val backups = LinkedHashMap<String, ByteArray>()
        val backupCalls = ArrayList<String>()
        var failBackupFor: String? = null

        override fun openRandomAccess(info: FileInfo, writable: Boolean): RandomAccess {
            val bytes = files[info.id] ?: throw FileNotFoundException(info.name)
            return MapAccess(info.id, bytes, files, writable)
        }

        override fun ensureBackup(info: FileInfo) {
            backupCalls.add(info.id)
            if (failBackupFor == info.id) throw IOException("disk full")
            if (info.id !in backups) {
                val bytes = files[info.id] ?: throw FileNotFoundException(info.name)
                backups[info.id] = bytes.copyOf()
            }
        }
    }

    private fun jpegBytes(): ByteArray =
        byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 0xD9.toByte())

    private fun pngChunk(type: String, payload: ByteArray): ByteArray {
        val out = ByteArray(12 + payload.size)
        putBe32(out, 0, payload.size.toLong())
        val typeBytes = type.toByteArray(Charsets.ISO_8859_1)
        System.arraycopy(typeBytes, 0, out, 4, 4)
        System.arraycopy(payload, 0, out, 8, payload.size)
        val crc = CRC32()
        crc.update(typeBytes)
        crc.update(payload)
        putBe32(out, 8 + payload.size, crc.value)
        return out
    }

    private fun pngBytes(): ByteArray {
        val sig = byteArrayOf(
            0x89.toByte(), 'P'.code.toByte(), 'N'.code.toByte(), 'G'.code.toByte(),
            0x0D, 0x0A, 0x1A, 0x0A,
        )
        val ihdr = ByteArray(13)
        putBe32(ihdr, 0, 1)
        putBe32(ihdr, 4, 1)
        ihdr[8] = 8
        ihdr[9] = 2
        return sig + pngChunk("IHDR", ihdr) +
            pngChunk("IDAT", byteArrayOf(1, 2, 3, 4)) +
            pngChunk("IEND", ByteArray(0))
    }

    private fun putBe32(buf: ByteArray, offset: Int, value: Long) {
        buf[offset] = ((value ushr 24) and 0xFF).toByte()
        buf[offset + 1] = ((value ushr 16) and 0xFF).toByte()
        buf[offset + 2] = ((value ushr 8) and 0xFF).toByte()
        buf[offset + 3] = (value and 0xFF).toByte()
    }

    private fun info(
        id: String,
        name: String,
        modified: LocalDateTime = dt,
        created: LocalDateTime = LocalDateTime.of(2020, 1, 2, 3, 4, 5),
    ): FileInfo = FileInfo(
        id = id,
        name = name,
        sizeBytes = 4,
        modifiedMs = localDateTimeToEpochMs(modified),
        createdMs = localDateTimeToEpochMs(created),
        extension = extensionOf(name),
        kind = kindForExtension(extensionOf(name)),
        storageKind = "direct",
        parentId = id.substringBeforeLast('/'),
    )

    // --- tests ---------------------------------------------------------------

    @Test
    fun batchFixesJpegBacksItUpAndVerifies() {
        val a = info("/media/a.jpg", "a.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes()))
        val events = ArrayList<BatchEvent>()
        val job = BatchJob(listOf(a), FILE_MODIFY_SOURCE, TIMESTAMP_FIELDS.toList())
        val processor = BatchProcessor(
            provider = provider,
            job = job,
            backup = true,
            verify = true,
            onEvent = { events.add(it) },
        )
        val summary = processor.run()

        assertEquals(1, summary.total)
        assertEquals(1, summary.processed)
        assertEquals(1, summary.counts["completed"])
        assertEquals(0, summary.counts["failed"])
        assertEquals(0, summary.counts["skipped"])
        assertFalse(summary.cancelled)
        assertEquals(FILE_MODIFY_SOURCE, summary.sourceTag)
        assertEquals(TIMESTAMP_FIELDS.toList(), summary.destinations)
        assertEquals(listOf("a.jpg"), summary.files)

        assertEquals(1, events.count { it is BatchEvent.Start })
        assertEquals(1, events.count { it is BatchEvent.Current })
        val fileEvent = events.filterIsInstance<BatchEvent.FileEvent>().single()
        assertEquals(COMPLETED, fileEvent.result.status)
        assertEquals("Applied 3 tag(s), verified. MediaCreateDate not writable in JPG.", fileEvent.result.message)
        assertEquals(1, events.count { it is BatchEvent.Finished })

        assertEquals(listOf(a.id), provider.backupCalls)
        assertTrue(provider.backups.containsKey(a.id))
        assertTrue(provider.backups.getValue(a.id).contentEquals(jpegBytes()))

        val meta = MetadataEngine.readMetadata(MemoryRandomAccess(provider.files.getValue(a.id)), ".jpg")
        assertEquals(exifDt, meta["DateTimeOriginal"])
        assertEquals(exifDt, meta["CreateDate"])
        assertEquals(exifDt, meta["ModifyDate"])
    }

    @Test
    fun secondRunSkipsAlreadyMatchingFileWithoutTouchingBackup() {
        val a = info("/media/a.jpg", "a.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes()))
        val job = BatchJob(listOf(a), FILE_MODIFY_SOURCE, TIMESTAMP_FIELDS.toList())

        BatchProcessor(provider, job, backup = true, verify = true, onEvent = {}).run()
        val backupBefore = provider.backups.getValue(a.id).copyOf()
        val fileBefore = provider.files.getValue(a.id).copyOf()

        val results = ArrayList<BatchEvent>()
        val summary = BatchProcessor(
            provider, job, backup = true, verify = true,
            onEvent = { if (it is BatchEvent.FileEvent) results.add(it) },
        ).run()

        assertEquals(1, summary.counts["skipped"])
        assertEquals(0, summary.counts["completed"])
        val result = (results.single() as BatchEvent.FileEvent).result
        assertEquals(SKIPPED, result.status)
        assertEquals("Destinations already match the source.", result.message)
        // Backup is still made once only; a matching file is never rewritten.
        assertEquals(1, provider.backupCalls.size)
        assertTrue(provider.backups.getValue(a.id).contentEquals(backupBefore))
        assertTrue(provider.files.getValue(a.id).contentEquals(fileBefore))
    }

    @Test
    fun backupFailureMarksFileFailedAndLeavesBytesUntouched() {
        val a = info("/media/a.jpg", "a.jpg")
        val original = jpegBytes()
        val provider = FakeProvider(mapOf(a.id to original))
        provider.failBackupFor = a.id
        val events = ArrayList<BatchEvent>()
        val job = BatchJob(listOf(a), FILE_MODIFY_SOURCE, listOf("DateTimeOriginal"))
        val summary = BatchProcessor(
            provider, job, backup = true, verify = true,
            onEvent = { if (it is BatchEvent.FileEvent) events.add(it) },
        ).run()

        assertEquals(1, summary.counts["failed"])
        val result = (events.single() as BatchEvent.FileEvent).result
        assertEquals(FAILED, result.status)
        assertEquals("Backup copy failed: disk full", result.message)
        assertTrue(provider.files.getValue(a.id).contentEquals(original))
        assertTrue(provider.backups.isEmpty())
    }

    @Test
    fun backupDisabledWritesWithoutCreatingBackup() {
        val a = info("/media/a.jpg", "a.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes()))
        val job = BatchJob(listOf(a), FILE_MODIFY_SOURCE, listOf("DateTimeOriginal"))
        val summary = BatchProcessor(
            provider, job, backup = false, verify = true,
            onEvent = { if (it is BatchEvent.FileEvent) assertEquals(COMPLETED, it.result.status) },
        ).run()
        assertEquals(1, summary.counts["completed"])
        assertTrue(provider.backupCalls.isEmpty())
        assertTrue(provider.backups.isEmpty())
        val meta = MetadataEngine.readMetadata(MemoryRandomAccess(provider.files.getValue(a.id)), ".jpg")
        assertEquals(exifDt, meta["DateTimeOriginal"])
    }

    @Test
    fun pngJobDropsMediaCreateDateAndWritesRemainingTags() {
        val p = info("/media/pic.png", "pic.png")
        val provider = FakeProvider(mapOf(p.id to pngBytes()))
        val events = ArrayList<BatchEvent>()
        val job = BatchJob(listOf(p), FILE_MODIFY_SOURCE, TIMESTAMP_FIELDS.toList())
        val summary = BatchProcessor(
            provider, job, backup = true, verify = true,
            onEvent = { if (it is BatchEvent.FileEvent) events.add(it) },
        ).run()

        assertEquals(1, summary.counts["completed"])
        val result = (events.single() as BatchEvent.FileEvent).result
        assertEquals("Applied 3 tag(s), verified. MediaCreateDate not writable in PNG.", result.message)
        val meta = MetadataEngine.readMetadata(MemoryRandomAccess(provider.files.getValue(p.id)), ".png")
        assertEquals(exifDt, meta["DateTimeOriginal"])
        assertEquals(exifDt, meta["CreateDate"])
        assertEquals(exifDt, meta["ModifyDate"])
        assertNotNull(provider.backups[p.id])
    }

    @Test
    fun createDateSourceCopiesFilesystemCreationTime() {
        val a = info("/media/a.jpg", "a.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes()))
        val events = ArrayList<BatchEvent>()
        val job = BatchJob(listOf(a), FILE_CREATE_SOURCE, listOf("DateTimeOriginal"))
        BatchProcessor(
            provider, job, backup = false, verify = true,
            onEvent = { if (it is BatchEvent.FileEvent) events.add(it) },
        ).run()
        assertEquals(COMPLETED, (events.single() as BatchEvent.FileEvent).result.status)
        val meta = MetadataEngine.readMetadata(MemoryRandomAccess(provider.files.getValue(a.id)), ".jpg")
        assertEquals("2020:01:02 03:04:05", meta["DateTimeOriginal"])
    }

    @Test
    fun cancelBeforeFirstFileStopsCleanlyWithStartAndFinishedOnly() {
        val a = info("/media/a.jpg", "a.jpg")
        val b = info("/media/b.jpg", "b.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes(), b.id to jpegBytes()))
        val cancelFlag = AtomicBoolean(true)
        val events = ArrayList<BatchEvent>()
        val job = BatchJob(listOf(a, b), FILE_MODIFY_SOURCE, listOf("DateTimeOriginal"))
        val summary = BatchProcessor(
            provider, job, backup = true, verify = true, cancelFlag = cancelFlag,
            onEvent = { events.add(it) },
        ).run()

        assertTrue(summary.cancelled)
        assertEquals(2, summary.total)
        assertEquals(0, summary.processed)
        assertEquals(0, summary.counts["completed"])
        assertEquals(0, summary.counts["failed"])
        assertEquals(0, summary.counts["skipped"])
        assertEquals(2, events.size)
        assertTrue(events[0] is BatchEvent.Start)
        assertTrue(events[1] is BatchEvent.Finished)
        assertTrue(provider.backupCalls.isEmpty())
    }

    @Test
    fun cancelBetweenFilesStopsAtFileBoundary() {
        val a = info("/media/a.jpg", "a.jpg")
        val b = info("/media/b.jpg", "b.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes(), b.id to jpegBytes()))
        val cancelFlag = AtomicBoolean(false)
        val job = BatchJob(listOf(a, b), FILE_MODIFY_SOURCE, listOf("DateTimeOriginal"))
        val summary = BatchProcessor(
            provider, job, backup = false, verify = true, cancelFlag = cancelFlag,
            onEvent = { event ->
                // Request cancel as soon as the first file finishes.
                if (event is BatchEvent.FileEvent) cancelFlag.set(true)
            },
        ).run()

        assertTrue(summary.cancelled)
        assertEquals(2, summary.total)
        assertEquals(1, summary.processed)
        assertEquals(1, summary.counts["completed"])
        assertTrue(provider.backupCalls.isEmpty())
        assertTrue(provider.files.getValue(a.id).contentEquals(jpegBytes()).not())
        assertTrue(provider.files.getValue(b.id).contentEquals(jpegBytes()))
    }

    @Test
    fun emptyDestinationsFailsImmediately() {
        val a = info("/media/a.jpg", "a.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes()))
        val job = BatchJob(listOf(a), FILE_MODIFY_SOURCE, emptyList())
        val processor = BatchProcessor(provider, job, backup = true, verify = true, onEvent = {})
        val result = processor.processFile(a)
        assertEquals(FAILED, result.status)
        assertEquals("No destination tags selected.", result.message)
        assertTrue(provider.backupCalls.isEmpty())
    }

    @Test
    fun embeddedSourceThatIsMissingValueSkipsFile() {
        val a = info("/media/a.jpg", "a.jpg")
        val provider = FakeProvider(mapOf(a.id to jpegBytes()))
        val job = BatchJob(listOf(a), "MediaCreateDate", listOf("DateTimeOriginal"))
        val processor = BatchProcessor(provider, job, backup = true, verify = true, onEvent = {})
        val result = processor.processFile(a)
        assertEquals(SKIPPED, result.status)
        assertEquals("Source 'MediaCreateDate' has no value in this file.", result.message)
    }

    @Test
    fun missingSourceFileFailsBackupCopyLikeKivyApp() {
        val a = info("/media/gone.jpg", "gone.jpg")
        val provider = FakeProvider(emptyMap())
        val job = BatchJob(listOf(a), FILE_MODIFY_SOURCE, listOf("DateTimeOriginal"))
        val events = ArrayList<BatchEvent>()
        BatchProcessor(
            provider, job, backup = true, verify = true,
            onEvent = { if (it is BatchEvent.FileEvent) events.add(it) },
        ).run()
        val result = (events.single() as BatchEvent.FileEvent).result
        assertEquals(FAILED, result.status)
        assertEquals("Backup copy failed: gone.jpg", result.message)
    }

    @Test
    fun historyJobDisplayFormatsBatchAndRestoreCards() {
        val job = HistoryJobRecord(
            id = "abc",
            finished = "2026-01-02T03:04:05",
            sourceTag = FILE_MODIFY_SOURCE,
            destinations = listOf("CreateDate", "ModifyDate"),
            total = 7,
            processed = 7,
            counts = JobCounts(completed = 5, failed = 1, skipped = 1),
            cancelled = false,
            elapsed = 2.0,
            files = listOf("a", "b", "c", "d", "e", "f", "g"),
        )
        val display = historyJobDisplay(job)
        assertEquals("2026-01-02T03:04:05  \u2014  Finished", display.title)
        assertEquals("Finished", display.state)
        assertEquals("FileModifyDate (filesystem) -> CreateDate, ModifyDate", display.route)
        assertEquals("5 completed \u00b7 1 failed \u00b7 1 skipped \u00b7 2.0s", display.totals)
        assertEquals("a, b, c, d, e (+2 more)", display.files)

        val cancelled = historyJobDisplay(job.copy(cancelled = true))
        assertEquals("Cancelled", cancelled.state)
        assertEquals("2026-01-02T03:04:05  \u2014  Cancelled", cancelled.title)

        val restore = HistoryJobRecord(
            id = "r",
            finished = "2026-01-02T03:04:06",
            sourceTag = HistoryStore.RESTORE_SOURCE_TAG,
            destinations = emptyList(),
            total = 2,
            processed = 2,
            counts = JobCounts(completed = 2, failed = 0, skipped = 0),
            cancelled = false,
            elapsed = 0.0,
            files = emptyList(),
        )
        val restoreDisplay = historyJobDisplay(restore)
        assertEquals("Restore .bak backups", restoreDisplay.route)
        assertEquals("2 completed \u00b7 0 failed \u00b7 0 skipped \u00b7 0s", restoreDisplay.totals)
        assertEquals("", restoreDisplay.files)
    }
}
