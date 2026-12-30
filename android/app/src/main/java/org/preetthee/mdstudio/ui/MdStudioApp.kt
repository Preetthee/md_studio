package org.preetthee.mdstudio.ui

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Restore
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.core.view.WindowCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import org.preetthee.mdstudio.storage.STORAGE_KIND_DIRECT
import org.preetthee.mdstudio.storage.STORAGE_KIND_SAF
import org.preetthee.mdstudio.ui.screens.AccessScreen
import org.preetthee.mdstudio.ui.screens.FileDetailSheet
import org.preetthee.mdstudio.ui.screens.FilesScreen
import org.preetthee.mdstudio.ui.screens.HistoryScreen
import org.preetthee.mdstudio.ui.screens.PickerScreen
import org.preetthee.mdstudio.ui.screens.SettingsScreen
import org.preetthee.mdstudio.ui.theme.MdStudioTheme

/**
 * Root composable: one Activity, one ViewModel, one unidirectional state
 * flow. Mirrors Preetthee's Kivy screen flow (access gate -> folder picker ->
 * files / settings / history) with the Android consequences of SAF access
 * and legacy permissions handled through activity-result launchers.
 */
@Composable
fun MdStudioApp(viewModel: MdStudioViewModel) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val context = LocalContext.current
    val darkTheme = state.settings.appearance != "light"

    MdStudioTheme(darkTheme = darkTheme) {
        val scheme = MaterialTheme.colorScheme
        val view = LocalView.current
        if (!view.isInEditMode) {
            SideEffect {
                val window = (view.context as? Activity)?.window ?: return@SideEffect
                val controller = WindowCompat.getInsetsController(window, view)
                controller.isAppearanceLightStatusBars = !darkTheme
                controller.isAppearanceLightNavigationBars = !darkTheme
            }
        }

        // Re-check All-files access whenever the user returns from system
        // settings or another app.
        LifecycleEventEffect(Lifecycle.Event.ON_RESUME) {
            viewModel.refreshAccess()
        }

        val treePicker = rememberLauncherForActivityResult(
            ActivityResultContracts.OpenDocumentTree(),
        ) { uri ->
            viewModel.onTreePicked(uri)
        }
        val legacyPermissions = rememberLauncherForActivityResult(
            ActivityResultContracts.RequestMultiplePermissions(),
        ) { _ ->
            viewModel.refreshAccess()
        }

        val chooseFolder: () -> Unit = {
            val initial = state.picker.location
                ?.takeIf { it.kind == STORAGE_KIND_SAF }
                ?.let { loc -> runCatching { Uri.parse(loc.path) }.getOrNull() }
            try {
                treePicker.launch(initial)
            } catch (_: Exception) {
                viewModel.showToast("No system folder picker is available on this device.")
            }
        }

        val grantAllFiles: () -> Unit = {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                val packageUri = Uri.parse("package:${context.packageName}")
                val appSettings = Intent(
                    Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                    packageUri,
                )
                val launched = try {
                    context.startActivity(appSettings)
                    true
                } catch (_: Exception) {
                    false
                }
                if (!launched) {
                    val fallback = try {
                        context.startActivity(
                            Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION),
                        )
                        true
                    } catch (_: Exception) {
                        false
                    }
                    if (!fallback) {
                        try {
                            context.startActivity(
                                Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, packageUri),
                            )
                        } catch (_: Exception) {
                            viewModel.showToast("Couldn't open system settings.")
                        }
                    }
                }
            } else {
                legacyPermissions.launch(
                    arrayOf(
                        Manifest.permission.READ_EXTERNAL_STORAGE,
                        Manifest.permission.WRITE_EXTERNAL_STORAGE,
                    ),
                )
            }
        }

        // Hardware / gesture Back, matching androidui/app.py on_android_back:
        // Files/Settings -> picker, History -> its origin, Picker -> system.
        val consumeBack = state.screen == AppScreen.FILES ||
            state.screen == AppScreen.SETTINGS ||
            state.screen == AppScreen.HISTORY ||
            state.detailRow != null ||
            state.restorePrompt != null ||
            state.deletePrompt != null ||
            state.clearHistoryPrompt
        BackHandler(enabled = consumeBack) {
            viewModel.handleSystemBack()
        }

        val snackbarHostState = remember { SnackbarHostState() }
        LaunchedEffect(state.toast) {
            val message = state.toast
            if (message != null) {
                snackbarHostState.showSnackbar(message)
                viewModel.dismissToast()
            }
        }

        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(scheme.background)
                .windowInsetsPadding(WindowInsets.systemBars)
                .imePadding(),
        ) {
            when (state.screen) {
                AppScreen.ACCESS -> AccessScreen(
                    access = state.access,
                    onChooseFolder = chooseFolder,
                    onGrantAllFiles = grantAllFiles,
                    onRecheck = { viewModel.refreshAccess() },
                )

                AppScreen.PICKER -> PickerScreen(
                    state = state.picker,
                    canBrowseDeviceRoot = state.access.allFilesGranted &&
                        state.picker.location?.kind != STORAGE_KIND_DIRECT,
                    onHistory = { viewModel.openHistory() },
                    onSettings = { viewModel.openSettings() },
                    onChooseFolder = chooseFolder,
                    onUp = { viewModel.pickerGoUp() },
                    onNavigate = { location -> viewModel.navigatePicker(location) },
                    onOpenCurrent = { viewModel.pickerOpenCurrent() },
                    onBrowseDeviceRoot = { viewModel.browseDeviceRoot() },
                )

                AppScreen.FILES -> FilesScreen(
                    state = state.files,
                    onBack = { viewModel.filesBack() },
                    onSettings = { viewModel.openSettings() },
                    onQueryChange = { viewModel.setQuery(it) },
                    onFilterChange = { viewModel.setFilter(it) },
                    onSelectAll = { viewModel.selectAll() },
                    onSelectMismatches = { viewModel.selectMismatches() },
                    onClearSelection = { viewModel.clearSelection() },
                    onRecursiveChange = { viewModel.setRecursive(it) },
                    onSourceChange = { viewModel.setSourceCreateDate(it) },
                    onBackupChange = { viewModel.setBackup(it) },
                    onToggleRow = { viewModel.toggleSelection(it) },
                    onOpenDetail = { viewModel.openDetail(it) },
                    onRestore = { viewModel.requestRestore() },
                    onFix = { viewModel.fixSelected() },
                    onCancel = { viewModel.cancelBatch() },
                )

                AppScreen.SETTINGS -> SettingsScreen(
                    appearance = state.settings.appearance,
                    recursiveDefault = state.settings.recursiveScan,
                    backupDefault = state.settings.backupBeforeWrite,
                    onBack = { viewModel.backFromSettings() },
                    onToggleAppearance = { viewModel.toggleAppearance() },
                    onRecursiveDefault = { viewModel.setRecursiveDefault(it) },
                    onBackupDefault = { viewModel.setBackupDefault(it) },
                    onOpenHistory = { viewModel.openHistory() },
                )

                AppScreen.HISTORY -> HistoryScreen(
                    jobs = state.history,
                    onBack = { viewModel.backFromHistory() },
                    onRefresh = { viewModel.refreshHistory() },
                    onRequestClear = { viewModel.requestClearHistory() },
                )
            }

            SnackbarHost(
                hostState = snackbarHostState,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(12.dp),
            )
        }

        // --- overlays ---------------------------------------------------------

        state.detailRow?.let { row ->
            FileDetailSheet(row = row, onDismiss = { viewModel.closeDetail() })
        }

        state.restorePrompt?.let { prompt ->
            AlertDialog(
                onDismissRequest = { viewModel.dismissRestorePrompt() },
                properties = DialogProperties(dismissOnClickOutside = false),
                containerColor = scheme.surfaceContainerHigh,
                icon = {
                    Icon(
                        imageVector = Icons.Rounded.Restore,
                        contentDescription = null,
                        tint = scheme.primary,
                    )
                },
                title = {
                    Text(
                        text = "Restore backups",
                        style = MaterialTheme.typography.titleLarge,
                        color = scheme.primary,
                        fontWeight = FontWeight.Bold,
                    )
                },
                text = {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            text = prompt.message,
                            style = MaterialTheme.typography.bodyLarge,
                            fontWeight = FontWeight.SemiBold,
                            color = scheme.onSurface,
                        )
                        Text(
                            text = "Each .bak will be copied back over its original. " +
                                "The backups stay in place unless you delete them afterwards.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = scheme.onSurfaceVariant,
                        )
                    }
                },
                confirmButton = {
                    Button(onClick = { viewModel.confirmRestore() }) {
                        Text("Restore")
                    }
                },
                dismissButton = {
                    TextButton(onClick = { viewModel.dismissRestorePrompt() }) {
                        Text("Cancel")
                    }
                },
            )
        }

        state.deletePrompt?.let { _ ->
            AlertDialog(
                onDismissRequest = { viewModel.keepBackups() },
                properties = DialogProperties(dismissOnClickOutside = false),
                containerColor = scheme.surfaceContainerHigh,
                title = {
                    Text(
                        text = "Backups",
                        style = MaterialTheme.typography.titleLarge,
                        color = scheme.primary,
                        fontWeight = FontWeight.Bold,
                    )
                },
                text = {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            text = "Restore complete.",
                            style = MaterialTheme.typography.bodyLarge,
                            fontWeight = FontWeight.SemiBold,
                            color = scheme.onSurface,
                        )
                        Text(
                            text = "Delete the .bak files now? Keeping them lets you " +
                                "restore again later.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = scheme.onSurfaceVariant,
                        )
                    }
                },
                confirmButton = {
                    Button(onClick = { viewModel.keepBackups() }) {
                        Text("Keep backups")
                    }
                },
                dismissButton = {
                    FilledTonalButton(onClick = { viewModel.deleteBackups() }) {
                        Text("Delete them")
                    }
                },
            )
        }

        if (state.clearHistoryPrompt) {
            AlertDialog(
                onDismissRequest = { viewModel.dismissClearHistory() },
                properties = DialogProperties(dismissOnClickOutside = false),
                containerColor = scheme.surfaceContainerHigh,
                title = {
                    Text(
                        text = "Clear history",
                        style = MaterialTheme.typography.titleLarge,
                        color = scheme.primary,
                        fontWeight = FontWeight.Bold,
                    )
                },
                text = {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text(
                            text = "Clear all recorded jobs?",
                            style = MaterialTheme.typography.bodyLarge,
                            fontWeight = FontWeight.SemiBold,
                            color = scheme.onSurface,
                        )
                        Text(
                            text = "Stored job records on this device are removed. " +
                                "Media files and backups are not touched.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = scheme.onSurfaceVariant,
                        )
                    }
                },
                confirmButton = {
                    Button(onClick = { viewModel.confirmClearHistory() }) {
                        Text("Clear all")
                    }
                },
                dismissButton = {
                    TextButton(onClick = { viewModel.dismissClearHistory() }) {
                        Text("Cancel")
                    }
                },
            )
        }
    }
}
