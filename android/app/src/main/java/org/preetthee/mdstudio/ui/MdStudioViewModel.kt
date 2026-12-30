package org.preetthee.mdstudio.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import io.sentry.Sentry
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import org.preetthee.mdstudio.core.BatchEvent
import org.preetthee.mdstudio.core.BatchJob
import org.preetthee.mdstudio.core.BatchProcessor
import org.preetthee.mdstudio.core.BatchSummary
import org.preetthee.mdstudio.core.FILE_CREATE_SOURCE
import org.preetthee.mdstudio.core.FILE_MODIFY_SOURCE
import org.preetthee.mdstudio.core.FilterMode
import org.preetthee.mdstudio.core.RowData
import org.preetthee.mdstudio.core.TIMESTAMP_FIELDS
import org.preetthee.mdstudio.core.bestEmbeddedDate
import org.preetthee.mdstudio.core.compareTimestamps
import org.preetthee.mdstudio.core.filterRows
import org.preetthee.mdstudio.core.getTimestampFields
import org.preetthee.mdstudio.core.mismatchFlag
import org.preetthee.mdstudio.data.AppSettings
import org.preetthee.mdstudio.data.HistoryJobRecord
import org.preetthee.mdstudio.data.HistoryStore
import org.preetthee.mdstudio.data.SettingsStore
import org.preetthee.mdstudio.data.rememberFolder
import org.preetthee.mdstudio.storage.BackupPair
import org.preetthee.mdstudio.storage.FileStore
import org.preetthee.mdstudio.storage.FolderEntry
import org.preetthee.mdstudio.storage.FolderLocation
import org.preetthee.mdstudio.storage.STORAGE_KIND_DIRECT
import org.preetthee.mdstudio.storage.STORAGE_KIND_SAF
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean

enum class AppScreen { ACCESS, PICKER, FILES, SETTINGS, HISTORY }

data class AccessState(
    val allFilesGranted: Boolean = false,
    val safGranted: Boolean = false,
    val legacyPermissionsRequired: Boolean = false,
)

data class PickerState(
    val location: FolderLocation? = null,
    val quickAccess: List<FolderEntry> = emptyList(),
    val recents: List<FolderEntry> = emptyList(),
    val subfolders: List<FolderEntry> = emptyList(),
    val loading: Boolean = false,
    val canGoUp: Boolean = false,
)

data class FilesState(
    val location: FolderLocation? = null,
    val rows: List<RowData> = emptyList(),
    val selected: Set<String> = emptySet(),
    val query: String = "",
    val filter: FilterMode = FilterMode.ALL,
    val recursive: Boolean = false,
    val sourceTag: String = FILE_MODIFY_SOURCE,
    val backup: Boolean = true,
    val scanning: Boolean = false,
    val statusText: String = "",
    val progressVisible: Boolean = false,
    val progressDone: Int = 0,
    val progressTotal: Int = 0,
    val batchRunning: Boolean = false,
    val restoring: Boolean = false,
) {
    val busy: Boolean get() = batchRunning || restoring
    val visibleRows: List<RowData> get() = filterRows(rows, query, filter)
    val selectedCount: Int get() = rows.count { it.info.id in selected }
    val mismatchCount: Int get() = rows.count { it.mismatch == true }
    val fixLabel: String get() = if (rows.isEmpty()) "Fix timestamps" else "Fix ($selectedCount)"
    val canFix: Boolean get() = rows.isNotEmpty() && selectedCount > 0 && !busy && !scanning
    val progressFraction: Float
        get() = if (progressTotal <= 0) 0f else (progressDone.toFloat() / progressTotal).coerceIn(0f, 1f)
}

data class RestorePrompt(val pairs: List<BackupPair>, val sampleName: String) {
    val message: String get() = "${pairs.size} backup file(s) found (e.g. $sampleName.bak)."
}

data class UiState(
    val screen: AppScreen = AppScreen.ACCESS,
    val returnScreen: AppScreen = AppScreen.PICKER,
    val historyReturn: AppScreen = AppScreen.PICKER,
    val settings: AppSettings = AppSettings(),
    val access: AccessState = AccessState(),
    val picker: PickerState = PickerState(),
    val files: FilesState = FilesState(),
    val history: List<HistoryJobRecord> = emptyList(),
    val detailRow: RowData? = null,
    val restorePrompt: RestorePrompt? = null,
    val deletePrompt: List<BackupPair>? = null,
    val clearHistoryPrompt: Boolean = false,
    val toast: String? = null,
)

