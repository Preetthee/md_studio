package org.preetthee.mdstudio.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import org.preetthee.mdstudio.core.historyJobDisplay
import org.preetthee.mdstudio.data.HistoryJobRecord
import org.preetthee.mdstudio.ui.theme.LocalMdColors

@Composable
fun HistoryScreen(
    jobs: List<HistoryJobRecord>,
    onBack: () -> Unit,
    onRefresh: () -> Unit,
    onRequestClear: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val ext = LocalMdColors.current
    val hasJobs = jobs.isNotEmpty()
    val clearColor = if (hasJobs) ext.red else scheme.onSurfaceVariant.copy(alpha = 0.45f)

    Column(modifier = Modifier.fillMaxSize()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 10.dp, end = 14.dp, top = 8.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            FilledTonalButton(
                onClick = onBack,
                shape = RoundedCornerShape(50),
                contentPadding = PaddingValues(horizontal = 12.dp),
                modifier = Modifier.height(38.dp),
            ) {
                Text("Back", style = MaterialTheme.typography.labelMedium)
            }
            Text(
                text = "History",
                style = MaterialTheme.typography.headlineSmall,
                color = scheme.onSurface,
                fontWeight = FontWeight.Bold,
            )
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 14.dp, end = 10.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text(
                text = "${jobs.size} job(s) recorded",
                style = MaterialTheme.typography.bodySmall,
                color = scheme.onSurfaceVariant,
                modifier = Modifier.weight(1f),
            )
            FilledTonalButton(
                onClick = onRefresh,
                shape = RoundedCornerShape(50),
                contentPadding = PaddingValues(horizontal = 14.dp),
                modifier = Modifier.height(38.dp),
            ) {
                Text("Refresh", style = MaterialTheme.typography.labelMedium)
            }
            FilledTonalButton(
                onClick = onRequestClear,
                enabled = hasJobs,
                shape = RoundedCornerShape(50),
                contentPadding = PaddingValues(horizontal = 14.dp),
                colors = androidx.compose.material3.ButtonDefaults.filledTonalButtonColors(
                    containerColor = scheme.surfaceContainerHigh,
                    contentColor = clearColor,
                    disabledContainerColor = scheme.surfaceContainerLow,
                    disabledContentColor = clearColor,
                ),
                modifier = Modifier.height(38.dp),
            ) {
                Text("Clear", style = MaterialTheme.typography.labelMedium)
            }
        }

        if (!hasJobs) {
            Text(
                text = "No processing jobs recorded yet. Run a batch or restore " +
                    "backups to build history.",
                style = MaterialTheme.typography.bodyMedium,
                color = scheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 18.dp),
            )
        } else {
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentPadding = PaddingValues(start = 10.dp, end = 10.dp, top = 4.dp, bottom = 12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(jobs, key = { it.id }) { job ->
                    HistoryJobCard(job = job, cancelledColor = ext.yellow)
                }
            }
        }
    }
}

@Composable
private fun HistoryJobCard(job: HistoryJobRecord, cancelledColor: androidx.compose.ui.graphics.Color) {
    val scheme = MaterialTheme.colorScheme
    val display = historyJobDisplay(job)
    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(18.dp),
        color = scheme.surfaceContainerLow,
        border = BorderStroke(1.dp, scheme.outlineVariant),
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(3.dp),
        ) {
            Text(
                text = display.title,
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.SemiBold,
                color = if (job.cancelled) cancelledColor else scheme.onSurface,
            )
            Text(
                text = display.route,
                style = MaterialTheme.typography.bodySmall,
                color = scheme.onSurfaceVariant,
            )
            Text(
                text = display.totals,
                style = MaterialTheme.typography.bodySmall,
                color = scheme.onSurfaceVariant,
            )
            if (display.files.isNotEmpty()) {
                Text(
                    text = display.files,
                    style = MaterialTheme.typography.labelSmall,
                    color = scheme.onSurfaceVariant,
                )
            }
        }
    }
}
