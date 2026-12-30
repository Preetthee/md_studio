package org.preetthee.mdstudio.engine

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Duration
import java.time.LocalDateTime
import java.util.zip.CRC32

/**
 * Fixture-driven tests for the built-in Kotlin metadata engine port
 * (JPEG Exif, PNG chunks, HEIC Exif item and ISO-BMFF video boxes). Every
 * fixture is synthetic so media payload bytes never enter the repo.
 */
class EngineTest {

    private val dt = LocalDateTime.of(2021, 3, 4, 5, 6, 7)
    private val exifDt = "2021:03:04 05:06:07"

    // --- helpers -------------------------------------------------------------

    private fun be16Bytes(value: Int): ByteArray =
        ByteArray(2).also { putBe16(it, 0, value) }

    private fun be32Bytes(value: Long): ByteArray =
        ByteArray(4).also { putBe32(it, 0, value) }

    private fun box(type: String, vararg parts: ByteArray): ByteArray {
        var payloadSize = 0
        for (part in parts) payloadSize += part.size
        val out = ByteArray(8 + payloadSize)
        putBe32(out, 0, out.size.toLong())
        System.arraycopy(type.toByteArray(Charsets.ISO_8859_1), 0, out, 4, 4)
        var pos = 8
        for (part in parts) {
            System.arraycopy(part, 0, out, pos, part.size)
            pos += part.size
        }
        return out
    }

    private fun jpegBytes(): ByteArray {
        // SOI + tiny APP0-looking payload + EOI. The engine never decodes the
        // image, it only walks marker segments.
        val app0Payload = "JFIF\u0000".toByteArray(Charsets.ISO_8859_1)
        val app0 = byteArrayOf(0xFF.toByte(), 0xE0.toByte()) +
            be16Bytes(app0Payload.size + 2) + app0Payload
        return byteArrayOf(0xFF.toByte(), 0xD8.toByte()) + app0 +
            "SCAN-PAYLOAD".toByteArray(Charsets.ISO_8859_1) +
            byteArrayOf(0xFF.toByte(), 0xD9.toByte())
    }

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

    private val pngMagic = byteArrayOf(
        0x89.toByte(), 'P'.code.toByte(), 'N'.code.toByte(), 'G'.code.toByte(),
        0x0D, 0x0A, 0x1A, 0x0A,
    )

    private val idatPayload = byteArrayOf(0x78, 0x9C.toByte(), 0x03, 0x00, 0x00, 0x00, 0x00, 0x01)

    private fun pngBytes(): ByteArray {
        val ihdr = ByteArray(13)
        putBe32(ihdr, 0, 1)
        putBe32(ihdr, 4, 1)
        ihdr[8] = 8
        ihdr[9] = 2
        return pngMagic + pngChunk("IHDR", ihdr) +
            pngChunk("IDAT", idatPayload) +
            pngChunk("IEND", ByteArray(0))
    }

    // --- HEIC fixtures -------------------------------------------------------

    private fun infe(id: Int, type: String): ByteArray =
        box(
            "infe",
            byteArrayOf(2, 0, 0, 0) + be16Bytes(id) + be16Bytes(0) +
                type.toByteArray(Charsets.ISO_8859_1),
        )

    private fun ftyp(): ByteArray =
        box("ftyp", "heic".toByteArray(Charsets.ISO_8859_1) + ByteArray(4) +
            "mif1heic".toByteArray(Charsets.ISO_8859_1))

    private fun heicMissingExif(): ByteArray {
        val iinf = box("iinf", ByteArray(4) + be16Bytes(0))
        val iloc = box("iloc", ByteArray(4) + be16Bytes(0x4400) + be16Bytes(0))
        val meta = box("meta", ByteArray(4) + iinf + iloc)
        val mdat = box("mdat", "media-payload".toByteArray(Charsets.ISO_8859_1))
        return ftyp() + meta + mdat
    }

