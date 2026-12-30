package org.preetthee.mdstudio.data

import android.content.Context
import org.json.JSONArray
import org.preetthee.mdstudio.storage.FolderLocation
import org.preetthee.mdstudio.storage.STORAGE_KIND_DIRECT

/** Persistent app settings; keys mirror the desktop/Kivy settings.json. */
data class AppSettings(
    val appearance: String = "dark",
    val recursiveScan: Boolean = false,
    val metadataEngine: String = "python",
    val backupBeforeWrite: Boolean = true,
    val explorerView: String = "list",
    val recentFolders: List<FolderLocation> = emptyList(),
)

/**
 * SharedPreferences-backed settings store. Loaded values are validated
 * against defaults the same way utils/settings.py merges settings.json, so a
 * corrupt value falls back to its default instead of breaking the app.
 * The built-in Python-compatible engine is the only engine on Android
 * (there is no Perl/ExifTool binary in the APK), so metadata_engine is
 * always stored as "python".
 */
class SettingsStore(context: Context) {
    private val prefs = context.applicationContext
        .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(): AppSettings {
        val appearance = prefs.getString(KEY_APPEARANCE, "dark")
            ?.takeIf { it == "dark" || it == "light" } ?: "dark"
        val recursive = prefs.getBoolean(KEY_RECURSIVE, false)
        val backup = prefs.getBoolean(KEY_BACKUP, true)
        val engine = prefs.getString(KEY_ENGINE, "python")
            ?.takeIf { it == "python" } ?: "python"
        val view = prefs.getString(KEY_EXPLORER_VIEW, "list")
            ?.takeIf { it == "list" || it == "grid" } ?: "list"
        val recents = parseRecents(prefs.getString(KEY_RECENTS, null))
        return AppSettings(
            appearance = appearance,
            recursiveScan = recursive,
            metadataEngine = engine,
            backupBeforeWrite = backup,
            explorerView = view,
            recentFolders = recents,
        )
    }

    fun save(settings: AppSettings) {
        prefs.edit()
            .putString(KEY_APPEARANCE, settings.appearance)
            .putBoolean(KEY_RECURSIVE, settings.recursiveScan)
            .putString(KEY_ENGINE, settings.metadataEngine)
            .putBoolean(KEY_BACKUP, settings.backupBeforeWrite)
            .putString(KEY_EXPLORER_VIEW, settings.explorerView)
            .putString(KEY_RECENTS, encodeRecents(settings.recentFolders))
            .apply()
    }

    private fun encodeRecents(recents: List<FolderLocation>): String {
        val array = JSONArray()
        for (location in recents) array.put(location.toJson())
        return array.toString()
    }

    private fun parseRecents(raw: String?): List<FolderLocation> {
        if (raw.isNullOrEmpty()) return emptyList()
        return try {
            val array = JSONArray(raw)
            val out = ArrayList<FolderLocation>()
            for (i in 0 until array.length()) {
                when (val item = array.opt(i)) {
                    is String -> if (item.isNotEmpty()) {
                        // Tolerate the old plain-path format.
                        out.add(FolderLocation(STORAGE_KIND_DIRECT, item, item))
                    }
                    is org.json.JSONObject -> FolderLocation.fromJson(item)?.let { out.add(it) }
                }
            }
            out
        } catch (_: Exception) {
            emptyList()
        }
    }

    companion object {
        private const val PREFS_NAME = "mdstudio_settings"
        private const val KEY_APPEARANCE = "appearance"
        private const val KEY_RECURSIVE = "recursive_scan"
        private const val KEY_ENGINE = "metadata_engine"
        private const val KEY_BACKUP = "backup_before_write"
        private const val KEY_EXPLORER_VIEW = "explorer_view"
        private const val KEY_RECENTS = "recent_folders"
    }
}

/**
 * Pure recent-folder list arithmetic (androidui/flow.py remember_folder):
 * move the opened folder to the front, drop duplicates, cap at six.
 */
fun rememberFolder(
    recent: List<FolderLocation>,
    location: FolderLocation,
    limit: Int = 6,
    accessible: (FolderLocation) -> Boolean = { true },
): List<FolderLocation> {
    fun identity(loc: FolderLocation): String {
        val crumbs = loc.crumbs.joinToString("/") { it.docId }
        val base = "${loc.kind}|${loc.path}|$crumbs"
        return if (loc.kind == STORAGE_KIND_DIRECT) base.lowercase() else base
    }
    val target = identity(location)
    val kept = recent.filter { identity(it) != target && accessible(it) }
    return (listOf(location) + kept).take(limit)
}
