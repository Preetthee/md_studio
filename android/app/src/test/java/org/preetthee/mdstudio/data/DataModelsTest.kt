package org.preetthee.mdstudio.data

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.preetthee.mdstudio.storage.FolderCrumb
import org.preetthee.mdstudio.storage.FolderLocation
import org.preetthee.mdstudio.storage.STORAGE_KIND_DIRECT
import org.preetthee.mdstudio.storage.STORAGE_KIND_SAF

/** Pure JVM tests for storage/settings/history JSON models. */
class DataModelsTest {

    @Test
    fun folderLocationJsonRoundTripsForDirectAndSaf() {
        val direct = FolderLocation(STORAGE_KIND_DIRECT, "/storage/emulated/0/DCIM", "/storage/emulated/0/DCIM")
        assertEquals(direct, FolderLocation.fromJson(direct.toJson()))

        val saf = FolderLocation(
            kind = STORAGE_KIND_SAF,
            path = "content://com.android.externalstorage.documents/tree/primary%3ADCIM",
            displayPath = "/storage/emulated/0/DCIM",
            crumbs = listOf(
                FolderCrumb("primary:DCIM", "DCIM"),
                FolderCrumb("primary:DCIM/Camera", "Camera"),
            ),
        )
        assertEquals(saf, FolderLocation.fromJson(saf.toJson()))
        assertNull(FolderLocation.fromJson(JSONObject().put("kind", "bogus").put("path", "/x")))
        assertNull(FolderLocation.fromJson(JSONObject().put("kind", STORAGE_KIND_DIRECT)))
    }

    @Test
    fun historyJobRecordJsonRoundTripMatchesPythonSchema() {
        val record = HistoryJobRecord(
            id = "a1b2c3d4",
            finished = "2026-01-02T03:04:05",
            sourceTag = "FileModifyDate (filesystem)",
            destinations = listOf("DateTimeOriginal", "CreateDate"),
            total = 3,
            processed = 3,
            counts = JobCounts(completed = 2, failed = 1, skipped = 0),
            cancelled = false,
            elapsed = 1.4,
            files = listOf("a.jpg", "b.jpg", "c.png"),
        )
        val json = record.toJson()
        assertEquals("a1b2c3d4", json.getString("id"))
        assertEquals("2026-01-02T03:04:05", json.getString("finished"))
        assertEquals("FileModifyDate (filesystem)", json.getString("source_tag"))
        assertEquals(2, json.getJSONArray("destinations").length())
        assertEquals(3, json.getInt("total"))
        assertEquals(3, json.getInt("processed"))
        assertEquals(2, json.getJSONObject("counts").getInt("completed"))
        assertEquals(1, json.getJSONObject("counts").getInt("failed"))
        assertEquals(0, json.getJSONObject("counts").getInt("skipped"))
        assertEquals(false, json.getBoolean("cancelled"))
        assertEquals(1.4, json.getDouble("elapsed"), 0.0)
        assertEquals(3, json.getJSONArray("files").length())

        assertEquals(record, HistoryJobRecord.fromJson(json))
        // Serializable through text exactly like HistoryStore persists it.
        assertEquals(record, HistoryJobRecord.fromJson(JSONObject(json.toString())))
    }

    @Test
    fun historyJobRecordToleratesMissingOrMalformedFields() {
        val empty = HistoryJobRecord.fromJson(JSONObject("{}"))!!
        assertEquals("", empty.id)
        assertEquals("?", empty.finished)
        assertEquals("?", empty.sourceTag)
        assertEquals(emptyList<String>(), empty.destinations)
        assertEquals(0, empty.total)
        assertEquals(0, empty.processed)
        assertEquals(JobCounts(0, 0, 0), empty.counts)
        assertEquals(false, empty.cancelled)
        assertEquals(0.0, empty.elapsed, 0.0)
        assertEquals(emptyList<String>(), empty.files)
        assertEquals("0", empty.elapsedText)

        val nulls = HistoryJobRecord.fromJson(
            JSONObject()
                .put("destinations", org.json.JSONArray().put(JSONObject.NULL).put("A"))
                .put("files", org.json.JSONArray().put("x"))
                .put("elapsed", "not-a-number"),
        )!!
        assertEquals(listOf("A"), nulls.destinations)
        assertEquals(listOf("x"), nulls.files)
        assertEquals(0.0, nulls.elapsed, 0.0)
    }