    /**
     * HEIC with an Exif item (id 1) and a second item (id 2) stored after it
     * in the same mdat, so growing the Exif payload must shift the other
     * extent's absolute offset.
     */
    private fun heicExistingExif(initialTiff: ByteArray): ByteArray {
        val exifPayload = be32Bytes(6) + "Exif\u0000\u0000".toByteArray(Charsets.ISO_8859_1) + initialTiff
        val otherPayload = "OTHERDATA".toByteArray(Charsets.ISO_8859_1)
        val full = ftyp()
        val iinf = box("iinf", ByteArray(4) + be16Bytes(2) + infe(1, "Exif") + infe(2, "mimi"))

        fun iloc(exifOff: Long, otherOff: Long): ByteArray {
            val entry1 = be16Bytes(1) + be16Bytes(0) + be16Bytes(1) +
                be32Bytes(exifOff) + be32Bytes(exifPayload.size.toLong())
            val entry2 = be16Bytes(2) + be16Bytes(0) + be16Bytes(1) +
                be32Bytes(otherOff) + be32Bytes(otherPayload.size.toLong())
            return box("iloc", ByteArray(4) + be16Bytes(0x4400) + be16Bytes(2) + entry1 + entry2)
        }

        val placeholderIloc = iloc(0, 0)
        val metaSize = 8 + 4 + iinf.size + placeholderIloc.size
        val exifOff = full.size.toLong() + metaSize.toLong() + 8L
        val otherOff = exifOff + exifPayload.size
        val meta = box("meta", ByteArray(4) + iinf + iloc(exifOff, otherOff))
        val mdat = box("mdat", exifPayload + otherPayload)
        return full + meta + mdat
    }

    // --- JPEG ----------------------------------------------------------------

    @Test
    fun jpegCreatesExifAfterSoiAndRoundTrips() {
        val original = jpegBytes()
        val mem = MemoryRandomAccess(original)
        val errors = MetadataEngine.writeTimestamps(
            mem, ".jpg", "photo.jpg",
            listOf(
                "DateTimeOriginal" to dt,
                "CreateDate" to dt,
                "ModifyDate" to dt,
            ),
        )
        assertEquals(emptyList<String>(), errors)
        val meta = MetadataEngine.readMetadata(mem, ".jpg")
        assertEquals(exifDt, meta["DateTimeOriginal"])
        assertEquals(exifDt, meta["CreateDate"])
        assertEquals(exifDt, meta["ModifyDate"])

        val after = mem.bytes()
        assertTrue(after.size > original.size)
        // New APP1 lands right after SOI and the scan payload survives intact.
        assertEquals(0xFF, after[0].toInt() and 0xFF)
        assertEquals(0xD8, after[1].toInt() and 0xFF)
        assertEquals(0xFF, after[2].toInt() and 0xFF)
        assertEquals(0xE1, after[3].toInt() and 0xFF)
        val scanText = "SCAN-PAYLOAD".toByteArray(Charsets.ISO_8859_1)
        assertTrue(indexOf(after, scanText) > 0)
    }

    @Test
    fun jpegSecondWritePatchesInPlaceWithoutResizing() {
        val mem = MemoryRandomAccess(jpegBytes())
        assertEquals(
            emptyList<String>(),
            MetadataEngine.writeTimestamps(
                mem, ".jpeg", "p.jpeg",
                listOf("DateTimeOriginal" to dt, "CreateDate" to dt, "ModifyDate" to dt),
            ),
        )
        val sizeBefore = mem.size
        val next = LocalDateTime.of(2022, 12, 31, 23, 59, 58)
        assertEquals(
            emptyList<String>(),
            MetadataEngine.writeTimestamps(
                mem, ".jpeg", "p.jpeg",
                listOf("DateTimeOriginal" to next, "CreateDate" to next, "ModifyDate" to next),
            ),
        )
        assertEquals(sizeBefore, mem.size)
        val meta = MetadataEngine.readMetadata(mem, ".jpeg")
        assertEquals("2022:12:31 23:59:58", meta["DateTimeOriginal"])
        assertEquals("2022:12:31 23:59:58", meta["CreateDate"])
        assertEquals("2022:12:31 23:59:58", meta["ModifyDate"])
    }

    @Test
    fun jpegInvalidExifReturnsExactError() {
        val bad = byteArrayOf(
            0xFF.toByte(), 0xD8.toByte(),
            0xFF.toByte(), 0xE1.toByte(), 0x00, 0x0A,
            'E'.code.toByte(), 'x'.code.toByte(), 'i'.code.toByte(), 'f'.code.toByte(), 0, 0,
            'x'.code.toByte(), 'y'.code.toByte(),
        )
        val mem = MemoryRandomAccess(bad)
        val errors = MetadataEngine.writeTimestamps(mem, ".jpg", "bad.jpg", listOf("DateTimeOriginal" to dt))
        assertEquals(listOf("Error: Cannot parse the Exif segment (bad.jpg)"), errors)
        assertEquals(emptyMap<String, Any?>(), MetadataEngine.readMetadata(mem, ".jpg"))
    }

