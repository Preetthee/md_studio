package org.preetthee.mdstudio.core

import org.preetthee.mdstudio.data.HistoryJobRecord
import org.preetthee.mdstudio.engine.MetadataEngine
import org.preetthee.mdstudio.engine.RandomAccess
import java.util.concurrent.atomic.AtomicBoolean

/** Storage operations the batch processor needs (implemented by FileStore). */
interface FileAccessProvider {
    fun openRandomAccess(info: FileInfo, writable: Boolean): RandomAccess

    /** Copy the original to a one-time sibling `.bak`, never overwriting one. */
    fun ensureBackup(info: FileInfo)
}

data class FileResult(
    val path: String,
    val name: String,
    val status: String,
    val message: String,
)

data class BatchJob(
    val files: List<FileInfo>,
    val sourceTag: String,
    val destinations: List<String>,
)

data class BatchSummary(
    val total: Int,
    val processed: Int,
    val counts: Map<String, Int>,
    val cancelled: Boolean,
    val elapsed: Double,
    val sourceTag: String,
    val destinations: List<String>,
    val files: List<String>,
)

sealed interface BatchEvent {
    data class Start(val total: Int, val sourceTag: String, val destinations: List<String>) : BatchEvent
    data class Current(val index: Int, val name: String) : BatchEvent
    data class FileEvent(val index: Int, val result: FileResult) : BatchEvent
    data class Finished(val summary: BatchSummary) : BatchEvent
}

/**
 * Apply a timestamp job file-by-file on a worker thread. Cancel is honoured
 * only at file boundaries so no file is ever left mid-write. Mirrors
 * core/processor.py's BatchProcessor, including per-format writability,
 * one-time .bak backups, re-read verification and summary shape.
 */
