package org.preetthee.mdstudio.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDateTime

class CoreTest {

    private fun info(
        id: String = "/media/a.jpg",
        name: String = "a.jpg",
        modified: LocalDateTime = LocalDateTime.of(2021, 3, 4, 5, 6, 7),
        created: LocalDateTime = LocalDateTime.of(2020, 1, 2, 3, 4, 5),
    ): FileInfo = FileInfo(
        id = id,
        name = name,
        sizeBytes = 2048,
        modifiedMs = localDateTimeToEpochMs(modified),
        createdMs = localDateTimeToEpochMs(created),
        extension = extensionOf(name),
        kind = kindForExtension(extensionOf(name)),
        storageKind = "direct",
        parentId = "/media",
    )

    @Test
    fun writableTagsDependOnExtension() {
        val all = TIMESTAMP_FIELDS.toSet()
        assertEquals(all, writableTimestampTags(".mp4"))
        assertEquals(all, writableTimestampTags(".MOV"))
        assertEquals(all, writableTimestampTags(".mkv"))
        val noMediaCreate = all - "MediaCreateDate"
        assertEquals(noMediaCreate, writableTimestampTags(".jpg"))
        assertEquals(noMediaCreate, writableTimestampTags(".JPEG"))
        assertEquals(noMediaCreate, writableTimestampTags(".png"))
        assertEquals(noMediaCreate, writableTimestampTags(".heic"))
        assertEquals(noMediaCreate, writableTimestampTags(".heif"))
    }

    @Test
    fun extensionKindAndLabelHelpers() {
        assertEquals(".jpg", extensionOf("IMG_0001.JPG"))
        assertEquals("", extensionOf("noextension"))
        assertEquals("JPG", formatLabel(".jpg"))
        assertEquals("UNKNOWN", formatLabel(""))
        assertEquals("image", kindForExtension(".png"))
        assertEquals("video", kindForExtension(".MOV"))
        assertEquals("image", kindForExtension(".gif"))
        assertEquals("other", kindForExtension(".txt"))
        assertEquals("IMG", mediaBadge("image"))
        assertEquals("VID", mediaBadge("video"))
        assertEquals("FILE", mediaBadge("other"))
    }

    @Test
    fun sizeFormattingMatchesPythonHelper() {
        assertEquals("0 B", formatSize(0))
        assertEquals("1023 B", formatSize(1023))
        assertEquals("1.0 KB", formatSize(1024))
        assertEquals("1.4 MB", formatSize(1_468_006))
        assertEquals("1.0 GB", formatSize(1024L * 1024 * 1024))
    }

    @Test
    fun elapsedFormatting() {
        assertEquals(1.2, elapsedTenths(1249), 0.0)
        assertEquals(1.3, elapsedTenths(1250), 0.0)
        assertEquals(0.0, elapsedTenths(0), 0.0)
        assertEquals("0", formatElapsedText(0.0))
        assertEquals("1.2", formatElapsedText(1.2))
        assertEquals("2.0", formatElapsedText(2.0))
    }

    @Test
    fun exifDateParsingAllowsOffsetsButDropsThemForWallClockComparison() {
        assertEquals(LocalDateTime.of(2024, 5, 10, 13, 22, 11), DateValues.parseExif("2024:05:10 13:22:11"))
        assertEquals(
            LocalDateTime.of(2024, 5, 10, 13, 22, 11),
            DateValues.parseExif("2024:05:10 13:22:11+02:00"),
        )
        assertEquals(
            LocalDateTime.of(2024, 5, 10, 13, 22, 11),
            DateValues.parseExif("2024:05:10 13:22:11Z"),
        )
        assertNull(DateValues.parseExif("2024:05:10 13:22:11garbage"))
        assertNull(DateValues.parseExif("2024-05-10 13:22:11"))
        assertNull(DateValues.parseExif("short"))
        assertNull(DateValues.parseExif(null))
    }

    @Test
    fun engineDateParsingConvertsOffsetsToUtcWallClock() {
        assertEquals(
            LocalDateTime.of(2024, 5, 10, 11, 22, 11),
            DateValues.parseEngineDate("2024:05:10 13:22:11+02:00"),
        )
        assertEquals(
            LocalDateTime.of(2024, 5, 10, 18, 52, 11),
            DateValues.parseEngineDate("2024:05:10 13:22:11-0530"),
        )
        assertEquals(
            LocalDateTime.of(2024, 5, 10, 13, 22, 11),
            DateValues.parseEngineDate("2024:05:10 13:22:11Z"),
        )
        assertEquals(
            LocalDateTime.of(2024, 5, 10, 13, 22, 11),
            DateValues.parseEngineDate("2024:05:10 13:22:11"),
        )
        assertNull(DateValues.parseEngineDate("2024:05:10 13:22:11+25:00"))
        assertNull(DateValues.parseEngineDate("bad"))
    }

    @Test
    fun valuesEquivalentWithinOneSecond() {
        assertTrue(DateValues.valuesEquivalent(null, null))
        assertTrue(DateValues.valuesEquivalent("2024:05:10 13:22:11", "2024:05:10 13:22:12+02:00"))
        assertFalse(DateValues.valuesEquivalent("2024:05:10 13:22:11", "2024:05:10 13:22:13"))
        assertFalse(DateValues.valuesEquivalent(null, "2024:05:10 13:22:11"))
        assertFalse(DateValues.valuesEquivalent("nonsense", "2024:05:10 13:22:11"))
    }