    @Test
    fun jpegUnknownTagIsRejected() {
        val mem = MemoryRandomAccess(jpegBytes())
        val errors = MetadataEngine.writeTimestamps(mem, ".jpg", "x.jpg", listOf("Bogus" to dt))
        assertEquals(listOf("Error: Unknown tag 'Bogus' (x.jpg)"), errors)
    }

    // --- PNG -----------------------------------------------------------------

    @Test
    fun pngWritesTimeTextAndExifChunksWithoutTouchingIdat() {
        val mem = MemoryRandomAccess(pngBytes())
        val errors = MetadataEngine.writeTimestamps(
            mem, ".png", "image.png",
            listOf(
                "DateTimeOriginal" to dt,
                "CreateDate" to dt,
                "ModifyDate" to dt,
            ),
        )
        assertEquals(emptyList<String>(), errors)
        val meta = MetadataEngine.readMetadata(mem, ".png")
        assertEquals(exifDt, meta["DateTimeOriginal"])
        assertEquals(exifDt, meta["CreateDate"])
        assertEquals(exifDt, meta["ModifyDate"])

        val bytes = mem.bytes()
        // All new chunks are inserted before IDAT; the IDAT payload itself
        // appears exactly once, unchanged.
        assertEquals(1, countOccurrences(bytes, idatPayload))
        val idatPos = indexOf(bytes, "IDAT".toByteArray(Charsets.ISO_8859_1))
        assertTrue(indexOf(bytes, "eXIf".toByteArray(Charsets.ISO_8859_1)) in 0 until idatPos)
        assertTrue(indexOf(bytes, "tIME".toByteArray(Charsets.ISO_8859_1)) in 0 until idatPos)
        assertTrue(indexOf(bytes, "tEXt".toByteArray(Charsets.ISO_8859_1)) in 0 until idatPos)

        // Rewriting existing chunks keeps the size stable.
        val sizeBefore = mem.size
        val next = LocalDateTime.of(2024, 2, 29, 12, 0, 0)
        assertEquals(
            emptyList<String>(),
            MetadataEngine.writeTimestamps(
                mem, ".png", "image.png",
                listOf("DateTimeOriginal" to next, "CreateDate" to next, "ModifyDate" to next),
            ),
        )
        val afterSize = mem.size
        assertEquals(sizeBefore, afterSize)
        val updated = MetadataEngine.readMetadata(mem, ".png")
        assertEquals("2024:02:29 12:00:00", updated["DateTimeOriginal"])
        assertEquals("2024:02:29 12:00:00", updated["CreateDate"])
        assertEquals("2024:02:29 12:00:00", updated["ModifyDate"])
    }

    @Test
    fun pngCorruptSignatureIsRejected() {
        val mem = MemoryRandomAccess("not a png".toByteArray())
        val errors = MetadataEngine.writeTimestamps(mem, ".png", "broken.png", listOf("ModifyDate" to dt))
        assertEquals(listOf("Error: Not a valid PNG (broken.png)"), errors)
        assertEquals(emptyMap<String, Any?>(), MetadataEngine.readMetadata(mem, ".png"))
    }

    // --- HEIC ----------------------------------------------------------------

    @Test
    fun heicMissingExifCreatesItemAndRebuildsOnLaterWrites() {
        val mem = MemoryRandomAccess(heicMissingExif())
        assertEquals(emptyMap<String, Any?>(), MetadataEngine.readMetadata(mem, ".heic"))

        val errors = MetadataEngine.writeTimestamps(
            mem, ".heic", "photo.heic",
            listOf("DateTimeOriginal" to dt, "CreateDate" to dt),
        )
        assertEquals(emptyList<String>(), errors)
        val first = MetadataEngine.readMetadata(mem, ".heic")
        assertEquals(exifDt, first["DateTimeOriginal"])
        assertEquals(exifDt, first["CreateDate"])
        assertNotNull(parseHeicContainer(mem.bytes())?.exif)

        // Adding a tag that was not in the first write forces a payload rebuild
        // (grow) of the newly created Exif item.
        val next = LocalDateTime.of(2023, 8, 9, 10, 11, 12)
        val errors2 = MetadataEngine.writeTimestamps(
            mem, ".heic", "photo.heic",
            listOf("DateTimeOriginal" to next, "CreateDate" to next, "ModifyDate" to next),
        )
        assertEquals(emptyList<String>(), errors2)
        val second = MetadataEngine.readMetadata(mem, ".heic")
        assertEquals("2023:08:09 10:11:12", second["DateTimeOriginal"])
        assertEquals("2023:08:09 10:11:12", second["CreateDate"])
        assertEquals("2023:08:09 10:11:12", second["ModifyDate"])
    }

