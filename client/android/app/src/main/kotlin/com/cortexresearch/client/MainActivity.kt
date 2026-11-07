package com.cortexresearch.client

import android.content.Intent
import android.os.Bundle
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/** Meneruskan callback recovery tanpa mencatat URL atau kode autentikasi. */
class MainActivity : FlutterActivity() {
    /** Menyamakan latar window dengan snapshot visual sebelum pemulihan sesi. */
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        StartupAppearance(this).applyWindow()
    }

    private var linkChannel: MethodChannel? = null

    /** Menyediakan intent awal satu kali setelah engine Flutter tersedia. */
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        StartupAppearance(this).configure(flutterEngine)
        ReaderExternalLinks(this).configure(flutterEngine)
        linkChannel = MethodChannel(flutterEngine.dartExecutor.binaryMessenger,
            "com.cortexresearch.client/auth_links").also { channel ->
            channel.setMethodCallHandler { call, result ->
                if (call.method == "initialLink") {
                    result.success(recoveryLink(intent))
                    intent?.data = null
                } else result.notImplemented()
            }
        }
    }

    /** Meneruskan intent saat aplikasi berjalan dengan launch mode singleTop. */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        recoveryLink(intent)?.let { linkChannel?.invokeMethod("onLink", it) }
    }

    /** Membatasi channel hanya pada intent VIEW untuk callback aplikasi. */
    private fun recoveryLink(intent: Intent?): String? {
        val uri = intent?.data ?: return null
        return if (intent.action == Intent.ACTION_VIEW &&
            uri.scheme == "com.cortexresearch.client" && uri.host == "auth" &&
            uri.path == "/recovery") uri.toString() else null
    }
}