    @Test
    fun timestampFieldsHonorPreferredGroupOrderAndBaseNames() {
        val meta = linkedMapOf<String, Any?>(
            "XMP" to linkedMapOf("CreateDate" to "xmp-create", "ModifyDate" to "xmp-modify"),
            "QuickTime" to linkedMapOf("MediaCreateDate" to "qt-media"),
            "EXIF" to linkedMapOf(
                "DateTimeOriginal" to "exif-original",
                "CreateDate" to "exif-create",
                "ModifyDate" to "",
            ),
            "EXIF:CreateDate" to "flat-ignored",
        )
        val fields = getTimestampFields(meta)
        assertEquals(listOf("DateTimeOriginal", "CreateDate", "ModifyDate", "MediaCreateDate"), fields.keys.toList())
        assertEquals("exif-original", fields["DateTimeOriginal"])
        assertEquals("exif-create", fields["CreateDate"])
        assertEquals("xmp-modify", fields["ModifyDate"])
        assertEquals("qt-media", fields["MediaCreateDate"])
    }

    @Test
    fun comparisonAndMismatchFlags() {
        val fileTime = LocalDateTime.of(2021, 3, 4, 5, 6, 7)
        val modifiedMs = localDateTimeToEpochMs(fileTime)
        val timestamps = mapOf(
            "DateTimeOriginal" to "2021:03:04 05:06:07",
            "CreateDate" to "2021:03:04 05:06:09",
            "ModifyDate" to null,
            "MediaCreateDate" to null,
        )
        val comparison = compareTimestamps(modifiedMs, timestamps)
        assertEquals(ComparisonEntry("2021:03:04 05:06:07", true), comparison["DateTimeOriginal"])
        assertEquals(ComparisonEntry("2021:03:04 05:06:09", false), comparison["CreateDate"])
        assertEquals(ComparisonEntry(null, null), comparison["ModifyDate"])
        assertEquals(true, mismatchFlag(comparison))

        val allMatch = mapOf("DateTimeOriginal" to "2021:03:04 05:06:07")
        assertEquals(false, mismatchFlag(compareTimestamps(modifiedMs, allMatch)))

        val noneComparable = mapOf("DateTimeOriginal" to null)
        assertNull(mismatchFlag(compareTimestamps(modifiedMs, noneComparable)))

        assertEquals("2021:03:04 05:06:07", bestEmbeddedDate(timestamps))
        assertNull(bestEmbeddedDate(mapOf("DateTimeOriginal" to "", "CreateDate" to null)))
    }

    @Test
    fun planDetectsChangesIssuesAndEmbeddedSource() {
        val item = info()
        val fileValue = "2021:03:04 05:06:07"
        val sourceModify = filesystemSourceValue(item, FILE_MODIFY_SOURCE)
        assertEquals(fileValue, sourceModify)
        assertEquals("2020:01:02 03:04:05", filesystemSourceValue(item, FILE_CREATE_SOURCE))

        val timestamps = mapOf(
            "DateTimeOriginal" to "2021:03:04 05:06:07",
            "CreateDate" to "2021:03:04 05:06:09",
            "ModifyDate" to null,
            "MediaCreateDate" to null,
        )
        val plan = buildPlan(item, timestamps, FILE_MODIFY_SOURCE, listOf("CreateDate", "ModifyDate"))
        assertTrue(plan.issues.isEmpty())
        assertTrue(plan.hasChanges)
        assertEquals(2, plan.changes.size)
        assertTrue(plan.changes[0].changesValue)
        assertTrue(plan.changes[1].changesValue)
        assertEquals("2021:03:04 05:06:09", plan.changes[0].oldValue)
        assertEquals(fileValue, plan.changes[0].newValue)

        val noChanges = buildPlan(item, timestamps, FILE_MODIFY_SOURCE, listOf("DateTimeOriginal"))
        assertFalse(noChanges.hasChanges)
        assertTrue(noChanges.issues.isEmpty())

        val embedded = buildPlan(item, timestamps, "CreateDate", listOf("DateTimeOriginal"))
        assertTrue(embedded.hasChanges)
        assertEquals("2021:03:04 05:06:09", embedded.changes.first().newValue)

        val missingSource = buildPlan(item, timestamps, "MediaCreateDate", listOf("CreateDate"))
        assertEquals(listOf("Source 'MediaCreateDate' has no value in this file."), missingSource.issues)

        val noDest = buildPlan(item, timestamps, FILE_MODIFY_SOURCE, emptyList())
        assertEquals(listOf("No destination tags selected."), noDest.issues)

        val selfCopy = buildPlan(item, timestamps, "CreateDate", listOf("CreateDate"))
        assertEquals(listOf("'CreateDate' is both source and destination (no-op)."), selfCopy.issues)
        assertFalse(selfCopy.hasChanges)
    }

    @Test
    fun rowFilteringByModeAndSearch() {
        val matchRow = RowData(info = info(name = "Beach.JPG"), mismatch = false)
        val mismatchRow = RowData(info = info(name = "beach_night.jpg"), mismatch = true)
        val noDateRow = RowData(info = info(name = "clip.mp4"), mismatch = null)
        val rows = listOf(matchRow, mismatchRow, noDateRow)

        assertEquals(rows, filterRows(rows, "  ", FilterMode.ALL))
        assertEquals(listOf(mismatchRow), filterRows(rows, "", FilterMode.MISMATCHED))
        assertEquals(listOf(matchRow), filterRows(rows, "", FilterMode.MATCHED))
        assertEquals(listOf(noDateRow), filterRows(rows, "", FilterMode.NODATE))
        assertEquals(listOf(matchRow, mismatchRow), filterRows(rows, "BEACH", FilterMode.ALL))
        assertEquals(emptyList<RowData>(), filterRows(rows, "clip", FilterMode.MISMATCHED))
        assertEquals("All", FilterMode.ALL.label)
        assertEquals("No dates", FilterMode.NODATE.label)
    }
}
