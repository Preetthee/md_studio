package org.preetthee.mdstudio.data

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import org.preetthee.mdstudio.core.BatchSummary
import org.preetthee.mdstudio.core.formatElapsedText
import java.io.File
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID

/**
 * One finished batch or restore record. JSON keys match the Python app's
 * logs/history.json schema exactly:
 *   id, finished, source_tag, destinations, total, processed,
 *   counts {completed, failed, skipped}, cancelled, elapsed, files
 */
data class HistoryJobRecord(
    val id: String,
    val finished: String,
    val sourceTag: String,
    val destinations: List<String>,
    val total: Int,
    val processed: Int,
    val counts: JobCounts,
    val cancelled: Boolean,
    val elapsed: Double,
    val files: List<String>,
) {
    val countsCompleted: Int get() = counts.completed
    val countsFailed: Int get() = counts.failed
    val countsSkipped: Int get() = counts.skipped
    val elapsedText: String get() = formatElapsedText(elapsed)

    fun toJson(): JSONObject {
        val obj = JSONObject()
        obj.put("id", id)
        obj.put("finished", finished)
        obj.put("source_tag", sourceTag)
        obj.put("destinations", JSONArray(destinations))
        obj.put("total", total)
        obj.put("processed", processed)
        obj.put(
            "counts",
            JSONObject()
                .put("completed", counts.completed)
                .put("failed", counts.failed)
                .put("skipped", counts.skipped),
        )
        obj.put("cancelled", cancelled)
        obj.put("elapsed", elapsed)
        obj.put("files", JSONArray(files))
        return obj
    }

    companion object {
        fun fromJson(obj: JSONObject): HistoryJobRecord? {
            val countsObj = obj.optJSONObject("counts")
            val counts = if (countsObj != null) {
                JobCounts(
                    completed = countsObj.optInt("completed", 0),
                    failed = countsObj.optInt("failed", 0),
                    skipped = countsObj.optInt("skipped", 0),
                )
            } else {
                JobCounts()
            }
            fun stringList(key: String): List<String> {
                val array = obj.optJSONArray(key) ?: return emptyList()
                val out = ArrayList<String>()
                for (i in 0 until array.length()) {
                    val value = array.opt(i)
                    if (value != null && value != JSONObject.NULL) out.add(value.toString())
                }
                return out
            }
            return HistoryJobRecord(
                id = obj.optString("id", ""),
                finished = obj.optString("finished", "?"),
                sourceTag = obj.optString("source_tag", "?"),
                destinations = stringList("destinations"),
                total = obj.optInt("total", 0),
                processed = obj.optInt("processed", 0),
                counts = counts,
                cancelled = obj.optBoolean("cancelled", false),
                elapsed = obj.optDouble("elapsed", 0.0).let { if (it.isNaN()) 0.0 else it },
                files = stringList("files"),
            )
        }
    }
}

data class JobCounts(val completed: Int = 0, val failed: Int = 0, val skipped: Int = 0)

/**
 * Processing history persisted as JSON at filesDir/logs/history.json
 * (utils/logger.py equivalent). Only summaries are stored, never file
 * contents; the list is capped at [MAX_JOBS] entries, oldest dropped first.
 * All methods block on file I/O and are called from background dispatchers.
 */
class HistoryStore(context: Context) {
    private val logDir = File(context.applicationContext.filesDir, "logs")
    private val historyFile = File(logDir, "history.json")
    private val lock = Any()

    private val finishedFormat = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss", Locale.US)

    private fun nowStamp(): String = LocalDateTime.now().format(finishedFormat)

    private fun newId(): String = UUID.randomUUID().toString().replace("-", "").take(8)

    private fun readRaw(): List<HistoryJobRecord> {
        return try {
            if (!historyFile.isFile) return emptyList()
            val text = historyFile.readText(Charsets.UTF_8)
            val array = JSONArray(text)
            val out = ArrayList<HistoryJobRecord>()
            for (i in 0 until array.length()) {
                val obj = array.optJSONObject(i) ?: continue
                HistoryJobRecord.fromJson(obj)?.let { out.add(it) }
            }
            out
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun writeRaw(jobs: List<HistoryJobRecord>) {
        try {
            logDir.mkdirs()
            val array = JSONArray()
            for (job in jobs) array.put(job.toJson())
            historyFile.writeText(array.toString(2), Charsets.UTF_8)
        } catch (_: Exception) {
            // Unwritable storage keeps the app running, like the Python app.
        }
    }

    private fun append(record: HistoryJobRecord) {
        synchronized(lock) {
            val jobs = readRaw().toMutableList()
            jobs.add(record)
            writeRaw(jobs.takeLast(MAX_JOBS))
        }
    }

    /** Record a finished batch summary (BatchProcessor's finished event). */
    fun recordSummary(summary: BatchSummary): HistoryJobRecord {
        val record = HistoryJobRecord(
            id = newId(),
            finished = nowStamp(),
            sourceTag = summary.sourceTag,
            destinations = summary.destinations,
            total = summary.total,
            processed = summary.processed,
            counts = JobCounts(
                completed = summary.counts["completed"] ?: 0,
                failed = summary.counts["failed"] ?: 0,
                skipped = summary.counts["skipped"] ?: 0,
            ),
            cancelled = summary.cancelled,
            elapsed = summary.elapsed,
            files = summary.files,
        )
        append(record)
        return record
    }

    /**
     * Record a restore-backups job: source "Restore .bak backups", no
     * destinations, completed = restored + recreated, elapsed 0.
     */
    fun recordRestore(
        total: Int,
        restored: Int,
        recreated: Int,
        failed: Int,
    ): HistoryJobRecord {
        val record = HistoryJobRecord(
            id = newId(),
            finished = nowStamp(),
            sourceTag = RESTORE_SOURCE_TAG,
            destinations = emptyList(),
            total = total,
            processed = restored + recreated + failed,
            counts = JobCounts(completed = restored + recreated, failed = failed, skipped = 0),
            cancelled = false,
            elapsed = 0.0,
            files = emptyList(),
        )
        append(record)
        return record
    }

    /** Stored job records newest first (logger.get_processing_history). */
    fun getProcessingHistory(): List<HistoryJobRecord> {
        synchronized(lock) {
            return readRaw().asReversed()
        }
    }

    fun clearHistory() {
        synchronized(lock) {
            writeRaw(emptyList())
        }
    }

    companion object {
        const val MAX_JOBS = 100
        const val RESTORE_SOURCE_TAG = "Restore .bak backups"
    }
}