    @Test
    fun restoreHistoryRecordShapeMatchesKivyFlow() {
        // Mirrors HistoryStore.recordRestore: completed = restored + recreated,
        // no destinations, no files, elapsed 0.
        val restored = 2
        val recreated = 1
        val failed = 0
        val record = HistoryJobRecord(
            id = "r1",
            finished = "2026-01-02T03:04:05",
            sourceTag = HistoryStore.RESTORE_SOURCE_TAG,
            destinations = emptyList(),
            total = 3,
            processed = restored + recreated + failed,
            counts = JobCounts(completed = restored + recreated, failed = failed, skipped = 0),
            cancelled = false,
            elapsed = 0.0,
            files = emptyList(),
        )
        val copy = HistoryJobRecord.fromJson(record.toJson())!!
        assertEquals("Restore .bak backups", copy.sourceTag)
        assertEquals(emptyList<String>(), copy.destinations)
        assertEquals(3, copy.processed)
        assertEquals(3, copy.counts.completed)
        assertEquals(0, copy.counts.failed)
        assertEquals(0, copy.counts.skipped)
        assertEquals(0.0, copy.elapsed, 0.0)
        assert(copy.files.isEmpty())
    }

    @Test
    fun rememberFolderMovesToFrontDedupesFiltersAndCaps() {
        fun direct(path: String) = FolderLocation(STORAGE_KIND_DIRECT, path, path)

        val a = direct("/storage/emulated/0/DCIM")
        val b = direct("/storage/emulated/0/Pictures")
        val c = direct("/storage/emulated/0/Movies")
        val inaccessible = direct("/storage/emulated/0/Gone")

        val opened = rememberFolder(listOf(a, b), c, accessible = { true })
        assertEquals(listOf(c, a, b), opened)

        // Re-opening is case-insensitive for direct paths and moves to front.
        val reopened = rememberFolder(opened, direct("/storage/emulated/0/DCIM"), accessible = { true })
        assertEquals(listOf("/storage/emulated/0/DCIM", "/storage/emulated/0/Movies", "/storage/emulated/0/Pictures"), reopened.map { it.path })
        assertEquals(3, reopened.size)

        // Inaccessible recents are pruned while opening.
        val pruned = rememberFolder(listOf(a, inaccessible, b), c, accessible = { it != inaccessible })
        assertEquals(listOf(c, a, b), pruned)

        // Capped at 6, newest first.
        val many = (1..6).map { direct("/storage/emulated/0/D$it") }
        val capped = rememberFolder(many, direct("/storage/emulated/0/New"), accessible = { true })
        assertEquals(6, capped.size)
        assertEquals("/storage/emulated/0/New", capped.first().path)
        assertEquals("/storage/emulated/0/D5", capped.last().path)
    }

    @Test
    fun rememberFolderKeepsSafIdentityPerTreeAndCrumbs() {
        val treeA = "content://com.android.externalstorage.documents/tree/primary%3ADCIM"
        val treeB = "content://com.android.externalstorage.documents/tree/primary%3APictures"
        fun saf(tree: String, docId: String): FolderLocation = FolderLocation(
            STORAGE_KIND_SAF,
            tree,
            "/storage/emulated/0/${docId.substringAfter(':')}",
            listOf(FolderCrumb(docId, docId.substringAfter(':'))),
        )
        val dcim = saf(treeA, "primary:DCIM")
        val camera = saf(treeA, "primary:DCIM/Camera")
        val otherRoot = saf(treeB, "primary:DCIM")
        // Same docId in a different tree is a different folder.
        val result = rememberFolder(listOf(dcim), otherRoot, accessible = { true })
        assertEquals(listOf(otherRoot, dcim), result)
        // Same tree + crumb path dedupes.
        val result2 = rememberFolder(listOf(dcim, camera), camera, accessible = { true })
        assertEquals(listOf(camera, dcim), result2)
    }
}
