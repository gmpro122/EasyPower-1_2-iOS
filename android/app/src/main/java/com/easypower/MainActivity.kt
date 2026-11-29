package com.easypower

import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.wifi.WifiManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.text.InputFilter
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/** Startscherm: de grote aan/uit-knop, snelle acties, slaaptimer en media. Al het instellen zit in SettingsActivity. */
class MainActivity : BaseActivity() {

    private lateinit var statusText: TextView
    private lateinit var tapText: TextView
    private lateinit var orb: OrbView
    private lateinit var timerCard: LinearLayout
    private lateinit var timerIdle: LinearLayout
    private lateinit var timerActive: LinearLayout
    private lateinit var timerText: TextView
    private lateinit var mediaCard: LinearLayout
    private val quick = mutableMapOf<String, TextView>()
    private val timerPills = mutableMapOf<String, TextView>()

    // toestand van de pc
    private var online: Boolean? = null   // null = nog niet gecontroleerd
    private var pausedOnPc = false
    private var pcName = ""
    private var actions: Set<String> = emptySet()
    private var busy: String? = null      // wake / shutdown / restart / sleep
    private var busyUntil = 0L
    private var sawOffline = false

    // slaaptimer
    private var timerAction: String? = null
    private var timerEndsAt = 0L          // SystemClock.elapsedRealtime() waarop de timer afgaat
    private var chosenTimerAction = "shutdown"
    private val handler = Handler(Looper.getMainLooper())
    private val ticker = object : Runnable {
        override fun run() {
            renderTimer()
            handler.postDelayed(this, 1000)
        }
    }

    @Volatile private var pollGen = 0
    private var nsd: NsdManager? = null
    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private var multicastLock: WifiManager.MulticastLock? = null

