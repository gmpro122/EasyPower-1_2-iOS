package com.easypower

import android.content.Context
import android.content.SharedPreferences
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.view.View
import kotlin.math.min
import kotlin.math.sin

/**
 * Thema's. Precies dezelfde paletten als de pc-app.
 * Standaard "aurora" = de kleuren van het app-icoon: roze, paars, cyaan en diep indigo.
 */
object Theme {
    class P(
        val light: Boolean, val bg: String, val card: String, val card2: String, val text: String,
        val muted: String, val accent: String, val accent2: String, val accent3: String,
        val green: String, val warn: String, val bad: String, val gray: String
    )

    val PRESETS = linkedMapOf(
        "aurora" to P(true, "#EEEAFB", "#FBFAFF", "#E5E0F6", "#2E2F6B", "#726F9A", "#8E7CF0", "#5BC4E8", "#F58FB4",
            "#27B79A", "#EE9F45", "#E5567F", "#C6C1E2"),
        "aurora_dark" to P(false, "#151230", "#1F1B42", "#2D2858", "#F2EFFF", "#A9A4D0", "#9D8CFF", "#5ED3F0", "#F58FB4",
            "#34D3A8", "#F5A94F", "#F2698E", "#413C74"),
        "midnight" to P(false, "#0B0E14", "#141925", "#1D2535", "#E6E9F2", "#8B93A7", "#6366F1", "#22D3EE", "#A78BFA",
            "#10B981", "#F59E0B", "#EF4444", "#3B4256"),
        "ocean" to P(false, "#08171F", "#0E2531", "#16394A", "#E4F4F8", "#86A9B8", "#1FA5E0", "#4FE0C8", "#6C8CFF",
            "#22C55E", "#F59E0B", "#EF4466", "#2D5568"),
        "sunset" to P(false, "#1C1117", "#2A1822", "#3B2332", "#FCEDEF", "#BE9AA6", "#F2607E", "#FFB067", "#C77DFF",
            "#2DD4A0", "#FBBF24", "#FF5A5F", "#5A3A4C"),
        "mint" to P(true, "#E5F5EE", "#F7FDFA", "#D2EBE0", "#16382F", "#5E8378", "#2DB58C", "#4AC5E3", "#8BD87A",
            "#1FA971", "#E8963A", "#E04F6B", "#B5D6CB")
    )
    val ACCENTS = listOf("#8E7CF0", "#F58FB4", "#5BC4E8", "#2DB58C", "#F5A04B", "#EF5B6F", "#3B82F6")

    var LIGHT = true
    var BG = 0
    var CARD = 0
    var CARD2 = 0
    var TEXT = 0
    var MUTED = 0
    var ACCENT = 0
    var ACCENT2 = 0
    var ACCENT3 = 0
    var GREEN = 0
    var AMBER = 0
    var BAD = 0
    var GRAY = 0
    var IDLE = 0

    /** Leest het gekozen thema (+ optionele accentkleur). Aanroepen vóór het bouwen van de interface. */
    fun load(prefs: SharedPreferences) {
        val p = PRESETS[prefs.getString("theme", "aurora")] ?: PRESETS.getValue("aurora")
        val accent = prefs.getString("accent", "") ?: ""
        LIGHT = p.light
        BG = Color.parseColor(p.bg)
        CARD = Color.parseColor(p.card)
        CARD2 = Color.parseColor(p.card2)
        TEXT = Color.parseColor(p.text)
        MUTED = Color.parseColor(p.muted)
        ACCENT = Color.parseColor(accent.ifEmpty { p.accent })
        ACCENT2 = Color.parseColor(p.accent2)
        ACCENT3 = Color.parseColor(p.accent3)
        GREEN = Color.parseColor(p.green)
        AMBER = Color.parseColor(p.warn)
        BAD = Color.parseColor(p.bad)
        GRAY = Color.parseColor(p.gray)
        IDLE = lerp(GRAY, MUTED, 0.55f)
    }

    fun lerp(a: Int, b: Int, t: Float): Int {
        val k = t.coerceIn(0f, 1f)
        return Color.rgb(
            (Color.red(a) + (Color.red(b) - Color.red(a)) * k).toInt(),
            (Color.green(a) + (Color.green(b) - Color.green(a)) * k).toInt(),
            (Color.blue(a) + (Color.blue(b) - Color.blue(a)) * k).toInt()
        )
    }
}

