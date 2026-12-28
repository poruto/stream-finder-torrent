package org.poruto.streamfinder

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity

class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView
    private lateinit var progress: ProgressBar
    private lateinit var errorView: TextView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        val container = findViewById<FrameLayout>(R.id.root)
        web = WebView(this)
        progress = findViewById(R.id.progress)
        errorView = findViewById(R.id.error)
        container.addView(web, 0)

        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            userAgentString += " StreamFinderTV" // turns on static/js/remote.js
            mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            // TV remotes have no hover; keep the site's own focus styles usable.
            forceRenderALayout()
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onProgressChanged(view: WebView?, newProgress: Int) {
                progress.visibility = if (newProgress < 100) View.VISIBLE else View.GONE
                progress.progress = newProgress
            }
        }
        web.webViewClient = object : android.webkit.WebViewClient() {
            /** Links out of the app (trailers) open in their own app, YouTube for example. */
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (request.url.host == "127.0.0.1") return false
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(request.url.toString())))
                } catch (_: ActivityNotFoundException) {
                    Toast.makeText(this@MainActivity, R.string.no_app_for_link, Toast.LENGTH_LONG).show()
                }
                return true
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                super.onPageFinished(view, url)
                errorView.visibility = View.GONE
            }
        }

        // A focused WebView gets the D-pad keys by itself. Never re-dispatch them to it
        // from a key listener or onKeyDown: that recursed until the app crashed.
        web.requestFocus()

        val serviceIntent = Intent(this, ServerService::class.java)
        startForegroundService(serviceIntent)

        // Wait for the server, then load it. Retry a few times while it boots.
        waitForServerAndLoad()
    }

    private fun waitForServerAndLoad() {
        Thread {
            var ok = false
            for (i in 1..40) {
                try {
                    val url = java.net.URL("http://127.0.0.1:5000/api/healthz")
                    val conn = url.openConnection() as java.net.HttpURLConnection
                    conn.connectTimeout = 2000
                    conn.readTimeout = 2000
                    ok = conn.responseCode in 200..399
                    conn.disconnect()
                    if (ok) break
                } catch (_: Exception) {
                }
                Thread.sleep(1000)
            }
            runOnUiThread {
                if (ok) {
                    web.loadUrl("http://127.0.0.1:5000/")
                } else {
                    errorView.text = getString(R.string.server_failed)
                    errorView.visibility = View.VISIBLE
                }
            }
        }.start()
    }

    /** Back closes what is open on the page, then goes a page back, then leaves the app. */
    override fun onBackPressed() {
        web.evaluateJavascript("window.SF && SF.back ? SF.back() : false") { result ->
            when {
                result == "true" -> Unit
                result != "\"exit\"" && web.canGoBack() -> web.goBack()
                else -> finish()
            }
        }
    }

    override fun onDestroy() {
        web.destroy()
        super.onDestroy()
    }

    private fun WebSettings.forceRenderALayout() {
        // Enable the layout viewport so phone-designed CSS scales sanely on TVs.
        useWideViewPort = true
        loadWithOverviewMode = true
    }
}