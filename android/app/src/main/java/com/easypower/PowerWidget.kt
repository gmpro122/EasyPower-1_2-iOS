package com.easypower

import android.app.Activity
import android.app.AlertDialog
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.widget.RemoteViews
import android.widget.Toast

/**
 * Widget op het startscherm: pc-naam + status. Eén tik = aanzetten als hij uit is, of afsluiten (met bevestiging)
 * als hij aan is. De status wordt bijgewerkt bij een tik, als de app of de tegel de pc ziet, en elk half uur.
 */
class PowerWidget : AppWidgetProvider() {

    override fun onUpdate(ctx: Context, mgr: AppWidgetManager, ids: IntArray) {
        render(ctx)
        val pending = goAsync()
        val app = ctx.applicationContext
        Thread {
            try {
                if (Remote.linked(app)) fromHello(app, Remote.status(app))
            } finally {
                pending.finish()
            }
        }.start()
    }

    companion object {
        const val ON = "on"
        const val OFF = "off"
        const val WAKING = "waking"
        const val SHUTTING = "shutting"
        private const val BUSY_MS = 150_000L

        private fun state(ctx: Context) = Remote.prefs(ctx).getString("w_state", OFF) ?: OFF

        fun setState(ctx: Context, st: String) {
            Remote.prefs(ctx).edit().putString("w_state", st).putLong("w_time", System.currentTimeMillis()).apply()
            render(ctx)
        }

        /** Nieuwe status van de pc (null = niet bereikbaar). Tekent alleen opnieuw als er iets veranderd is. */
        fun fromHello(ctx: Context, h: Net.Hello?) {
            val cur = state(ctx)
            val age = System.currentTimeMillis() - Remote.prefs(ctx).getLong("w_time", 0L)
            val next = when {
                h != null -> if (cur == SHUTTING && age < BUSY_MS) SHUTTING else ON
                cur == WAKING && age < BUSY_MS -> WAKING // pc is nog aan het opstarten
                else -> OFF
            }
            if (next != cur) setState(ctx, next)
        }

        fun render(ctx: Context) {
            val mgr = AppWidgetManager.getInstance(ctx)
            val ids = mgr.getAppWidgetIds(ComponentName(ctx, PowerWidget::class.java))
            if (ids.isEmpty()) return
            val r = Lang.wrap(ctx)
            val linked = Remote.linked(ctx)
            val st = if (linked) state(ctx) else ""
            val v = RemoteViews(ctx.packageName, R.layout.widget_power)
            v.setTextViewText(R.id.widget_name, if (linked) Remote.pcName(ctx) else r.getString(R.string.app_name))
            v.setTextViewText(R.id.widget_status, r.getString(when (st) {
                ON -> R.string.w_on
                OFF -> R.string.w_off
                WAKING -> R.string.w_waking
                SHUTTING -> R.string.w_shutting
                else -> R.string.w_nopc
            }))
            v.setInt(R.id.widget_orb, "setBackgroundResource", when (st) {
                ON -> R.drawable.widget_orb_on
                WAKING, SHUTTING -> R.drawable.widget_orb_busy
                else -> R.drawable.widget_orb_off
            })
            val intent = Intent(ctx, ActionActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
            v.setOnClickPendingIntent(R.id.widget_root, PendingIntent.getActivity(
                ctx, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            mgr.updateAppWidget(ids, v)
        }
    }
}

/**
 * Onzichtbaar scherm achter een tik op de widget: kijkt of de pc aan staat en
 * zet hem dan aan, of vraagt of hij af moet. Er verschijnt alleen een korte melding of de bevestigingsvraag.
 */
class ActionActivity : Activity() {

    private var sending = false

    override fun attachBaseContext(base: Context) = super.attachBaseContext(Lang.wrap(base))

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = applicationContext
        if (!Remote.linked(app)) { // nog geen pc: open de app om te koppelen
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }
        Thread {
            val h = Remote.status(app)
            runOnUiThread {
                if (isFinishing) return@runOnUiThread
                PowerWidget.fromHello(app, h)
                when {
                    h == null -> wake()
                    !h.enabled -> done(R.string.err_paused)
                    else -> confirm()
                }
            }
        }.start()
    }

    private fun done(msg: Int) {
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
        finish()
    }

    private fun wake() {
        val app = applicationContext
        Thread {
            val ok = Remote.wake(app)
            runOnUiThread {
                if (ok) PowerWidget.setState(app, PowerWidget.WAKING)
                done(if (ok) R.string.wake_sent else R.string.no_mac)
            }
        }.start()
    }

    private fun confirm() {
        AlertDialog.Builder(this, android.R.style.Theme_DeviceDefault_Dialog_Alert)
            .setTitle(R.string.confirm_shutdown_t)
            .setMessage(getString(R.string.confirm_shutdown_m, Remote.pcName(this)))
            .setPositiveButton(R.string.yes) { _, _ -> shutdown() }
            .setNegativeButton(R.string.cancel, null)
            .setOnDismissListener { if (!sending) finish() }
            .show()
    }

    private fun shutdown() {
        sending = true
        val app = applicationContext
        Thread {
            val res = Remote.command(app, "shutdown")
            runOnUiThread {
                if (res == "ok") {
                    PowerWidget.setState(app, PowerWidget.SHUTTING)
                    done(R.string.st_shutdown)
                } else {
                    done(Remote.errorRes(res))
                }
            }
        }.start()
    }
}