/** Wat de grote knop laat zien. Wordt door MainActivity gezet. */
object PcState {
    const val NONE = 0     // nog geen pc gekoppeld
    const val OFF = 1      // pc is uit / niet bereikbaar
    const val BUSY = 2     // bezig met aanzetten / afsluiten / herstarten / slaapstand
    const val ON = 3       // pc staat aan

    @Volatile var mode = NONE
}

/** Grote aan/uit-knop: pulseert groen als de pc aan is, grijs als hij uit is, oranje met draaiende boog als er iets gebeurt. */
class OrbView(ctx: Context) : View(ctx) {
    private var t = 0f
    private var color = Theme.ACCENT
    private val dp = resources.displayMetrics.density
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 2f * dp }
    private val glyph = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE; style = Paint.Style.STROKE; strokeCap = Paint.Cap.ROUND
    }
    private val rect = RectF()

    override fun onDraw(c: Canvas) {
        t += 0.033f
        val mode = PcState.mode
        val target = when (mode) {
            PcState.NONE -> Theme.ACCENT
            PcState.OFF -> Theme.IDLE
            PcState.BUSY -> Theme.AMBER
            else -> Theme.GREEN
        }
        color = Theme.lerp(color, target, 0.12f)

        val cx = width / 2f
        val cy = height / 2f
        val base = min(width, height) * 0.22f
        val speed = if (mode == PcState.BUSY) 4f else 2f
        val breathe = when (mode) {
            PcState.ON -> 5f * dp
            PcState.OFF -> 2f * dp
            else -> 3.5f * dp
        }

        for (i in 0..2) {
            val r = base * (1.35f + 0.24f * i) + sin(t * speed + i * 0.9f) * breathe
            ring.color = color
            ring.alpha = (110 - i * 32)
            c.drawCircle(cx, cy, r, ring)
        }
        val r = base + sin(t * 3f) * 1.5f * dp
        fill.color = color
        c.drawCircle(cx, cy, r, fill)
        ring.color = Theme.lerp(color, Color.WHITE, 0.3f)
        ring.alpha = 255
        c.drawCircle(cx, cy, r, ring)

        if (mode == PcState.BUSY) { // draaiende boog
            rect.set(cx - r - 10 * dp, cy - r - 10 * dp, cx + r + 10 * dp, cy + r + 10 * dp)
            glyph.strokeWidth = 3.5f * dp
            c.drawArc(rect, t * 240f, 90f, false, glyph)
        }
        drawPower(c, cx, cy, base)
        postInvalidateOnAnimation()
    }

    /** Aan/uit-symbool: cirkel met opening aan de bovenkant + een streepje. */
    private fun drawPower(c: Canvas, cx: Float, cy: Float, base: Float) {
        val k = base / 60f
        val r = 24f * k
        glyph.strokeWidth = 5.5f * k
        rect.set(cx - r, cy - r + 3 * k, cx + r, cy + r + 3 * k)
        c.drawArc(rect, 305f, 290f, false, glyph) // begint rechtsboven, loopt de klok rond, eindigt linksboven
        c.drawLine(cx, cy - r - 6 * k, cx, cy - 4 * k, glyph)
    }
}

/** Kleine ronde kleurknop voor de thema- en accentkeuze. */
class SwatchView(ctx: Context, private val outer: Int, private val inner: Int?, private val selected: Boolean) : View(ctx) {
    private val dp = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)

    override fun onDraw(c: Canvas) {
        val cx = width / 2f
        val cy = height / 2f
        val r = min(width, height) / 2f - 4f * dp
        paint.style = Paint.Style.FILL
        paint.color = outer
        c.drawCircle(cx, cy, r, paint)
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = (if (selected) 3f else 1f) * dp
        paint.color = if (selected) Theme.TEXT else Theme.GRAY
        c.drawCircle(cx, cy, r, paint)
        if (inner != null) {
            paint.style = Paint.Style.FILL
            paint.color = inner
            c.drawCircle(cx, cy, r * 0.45f, paint)
        }
    }
}
