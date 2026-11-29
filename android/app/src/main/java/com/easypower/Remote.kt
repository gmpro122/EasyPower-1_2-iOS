package com.easypower

import android.content.Context
import android.content.SharedPreferences

/**
 * De gekoppelde pc bedienen vanuit plekken zonder het startscherm: de Quick Settings-tegel en de widget.
 * Alle functies behalve prefs/linked/errorRes doen netwerkverkeer: roep ze NOOIT aan vanaf de hoofdthread.
 */
object Remote {
    fun prefs(ctx: Context): SharedPreferences = ctx.getSharedPreferences("prefs", Context.MODE_PRIVATE)

    fun linked(ctx: Context) = (prefs(ctx).getString("ip", "") ?: "").isNotEmpty()

    fun pcName(ctx: Context) = (prefs(ctx).getString("pcname", "") ?: "").ifEmpty { "PC" }

    /** Statuscheck: null = pc uit, niet bereikbaar of niet gekoppeld. */
    fun status(ctx: Context): Net.Hello? {
        val p = prefs(ctx)
        val ip = p.getString("ip", "") ?: ""
        if (ip.isEmpty()) return null
        return Net.hello(ip, p.getInt("port", Net.PORT), 1500)
    }

    /** Wekpakket sturen. False als het MAC-adres onbekend is. */
    fun wake(ctx: Context): Boolean {
        val p = prefs(ctx)
        val mac = p.getString("mac", "") ?: ""
        if (Net.parseMac(mac) == null) return false
        Net.wake(ctx.applicationContext, mac, p.getString("bc", "") ?: "")
        return true
    }

    fun command(ctx: Context, cmd: String): String {
        val p = prefs(ctx)
        val ip = p.getString("ip", "") ?: ""
        if (ip.isEmpty()) return "offline"
        return Net.command(ip, p.getInt("port", Net.PORT), p.getString("pin", "") ?: "", cmd)
    }

    fun errorRes(res: String): Int = when (res) {
        "pin" -> R.string.err_pin
        "paused" -> R.string.err_paused
        "disabled" -> R.string.err_disabled
        "locked" -> R.string.err_locked
        "offline" -> R.string.err_offline
        "nouser" -> R.string.err_nouser
        "unknown" -> R.string.err_update
        else -> R.string.err_generic
    }
}
