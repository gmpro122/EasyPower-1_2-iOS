package com.easypower

import android.graphics.Color
import android.os.Bundle
import android.text.Editable
import android.text.InputFilter
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView

/** Instellingen: pc koppelen (QR / pincode / adres / MAC), thema, taal. Het startscherm blijft zo rustig. */
class SettingsActivity : BaseActivity() {

    private lateinit var ipField: EditText
    private lateinit var pinField: EditText
    private lateinit var macField: EditText
    private lateinit var pcText: TextView

    /** Slaat een invoerveld meteen op, zodat er nooit iets verloren gaat. */
    private fun watch(e: EditText, key: String) {
        e.addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
            override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) {}
            override fun afterTextChanged(s: Editable?) {
                prefs.edit().putString(key, s?.toString()?.trim() ?: "").apply()
                renderPc()
            }
        })
    }

    /** Een rij ronde kleurknoppen die de breedte gelijk verdelen. */
    private fun swatchRow(items: List<Triple<Int, Int?, Boolean>>, onPick: (Int) -> Unit): LinearLayout =
        LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(10) }
            items.forEachIndexed { i, (outer, inner, selected) ->
                addView(SwatchView(context, outer, inner, selected).apply {
                    layoutParams = LinearLayout.LayoutParams(0, dp(42), 1f)
                    setOnClickListener { onPick(i) }
                })
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(36), dp(20), dp(28))
        }
        val animated = mutableListOf<View>()

        // kop: terug + titel
        val header = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        header.addView(text("←", 22f, Theme.TEXT, true).apply {
            gravity = Gravity.CENTER
            background = bg(Theme.CARD2, 22)
            contentDescription = getString(R.string.back)
            layoutParams = LinearLayout.LayoutParams(dp(44), dp(44)).apply { rightMargin = dp(12) }
            setOnClickListener { finish() }
        })
        header.addView(text(getString(R.string.settings), 22f, Theme.TEXT, true))
        layout.addView(header, fullWidth(bottomDp = 18))
        animated.add(header)

        // computer: QR / pincode / adres / MAC
        val pc = card(getString(R.string.section_pc))
        pcText = text("", 13f, Theme.MUTED).apply { setPadding(0, dp(6), 0, 0) }
        pc.addView(pcText)
        pc.addView(text(getString(R.string.pair_hint), 12f, Theme.MUTED).apply { setPadding(0, dp(4), 0, 0) })
        pc.addView(button(getString(R.string.scan_qr), true) { scanQr { fillFields() } }, fullWidth(topDp = 12))
        pinField = EditText(this).apply {
            hint = getString(R.string.pin_hint)
            inputType = InputType.TYPE_CLASS_NUMBER
            filters = arrayOf(InputFilter.LengthFilter(6))
        }
        ipField = EditText(this).apply { hint = getString(R.string.ip_hint) }
        macField = EditText(this).apply {
            hint = getString(R.string.mac_hint)
            filters = arrayOf(InputFilter.LengthFilter(17))
        }
        for (f in listOf(pinField, ipField, macField)) {
            styleEdit(f)
            pc.addView(f)
        }
        fillFields()
        watch(pinField, "pin")
        watch(ipField, "ip")
        watch(macField, "mac")
        pc.addView(text(getString(R.string.wol_hint), 12f, Theme.MUTED).apply { setPadding(0, dp(12), 0, 0) })
        layout.addView(pc, fullWidth(bottomDp = 12))
        animated.add(pc)

        // thema
        val tc = card(getString(R.string.section_theme))
        val names = Theme.PRESETS.keys.toList()
        val current = prefs.getString("theme", "aurora") ?: "aurora"
        tc.addView(swatchRow(names.map {
            val p = Theme.PRESETS.getValue(it)
            Triple(Color.parseColor(p.bg), Color.parseColor(p.accent) as Int?, it == current)
        }) { i ->
            prefs.edit().putString("theme", names[i]).putString("accent", "").apply() // een preset heeft zijn eigen accent
            recreate()
        })
        tc.addView(text(getString(R.string.accent), 12f, Theme.MUTED).apply { setPadding(0, dp(12), 0, 0) })
        val currentAccent = prefs.getString("accent", "") ?: ""
        tc.addView(swatchRow(Theme.ACCENTS.map {
            Triple(Color.parseColor(it), null as Int?, it.equals(currentAccent, ignoreCase = true))
        }) { i ->
            prefs.edit().putString("accent", Theme.ACCENTS[i]).apply()
            recreate()
        })
        layout.addView(tc, fullWidth(bottomDp = 12))
        animated.add(tc)

        // taal + versie
        val gc = card(getString(R.string.section_general))
        val langs = row().apply { setPadding(0, dp(10), 0, 0) }
        for ((label, code) in listOf("Nederlands" to "nl", "English" to "en")) {
            val selected = Lang.current(this) == code
            langs.addView(pill(label, selected) {
                if (!selected) {
                    prefs.edit().putString("lang", code).apply()
                    recreate()
                }
            }, LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { rightMargin = dp(8) })
        }
        gc.addView(langs)
        gc.addView(text(getString(R.string.version, BuildConfigVersion.NAME), 12f, Theme.MUTED).apply {
            setPadding(0, dp(14), 0, 0)
        })
        layout.addView(gc, fullWidth(bottomDp = 12))
        animated.add(gc)

        showPage(layout, animated)
        renderPc()
    }

    /** Velden vullen vanuit de opgeslagen waarden (ook na het scannen van de QR-code). */
    private fun fillFields() {
        pinField.setText(str("pin"))
        ipField.setText(str("ip"))
        macField.setText(str("mac"))
        renderPc()
    }

    private fun renderPc() {
        if (!::pcText.isInitialized) return
        val name = str("pcname").ifEmpty { "PC" }
        pcText.text = if (str("ip").isNotEmpty()) getString(R.string.pc_linked, name, str("ip"))
        else getString(R.string.pc_none)
    }
}

/** Versienaam van de app (los van BuildConfig, zodat er geen extra Gradle-instelling nodig is). */
object BuildConfigVersion {
    const val NAME = "1.1"
}
