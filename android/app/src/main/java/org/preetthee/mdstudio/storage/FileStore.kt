package org.preetthee.mdstudio.storage

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.DocumentsContract
import android.system.Os
import android.webkit.MimeTypeMap
import androidx.core.content.ContextCompat
import org.preetthee.mdstudio.core.FileAccessProvider
import org.preetthee.mdstudio.core.FileInfo
import org.preetthee.mdstudio.core.QUICK_FOLDER_NAMES
import org.preetthee.mdstudio.core.SUPPORTED_EXTENSIONS
import org.preetthee.mdstudio.core.extensionOf
import org.preetthee.mdstudio.core.kindForExtension
import org.preetthee.mdstudio.engine.FileRandomAccess
import org.preetthee.mdstudio.engine.MetadataEngine
import org.preetthee.mdstudio.engine.RandomAccess
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.util.Locale

/**
 * Storage backend for both access modes:
 *
 *  - SAF (primary): a persisted tree URI from the system folder picker; all
 *    reads and writes go through the ContentResolver and the file descriptor
 *    given to us by the provider (never a guessed raw path).
 *  - Direct (optional All-files access): plain java.io.File paths under
 *    shared storage, which additionally allows restoring the filesystem
 *    mtime after writes (`-P`) and fast MediaStore rescans.
 *
 * Every method here is blocking and meant to run on a background dispatcher.
 */
class FileStore(private val context: Context) : FileAccessProvider {

    private val resolver = context.contentResolver

    // --- access checks -------------------------------------------------------