    @Test
    fun heicExistingExifGrowthShiftsFollowingExtents() {
        val dateTag = TiffCore.DATE_TAGS.getValue("DateTimeOriginal")
        val initialTiff = buildMinimalTiff(
            mapOf(dateTag to "2019:01:02 03:04:05\u0000".toByteArray(Charsets.ISO_8859_1)),
        )
        val mem = MemoryRandomAccess(heicExistingExif(initialTiff))
        assertEquals("2019:01:02 03:04:05", MetadataEngine.readMetadata(mem, ".heic")["DateTimeOriginal"])
        val before = parseHeicContainer(mem.bytes())!!
        val otherOffsetBefore = extentAbs(before, before.iloc.entries.getValue(2), 0)!!

        val target = LocalDateTime.of(2023, 7, 8, 9, 10, 11)
        val errors = MetadataEngine.writeTimestamps(
            mem, ".heic", "photo.heic",
            listOf(
                "DateTimeOriginal" to target,
                "CreateDate" to target,
                "ModifyDate" to target,
            ),
        )
        assertEquals(emptyList<String>(), errors)
        val meta = MetadataEngine.readMetadata(mem, ".heic")
        assertEquals("2023:07:08 09:10:11", meta["DateTimeOriginal"])
        assertEquals("2023:07:08 09:10:11", meta["CreateDate"])
        assertEquals("2023:07:08 09:10:11", meta["ModifyDate"])

        val after = parseHeicContainer(mem.bytes())!!
        val otherOffsetAfter = extentAbs(after, after.iloc.entries.getValue(2), 0)!!
        assertTrue(otherOffsetAfter > otherOffsetBefore)
        assertEquals(
            "OTHERDATA",
            String(mem.read(otherOffsetAfter, 9), Charsets.ISO_8859_1),
        )
    }

    // --- MP4 / MOV -----------------------------------------------------------

    private val qtEpoch = LocalDateTime.of(1904, 1, 1, 0, 0, 0)

    private fun qtSeconds(value: LocalDateTime): Long =
        Duration.between(qtEpoch, value).seconds

    private fun mvhdV0(creation: Long, modification: Long): ByteArray {
        val payload = ByteArray(100)
        putBe32(payload, 4, creation)
        putBe32(payload, 8, modification)
        return box("mvhd", payload)
    }

    private fun mvhdV1(creation: Long, modification: Long): ByteArray {
        val payload = ByteArray(112)
        payload[0] = 1
        putBe64(payload, 4, creation)
        putBe64(payload, 12, modification)
        return box("mvhd", payload)
    }

    private fun tkhdV0(creation: Long, modification: Long): ByteArray {
        val payload = ByteArray(84)
        putBe32(payload, 4, creation)
        putBe32(payload, 8, modification)
        return box("tkhd", payload)
    }

    private fun mdhdV0(creation: Long, modification: Long): ByteArray {
        val payload = ByteArray(24)
        putBe32(payload, 4, creation)
        putBe32(payload, 8, modification)
        return box("mdhd", payload)
    }

    private fun mp4Bytes(
        create: LocalDateTime,
        modify: LocalDateTime,
        includeTrak: Boolean = true,
    ): ByteArray {
        val c = qtSeconds(create)
        val m = qtSeconds(modify)
        val ftyp = box("ftyp", "isom".toByteArray() + ByteArray(4) + "isommp42".toByteArray())
        val mvhd = mvhdV0(c, m)
        val children = if (includeTrak) {
            mvhd + box(
                "trak",
                tkhdV0(c, m) + box(
                    "mdia",
                    mdhdV0(c, m) + box("minf", box("stbl", ByteArray(0))),
                ),
            )
        } else {
            mvhd
        }
        val moov = box("moov", children)
        val mdat = box("mdat", "VIDEO-PAYLOAD".toByteArray(Charsets.ISO_8859_1))
        return ftyp + moov + mdat
    }

