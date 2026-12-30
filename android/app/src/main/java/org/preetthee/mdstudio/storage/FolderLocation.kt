package org.preetthee.mdstudio.storage

import org.json.JSONArray
import org.json.JSONObject

const val STORAGE_KIND_DIRECT = "direct"
const val STORAGE_KIND_SAF = "saf"

/** One step in a SAF tree's breadcrumb (root first, current folder last). */
data class FolderCrumb(val docId: String, val name: String)

/**
 * A browsable folder. Direct folders keep an absolute filesystem path; SAF
 * folders keep the persisted tree URI plus the crumb trail inside that tree.
 */
data class FolderLocation(
    val kind: String,
    val path: String,
    val displayPath: String,
    val crumbs: List<FolderCrumb> = emptyList(),
) {
    fun toJson(): JSONObject {
        val obj = JSONObject()
        obj.put("kind", kind)
        obj.put("path", path)
        obj.put("displayPath", displayPath)
        val arr = JSONArray()
        for (crumb in crumbs) {
            arr.put(JSONObject().put("docId", crumb.docId).put("name", crumb.name))
        }
        obj.put("crumbs", arr)
        return obj
    }

    companion object {
        fun fromJson(obj: JSONObject): FolderLocation? {
            val kind = obj.optString("kind")
            val path = obj.optString("path")
            if (kind !in setOf(STORAGE_KIND_DIRECT, STORAGE_KIND_SAF) || path.isEmpty()) return null
            val display = obj.optString("displayPath").ifEmpty { path }
            val crumbs = ArrayList<FolderCrumb>()
            val arr = obj.optJSONArray("crumbs")
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val c = arr.optJSONObject(i) ?: continue
                    val docId = c.optString("docId")
                    val name = c.optString("name")
                    if (docId.isNotEmpty()) crumbs.add(FolderCrumb(docId, name.ifEmpty { docId }))
                }
            }
            return FolderLocation(kind, path, display, crumbs)
        }
    }
}

data class FolderEntry(val name: String, val location: FolderLocation)

data class BackupPair(
    val originalId: String,
    val originalName: String,
    val originalExtension: String,
    val originalParentId: String,
    val backupId: String,
    val originalExists: Boolean,
    val storageKind: String,
)

data class RestoreResult(
    var restored: Int = 0,
    var recreated: Int = 0,
    var failed: Int = 0,
    val errors: MutableList<String> = ArrayList(),
)