/**
 * Single source of truth for the Compose UI. Every disk/SAF operation runs on
 * Dispatchers.IO; batch events (which arrive on the worker thread) update the
 * thread-safe StateFlow directly, and all screen transitions happen on Main.
 */
class MdStudioViewModel(app: Application) : AndroidViewModel(app) {
    private val store = FileStore(app)
    private val settingsStore = SettingsStore(app)
    private val historyStore = HistoryStore(app)

    private val _state = MutableStateFlow(UiState())
    val state: StateFlow<UiState> = _state.asStateFlow()

    private var loadGeneration = 0
    private var pickerGeneration = 0
    private var batchCancel: AtomicBoolean? = null
    private val saveMutex = Mutex()

    init {
        val settings = try {
            settingsStore.load()
        } catch (e: Exception) {
            Sentry.captureException(e)
            AppSettings()
        }
        _state.update {
            it.copy(
                settings = settings,
                files = it.files.copy(
                    recursive = settings.recursiveScan,
                    backup = settings.backupBeforeWrite,
                ),
            )
        }
        refreshAccess()
        loadHistory()
    }

    // --- helpers -------------------------------------------------------------

    private fun persistSettings() {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                saveMutex.withLock {
                    // Always write the latest in-memory settings so queued saves
                    // cannot clobber a newer value.
                    settingsStore.save(_state.value.settings)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Sentry.captureException(e)
            }
        }
    }

    private fun isLocationUsable(location: FolderLocation, allFilesGranted: Boolean): Boolean {
        return if (location.kind == STORAGE_KIND_DIRECT) {
            allFilesGranted && store.isAccessible(location)
        } else {
            store.isAccessible(location)
        }
    }

    private fun resolveStartLocation(allFilesGranted: Boolean): FolderLocation? {
        val recents = _state.value.settings.recentFolders
        val saf = recents.firstOrNull {
            it.kind == STORAGE_KIND_SAF && store.isAccessible(it)
        }
        if (saf != null) return saf
        if (allFilesGranted) return store.directRoot()
        return null
    }

    fun showToast(message: String) {
        _state.update { it.copy(toast = message) }
    }

    fun dismissToast() {
        _state.update { it.copy(toast = null) }
    }

    // --- access gate ---------------------------------------------------------

    private data class AccessProbe(
        val allFiles: Boolean,
        val legacy: Boolean,
        val saf: Boolean,
        val start: FolderLocation?,
        val locationUsable: Boolean,
    )

    fun refreshAccess() {
        viewModelScope.launch {
            val probe = try {
                withContext(Dispatchers.IO) {
                    val allFiles = store.hasAllFilesAccess()
                    val legacy = store.needsLegacyStoragePermissions()
                    val snapshot = _state.value
                    val saf = snapshot.settings.recentFolders.any {
                        it.kind == STORAGE_KIND_SAF && store.isAccessible(it)
                    }
                    val start = resolveStartLocation(allFiles)
                    val location = when (snapshot.screen) {
                        AppScreen.PICKER -> snapshot.picker.location
                        AppScreen.FILES -> snapshot.files.location
                        else -> null
                    }
                    val usable = when (snapshot.screen) {
                        AppScreen.PICKER, AppScreen.FILES ->
                            location != null && isLocationUsable(location, allFiles)
                        else -> true
                    }
                    AccessProbe(allFiles, legacy, saf, start, usable)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Sentry.captureException(e)
                // Fall back to the access screen rather than crashing.
                AccessProbe(false, false, false, null, false)
            }
            _state.update { s ->
                s.copy(
                    access = s.access.copy(
                        allFilesGranted = probe.allFiles,
                        legacyPermissionsRequired = probe.legacy,
                        safGranted = probe.saf,
                    ),
                )
            }
            val current = _state.value
            if (current.screen == AppScreen.ACCESS) {
                if (probe.start != null) navigatePicker(probe.start)
                return@launch
            }
            if (current.screen == AppScreen.PICKER || current.screen == AppScreen.FILES) {
                if (!probe.locationUsable && !current.files.busy) {
                    if (probe.start != null) {
                        navigatePicker(probe.start)
                    } else {
                        _state.update {
                            it.copy(
                                screen = AppScreen.ACCESS,
                                picker = PickerState(),
                                detailRow = null,
                                restorePrompt = null,
                                deletePrompt = null,
                            )
                        }
                    }
                }
            }
        }
    }

    /** Called when the system folder picker returns a tree URI. */
    fun onTreePicked(uri: Uri?) {
        if (uri == null) return
        viewModelScope.launch {
            val result = try {
                withContext(Dispatchers.IO) {
                    val treePath = store.adoptTreeUri(uri) ?: return@withContext null
                    val root = store.treeRoot(treePath) ?: return@withContext null
                    val current = _state.value.settings
                    val allFiles = _state.value.access.allFilesGranted
                    val recents = rememberFolder(
                        current.recentFolders,
                        root,
                        accessible = { isLocationUsable(it, allFiles) },
                    )
                    val updated = current.copy(recentFolders = recents)
                    settingsStore.save(updated)
                    updated to root
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Sentry.captureException(e)
                null
            }
            if (result == null) {
                showToast("Couldn't get access to that folder. Try another one.")
                return@launch
            }
            val (settings, root) = result
            _state.update {
                it.copy(settings = settings, access = it.access.copy(safGranted = true))
            }
            navigatePicker(root)
            refreshAccess()
        }
    }

    // --- picker --------------------------------------------------------------

    fun navigatePicker(location: FolderLocation) {
        val generation = ++pickerGeneration
        _state.update { s ->
            s.copy(
                screen = AppScreen.PICKER,
                picker = s.picker.copy(
                    location = location,
                    quickAccess = emptyList(),
                    subfolders = emptyList(),
                    canGoUp = false,
                    loading = true,
                ),
            )
        }
        viewModelScope.launch {
            val data = try {
                withContext(Dispatchers.IO) {
                    val subs = store.listSubfolders(location)
                    val quick = store.quickAccess(subs)
                    val canGoUp = store.goUp(location) != null
                    val snapshot = _state.value
                    val recents = snapshot.settings.recentFolders
                        .filter { isLocationUsable(it, snapshot.access.allFilesGranted) }
                        .map { loc -> FolderEntry(recentName(loc), loc) }
                    PickerData(subs, quick, recents, canGoUp)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Sentry.captureException(e)
                PickerData(emptyList(), emptyList(), emptyList(), false)
            }
            if (generation != pickerGeneration) return@launch
            _state.update { s ->
                s.copy(
                    picker = s.picker.copy(
                        location = location,
                        quickAccess = data.quick,
                        recents = data.recents,
                        subfolders = data.subfolders,
                        loading = false,
                        canGoUp = data.canGoUp,
                    ),
                )
            }
        }
    }

    private data class PickerData(
        val subfolders: List<FolderEntry>,
        val quick: List<FolderEntry>,
        val recents: List<FolderEntry>,
        val canGoUp: Boolean,
    )

    private fun recentName(loc: FolderLocation): String {
        return if (loc.kind == STORAGE_KIND_SAF) {
            loc.crumbs.lastOrNull()?.name?.takeIf { it.isNotBlank() } ?: loc.displayPath
        } else {
            val name = File(loc.path).name
            name.ifEmpty { loc.path }
        }
    }

    fun pickerGoUp() {
        val location = _state.value.picker.location ?: return
        val parent = store.goUp(location) ?: return
        navigatePicker(parent)
    }

    fun pickerOpenCurrent() {
        val location = _state.value.picker.location ?: return
        openFolder(location)
    }

    fun browseDeviceRoot() {
        viewModelScope.launch {
            val root = withContext(Dispatchers.IO) {
                if (store.hasAllFilesAccess()) store.directRoot() else null
            }
            if (root == null) {
                showToast("All-files access is needed to browse the device root.")
                return@launch
            }
            navigatePicker(root)
        }
    }

    fun openFolder(location: FolderLocation) {
        viewModelScope.launch {
            val updated = try {
                withContext(Dispatchers.IO) {
                    val current = _state.value.settings
                    val allFiles = _state.value.access.allFilesGranted
                    val recents = rememberFolder(
                        current.recentFolders,
                        location,
                        accessible = { isLocationUsable(it, allFiles) },
                    )
                    val settings = current.copy(recentFolders = recents)
                    settingsStore.save(settings)
                    settings
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Sentry.captureException(e)
                _state.value.settings
            }
            _state.update { s ->
                s.copy(
                    settings = updated,
                    screen = AppScreen.FILES,
                    detailRow = null,
                    restorePrompt = null,
                    deletePrompt = null,
                    files = s.files.copy(
                        query = "",
                        filter = FilterMode.ALL,
                        recursive = updated.recursiveScan,
                        backup = updated.backupBeforeWrite,
                        sourceTag = FILE_MODIFY_SOURCE,
                    ),
                )
            }
            startLoadFiles(location, updated.recursiveScan)
        }
    }

    // --- files + metadata rows ----------------------------------------------

    private fun statusLine(rows: List<RowData>, visibleCount: Int): String {
        if (rows.isEmpty()) return "No media files found."
        val mismatches = rows.count { it.mismatch == true }
        return if (visibleCount == rows.size) {
            "${rows.size} file(s) \u2014 $mismatches mismatched"
        } else {
            "Showing $visibleCount of ${rows.size} \u2014 $mismatches mismatched"
        }
    }

    private fun refreshStatus(files: FilesState): FilesState {
        if (files.scanning || files.busy) return files
        val visible = filterRows(files.rows, files.query, files.filter).size
        return files.copy(statusText = statusLine(files.rows, visible))
    }

    private fun buildRows(location: FolderLocation, recursive: Boolean): List<RowData> {
        val infos = store.scan(location, recursive)
        val rows = ArrayList<RowData>(infos.size)
        var index = 0
        while (index < infos.size) {
            val chunk = infos.subList(index, minOf(index + READ_CHUNK, infos.size))
            val metas = chunk.map { info -> store.readMetadata(info) }
            for (i in chunk.indices) {
                val info = chunk[i]
                val timestamps = getTimestampFields(metas[i])
                val embedded = bestEmbeddedDate(timestamps)
                val comparison = compareTimestamps(info.modifiedMs, timestamps)
                rows.add(
                    RowData(
                        info = info,
                        embeddedDate = embedded,
                        mismatch = mismatchFlag(comparison),
                        fields = timestamps,
                        comparison = comparison,
                    ),
                )
            }
            index += READ_CHUNK
        }
        return rows
    }

    private fun startLoadFiles(location: FolderLocation, recursive: Boolean) {
        val generation = ++loadGeneration
        _state.update { s ->
            s.copy(
                files = s.files.copy(
                    location = location,
                    rows = emptyList(),
                    selected = emptySet(),
                    recursive = recursive,
                    scanning = true,
                    statusText = "Scanning\u2026",
                    progressVisible = false,
                    progressDone = 0,
                    progressTotal = 0,
                    batchRunning = false,
                    restoring = false,
                ),
            )
        }
        viewModelScope.launch {
            val rows = try {
                withContext(Dispatchers.IO) { buildRows(location, recursive) }
            } catch (e: Exception) {
                Sentry.captureException(e)
                withContext(Dispatchers.Main) {
                    if (generation == loadGeneration) {
                        _state.update { s ->
                            s.copy(
                                files = s.files.copy(
                                    scanning = false,
                                    rows = emptyList(),
                                    selected = emptySet(),
                                    statusText = "No media files found.",
                                ),
                            )
                        }
                    }
                }
                return@launch
            }
            if (generation != loadGeneration) return@launch
            _state.update { s ->
                val selected = rows.map { it.info.id }.toSet()
                val visible = filterRows(rows, s.files.query, s.files.filter).size
                s.copy(
                    files = s.files.copy(
                        rows = rows,
                        selected = selected,
                        scanning = false,
                        statusText = statusLine(rows, visible),
                    ),
                )
            }
        }
    }

    fun filesBack() {
        _state.update { it.copy(screen = AppScreen.PICKER) }
    }

    fun setQuery(query: String) {
        _state.update { s -> s.copy(files = refreshStatus(s.files.copy(query = query))) }
    }

    fun setFilter(filter: FilterMode) {
        _state.update { s -> s.copy(files = refreshStatus(s.files.copy(filter = filter))) }
    }

    fun setRecursive(enabled: Boolean) {
        val s = _state.value
        if (s.files.busy) return
        val updatedSettings = s.settings.copy(recursiveScan = enabled)
        _state.update {
            it.copy(
                settings = updatedSettings,
                files = refreshStatus(it.files.copy(recursive = enabled)),
            )
        }
        persistSettings()
        val location = s.files.location ?: return
        startLoadFiles(location, enabled)
    }

    fun setSourceCreateDate(create: Boolean) {
        _state.update { s ->
            s.copy(
                files = s.files.copy(
                    sourceTag = if (create) FILE_CREATE_SOURCE else FILE_MODIFY_SOURCE,
                ),
            )
        }
    }

    fun setBackup(enabled: Boolean) {
        _state.update { s -> s.copy(files = s.files.copy(backup = enabled)) }
    }

    fun toggleSelection(id: String) {
        _state.update { s ->
            val current = s.files.selected
            val next = if (id in current) current - id else current + id
            s.copy(files = s.files.copy(selected = next))
        }
    }

    fun selectAll() {
        _state.update { s ->
            val visible = filterRows(s.files.rows, s.files.query, s.files.filter)
            s.copy(files = s.files.copy(selected = visible.map { it.info.id }.toSet()))
        }
    }

    fun selectMismatches() {
        _state.update { s ->
            val visible = filterRows(s.files.rows, s.files.query, s.files.filter)
            s.copy(
                files = s.files.copy(
                    selected = visible.filter { it.mismatch == true }.map { it.info.id }.toSet(),
                ),
            )
        }
    }

    fun clearSelection() {
        _state.update { s -> s.copy(files = s.files.copy(selected = emptySet())) }
    }

    fun openDetail(row: RowData) {
        _state.update { it.copy(detailRow = row) }
    }

    fun closeDetail() {
        _state.update { it.copy(detailRow = null) }
    }

    // --- batch processing ----------------------------------------------------

    fun fixSelected() {
        val current = _state.value
        val files = current.files
        if (files.busy || files.scanning) return
        val selectedInfos = files.rows.filter { it.info.id in files.selected }.map { it.info }
        if (selectedInfos.isEmpty()) return

        val job = BatchJob(
            files = selectedInfos,
            sourceTag = files.sourceTag,
            destinations = TIMESTAMP_FIELDS.toList(),
        )
        val cancelFlag = AtomicBoolean(false)
        batchCancel = cancelFlag
        val processor = BatchProcessor(
            provider = store,
            job = job,
            backup = files.backup,
            verify = true,
            cancelFlag = cancelFlag,
            onEvent = { event -> handleBatchEvent(event) },
        )
        _state.update { s ->
            s.copy(
                detailRow = null,
                files = s.files.copy(
                    batchRunning = true,
                    progressVisible = true,
                    progressDone = 0,
                    progressTotal = maxOf(1, selectedInfos.size),
                    statusText = "Starting\u2026",
                ),
            )
        }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                processor.run()
            } catch (e: Exception) {
                Sentry.captureException(e)
                withContext(Dispatchers.Main) {
                    batchCancel = null
                    _state.update { s ->
                        s.copy(
                            files = s.files.copy(
                                batchRunning = false,
                                progressVisible = false,
                                statusText = "Batch failed: ${e.message ?: "unexpected error"}",
                            ),
                        )
                    }
                }
            }
        }
    }

    private fun handleBatchEvent(event: BatchEvent) {
        when (event) {
            is BatchEvent.Start -> _state.update { s ->
                s.copy(
                    files = s.files.copy(
                        progressVisible = true,
                        progressTotal = maxOf(1, event.total),
                        progressDone = 0,
                        statusText = "Processing 0/${event.total}\u2026",
                    ),
                )
            }
            is BatchEvent.Current -> _state.update { s ->
                s.copy(
                    files = s.files.copy(
                        statusText = "Processing ${event.index + 1}: ${event.name}",
                    ),
                )
            }
            is BatchEvent.FileEvent -> _state.update { s ->
                s.copy(
                    files = s.files.copy(
                        progressDone = event.index + 1,
                        statusText = "${event.result.name}: ${event.result.status} \u2014 ${event.result.message}",
                    ),
                )
            }
            is BatchEvent.Finished -> onBatchFinished(event.summary)
        }
    }

    private fun onBatchFinished(summary: BatchSummary) {
        batchCancel = null
        val completed = summary.counts["completed"] ?: 0
        val skipped = summary.counts["skipped"] ?: 0
        val failed = summary.counts["failed"] ?: 0
        val word = if (summary.cancelled) "cancelled" else "finished"
        val doneText = "$word: $completed fixed, $skipped skipped, $failed failed (${summary.elapsed}s)"

        val snapshot = _state.value.files
        val rescanPaths = snapshot.rows
            .filter { it.info.id in snapshot.selected && it.info.storageKind == STORAGE_KIND_DIRECT }
            .map { it.info.id }
        val location = snapshot.location
        val recursive = snapshot.recursive

        _state.update { s ->
            s.copy(
                files = s.files.copy(
                    batchRunning = false,
                    progressVisible = false,
                    statusText = doneText,
                ),
            )
        }
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                try {
                    historyStore.recordSummary(summary)
                } catch (e: Exception) {
                    Sentry.captureException(e)
                }
                store.mediaRescanDirect(rescanPaths)
            }
            loadHistory()
            if (location != null) {
                startLoadFiles(location, recursive)
            }
        }
    }

    fun cancelBatch() {
        batchCancel?.set(true)
        _state.update { s ->
            if (!s.files.batchRunning) s
            else s.copy(files = s.files.copy(statusText = "Cancelling after current file\u2026"))
        }
    }

    // --- restore backups -----------------------------------------------------

    fun requestRestore() {
        val files = _state.value.files
        if (files.busy) return
        val location = files.location ?: return
        val recursive = files.recursive
        viewModelScope.launch {
            val pairs = withContext(Dispatchers.IO) { store.findBackups(location, recursive) }
            if (pairs.isEmpty()) {
                _state.update { s ->
                    s.copy(files = s.files.copy(statusText = "No backups found in this folder."))
                }
            } else {
                val prompt = RestorePrompt(pairs, pairs.first().originalName)
                _state.update { it.copy(restorePrompt = prompt) }
            }
        }
    }

    fun dismissRestorePrompt() {
        _state.update { it.copy(restorePrompt = null) }
    }

    fun confirmRestore() {
        val prompt = _state.value.restorePrompt ?: return
        val pairs = prompt.pairs
        _state.update { s ->
            s.copy(
                restorePrompt = null,
                files = s.files.copy(
                    restoring = true,
                    statusText = "Restoring ${pairs.size} backup(s)\u2026",
                ),
            )
        }
        viewModelScope.launch {
            val result = withContext(Dispatchers.IO) {
                val outcome = store.restoreBackups(pairs)
                try {
                    historyStore.recordRestore(
                        total = pairs.size,
                        restored = outcome.restored,
                        recreated = outcome.recreated,
                        failed = outcome.failed,
                    )
                } catch (e: Exception) {
                    Sentry.captureException(e)
                }
                outcome
            }
            val status = "Restored ${result.restored}, recreated ${result.recreated}, failed ${result.failed}"
            _state.update { s ->
                s.copy(
                    files = s.files.copy(restoring = false, statusText = status),
                    deletePrompt = if (result.failed == 0) pairs else null,
                )
            }
            loadHistory()
        }
    }

    private fun rescanOriginalPaths(pairs: List<BackupPair>): List<String> =
        pairs.filter { it.storageKind == STORAGE_KIND_DIRECT && it.originalId.isNotEmpty() }
            .map { it.originalId }

    fun keepBackups() {
        val pairs = _state.value.deletePrompt ?: return
        _state.update { it.copy(deletePrompt = null) }
        val paths = rescanOriginalPaths(pairs)
        viewModelScope.launch {
            withContext(Dispatchers.IO) { store.mediaRescanDirect(paths) }
            val files = _state.value.files
            val location = files.location ?: return@launch
            startLoadFiles(location, files.recursive)
        }
    }

    fun deleteBackups() {
        val pairs = _state.value.deletePrompt ?: return
        _state.update { it.copy(deletePrompt = null) }
        val paths = rescanOriginalPaths(pairs)
        viewModelScope.launch {
            val removed = withContext(Dispatchers.IO) {
                val count = store.deleteBackups(pairs)
                store.mediaRescanDirect(paths)
                count
            }
            val files = _state.value.files
            val location = files.location ?: return@launch
            _state.update { it.copy(files = it.files.copy(statusText = "Deleted $removed backup file(s).")) }
            startLoadFiles(location, files.recursive)
        }
    }

    // --- settings + history navigation --------------------------------------

    fun openSettings() {
        _state.update { s ->
            if (s.screen == AppScreen.SETTINGS) s
            else s.copy(
                returnScreen = if (s.screen == AppScreen.ACCESS) AppScreen.PICKER else s.screen,
                screen = AppScreen.SETTINGS,
            )
        }
    }

    fun backFromSettings() {
        _state.update { s ->
            val target = s.returnScreen.takeIf {
                it == AppScreen.PICKER || it == AppScreen.FILES ||
                    it == AppScreen.HISTORY || it == AppScreen.ACCESS
            } ?: AppScreen.PICKER
            s.copy(screen = if (target == AppScreen.ACCESS) AppScreen.PICKER else target)
        }
    }

    fun openHistory() {
        _state.update { s ->
            val ret = if (s.screen == AppScreen.HISTORY) {
                s.historyReturn
            } else {
                s.screen.takeIf { it == AppScreen.PICKER || it == AppScreen.FILES || it == AppScreen.SETTINGS }
                    ?: AppScreen.PICKER
            }
            s.copy(historyReturn = ret, screen = AppScreen.HISTORY)
        }
        loadHistory()
    }

    fun backFromHistory() {
        _state.update { s ->
            val target = s.historyReturn.takeIf {
                it == AppScreen.PICKER || it == AppScreen.FILES || it == AppScreen.SETTINGS
            } ?: AppScreen.PICKER
            s.copy(screen = target)
        }
    }

    fun refreshHistory() {
        loadHistory()
    }

    private fun loadHistory() {
        viewModelScope.launch {
            val jobs = withContext(Dispatchers.IO) {
                try {
                    historyStore.getProcessingHistory()
                } catch (_: Exception) {
                    emptyList()
                }
            }
            _state.update { it.copy(history = jobs) }
        }
    }

    fun requestClearHistory() {
        if (_state.value.history.isEmpty()) return
        _state.update { it.copy(clearHistoryPrompt = true) }
    }

    fun dismissClearHistory() {
        _state.update { it.copy(clearHistoryPrompt = false) }
    }

    fun confirmClearHistory() {
        _state.update { it.copy(clearHistoryPrompt = false, history = emptyList()) }
        viewModelScope.launch {
            withContext(Dispatchers.IO) {
                try {
                    historyStore.clearHistory()
                } catch (e: Exception) {
                    Sentry.captureException(e)
                }
            }
            loadHistory()
        }
    }

    fun toggleAppearance() {
        val updated = _state.value.settings.let {
            it.copy(appearance = if (it.appearance == "dark") "light" else "dark")
        }
        _state.update { it.copy(settings = updated) }
        persistSettings()
    }

    fun setRecursiveDefault(enabled: Boolean) {
        _state.update { it.copy(settings = it.settings.copy(recursiveScan = enabled)) }
        persistSettings()
    }

    fun setBackupDefault(enabled: Boolean) {
        _state.update { it.copy(settings = it.settings.copy(backupBeforeWrite = enabled)) }
        persistSettings()
    }

    // --- hardware back -------------------------------------------------------

    /** Returns true when the back press was consumed by in-app navigation. */
    fun handleSystemBack(): Boolean {
        val snapshot = _state.value
        if (snapshot.detailRow != null) {
            closeDetail()
            return true
        }
        if (snapshot.restorePrompt != null) {
            dismissRestorePrompt()
            return true
        }
        if (snapshot.deletePrompt != null) {
            keepBackups()
            return true
        }
        if (snapshot.clearHistoryPrompt) {
            dismissClearHistory()
            return true
        }
        return when (snapshot.screen) {
            AppScreen.FILES, AppScreen.SETTINGS -> {
                _state.update { it.copy(screen = AppScreen.PICKER) }
                true
            }
            AppScreen.HISTORY -> {
                backFromHistory()
                true
            }
            else -> false
        }
    }

    companion object {
        private const val READ_CHUNK = 25
    }
}