    @Test
    fun mp4ReadsAndWritesTimestampsInPlace() {
        val start = LocalDateTime.of(2020, 1, 2, 3, 4, 5)
        val original = mp4Bytes(start, start)
        val mem = MemoryRandomAccess(original)
        val before = MetadataEngine.readMetadata(mem, ".mp4")
        assertEquals("2020:01:02 03:04:05", before["CreateDate"])
        assertEquals("2020:01:02 03:04:05", before["ModifyDate"])
        assertEquals("2020:01:02 03:04:05", before["DateTimeOriginal"])
        assertEquals("2020:01:02 03:04:05", before["MediaCreateDate"])

        val target = LocalDateTime.of(2023, 5, 6, 7, 8, 9)
        val errors = MetadataEngine.writeTimestamps(
            mem, ".mp4", "clip.mp4",
            listOf(
                "CreateDate" to target,
                "ModifyDate" to target,
                "DateTimeOriginal" to target,
                "MediaCreateDate" to target,
            ),
        )
        assertEquals(emptyList<String>(), errors)
        assertEquals(original.size.toLong(), mem.size)
        val after = MetadataEngine.readMetadata(mem, ".mp4")
        assertEquals("2023:05:06 07:08:09", after["CreateDate"])
        assertEquals("2023:05:06 07:08:09", after["ModifyDate"])
        assertEquals("2023:05:06 07:08:09", after["DateTimeOriginal"])
        assertEquals("2023:05:06 07:08:09", after["MediaCreateDate"])
        val bytes = mem.bytes()
        assertEquals(1, countOccurrences(bytes, "VIDEO-PAYLOAD".toByteArray(Charsets.ISO_8859_1)))
    }

    @Test
    fun mp4Version1Uses64BitFields() {
        val start = LocalDateTime.of(2020, 1, 2, 3, 4, 5)
        val c = qtSeconds(start)
        val m = qtSeconds(start)
        val ftyp = box("ftyp", "qt  ".toByteArray() + ByteArray(4) + "qt  ".toByteArray())
        val moov = box("moov", mvhdV1(c, m))
        val mem = MemoryRandomAccess(ftyp + moov)
        val before = MetadataEngine.readMetadata(mem, ".mov")
        assertEquals("2020:01:02 03:04:05", before["CreateDate"])
        assertEquals("2020:01:02 03:04:05", before["ModifyDate"])

        val target = LocalDateTime.of(2030, 6, 7, 8, 9, 10)
        val errors = MetadataEngine.writeTimestamps(
            mem, ".mov", "clip.mov",
            listOf("CreateDate" to target, "ModifyDate" to target),
        )
        assertEquals(emptyList<String>(), errors)
        val after = MetadataEngine.readMetadata(mem, ".mov")
        assertEquals("2030:06:07 08:09:10", after["CreateDate"])
        assertEquals("2030:06:07 08:09:10", after["ModifyDate"])
    }

    @Test
    fun mp4MissingBoxReportsExactErrorPerTag() {
        val start = LocalDateTime.of(2020, 1, 2, 3, 4, 5)
        val mem = MemoryRandomAccess(mp4Bytes(start, start, includeTrak = false))
        val target = LocalDateTime.of(2023, 5, 6, 7, 8, 9)
        val errors = MetadataEngine.writeTimestamps(
            mem, ".m4v", "clip.m4v",
            listOf("MediaCreateDate" to target, "TrackCreateDate" to target),
        )
        assertEquals(
            listOf(
                "Error: MediaCreateDate: file has no mdhd box (clip.m4v)",
                "Error: TrackCreateDate: file has no tkhd box (clip.m4v)",
            ),
            errors,
        )
    }

    // --- unsupported formats -------------------------------------------------

    @Test
    fun unsupportedFormatReadsEmptyAndReportsExactWriteError() {
        val mem = MemoryRandomAccess(ByteArray(32))
        assertEquals(emptyMap<String, Any?>(), MetadataEngine.readMetadata(mem, ".txt"))
        val errors = MetadataEngine.writeTimestamps(mem, ".txt", "note.txt", listOf("CreateDate" to dt))
        assertEquals(
            listOf(
                "Error: Unsupported format '.txt' - the built-in engine handles " +
                    "MP4, MOV, M4V, JPEG, HEIC and PNG (note.txt)",
            ),
            errors,
        )
    }

    // --- byte search helpers -------------------------------------------------

    private fun indexOf(haystack: ByteArray, needle: ByteArray, from: Int = 0): Int {
        if (needle.isEmpty()) return from
        var i = from
        outer@ while (i <= haystack.size - needle.size) {
            for (j in needle.indices) {
                if (haystack[i + j] != needle[j]) {
                    i++
                    continue@outer
                }
            }
            return i
        }
        return -1
    }

    private fun countOccurrences(haystack: ByteArray, needle: ByteArray): Int {
        var count = 0
        var pos = indexOf(haystack, needle)
        while (pos >= 0) {
            count++
            pos = indexOf(haystack, needle, pos + needle.size)
        }
        return count
    }
}
