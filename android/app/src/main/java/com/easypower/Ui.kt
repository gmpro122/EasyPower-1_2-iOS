package com.easypower

import android.app.Activity
import android.content.Context
import android.content.SharedPreferences
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning

/**
 * Gedeelde basis voor het startscherm en het instellingenscherm:
 * thema, taal, kleine bouwstenen voor de interface en koppelen met de QR-code.
 */
abstract class BaseActivity : Activity() {

    protected lateinit var prefs: SharedPreferences

    /** Thema + accent + taal waarmee dit scherm gebouwd is (om te zien of het opnieuw moet). */
    private var look = ""

    override fun attachBaseContext(base: Context) = super.attachBaseContext(Lang.wrap(base))

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefs = getSharedPreferences("prefs", Context.MODE_PRIVATE)
        Theme.load(prefs)
        look = currentLook()
        window.statusBarColor = Theme.BG
        window.navigationBarColor = Theme.BG
        @Suppress("DEPRECATION")
        window.decorView.systemUiVisibility = if (Theme.LIGHT)
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR else 0
    }

    override fun onResume() {
        super.onResume()
        if (currentLook() != look) recreate() // thema of taal gewijzigd op het instellingenscherm
    }

    private fun currentLook() =
        "${prefs.getString("theme", "")}|${prefs.getString("accent", "")}|${Lang.current(this)}"

    // ---- kleine bouwstenen ------------------------------------------------------------------- //
    fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    fun bg(color: Int, radiusDp: Int) = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radiusDp).toFloat()
    }

    fun text(t: String, size: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = t
        textSize = size
        setTextColor(color)
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    fun card(title: String): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        background = bg(Theme.CARD, 22)
        setPadding(dp(18), dp(16), dp(18), dp(16))
        addView(text(title, 15f, Theme.TEXT, true))
    }

    fun button(label: String, filled: Boolean, onClick: () -> Unit) =
        text(label, 14f, if (filled) Color.WHITE else Theme.TEXT, true).apply {
            gravity = Gravity.CENTER
            background = bg(if (filled) Theme.ACCENT else Theme.CARD2, 14)
            setPadding(dp(12), dp(12), dp(12), dp(12))
            setOnClickListener { onClick() }
        }

    /** Kleine knop die aan of uit kan staan (taal, timer-actie). */
    fun pill(label: String, selected: Boolean, onClick: () -> Unit) =
        text(label, 13f, if (selected) Color.WHITE else Theme.TEXT, true).apply {
            gravity = Gravity.CENTER
            background = bg(if (selected) Theme.ACCENT else Theme.CARD2, 20)
            setPadding(dp(14), dp(8), dp(14), dp(8))
            setOnClickListener { onClick() }
        }

    fun styleEdit(e: EditText) {
        e.setTextColor(Theme.TEXT)
        e.setHintTextColor(Theme.MUTED)
        e.background = bg(Theme.CARD2, 14)
        e.setPadding(dp(14), dp(12), dp(14), dp(12))
        e.setSingleLine()
        e.layoutParams = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(10) }
    }

    fun fullWidth(bottomDp: Int = 0, topDp: Int = 0) = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
    ).apply { bottomMargin = dp(bottomDp); topMargin = dp(topDp) }

    fun cell() = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        .apply { leftMargin = dp(4); rightMargin = dp(4) }

    fun row() = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }

    fun toast(res: Int, long: Boolean = false) =
        Toast.makeText(this, res, if (long) Toast.LENGTH_LONG else Toast.LENGTH_SHORT).show()

    fun toastText(t: String) = Toast.makeText(this, t, Toast.LENGTH_SHORT).show()

    fun str(key: String) = prefs.getString(key, "") ?: ""

    /** Zet de inhoud in een scrollbaar scherm en laat de blokken één voor één binnenschuiven. */
    fun showPage(layout: LinearLayout, animated: List<View>) {
        setContentView(ScrollView(this).apply {
            setBackgroundColor(Theme.BG)
            addView(layout)
        })
        animated.forEachIndexed { i, v ->
            v.alpha = 0f
            v.translationY = dp(36).toFloat()
            v.animate().alpha(1f).translationY(0f).setStartDelay(60L * i).setDuration(420).start()
        }
    }

    // ---- koppelen met QR-code --------------------------------------------------------------- //
    fun scanQr(onLinked: () -> Unit) {
        try {
            val options = GmsBarcodeScannerOptions.Builder()
                .setBarcodeFormats(Barcode.FORMAT_QR_CODE)
                .build()
            GmsBarcodeScanning.getClient(this, options).startScan()
                .addOnSuccessListener { if (saveQr(it.rawValue)) onLinked() }
                .addOnFailureListener { e ->
                    val cancelled = e.message?.contains("cancel", ignoreCase = true) ?: true
                    if (!cancelled) toast(R.string.scan_failed, true)
                }
        } catch (_: Exception) {
            toast(R.string.scan_failed, true)
        }
    }

    /** QR-inhoud: easypower://connect?ip=192.168.1.20&port=5050&pin=123456&mac=AA%3ABB..&bc=192.168.1.255&name=MIJN-PC */
    private fun saveQr(raw: String?): Boolean {
        val uri = try { Uri.parse(raw ?: "") } catch (_: Exception) { null }
        val ip = uri?.getQueryParameter("ip") ?: ""
        if (uri == null || uri.scheme != "easypower" || ip.isEmpty()) {
            toast(R.string.bad_qr, true)
            return false
        }
        prefs.edit()
            .putString("ip", ip)
            .putString("pin", uri.getQueryParameter("pin") ?: "")
            .putString("mac", uri.getQueryParameter("mac") ?: "")
            .putInt("port", uri.getQueryParameter("port")?.toIntOrNull() ?: Net.PORT)
            .putString("bc", uri.getQueryParameter("bc") ?: "")
            .putString("pcname", uri.getQueryParameter("name") ?: "")
            .apply()
        toast(R.string.qr_ok)
        return true
    }
}
