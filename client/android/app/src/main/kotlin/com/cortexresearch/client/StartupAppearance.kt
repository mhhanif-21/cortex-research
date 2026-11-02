package com.cortexresearch.client

import android.app.Activity
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.Build
import android.view.View
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/** Menyimpan metadata visual nonrahasia dan menyelaraskan window sebelum frame Flutter. */
class StartupAppearance(private val activity: Activity) {
    private val preferences = activity.getSharedPreferences("cortex.startup_appearance", 0)
    private val keys = listOf("theme_mode", "color_theme", "font_family", "font_size")

    /** Menerapkan warna terakhir tanpa membaca token, profil atau data akun. */
    fun applyWindow() {
        val background = preferences.getInt("background", Color.rgb(20, 23, 28))
        val dark = preferences.getString("theme_mode", "dark") == "dark"
        activity.window.setBackgroundDrawable(ColorDrawable(background))
        activity.window.statusBarColor = background
        activity.window.navigationBarColor = background
        var flags = activity.window.decorView.systemUiVisibility
        if (Build.VERSION.SDK_INT >= 23) {
            flags = if (dark) flags and View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR.inv()
                else flags or View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
        }
        if (Build.VERSION.SDK_INT >= 26) {
            flags = if (dark) flags and View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR.inv()
                else flags or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        }
        activity.window.decorView.systemUiVisibility = flags
    }

    /** Menghubungkan snapshot katalog ke Flutter dengan urutan pesan platform yang sama. */
    fun configure(engine: FlutterEngine) {
        MethodChannel(engine.dartExecutor.binaryMessenger,
            "com.cortexresearch.client/appearance").setMethodCallHandler { call, result ->
            when (call.method) {
                "load" -> result.success(if (preferences.contains("theme_mode"))
                    keys.associateWith { preferences.getString(it, null) } else null)
                "save" -> {
                    val values = call.arguments as? Map<*, *>
                    val mode = values?.get("theme_mode") as? String
                    val palette = values?.get("color_theme") as? String
                    if (mode !in listOf("light", "dark") || palette !in listOf("cortex", "parchment", "indigo")) {
                        result.error("invalid_appearance", "Appearance catalog value is invalid", null)
                    } else {
                        val edit = preferences.edit()
                        keys.forEach { edit.putString(it, values?.get(it) as? String) }
                        (values?.get("background") as? Number)?.let { edit.putInt("background", it.toInt()) }
                        edit.apply()
                        applyWindow()
                        result.success(null)
                    }
                }
                "clear" -> { preferences.edit().clear().apply(); applyWindow(); result.success(null) }
                else -> result.notImplemented()
            }
        }
    }
}
