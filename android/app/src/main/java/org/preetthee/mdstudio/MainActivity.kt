package org.preetthee.mdstudio

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.viewmodel.compose.viewModel
import org.preetthee.mdstudio.ui.MdStudioApp
import org.preetthee.mdstudio.ui.MdStudioViewModel

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val viewModel: MdStudioViewModel = viewModel()
            MdStudioApp(viewModel)
        }
    }
}