    // ---- scherm opbouwen -------------------------------------------------------------------- //
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        pcName = str("pcname")
        chosenTimerAction = prefs.getString("timer_action", "shutdown") ?: "shutdown"

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(36), dp(20), dp(28))
        }
        val animated = mutableListOf<View>()

        // kop: logo + titel + instellingen
        val header = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        header.addView(ImageView(this).apply {
            setImageResource(R.drawable.ic_logo)
            layoutParams = LinearLayout.LayoutParams(dp(48), dp(48)).apply { rightMargin = dp(12) }
        })
        val titles = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            addView(text(getString(R.string.app_name), 22f, Theme.TEXT, true))
            addView(text(getString(R.string.subtitle), 13f, Theme.MUTED))
        }
        header.addView(titles)
        header.addView(text("⚙", 22f, Theme.TEXT).apply {
            gravity = Gravity.CENTER
            background = bg(Theme.CARD2, 22)
            contentDescription = getString(R.string.settings)
            layoutParams = LinearLayout.LayoutParams(dp(44), dp(44))
            setOnClickListener { openSettings() }
        })
        layout.addView(header)
        animated.add(header)

        // grote aan/uit-knop
        orb = OrbView(this).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(280))
            contentDescription = getString(R.string.app_name)
            setOnClickListener {
                animate().scaleX(0.93f).scaleY(0.93f).setDuration(80).withEndAction {
                    animate().scaleX(1f).scaleY(1f).setDuration(160).start()
                }.start()
                onOrb()
            }
        }
        layout.addView(orb)
        animated.add(orb)

        statusText = text("", 18f, Theme.TEXT, true).apply {
            gravity = Gravity.CENTER
            setPadding(dp(8), 0, dp(8), 0)
        }
        tapText = text("", 13f, Theme.MUTED).apply {
            gravity = Gravity.CENTER
            setPadding(dp(16), dp(2), dp(16), 0)
        }
        layout.addView(statusText)
        layout.addView(tapText)
        animated.add(statusText)

        // snelle acties: herstarten / slaapstand / vergrendelen (alleen als de pc aan staat)
        val actionRow = row()
        for ((cmd, label) in listOf("restart" to R.string.btn_restart, "sleep" to R.string.btn_sleep,
                                    "lock" to R.string.btn_lock)) {
            val b = button(getString(label), false) {
                if (cmd == "restart") confirmAction(cmd) else send(cmd)
            }
            quick[cmd] = b
            actionRow.addView(b, cell())
        }
        layout.addView(actionRow, fullWidth(bottomDp = 16, topDp = 18))
        animated.add(actionRow)

        // slaaptimer
        timerCard = card(getString(R.string.timer_title))
        timerIdle = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val pills = row().apply { setPadding(0, dp(10), 0, dp(4)) }
        for ((cmd, label) in listOf("shutdown" to R.string.timer_shutdown, "sleep" to R.string.timer_sleep)) {
            val p = pill(getString(label), false) { chooseTimerAction(cmd) }
            timerPills[cmd] = p
            pills.addView(p, LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ).apply { rightMargin = dp(8) })
        }
        timerIdle.addView(pills)
        val presets = row()
        for (m in listOf(15, 30, 45, 60)) {
            presets.addView(button(getString(R.string.min_fmt, m), false) { startTimer(m) }, cell())
        }
        timerIdle.addView(presets, fullWidth(topDp = 8))
        timerIdle.addView(button(getString(R.string.timer_other), false) { askTimerMinutes() },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                .apply { topMargin = dp(8); leftMargin = dp(4); rightMargin = dp(4) })
        timerActive = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        timerText = text("", 24f, Theme.ACCENT, true).apply { setPadding(0, dp(10), 0, dp(10)) }
        timerActive.addView(timerText)
        timerActive.addView(button(getString(R.string.timer_cancel), false) { send("timer_cancel") }, fullWidth())
        timerCard.addView(timerIdle)
        timerCard.addView(timerActive)
        layout.addView(timerCard, fullWidth(bottomDp = 12))
        animated.add(timerCard)
        chooseTimerAction(chosenTimerAction)

        // media
        mediaCard = card(getString(R.string.media_title))
        val playRow = row()
        val volRow = row()
        for ((cmd, glyph, desc) in listOf(
            Triple("prev", "⏮", R.string.media_prev), Triple("play_pause", "⏯", R.string.media_play),
            Triple("next", "⏭", R.string.media_next))) {
            playRow.addView(mediaButton(cmd, glyph, desc), cell())
        }
        for ((cmd, glyph, desc) in listOf(
            Triple("vol_down", "🔉", R.string.vol_down), Triple("mute", "🔇", R.string.mute),
            Triple("vol_up", "🔊", R.string.vol_up))) {
            volRow.addView(mediaButton(cmd, glyph, desc), cell())
        }
        mediaCard.addView(playRow, fullWidth(topDp = 10))
        mediaCard.addView(volRow, fullWidth(topDp = 8))
        layout.addView(mediaCard, fullWidth(bottomDp = 12))
        animated.add(mediaCard)

        showPage(layout, animated)
        render()
    }

    private fun mediaButton(cmd: String, glyph: String, desc: Int) =
        button(glyph, false) { send(cmd) }.apply {
            textSize = 20f
            contentDescription = getString(desc)
        }

    private fun openSettings() = startActivity(Intent(this, SettingsActivity::class.java))

    override fun onStart() {
        super.onStart()
        startDiscovery()
        startPolling()
        handler.post(ticker)
    }

    override fun onStop() {
        pollGen++ // stopt de statuscontrole-thread
        handler.removeCallbacks(ticker)
        stopDiscovery()
        super.onStop()
    }

    override fun onResume() {
        super.onResume()
        pcName = str("pcname") // kan gewijzigd zijn op het instellingenscherm
        render()
    }

    // ---- status van de pc volgen ------------------------------------------------------------ //
    private fun startPolling() {
        val my = ++pollGen
        Thread {
            while (my == pollGen) {
                val ip = str("ip")
                val port = prefs.getInt("port", Net.PORT)
                val h = if (ip.isEmpty()) null else Net.hello(ip, port, 1500)
                if (my != pollGen) break
                runOnUiThread { onHello(h) }
                try {
                    Thread.sleep(2500)
                } catch (_: InterruptedException) {
                }
            }
        }.start()
    }

    private fun onHello(h: Net.Hello?) {
        online = h != null
        if (str("ip").isNotEmpty()) PowerWidget.fromHello(applicationContext, h) // widget gelijk houden
        if (h != null) {
            pausedOnPc = !h.enabled
            actions = h.actions
            setTimer(h.timerAction, h.timerLeft)
            if (h.name.isNotEmpty() && h.name != pcName) {
                pcName = h.name
                prefs.edit().putString("pcname", h.name).apply()
            }
            if (Net.parseMac(h.mac) != null && h.mac != str("mac")) prefs.edit().putString("mac", h.mac).apply()
        }
        val b = busy
        if (b != null) {
            when (b) {
                "wake" -> if (online == true) busy = null
                "shutdown", "sleep" -> if (online == false) busy = null
                "restart" -> {
                    if (online == false) sawOffline = true else if (sawOffline) busy = null
                }
            }
            if (busy != null && System.currentTimeMillis() > busyUntil) {
                if (b == "wake") toast(R.string.wake_timeout, true)
                busy = null
            }
        }
        render()
    }

    private fun render() {
        val hasPc = str("ip").isNotEmpty()
        val name = pcName.ifEmpty { "PC" }
        val mode: Int
        val st: String
        val tap: String
        val col: Int
        when {
            !hasPc -> {
                mode = PcState.NONE; st = getString(R.string.st_nopc); tap = getString(R.string.tap_scan); col = Theme.TEXT
            }
            busy == "wake" -> {
                mode = PcState.BUSY; st = getString(R.string.st_waking); tap = getString(R.string.tap_waking); col = Theme.AMBER
            }
            busy == "shutdown" -> {
                mode = PcState.BUSY; st = getString(R.string.st_shutdown); tap = getString(R.string.tap_busy); col = Theme.AMBER
            }
            busy == "restart" -> {
                mode = PcState.BUSY; st = getString(R.string.st_restart); tap = getString(R.string.tap_busy); col = Theme.AMBER
            }
            busy == "sleep" -> {
                mode = PcState.BUSY; st = getString(R.string.st_sleep); tap = getString(R.string.tap_busy); col = Theme.AMBER
            }
            online == true -> {
                mode = PcState.ON
                st = getString(R.string.st_online, name)
                tap = getString(if (pausedOnPc) R.string.tap_paused else R.string.tap_shutdown)
                col = Theme.GREEN
            }
            else -> {
                mode = PcState.OFF; st = getString(R.string.st_offline); tap = getString(R.string.tap_wake); col = Theme.TEXT
            }
        }
        PcState.mode = mode
        statusText.text = st
        statusText.setTextColor(col)
        tapText.text = tap
        val ready = online == true && busy == null
        for ((cmd, q) in quick) {
            val on = ready && cmd in actions
            q.isEnabled = on
            q.alpha = if (on) 1f else 0.4f
        }
        timerCard.visibility = if (ready && "timer" in actions || timerAction != null && online == true)
            View.VISIBLE else View.GONE
        mediaCard.visibility = if (ready && "media" in actions) View.VISIBLE else View.GONE
        renderTimer()
    }

    // ---- slaaptimer ------------------------------------------------------------------------- //
    private fun setTimer(action: String?, leftSeconds: Int) {
        timerAction = action
        timerEndsAt = if (action != null) SystemClock.elapsedRealtime() + leftSeconds * 1000L else 0L
    }

    private fun chooseTimerAction(cmd: String) {
        chosenTimerAction = cmd
        prefs.edit().putString("timer_action", cmd).apply()
        for ((c, p) in timerPills) {
            val sel = c == cmd
            p.setTextColor(if (sel) android.graphics.Color.WHITE else Theme.TEXT)
            p.background = bg(if (sel) Theme.ACCENT else Theme.CARD2, 20)
        }
    }

    private fun actionName(cmd: String?) =
        getString(if (cmd == "sleep") R.string.timer_sleep else R.string.timer_shutdown)

    private fun renderTimer() {
        if (!::timerText.isInitialized) return
        val a = timerAction
        val active = a != null
        timerActive.visibility = if (active) View.VISIBLE else View.GONE
        timerIdle.visibility = if (active) View.GONE else View.VISIBLE
        if (active) {
            val left = ((timerEndsAt - SystemClock.elapsedRealtime()) / 1000L).coerceAtLeast(0L)
            val h = left / 3600
            val m = (left % 3600) / 60
            val s = left % 60
            val time = if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
            timerText.text = getString(R.string.timer_left, actionName(a), time)
        }
    }

    private fun startTimer(minutes: Int) {
        if (minutes !in 1..1440) {
            toast(R.string.timer_bad, true)
            return
        }
        send("timer:$chosenTimerAction:$minutes")
    }

    private fun askTimerMinutes() {
        val input = EditText(this).apply {
            hint = getString(R.string.timer_dialog_hint)
            inputType = InputType.TYPE_CLASS_NUMBER
            filters = arrayOf(InputFilter.LengthFilter(4))
            setText(prefs.getInt("timer_custom", 20).toString())
            selectAll()
        }
        val box = FrameLayout(this).apply {
            setPadding(dp(22), dp(8), dp(22), 0)
            addView(input)
        }
        AlertDialog.Builder(this)
            .setTitle(getString(R.string.timer_dialog_t, actionName(chosenTimerAction)))
            .setView(box)
            .setPositiveButton(R.string.start) { _, _ ->
                val m = input.text.toString().trim().toIntOrNull() ?: 0
                if (m in 1..1440) prefs.edit().putInt("timer_custom", m).apply()
                startTimer(m)
            }
            .setNegativeButton(R.string.cancel, null)
            .show()
    }

    // ---- bedienen --------------------------------------------------------------------------- //
    private fun onOrb() {
        if (str("ip").isEmpty()) {
            scanQr { render() }
            return
        }
        val b = busy
        if (online == true && b == null) {
            confirmAction("shutdown")
        } else if (b == null || b == "wake") {
            wake()
        } // anders: bezig met afsluiten/herstarten/slaapstand, negeer de tik
    }

    private fun wake() {
        val mac = str("mac")
        if (Net.parseMac(mac) == null) {
            toast(R.string.no_mac, true)
            return
        }
        val bc = str("bc")
        val ctx = applicationContext
        Thread { Net.wake(ctx, mac, bc) }.start()
        busy = "wake"
        busyUntil = System.currentTimeMillis() + 150_000
        PowerWidget.setState(applicationContext, PowerWidget.WAKING)
        toast(R.string.wake_sent)
        render()
    }

    private fun confirmAction(cmd: String) {
        val shutdown = cmd == "shutdown"
        AlertDialog.Builder(this)
            .setTitle(if (shutdown) R.string.confirm_shutdown_t else R.string.confirm_restart_t)
            .setMessage(getString(if (shutdown) R.string.confirm_shutdown_m else R.string.confirm_restart_m, pcName.ifEmpty { "PC" }))
            .setPositiveButton(R.string.yes) { _, _ -> send(cmd) }
            .setNegativeButton(R.string.cancel, null)
            .show()
    }

    private fun send(cmd: String) {
        val ip = str("ip")
        if (ip.isEmpty()) {
            toast(R.string.no_pc, true)
            return
        }
        val port = prefs.getInt("port", Net.PORT)
        val pin = str("pin")
        Thread {
            val res = Net.command(ip, port, pin, cmd)
            runOnUiThread { afterCommand(cmd, res) }
        }.start()
    }

    private fun afterCommand(cmd: String, res: String) {
        if (res == "ok") {
            when {
                cmd == "lock" -> toast(R.string.lock_sent)
                cmd == "timer_cancel" -> {
                    setTimer(null, 0)
                    toast(R.string.timer_cancelled)
                }
                cmd.startsWith("timer:") -> {
                    val parts = cmd.split(":")
                    val minutes = parts[2].toInt()
                    setTimer(parts[1], minutes * 60)
                    toastText(getString(R.string.timer_set, actionName(parts[1]), minutes))
                }
                cmd in listOf("shutdown", "restart", "sleep") -> {
                    if (cmd != "restart") PowerWidget.setState(applicationContext, PowerWidget.SHUTTING)
                    busy = cmd
                    busyUntil = System.currentTimeMillis() + if (cmd == "restart") 180_000 else 90_000
                    sawOffline = false
                }
                // media: geen melding, je hoort/ziet het resultaat op de pc
            }
        } else {
            toast(
                when (res) {
                    "pin" -> R.string.err_pin
                    "paused" -> R.string.err_paused
                    "disabled" -> R.string.err_disabled
                    "locked" -> R.string.err_locked
                    "offline" -> R.string.err_offline
                    "nouser" -> R.string.err_nouser
                    "unknown" -> R.string.err_update
                    else -> R.string.err_generic
                }, true
            )
        }
        render()
    }

    // ---- pc terugvinden als het IP-adres verandert (mDNS / NSD) ------------------------------ //
    @Suppress("DEPRECATION")
    private fun startDiscovery() {
        try {
            val wifi = applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            multicastLock = wifi.createMulticastLock("easypower").apply {
                setReferenceCounted(false)
                acquire()
            }
            val manager = getSystemService(Context.NSD_SERVICE) as NsdManager
            nsd = manager
            val l = object : NsdManager.DiscoveryListener {
                override fun onServiceFound(info: NsdServiceInfo) {
                    if (!info.serviceType.contains("_easypower")) return
                    manager.resolveService(info, object : NsdManager.ResolveListener {
                        override fun onServiceResolved(r: NsdServiceInfo) {
                            val host = r.host?.hostAddress ?: return
                            if (host.contains(":")) return // alleen IPv4
                            val name = r.attributes["name"]?.let { String(it) } ?: ""
                            // alleen een al gekoppelde pc bijwerken (op naam), nooit zomaar een nieuwe koppelen
                            if (name.isNotEmpty() && name == str("pcname") && host != str("ip")) {
                                runOnUiThread {
                                    val e = prefs.edit().putString("ip", host)
                                    if (r.port > 0) e.putInt("port", r.port)
                                    e.apply()
                                    render()
                                }
                            }
                        }

                        override fun onResolveFailed(info: NsdServiceInfo, code: Int) {}
                    })
                }

                override fun onServiceLost(info: NsdServiceInfo) {}
                override fun onDiscoveryStarted(type: String) {}
                override fun onDiscoveryStopped(type: String) {}
                override fun onStartDiscoveryFailed(type: String, code: Int) {}
                override fun onStopDiscoveryFailed(type: String, code: Int) {}
            }
            discoveryListener = l
            manager.discoverServices("_easypower._tcp.", NsdManager.PROTOCOL_DNS_SD, l)
        } catch (_: Exception) {
        }
    }

    private fun stopDiscovery() {
        try { discoveryListener?.let { nsd?.stopServiceDiscovery(it) } } catch (_: Exception) {}
        discoveryListener = null
        try { multicastLock?.release() } catch (_: Exception) {}
        multicastLock = null
    }
}
