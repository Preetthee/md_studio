package org.preetthee.mdstudio.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Backup
import androidx.compose.material.icons.rounded.CalendarMonth
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import org.preetthee.mdstudio.core.FilterMode
import org.preetthee.mdstudio.core.RowData
import org.preetthee.mdstudio.core.TIMESTAMP_FIELDS
import org.preetthee.mdstudio.core.formatRowDate
import org.preetthee.mdstudio.core.formatSize
import org.preetthee.mdstudio.core.kindForExtension
import org.preetthee.mdstudio.ui.FilesState
import org.preetthee.mdstudio.ui.components.MediaThumbnail
import org.preetthee.mdstudio.ui.components.PillToggle
import org.preetthee.mdstudio.ui.components.StatusChip
import org.preetthee.mdstudio.ui.theme.LocalMdColors
import java.util.Locale

@OptIn(ExperimentalMaterial3ExpressiveApi::class, ExperimentalFoundationApi::class)
@Composable
fun FilesScreen(
    state: FilesState,
    onBack: () -> Unit,
    onSettings: () -> Unit,
    onQueryChange: (String) -> Unit,
    onFilterChange: (FilterMode) -> Unit,
    onSelectAll: () -> Unit,
    onSelectMismatches: () -> Unit,
    onClearSelection: () -> Unit,
    onRecursiveChange: (Boolean) -> Unit,
    onSourceChange: (Boolean) -> Unit,
    onBackupChange: (Boolean) -> Unit,
    onToggleRow: (String) -> Unit,
    onOpenDetail: (RowData) -> Unit,
    onRestore: () -> Unit,
    onFix: () -> Unit,
    onCancel: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val enabled = !state.busy

    Column(modifier = Modifier.fillMaxSize()) {
        // Header: Back, current path, Settings.
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 10.dp, end = 10.dp, top = 8.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            FilledTonalButton(
                onClick = onBack,
                enabled = enabled,
                shape = RoundedCornerShape(50),
                contentPadding = PaddingValues(horizontal = 12.dp),
                modifier = Modifier.height(38.dp),
            ) {
                Text("Back", style = MaterialTheme.typography.labelMedium)
            }
            Text(
                text = state.location?.displayPath ?: "",
                style = MaterialTheme.typography.labelMedium,
                color = scheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f),
            )
            FilledTonalButton(
                onClick = onSettings,
                shape = RoundedCornerShape(50),
                contentPadding = PaddingValues(horizontal = 12.dp),
                modifier = Modifier.height(38.dp),
            ) {
                Text("Settings", style = MaterialTheme.typography.labelMedium)
            }
        }

        // Search box.
        val focusManager = LocalFocusManager.current
        OutlinedTextField(
            value = state.query,
            onValueChange = onQueryChange,
            enabled = enabled,
            singleLine = true,
            placeholder = {
                Text("Search files\u2026", style = MaterialTheme.typography.bodyMedium)
            },
            leadingIcon = {
                Icon(
                    imageVector = Icons.Rounded.Search,
                    contentDescription = null,
                    modifier = Modifier.size(20.dp),
                )
            },
            trailingIcon = if (state.query.isNotEmpty()) {
                {
                    IconButton(onClick = { onQueryChange("") }, enabled = enabled) {
                        Icon(
                            imageVector = Icons.Rounded.Close,
                            contentDescription = "Clear search",
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            } else {
                null
            },
            textStyle = MaterialTheme.typography.bodyMedium,
            shape = RoundedCornerShape(18.dp),
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = scheme.primary,
                unfocusedBorderColor = scheme.outlineVariant,
                focusedContainerColor = scheme.surfaceContainerLow,
                unfocusedContainerColor = scheme.surfaceContainerLow,
                disabledContainerColor = scheme.surfaceContainerLow,
                disabledBorderColor = scheme.outlineVariant,
                cursorColor = scheme.primary,
            ),
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
            keyboardActions = KeyboardActions(onSearch = { focusManager.clearFocus() }),
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 10.dp),
        )
        Spacer(Modifier.height(8.dp))

        // Mismatch filter chips.
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(horizontal = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            for (mode in FilterMode.entries) {
                val selected = state.filter == mode
                FilterChip(
                    selected = selected,
                    onClick = { onFilterChange(mode) },
                    enabled = enabled,
                    label = {
                        Text(
                            text = mode.label,
                            style = MaterialTheme.typography.labelMedium,
                            maxLines = 1,
                        )
                    },
                    shape = RoundedCornerShape(50),
                    colors = FilterChipDefaults.filterChipColors(
                        containerColor = scheme.surfaceContainerHigh,
                        labelColor = scheme.onSurfaceVariant,
                        selectedContainerColor = scheme.primary,
                        selectedLabelColor = scheme.onPrimary,
                    ),
                    contentPadding = PaddingValues(horizontal = 10.dp),
                    modifier = Modifier.height(38.dp),
                )
            }
        }
        Spacer(Modifier.height(2.dp))

        // Selection shortcuts.
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(horizontal = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = onSelectAll, enabled = enabled) {
                Text("Select all", style = MaterialTheme.typography.labelMedium)
            }
            TextButton(onClick = onSelectMismatches, enabled = enabled) {
                Text("Select mismatches", style = MaterialTheme.typography.labelMedium)
            }
            TextButton(onClick = onClearSelection, enabled = enabled) {
                Text("Clear", style = MaterialTheme.typography.labelMedium)
            }
        }

        // Scan / source / backup toggles.
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(horizontal = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            PillToggle(
                checked = state.recursive,
                onCheckedChange = onRecursiveChange,
                label = "Subfolders",
                icon = Icons.Rounded.FolderOpen,
                enabled = enabled && !state.scanning,
            )
            val createSource = state.sourceTag == org.preetthee.mdstudio.core.FILE_CREATE_SOURCE
            PillToggle(
                checked = createSource,
                onCheckedChange = onSourceChange,
                label = if (createSource) "Source: Create date" else "Source: Modify date",
                icon = Icons.Rounded.CalendarMonth,
                enabled = enabled,
            )
            PillToggle(
                checked = state.backup,
                onCheckedChange = onBackupChange,
                label = "Backup",
                icon = Icons.Rounded.Backup,
                enabled = enabled,
            )
        }

        // File list.
        val visible = state.visibleRows
        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
        ) {
            if (visible.isEmpty()) {
                if (!state.scanning) {
                    Text(
                        text = "No media files found in this folder.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = scheme.onSurfaceVariant,
                        textAlign = TextAlign.Center,
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 24.dp, vertical = 32.dp),
                    )
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    items(visible, key = { it.info.id }) { row ->
                        FileRowCard(
                            row = row,
                            selected = row.info.id in state.selected,
                            enabled = enabled,
                            onToggle = { onToggleRow(row.info.id) },
                            onClick = { onOpenDetail(row) },
                        )
                    }
                }
            }
        }

        // Footer: status, progress, actions.
        Surface(
            color = scheme.background,
            tonalElevation = 0.dp,
            shadowElevation = 0.dp,
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 6.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text(
                    text = state.statusText,
                    style = MaterialTheme.typography.bodySmall,
                    color = scheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
                if (state.progressVisible) {
                    LinearWavyProgressIndicator(
                        progress = { state.progressFraction },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(8.dp),
                        color = scheme.primary,
                        trackColor = scheme.surfaceContainerHigh,
                    )
                } else if (state.scanning) {
                    LinearWavyProgressIndicator(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(8.dp),
                        color = scheme.primary,
                        trackColor = scheme.surfaceContainerHigh,
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    FilledTonalButton(
                        onClick = onRestore,
                        enabled = enabled,
                        shape = RoundedCornerShape(16.dp),
                        contentPadding = PaddingValues(horizontal = 8.dp),
                        modifier = Modifier
                            .weight(1.15f)
                            .height(50.dp),
                    ) {
                        Text(
                            text = "Restore backups",
                            style = MaterialTheme.typography.labelLarge,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    Button(
                        onClick = onFix,
                        enabled = state.canFix,
                        shape = RoundedCornerShape(16.dp),
                        contentPadding = PaddingValues(horizontal = 8.dp),
                        modifier = Modifier
                            .weight(1f)
                            .height(50.dp),
                    ) {
                        Text(
                            text = state.fixLabel,
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.Bold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    if (state.batchRunning) {
                        OutlinedButton(
                            onClick = onCancel,
                            shape = RoundedCornerShape(16.dp),
                            contentPadding = PaddingValues(horizontal = 12.dp),
                            modifier = Modifier.height(50.dp),
                        ) {
                            Text("Cancel", style = MaterialTheme.typography.labelLarge, maxLines = 1)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FileRowCard(
    row: RowData,
    selected: Boolean,
    enabled: Boolean,
    onToggle: () -> Unit,
    onClick: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val ext = LocalMdColors.current
    val mismatch = row.mismatch == true
    val info = row.info
    val detailLine = "File: ${formatRowDate(info.modifiedMs)}   \u00b7   " +
        "Embedded: ${row.embeddedDate ?: "no embedded date"}   \u00b7   " +
        formatSize(info.sizeBytes)
    Surface(
        onClick = onClick,
        enabled = true,
        shape = RoundedCornerShape(18.dp),
        color = if (mismatch) ext.warnBg else scheme.surfaceContainerLow,
        border = BorderStroke(1.dp, if (mismatch) ext.warnBorder else scheme.outlineVariant),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 4.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = selected,
                onCheckedChange = { onToggle() },
                enabled = enabled,
                colors = CheckboxDefaults.colors(
                    checkedColor = scheme.primary,
                    uncheckedColor = scheme.onSurfaceVariant,
                    checkmarkColor = scheme.onPrimary,
                    disabledCheckedColor = scheme.primary.copy(alpha = 0.5f),
                    disabledUncheckedColor = scheme.onSurfaceVariant.copy(alpha = 0.4f),
                ),
            )
            MediaThumbnail(info)
            Spacer(Modifier.width(10.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = info.name,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = scheme.onSurface,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(2.dp))
                Text(
                    text = detailLine,
                    style = MaterialTheme.typography.labelSmall,
                    color = scheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(8.dp))
            StatusChip(mismatch = row.mismatch, modifier = Modifier.padding(end = 4.dp))
        }
    }
}

private data class DetailLine(val caption: String, val value: String, val color: Color)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FileDetailSheet(
    row: RowData,
    onDismiss: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val ext = LocalMdColors.current
    val info = row.info
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    val lines = ArrayList<DetailLine>()
    lines.add(DetailLine("Filesystem modified", org.preetthee.mdstudio.core.formatDetailDate(info.modifiedMs), scheme.onSurface))
    lines.add(DetailLine("Filesystem created", org.preetthee.mdstudio.core.formatDetailDate(info.createdMs), scheme.onSurface))
    for (name in TIMESTAMP_FIELDS) {
        val entry = row.comparison[name] ?: continue
        val value = entry.value
        if (value.isNullOrEmpty()) continue
        val color = when (entry.matchesFileModified) {
            true -> ext.green
            false -> ext.red
            null -> scheme.onSurface
        }
        lines.add(DetailLine("Embedded $name", value, color))
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = scheme.surfaceContainerLow,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 24.dp),
        ) {
            Text(
                text = "File details",
                style = MaterialTheme.typography.titleLarge,
                color = scheme.primary,
                fontWeight = FontWeight.Bold,
            )
            Spacer(Modifier.height(10.dp))
            Text(
                text = info.name,
                style = MaterialTheme.typography.titleMedium,
                color = scheme.onSurface,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            val kindLabel = kindForExtension(info.extension)
                .replaceFirstChar { if (it.isLowerCase()) it.titlecase(Locale.US) else it.toString() }
            Text(
                text = "$kindLabel \u00b7 ${formatSize(info.sizeBytes)}",
                style = MaterialTheme.typography.bodySmall,
                color = scheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(12.dp))
            HorizontalDivider(color = scheme.outlineVariant)
            Spacer(Modifier.height(10.dp))
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                for (line in lines) {
                    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(
                            text = line.caption,
                            style = MaterialTheme.typography.labelSmall,
                            color = scheme.onSurfaceVariant,
                        )
                        Text(
                            text = line.value,
                            style = MaterialTheme.typography.bodyMedium,
                            color = line.color,
                        )
                    }
                }
            }
            Spacer(Modifier.height(18.dp))
            Button(
                onClick = onDismiss,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(50.dp),
            ) {
                Text("Close", style = MaterialTheme.typography.titleSmall)
            }
        }
    }
}
