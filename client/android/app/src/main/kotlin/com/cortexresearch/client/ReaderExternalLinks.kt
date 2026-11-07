/** Boundary native untuk membuka tautan sumber HTTPS dari Reader terautentikasi. */
package com.cortexresearch.client

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/** Membuka tautan sumber Reader melalui aplikasi HTTPS yang tersedia pada perangkat. */
class ReaderExternalLinks(private val activity: Activity) {
    /** Memeriksa origin kembali sebelum meneruskan URL dari Flutter ke Android. */
    fun configure(engine: FlutterEngine) {
        MethodChannel(engine.dartExecutor.binaryMessenger,
            "com.cortexresearch.client/reader_links").setMethodCallHandler { call, result ->
            if (call.method != "open") {
                result.notImplemented()
                return@setMethodCallHandler
            }
            val value = call.arguments as? String
            val uri = value?.let { Uri.parse(it) }
            if (uri == null || uri.scheme != "https" || uri.userInfo != null ||
                uri.host !in setOf("arxiv.org", "github.com", "doi.org")) {
                result.error("INVALID_LINK", "This source link is not supported.", null)
                return@setMethodCallHandler
            }
            try {
                activity.startActivity(Intent(Intent.ACTION_VIEW, uri).addCategory(Intent.CATEGORY_BROWSABLE))
                result.success(null)
            } catch (error: ActivityNotFoundException) {
                result.error("LINK_UNAVAILABLE", "No app is available to open this link.", null)
            }
        }
    }
}
