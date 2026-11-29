package com.easypower

import android.content.Context
import android.content.res.Configuration
import android.net.wifi.WifiManager
import org.json.JSONObject
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.util.Locale
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** Taal: de eigen keuze (opgeslagen), anders de taal van de telefoon (Nederlands of Engels). */
object Lang {
    fun current(base: Context): String {
        val saved = base.getSharedPreferences("prefs", Context.MODE_PRIVATE).getString("lang", null)
        if (saved != null) return saved
        return if (Locale.getDefault().language == "nl") "nl" else "en"
    }

    fun wrap(base: Context): Context {
        val cfg = Configuration(base.resources.configuration)
        cfg.setLocale(Locale(current(base)))
        return base.createConfigurationContext(cfg)
    }
}

/**
 * Praat met de Easy Power pc-app (zie pc/core.py voor het volledige protocol) en stuurt Wake-on-LAN-pakketten.
 * Alle functies hier doen netwerkverkeer: roep ze NOOIT aan vanaf de hoofdthread.
 */
object Net {
    const val PORT = 5050

    /**
     * Wat de pc meldt bij elke verbinding.
     * actions: toegestane stroomacties + "media" en "timer" als die beschikbaar zijn.
     * timerAction / timerLeft: lopende slaaptimer (actie en resterende seconden), of null / 0.
     */
    class Hello(
        val name: String, val mac: String, val nonce: String, val enabled: Boolean,
        val actions: Set<String>, val timerAction: String?, val timerLeft: Int
    )

    private val OLD_ACTIONS = setOf("shutdown", "restart", "sleep", "lock")

    private fun parseHello(line: String?): Hello? {
        if (line == null) return null
        return try {
            val j = JSONObject(line)
            if (j.optString("app") != "easypower") return null
            val arr = j.optJSONArray("actions")
            val actions = if (arr == null) OLD_ACTIONS else (0 until arr.length()).map { arr.optString(it) }.toSet()
            val t = j.optJSONObject("timer")
            Hello(
                j.optString("name"), j.optString("mac"), j.optString("nonce"), j.optBoolean("enabled", true),
                actions, t?.optString("action")?.ifEmpty { null }, t?.optInt("left", 0) ?: 0
            )
        } catch (_: Exception) {
            null
        }
    }

    /** Statuscheck: geeft iets terug als de pc-app bereikbaar is, anders null. */
    fun hello(ip: String, port: Int, timeoutMs: Int): Hello? {
        return try {
            Socket().use { s ->
                s.connect(InetSocketAddress(ip, port), timeoutMs)
                s.soTimeout = timeoutMs
                parseHello(BufferedReader(InputStreamReader(s.getInputStream())).readLine())
            }
        } catch (_: Exception) {
            null
        }
    }

    /** HMAC-SHA256 (sleutel = pincode, bericht = "nonce:cmd") als hex met kleine letters. Zelfde als pc/core.py sign(). */
    fun hmacHex(pin: String, nonce: String, cmd: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(pin.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        val out = mac.doFinal("$nonce:$cmd".toByteArray(Charsets.UTF_8))
        return out.joinToString("") { "%02x".format(it) }
    }

    /**
     * Stuurt een commando: auth, shutdown, restart, sleep, lock, play_pause, next, prev, vol_up, vol_down, mute,
     * timer:<shutdown|sleep>:<minuten> of timer_cancel.
     * Geeft "ok" of een foutcode: pin, paused, disabled, locked, unknown, nouser, bad, offline, error.
     */
    fun command(ip: String, port: Int, pin: String, cmd: String): String {
        if (pin.isEmpty()) return "pin"
        return try {
            Socket().use { s ->
                s.connect(InetSocketAddress(ip, port), 2500)
                s.soTimeout = 5000 // een foute pincode wordt bewust 1 seconde vertraagd
                val reader = BufferedReader(InputStreamReader(s.getInputStream()))
                val hello = parseHello(reader.readLine()) ?: return@use "error"
                val req = JSONObject().put("cmd", cmd).put("sig", hmacHex(pin, hello.nonce, cmd))
                val out = s.getOutputStream()
                out.write((req.toString() + "\n").toByteArray(Charsets.UTF_8))
                out.flush()
                val reply = reader.readLine() ?: return@use "error"
                val j = JSONObject(reply)
                if (j.optBoolean("ok")) "ok" else j.optString("err", "error")
            }
        } catch (_: IOException) {
            "offline"
        } catch (_: Exception) {
            "error"
        }
    }

    // ---- Wake-on-LAN ------------------------------------------------------------------------- //

    /** "AA:BB:CC:DD:EE:FF" (of met streepjes) -> 6 bytes, of null als het geen geldig MAC-adres is. */
    fun parseMac(mac: String): ByteArray? {
        val parts = mac.trim().split(":", "-")
        if (parts.size != 6) return null
        val out = ByteArray(6)
        for (i in 0 until 6) {
            val p = parts[i]
            if (p.length != 2) return null
            val v = p.toIntOrNull(16) ?: return null
            if (v < 0) return null
            out[i] = v.toByte()
        }
        return out
    }

    /** Magic packet: 6 x 0xFF gevolgd door 16 x het MAC-adres (102 bytes). */
    fun magicPacket(mac: ByteArray): ByteArray {
        val p = ByteArray(6 + 16 * 6)
        for (i in 0 until 6) p[i] = 0xFF.toByte()
        for (i in 0 until 16) System.arraycopy(mac, 0, p, 6 + i * 6, 6)
        return p
    }

    /** Broadcast-adres van het wifi-netwerk waar de telefoon nu op zit (bijv. 192.168.1.255), of null. */
    @Suppress("DEPRECATION")
    fun directedBroadcast(ctx: Context): String? {
        return try {
            val wifi = ctx.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
            val d = wifi.dhcpInfo ?: return null
            if (d.ipAddress == 0) return null
            val mask = if (d.netmask != 0) d.netmask else 0x00FFFFFF // little-endian: 255.255.255.0
            val bc = (d.ipAddress and mask) or mask.inv()
            "${bc and 0xFF}.${(bc shr 8) and 0xFF}.${(bc shr 16) and 0xFF}.${(bc shr 24) and 0xFF}"
        } catch (_: Exception) {
            null
        }
    }

    /**
     * Stuurt het wekpakket 3x naar alle bekende broadcast-adressen (poort 9 en 7).
     * Geeft true als minstens één verzending gelukt is. Dit zegt NIET dat de pc wakker wordt.
     */
    fun wake(ctx: Context, mac: String, qrBroadcast: String): Boolean {
        val bytes = parseMac(mac) ?: return false
        val packet = magicPacket(bytes)
        val targets = linkedSetOf("255.255.255.255")
        if (qrBroadcast.isNotEmpty()) targets.add(qrBroadcast)
        directedBroadcast(ctx)?.let { targets.add(it) }
        var sent = false
        try {
            DatagramSocket().use { sock ->
                sock.broadcast = true
                repeat(3) {
                    for (t in targets) {
                        for (port in intArrayOf(9, 7)) {
                            try {
                                sock.send(DatagramPacket(packet, packet.size, InetAddress.getByName(t), port))
                                sent = true
                            } catch (_: Exception) {
                            }
                        }
                    }
                    try {
                        Thread.sleep(200)
                    } catch (_: InterruptedException) {
                    }
                }
            }
        } catch (_: Exception) {
        }
        return sent
    }
}