    fun hasAllFilesAccess(): Boolean {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            try {
                Environment.isExternalStorageManager()
            } catch (_: Exception) {
                false
            }
        } else {
            val write = ContextCompat.checkSelfPermission(
                context, Manifest.permission.WRITE_EXTERNAL_STORAGE,
            ) == PackageManager.PERMISSION_GRANTED
            val read = ContextCompat.checkSelfPermission(
                context, Manifest.permission.READ_EXTERNAL_STORAGE,
            ) == PackageManager.PERMISSION_GRANTED
            write && read
        }
    }

    /** Android 10 and older need runtime storage permissions for direct mode. */
    fun needsLegacyStoragePermissions(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.R && !hasAllFilesAccess()

    fun allFilesSettingsIntent(): Intent {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Intent(
                android.provider.Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                Uri.parse("package:${context.packageName}"),
            )
        } else {
            Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
                .setData(Uri.parse("package:${context.packageName}"))
        }
    }

    fun directRoot(): FolderLocation? {
        val root = try {
            Environment.getExternalStorageDirectory()
        } catch (_: Exception) {
            null
        } ?: return null
        if (!root.isDirectory) return null
        return FolderLocation(STORAGE_KIND_DIRECT, root.absolutePath, root.absolutePath)
    }

    // --- SAF tree helpers ----------------------------------------------------

    private fun parseTreeUri(treePath: String): Uri? =
        try {
            Uri.parse(treePath)
        } catch (_: Exception) {
            null
        }

    private fun normalizedTreeUri(uri: Uri): Uri? {
        return try {
            val treeDocId = DocumentsContract.getTreeDocumentId(uri)
            DocumentsContract.buildTreeDocumentUri(uri.authority, treeDocId)
        } catch (_: Exception) {
            null
        }
    }

    private fun hasPersistedTreePermission(treeUri: Uri): Boolean {
        return try {
            resolver.persistedUriPermissions.any { perm ->
                perm.isReadPermission && perm.isWritePermission &&
                    perm.uri.toString() == treeUri.toString()
            }
        } catch (_: Exception) {
            false
        }
    }

    /**
     * Persist read/write access for a tree URI returned by
     * ACTION_OPEN_DOCUMENT_TREE. Returns the normalized tree URI as a string
     * when the grant is usable, or null when the provider refused it.
     */
    fun adoptTreeUri(uri: Uri): String? {
        val treeUri = normalizedTreeUri(uri) ?: return null
        try {
            resolver.takePersistableUriPermission(
                treeUri,
                Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
            )
        } catch (_: SecurityException) {
            // Some providers only offer read; try read-only so at least
            // browsing still works. Writes will report their own error.
            try {
                resolver.takePersistableUriPermission(
                    treeUri, Intent.FLAG_GRANT_READ_URI_PERMISSION,
                )
            } catch (_: SecurityException) {
                return null
            }
        } catch (_: Exception) {
            return null
        }
        return treeUri.toString()
    }

    fun treeRoot(treePath: String): FolderLocation? {
        val parsed = parseTreeUri(treePath) ?: return null
        val treeUri = normalizedTreeUri(parsed) ?: return null
        val treeDocId = try {
            DocumentsContract.getTreeDocumentId(treeUri)
        } catch (_: Exception) {
            return null
        }
        val rootName = queryDisplayName(treeUri, treeDocId) ?: displayPathForDocId(treeDocId)
        val crumbs = listOf(FolderCrumb(treeDocId, rootName))
        return FolderLocation(
            kind = STORAGE_KIND_SAF,
            path = treeUri.toString(),
            displayPath = displayPathForDocId(treeDocId),
            crumbs = crumbs,
        )
    }

    fun isAccessible(location: FolderLocation): Boolean {
        return when (location.kind) {
            STORAGE_KIND_DIRECT -> try {
                File(location.path).isDirectory
            } catch (_: Exception) {
                false
            }
            STORAGE_KIND_SAF -> {
                val treeUri = parseTreeUri(location.path) ?: return false
                val tree = normalizedTreeUri(treeUri) ?: return false
                val docId = location.crumbs.lastOrNull()?.docId ?: return false
                queryDisplayName(tree, docId) != null
            }
            else -> false
        }
    }

    private fun treeUriOf(location: FolderLocation): Uri? =
        normalizedTreeUri(parseTreeUri(location.path) ?: return null)

    private fun currentDocId(location: FolderLocation): String? {
        val fromCrumb = location.crumbs.lastOrNull()?.docId
        if (fromCrumb != null) return fromCrumb
        val treeUri = treeUriOf(location) ?: return null
        return try {
            DocumentsContract.getTreeDocumentId(treeUri)
        } catch (_: Exception) {
            null
        }
    }

    private fun docUri(treeUri: Uri, docId: String): Uri =
        DocumentsContract.buildDocumentUriUsingTree(treeUri, docId)

    private fun childrenUri(treeUri: Uri, docId: String): Uri =
        DocumentsContract.buildChildDocumentsUriUsingTree(treeUri, docId)

    /** Translate common SAF document IDs into familiar storage paths. */
    fun displayPathForDocId(docId: String): String {
        val raw = docId.removePrefix("raw:")
        val colon = raw.indexOf(':')
        if (colon <= 0) return docId
        val volume = raw.substring(0, colon)
        val rest = raw.substring(colon + 1).trimStart('/')
        val suffix = if (rest.isEmpty()) "" else "/$rest"
        return when {
            volume.equals("primary", ignoreCase = true) -> "/storage/emulated/0$suffix"
            Regex("^[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}$").matches(volume) -> "/storage/$volume$suffix"
            else -> docId
        }
    }

    private fun queryDisplayName(treeUri: Uri, docId: String): String? {
        return try {
            resolver.query(
                docUri(treeUri, docId),
                arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME),
                null, null, null,
            )?.use { c ->
                if (c.moveToFirst() && !c.isNull(0)) c.getString(0) else null
            }
        } catch (_: Exception) {
            null
        }
    }

    private class DocRow(
        val docId: String,
        val name: String,
        val mime: String,
        val size: Long,
        val modified: Long,
    )

    private fun queryChildren(uri: Uri): List<DocRow> {
        val out = ArrayList<DocRow>()
        val projection = arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_SIZE,
            DocumentsContract.Document.COLUMN_LAST_MODIFIED,
        )
        try {
            resolver.query(uri, projection, null, null, null)?.use { c ->
                val iId = c.getColumnIndex(DocumentsContract.Document.COLUMN_DOCUMENT_ID)
                val iName = c.getColumnIndex(DocumentsContract.Document.COLUMN_DISPLAY_NAME)
                val iMime = c.getColumnIndex(DocumentsContract.Document.COLUMN_MIME_TYPE)
                val iSize = c.getColumnIndex(DocumentsContract.Document.COLUMN_SIZE)
                val iMod = c.getColumnIndex(DocumentsContract.Document.COLUMN_LAST_MODIFIED)
                if (iId < 0 || iName < 0) return out
                while (c.moveToNext()) {
                    val id = c.getString(iId) ?: continue
                    val name = c.getString(iName) ?: continue
                    val mime = if (iMime >= 0 && !c.isNull(iMime)) c.getString(iMime) ?: "" else ""
                    val size = if (iSize >= 0 && !c.isNull(iSize)) c.getLong(iSize) else -1L
                    val modified = if (iMod >= 0 && !c.isNull(iMod)) c.getLong(iMod) else -1L
                    out.add(DocRow(id, name, mime, size, modified))
                }
            }
        } catch (_: Exception) {
            // Unreadable folder or revoked grant: behave as an empty folder.
        }
        return out
    }

    // --- browsing ------------------------------------------------------------

    fun listSubfolders(location: FolderLocation): List<FolderEntry> {
        return when (location.kind) {
            STORAGE_KIND_DIRECT -> {
                val dir = File(location.path)
                val children = try {
                    dir.listFiles()
                } catch (_: Exception) {
                    null
                } ?: return emptyList()
                children
                    .filter { it.isDirectory }
                    .sortedBy { it.name.lowercase(Locale.ROOT) }
                    .map { child ->
                        val abs = child.absolutePath
                        FolderEntry(child.name, FolderLocation(STORAGE_KIND_DIRECT, abs, abs))
                    }
            }
            STORAGE_KIND_SAF -> {
                val treeUri = treeUriOf(location) ?: return emptyList()
                val docId = currentDocId(location) ?: return emptyList()
                val rows = queryChildren(childrenUri(treeUri, docId))
                rows
                    .filter { it.mime == DocumentsContract.Document.MIME_TYPE_DIR && it.name.isNotEmpty() }
                    .sortedBy { it.name.lowercase(Locale.ROOT) }
                    .map { row ->
                        val crumbs = location.crumbs + FolderCrumb(row.docId, row.name)
                        val child = FolderLocation(
                            kind = STORAGE_KIND_SAF,
                            path = location.path,
                            displayPath = displayPathForDocId(row.docId),
                            crumbs = crumbs,
                        )
                        FolderEntry(row.name, child)
                    }
            }
            else -> emptyList()
        }
    }

    fun goUp(location: FolderLocation): FolderLocation? {
        return when (location.kind) {
            STORAGE_KIND_DIRECT -> {
                val dir = File(location.path)
                val parent = dir.parentFile ?: return null
                if (parent.absolutePath == dir.absolutePath) return null
                FolderLocation(STORAGE_KIND_DIRECT, parent.absolutePath, parent.absolutePath)
            }
            STORAGE_KIND_SAF -> {
                if (location.crumbs.size <= 1) return null
                val crumbs = location.crumbs.dropLast(1)
                val top = crumbs.last()
                FolderLocation(
                    kind = STORAGE_KIND_SAF,
                    path = location.path,
                    displayPath = displayPathForDocId(top.docId),
                    crumbs = crumbs,
                )
            }
            else -> null
        }
    }

    fun quickAccess(subfolders: List<FolderEntry>): List<FolderEntry> {
        val byName = subfolders.associateBy { it.name }
        return QUICK_FOLDER_NAMES.mapNotNull { byName[it] }
    }

    /** True when the user can reach the standard shared-storage folders. */
    fun canBrowseDeviceRoot(settingsTreePath: String?): Boolean {
        if (!hasAllFilesAccess()) return false
        return settingsTreePath == null || true
    }

    // --- scanning ------------------------------------------------------------

    private fun creationMs(file: File, fallback: Long): Long {
        return try {
            val stat = Os.stat(file.absolutePath)
            val seconds = stat.st_ctime
            if (seconds > 0) seconds * 1000L else fallback
        } catch (_: Exception) {
            fallback
        }
    }

    fun scan(location: FolderLocation, recursive: Boolean): List<FileInfo> {
        val results = ArrayList<FileInfo>()
        when (location.kind) {
            STORAGE_KIND_DIRECT -> scanDirect(location, recursive, results)
            STORAGE_KIND_SAF -> scanSaf(location, recursive, results)
        }
        results.sortBy { it.name.lowercase(Locale.ROOT) }
        return results
    }

    private fun scanDirect(location: FolderLocation, recursive: Boolean, results: MutableList<FileInfo>) {
        val root = File(location.path)
        if (!root.isDirectory) return
        val pending = ArrayDeque<File>()
        pending.add(root)
        while (pending.isNotEmpty()) {
            val dir = pending.removeFirst()
            val entries = try {
                dir.listFiles()
            } catch (_: Exception) {
                null
            } ?: continue
            for (entry in entries) {
                try {
                    if (entry.isDirectory) {
                        if (recursive) pending.add(entry)
                        continue
                    }
                    if (!entry.isFile) continue
                    val ext = extensionOf(entry.name)
                    if (ext !in SUPPORTED_EXTENSIONS) continue
                    val modified = entry.lastModified()
                    if (modified < 0L) continue
                    val created = creationMs(entry, modified)
                    results.add(
                        FileInfo(
                            id = entry.absolutePath,
                            name = entry.name,
                            sizeBytes = entry.length(),
                            modifiedMs = modified,
                            createdMs = created,
                            extension = ext,
                            kind = kindForExtension(ext),
                            storageKind = STORAGE_KIND_DIRECT,
                            parentId = entry.parent,
                        ),
                    )
                } catch (_: Exception) {
                    // One unreadable entry is skipped, never fatal.
                }
            }
            if (!recursive) break
        }
    }

    private fun scanSaf(location: FolderLocation, recursive: Boolean, results: MutableList<FileInfo>) {
        val treeUri = treeUriOf(location) ?: return
        val startDocId = currentDocId(location) ?: return
        val pending = ArrayDeque<String>()
        pending.add(startDocId)
        while (pending.isNotEmpty()) {
            val dirDocId = pending.removeFirst()
            val rows = queryChildren(childrenUri(treeUri, dirDocId))
            val parentUri = docUri(treeUri, dirDocId).toString()
            for (row in rows) {
                if (row.mime == DocumentsContract.Document.MIME_TYPE_DIR) {
                    if (recursive) pending.add(row.docId)
                    continue
                }
                val ext = extensionOf(row.name)
                if (ext !in SUPPORTED_EXTENSIONS) continue
                if (row.name.endsWith(".bak", ignoreCase = true)) continue
                val modified = if (row.modified >= 0L) row.modified else 0L
                results.add(
                    FileInfo(
                        id = docUri(treeUri, row.docId).toString(),
                        name = row.name,
                        sizeBytes = if (row.size >= 0L) row.size else 0L,
                        modifiedMs = modified,
                        // SAF exposes no creation time; last-modified is the
                        // closest stable filesystem date the provider gives.
                        createdMs = modified,
                        extension = ext,
                        kind = kindForExtension(ext),
                        storageKind = STORAGE_KIND_SAF,
                        parentId = parentUri,
                    ),
                )
            }
            if (!recursive) break
        }
    }

    // --- metadata + file access ----------------------------------------------

    fun readMetadata(info: FileInfo): Map<String, Any?> {
        return try {
            openRandomAccess(info, writable = false).use { access ->
                MetadataEngine.readMetadata(access, info.extension)
            }
        } catch (_: Exception) {
            emptyMap()
        }
    }

    override fun openRandomAccess(info: FileInfo, writable: Boolean): RandomAccess {
        return when (info.storageKind) {
            STORAGE_KIND_SAF -> {
                val uri = Uri.parse(info.id)
                val mode = if (writable) "rw" else "r"
                val pfd = resolver.openFileDescriptor(uri, mode)
                    ?: throw IOException("Cannot open ${info.name}")
                PfdRandomAccess(pfd, times = null)
            }
            else -> FileRandomAccess(File(info.id), if (writable) "rw" else "r")
        }
    }

    private fun copyStream(input: InputStream, output: OutputStream) {
        val buffer = ByteArray(64 * 1024)
        while (true) {
            val read = input.read(buffer)
            if (read < 0) break
            if (read > 0) output.write(buffer, 0, read)
        }
    }

    private fun copyFileStreams(source: File, target: File) {
        FileInputStream(source).use { input ->
            FileOutputStream(target).use { output ->
                copyStream(input, output)
            }
        }
    }

    private fun mimeForName(name: String): String {
        val ext = extensionOf(name).removePrefix(".")
        val mime = if (ext.isNotEmpty()) MimeTypeMap.getSingleton().getMimeTypeFromExtension(ext) else null
        return mime ?: when (extensionOf(name)) {
            in setOf(".jpg", ".jpeg") -> "image/jpeg"
            ".png" -> "image/png"
            ".heic", ".heif" -> "image/heic"
            ".mp4", ".m4v" -> "video/mp4"
            ".mov" -> "video/quicktime"
            else -> "application/octet-stream"
        }
    }

    private fun openForOverwrite(uri: Uri): OutputStream? {
        return try {
            resolver.openOutputStream(uri, "wt")
        } catch (_: Exception) {
            try {
                resolver.openOutputStream(uri, "w")
            } catch (_: Exception) {
                null
            }
        }
    }

    private fun uriExists(uri: Uri): Boolean {
        return try {
            resolver.query(
                uri, arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID), null, null, null,
            )?.use { it.moveToFirst() } ?: false
        } catch (_: Exception) {
            false
        }
    }

    private fun treeUriOfDocument(uri: Uri): Uri? {
        return try {
            val treeDocId = DocumentsContract.getTreeDocumentId(uri)
            DocumentsContract.buildTreeDocumentUri(uri.authority, treeDocId)
        } catch (_: Exception) {
            null
        }
    }

    private fun findSiblingBackup(parentUri: Uri, backupName: String): Uri? {
        return try {
            val treeUri = treeUriOfDocument(parentUri) ?: return null
            val parentDocId = DocumentsContract.getDocumentId(parentUri)
            val rows = queryChildren(childrenUri(treeUri, parentDocId))
            val row = rows.firstOrNull {
                it.name == backupName && it.mime != DocumentsContract.Document.MIME_TYPE_DIR
            } ?: return null
            docUri(treeUri, row.docId)
        } catch (_: Exception) {
            null
        }
    }

    override fun ensureBackup(info: FileInfo) {
        if (info.storageKind == STORAGE_KIND_SAF) {
            ensureBackupSaf(info)
            return
        }
        val original = File(info.id)
        val backup = File(info.id + ".bak")
        if (backup.exists()) return
        try {
            copyFileStreams(original, backup)
            backup.setLastModified(original.lastModified())
        } catch (e: Exception) {
            backup.delete()
            throw IOException(e.message ?: "Backup copy failed", e)
        }
    }

    private fun ensureBackupSaf(info: FileInfo) {
        val parentUriString = info.parentId
            ?: throw IOException("${info.name} has no known parent folder")
        val parentUri = Uri.parse(parentUriString)
        val backupName = info.name + ".bak"
        if (findSiblingBackup(parentUri, backupName) != null) return
        val created = try {
            DocumentsContract.createDocument(resolver, parentUri, mimeForName(info.name), backupName)
        } catch (e: Exception) {
            throw IOException(e.message ?: "Backup copy failed", e)
        } ?: throw IOException("Backup copy failed")
        try {
            val input = resolver.openInputStream(Uri.parse(info.id))
                ?: throw IOException("Cannot read ${info.name}")
            val output = openForOverwrite(created)
                ?: throw IOException("Cannot create $backupName")
            input.use { src -> output.use { dst -> copyStream(src, dst) } }
        } catch (e: Exception) {
            try {
                DocumentsContract.deleteDocument(resolver, created)
            } catch (_: Exception) {
                // Best effort cleanup of a partial backup.
            }
            throw IOException(e.message ?: "Backup copy failed", e)
        }
    }

    // --- restore backups -----------------------------------------------------

    fun findBackups(location: FolderLocation, recursive: Boolean): List<BackupPair> {
        val pairs = ArrayList<BackupPair>()
        val seen = HashSet<String>()
        when (location.kind) {
            STORAGE_KIND_DIRECT -> {
                val dirs = ArrayList<File>()
                val root = File(location.path)
                dirs.add(root)
                if (recursive) {
                    val pending = ArrayDeque<File>()
                    pending.add(root)
                    while (pending.isNotEmpty()) {
                        val dir = pending.removeFirst()
                        val children = try {
                            dir.listFiles()
                        } catch (_: Exception) {
                            null
                        } ?: continue
                        for (child in children) {
                            if (child.isDirectory) {
                                dirs.add(child)
                                pending.add(child)
                            }
                        }
                    }
                }
                for (dir in dirs) {
                    val entries = try {
                        dir.listFiles()
                    } catch (_: Exception) {
                        null
                    } ?: continue
                    for (entry in entries) {
                        if (!entry.isFile) continue
                        val name = entry.name
                        if (!name.lowercase(Locale.ROOT).endsWith(".bak")) continue
                        val originalName = name.dropLast(4)
                        val ext = extensionOf(originalName)
                        if (ext !in SUPPORTED_EXTENSIONS) continue
                        val original = File(dir, originalName)
                        val key = original.absolutePath.lowercase(Locale.ROOT)
                        if (!seen.add(key)) continue
                        pairs.add(
                            BackupPair(
                                originalId = original.absolutePath,
                                originalName = originalName,
                                originalExtension = ext,
                                originalParentId = dir.absolutePath,
                                backupId = entry.absolutePath,
                                originalExists = original.exists(),
                                storageKind = STORAGE_KIND_DIRECT,
                            ),
                        )
                    }
                }
            }
            STORAGE_KIND_SAF -> {
                val treeUri = treeUriOf(location) ?: return emptyList()
                val startDocId = currentDocId(location) ?: return emptyList()
                val pending = ArrayDeque<String>()
                pending.add(startDocId)
                while (pending.isNotEmpty()) {
                    val dirDocId = pending.removeFirst()
                    val rows = queryChildren(childrenUri(treeUri, dirDocId))
                    val parentUri = docUri(treeUri, dirDocId)
                    val byName = rows.associateBy { it.name }
                    for (row in rows) {
                        if (row.mime == DocumentsContract.Document.MIME_TYPE_DIR) {
                            if (recursive) pending.add(row.docId)
                            continue
                        }
                        val name = row.name
                        if (!name.lowercase(Locale.ROOT).endsWith(".bak")) continue
                        val originalName = name.dropLast(4)
                        val ext = extensionOf(originalName)
                        if (ext !in SUPPORTED_EXTENSIONS) continue
                        val key = dirDocId + "/" + originalName.lowercase(Locale.ROOT)
                        if (!seen.add(key)) continue
                        val original = byName[originalName]
                        val originalId = if (
                            original != null &&
                            original.mime != DocumentsContract.Document.MIME_TYPE_DIR
                        ) {
                            docUri(treeUri, original.docId).toString()
                        } else {
                            ""
                        }
                        pairs.add(
                            BackupPair(
                                originalId = originalId,
                                originalName = originalName,
                                originalExtension = ext,
                                originalParentId = parentUri.toString(),
                                backupId = docUri(treeUri, row.docId).toString(),
                                originalExists = originalId.isNotEmpty(),
                                storageKind = STORAGE_KIND_SAF,
                            ),
                        )
                    }
                    if (!recursive) break
                }
            }
        }
        pairs.sortBy { it.originalName.lowercase(Locale.ROOT) }
        return pairs
    }

    fun restoreBackups(pairs: List<BackupPair>): RestoreResult {
        val result = RestoreResult()
        for (pair in pairs) {
            try {
                if (pair.storageKind == STORAGE_KIND_SAF) {
                    restoreSaf(pair, result)
                } else {
                    val original = File(pair.originalId)
                    val backup = File(pair.backupId)
                    val missing = !original.exists()
                    copyFileStreams(backup, original)
                    try {
                        original.setLastModified(backup.lastModified())
                    } catch (_: Exception) {
                        // Timestamp preservation is best-effort.
                    }
                    if (missing) result.recreated++ else result.restored++
                }
            } catch (e: Exception) {
                result.failed++
                result.errors.add("${pair.originalName}: ${e.message ?: e}")
            }
        }
        return result
    }

    private fun restoreSaf(pair: BackupPair, result: RestoreResult) {
        val backupUri = Uri.parse(pair.backupId)
        val existingTarget = if (pair.originalExists && pair.originalId.isNotEmpty()) {
            Uri.parse(pair.originalId)
        } else {
            null
        }
        val missing = existingTarget == null || !uriExists(existingTarget)
        val input = resolver.openInputStream(backupUri)
            ?: throw IOException("Cannot read ${pair.originalName}.bak")
        input.use { src ->
            var createdTarget: Uri? = null
            try {
                val targetUri: Uri = if (missing) {
                    val parentUri = Uri.parse(pair.originalParentId)
                    DocumentsContract.createDocument(
                        resolver, parentUri, mimeForName(pair.originalName), pair.originalName,
                    )?.also { createdTarget = it }
                        ?: throw IOException("Cannot recreate ${pair.originalName}")
                } else {
                    existingTarget
                }
                val output = openForOverwrite(targetUri)
                    ?: throw IOException("Cannot write ${pair.originalName}")
                output.use { dst -> copyStream(src, dst) }
            } catch (e: Exception) {
                // Do not leave an empty/partial recreated file behind.
                val created = createdTarget
                if (created != null) {
                    try {
                        DocumentsContract.deleteDocument(resolver, created)
                    } catch (_: Exception) {
                        // Best effort cleanup.
                    }
                }
                throw e
            }
        }
        if (missing) result.recreated++ else result.restored++
    }

    fun deleteBackups(pairs: List<BackupPair>): Int {
        var removed = 0
        for (pair in pairs) {
            try {
                val deleted = if (pair.storageKind == STORAGE_KIND_SAF) {
                    DocumentsContract.deleteDocument(resolver, Uri.parse(pair.backupId))
                } else {
                    File(pair.backupId).delete()
                }
                if (deleted) removed++
            } catch (_: Exception) {
                // Keep going: one stubborn backup should not block the rest.
            }
        }
        return removed
    }

    /**
     * Ask MediaStore to re-index direct paths so gallery apps pick up new
     * dates immediately. SAF content has no raw path to scan, so it is
     * skipped; the provider's own media index notices the change instead.
     */
    fun mediaRescanDirect(paths: List<String>) {
        if (paths.isEmpty()) return
        try {
            MediaScannerConnection.scanFile(
                context.applicationContext,
                paths.toTypedArray(),
                null,
                null,
            )
        } catch (_: Exception) {
            // Fire-and-forget, like the Kivy app: the fix already succeeded.
        }
    }
}
