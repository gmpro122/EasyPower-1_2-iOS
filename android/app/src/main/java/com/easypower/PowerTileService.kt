package com.easypower

import android.app.AlertDialog
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.widget.Toast

/**
 * Quick Settings-tegel (meldingenpaneel): aan = pc staat aan.
 * Tik als de pc uit is: aanzetten (Wake-on-LAN). Tik als hij aan is: bevestigen en afsluiten.
 */
class PowerTileService : TileService() {

    @Volatile private var online: Boolean? = null // null = nog niet bekend
    private var waking = false
    private val main = Handler(Looper.getMainLooper())

    override fun attachBaseContext(base: Context) = super.attachBaseContext(Lang.wrap(base))

    override fun onStartListening() {
        super.onStartListening()
        render()
        refresh()
    }

    private fun refresh() {
        if (!Remote.linked(this)) {
            online = null
            render()
            return
        }
        val ctx = applicationContext
        Thread {
            val h = Remote.status(ctx)
            main.post {
                online = h != null
                if (h != null) waking = false
                PowerWidget.fromHello(ctx, h)
                render()
            }
        }.start()
    }

    private fun render() {
        val t = qsTile ?: return
        val linked = Remote.linked(this)
        t.label = if (linked) Remote.pcName(this) else getString(R.string.tile_label)
        t.state = if (linked && online == true) Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
        val sub = getString(when {
            !linked -> R.string.tile_nopc
            waking -> R.string.w_waking
            online == true -> R.string.tile_on
            online == false -> R.string.tile_off
            else -> R.string.w_checking
        })
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) t.subtitle = sub else t.label = "${t.label} · $sub"
        t.updateTile()
    }

    override fun onClick() {
        super.onClick()
        if (!Remote.linked(this)) {
            openApp()
            return
        }
        if (online == true) {
            if (isLocked) unlockAndRun { confirmShutdown() } else confirmShutdown()
        } else {
            // uit of nog onbekend: een wekpakket naar een pc die al aan staat kan geen kwaad
            val ctx = applicationContext
            Thread {
                val ok = Remote.wake(ctx)
                main.post {
                    Toast.makeText(this, if (ok) R.string.wake_sent else R.string.no_mac, Toast.LENGTH_LONG).show()
                    if (ok) {
                        waking = true
                        PowerWidget.setState(ctx, PowerWidget.WAKING)
                    }
                    render()
                }
            }.start()
        }
    }

    private fun confirmShutdown() {
        val dialog = AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle(R.string.confirm_shutdown_t)
            .setMessage(getString(R.string.confirm_shutdown_m, Remote.pcName(this)))
            .setPositiveButton(R.string.yes) { _, _ -> shutdown() }
            .setNegativeButton(R.string.cancel, null)
            .create()
        showDialog(dialog)
    }

    private fun shutdown() {
        val ctx = applicationContext
        Thread {
            val res = Remote.command(ctx, "shutdown")
            main.post {
                if (res == "ok") {
                    Toast.makeText(this, R.string.st_shutdown, Toast.LENGTH_SHORT).show()
                    PowerWidget.setState(ctx, PowerWidget.SHUTTING)
                } else {
                    Toast.makeText(this, Remote.errorRes(res), Toast.LENGTH_LONG).show()
                }
            }
        }.start()
    }

    private fun openApp() {
        val intent = Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= 34) {
            startActivityAndCollapse(
                PendingIntent.getActivity(this, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            )
        } else {
            @Suppress("DEPRECATION")
            startActivityAndCollapse(intent)
        }
    }
}