class BatchProcessor(
    private val provider: FileAccessProvider,
    private val job: BatchJob,
    private val backup: Boolean = true,
    private val verify: Boolean = true,
    private val cancelFlag: AtomicBoolean = AtomicBoolean(false),
    private val onEvent: (BatchEvent) -> Unit,
) {
    companion object {
        private const val READ_CHUNK = 25
        private const val READ_CHUNK_SIZE = 25
    }

    fun cancel() {
        cancelFlag.set(true)
    }

    private fun readMeta(info: FileInfo): Map<String, Any?> {
        return try {
            provider.openRandomAccess(info, writable = false).use { access ->
                MetadataEngine.readMetadata(access, info.extension)
            }
        } catch (_: Exception) {
            emptyMap()
        }
    }

    fun processFile(info: FileInfo, meta: Map<String, Any?>? = null): FileResult {
        fun result(status: String, message: String) =
            FileResult(path = info.id, name = info.name, status = status, message = message)

        if (job.destinations.isEmpty()) {
            return result(FAILED, "No destination tags selected.")
        }

        val writable = writableTimestampTags(info.extension)
        val destinations = job.destinations.filter { it in writable }
        val unsupported = job.destinations.filter { it !in writable }
        val skippedNote = if (unsupported.isNotEmpty()) {
            " ${unsupported.joinToString(", ")} not writable in ${formatLabel(info.extension)}."
        } else {
            ""
        }

        if (destinations.isEmpty()) {
            return result(
                SKIPPED,
                "No selected destination tag is writable in ${formatLabel(info.extension)} files.",
            )
        }

        val rawMeta = meta ?: readMeta(info)
        val timestamps = getTimestampFields(rawMeta)
        val plan = buildPlan(info, timestamps, job.sourceTag, destinations)

        if (plan.issues.any { it.startsWith("Source") }) {
            return result(SKIPPED, plan.issues.first())
        }
        if (!plan.hasChanges) {
            return result(SKIPPED, "Destinations already match the source.")
        }

        if (backup) {
            try {
                provider.ensureBackup(info)
            } catch (e: Exception) {
                return result(FAILED, "Backup copy failed: ${e.message ?: e}")
            }
        }

        val sourceValue = plan.changes.firstOrNull()?.newValue
        val parsedSource = DateValues.parseEngineDate(sourceValue)
            ?: return result(
                FAILED,
                "Error: Cannot parse source value '${sourceValue ?: ""}' for ${job.sourceTag} (${info.name})",
            )
        val targets = destinations.map { tag -> tag to parsedSource }

        val errors = try {
            provider.openRandomAccess(info, writable = true).use { access ->
                MetadataEngine.writeTimestamps(access, info.extension, info.name, targets, preserveTimes = true)
            }
        } catch (e: Exception) {
            listOf("Error: ${e.message ?: e} (${info.id})")
        }

        if (errors.isNotEmpty()) {
            val detail = errors.joinToString("\n").trim().ifEmpty { "ExifTool exited with code 1." }
            return result(FAILED, detail)
        }

        val count = plan.changes.count { it.changesValue }
        if (!verify) {
            return result(COMPLETED, "Applied $count tag(s).$skippedNote")
        }

        val after = getTimestampFields(readMeta(info))
        val fields = plan.changes.map { change ->
            Triple(change.tag, change.newValue, after[change.tag])
        }
        val mismatches = fields.filter { (_, expected, actual) ->
            !DateValues.valuesEquivalent(actual, expected)
        }
        if (fields.isNotEmpty() && mismatches.isEmpty()) {
            return result(COMPLETED, "Applied $count tag(s), verified.$skippedNote")
        }
        val bad = mismatches.joinToString(", ") { it.first }
        return result(
            FAILED,
            "Applied $count tag(s) but verification failed: $bad.$skippedNote",
        )
    }

    fun run(): BatchSummary {
        val startNanos = System.nanoTime()
        val total = job.files.size
        val counts = linkedMapOf(COMPLETED to 0, FAILED to 0, SKIPPED to 0)
        var cancelled = false
        var processed = 0

        onEvent(BatchEvent.Start(total, job.sourceTag, job.destinations.toList()))

        val metas = ArrayDeque<Map<String, Any?>>()
        var index = 0
        while (index < total) {
            if (cancelFlag.get()) {
                cancelled = true
                break
            }
            val info = job.files[index]
            onEvent(BatchEvent.Current(index, info.name))

            if (metas.isEmpty()) {
                val end = minOf(index + READ_CHUNK_SIZE, total)
                for (item in job.files.subList(index, end)) {
                    metas.addLast(readMeta(item))
                }
            }
            val meta = metas.removeFirst()
            val result = processFile(info, meta)
            counts[result.status] = (counts[result.status] ?: 0) + 1
            processed++
            onEvent(BatchEvent.FileEvent(index, result))
            index++
        }

        val elapsedMs = (System.nanoTime() - startNanos) / 1_000_000L
        val summary = BatchSummary(
            total = total,
            processed = processed,
            counts = counts,
            cancelled = cancelled,
            elapsed = elapsedTenths(elapsedMs),
            sourceTag = job.sourceTag,
            destinations = job.destinations.toList(),
            files = job.files.map { it.name },
        )
        onEvent(BatchEvent.Finished(summary))
        return summary
    }
}

/** Human-readable state/counts route for a stored history job card. */
data class HistoryJobDisplay(
    val title: String,
    val state: String,
    val route: String,
    val totals: String,
    val files: String,
)

fun historyJobDisplay(job: HistoryJobRecord): HistoryJobDisplay {
    val destinations = job.destinations.filter { it.isNotEmpty() }
    val source = job.sourceTag.ifEmpty { "?" }
    val route = if (destinations.isNotEmpty()) {
        "$source -> ${destinations.joinToString(", ")}"
    } else {
        source
    }
    val state = if (job.cancelled) "Cancelled" else "Finished"
    val totals = "${job.counts.completed} completed \u00b7 " +
        "${job.counts.failed} failed \u00b7 " +
        "${job.counts.skipped} skipped \u00b7 " +
        "${job.elapsedText}s"
    val names = job.files.take(5)
    var files = names.joinToString(", ")
    if (job.files.size > 5) files += " (+${job.files.size - 5} more)"
    return HistoryJobDisplay(
        title = "${job.finished}  \u2014  $state",
        state = state,
        route = route,
        totals = totals,
        files = files,
    )
}
