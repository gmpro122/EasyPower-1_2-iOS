"""
Rooktest voor de pc-interface zonder scherm: tkinter / customtkinter / pystray / qrcode worden vervangen door
simpele stand-ins, zodat de ECHTE code van easy_power.py (build, tick, taalwissel, pauzeren, logboek...) draait.
Dit vangt typefouten, ontbrekende vertaalsleutels en vergeten attributen. De echte tekenkwaliteit zie je pas op Windows.
"""
import os
import sys
import tempfile
import time
import types
import unittest

os.environ["APPDATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pc"))


class Any:
    """Widget-stand-in: accepteert alles en onthoudt de laatste configure()-waarden."""

    def __init__(self, *a, **k):
        self.opts = dict(k)

    def configure(self, **k):
        self.opts.update(k)

    def cget(self, key):
        return self.opts.get(key)

    def winfo_children(self):
        return []

    def after(self, *a, **k):
        return None

    def __getattr__(self, name):
        return lambda *a, **k: Any()


class Var:
    def __init__(self, value=None, **k):
        self.v = value

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


def install_stubs():
    tk = types.ModuleType("tkinter")
    tk.Canvas = type("Canvas", (Any,), {})
    tk.Tk = Any
    tk.BooleanVar = Var
    mb = types.ModuleType("tkinter.messagebox")
    mb.shown = []
    mb.showinfo = lambda t, m: mb.shown.append((t, m))
    mb.showerror = lambda t, m: mb.shown.append((t, m))
    tk.messagebox = mb

    ctk = types.ModuleType("customtkinter")
    for n in ("CTk", "CTkFrame", "CTkLabel", "CTkButton", "CTkSwitch", "CTkSlider", "CTkOptionMenu",
              "CTkSegmentedButton", "CTkScrollableFrame", "CTkImage", "CTkEntry"):
        setattr(ctk, n, type(n, (Any,), {}))
    ctk.set_appearance_mode = lambda m: None

    st = types.ModuleType("pystray")
    st.Icon = type("Icon", (Any,), {})
    st.Menu = Any
    st.MenuItem = Any

    qr = types.ModuleType("qrcode")
    qr.QRCode = type("QRCode", (Any,), {})
    qr.constants = types.SimpleNamespace(ERROR_CORRECT_M=0)

    sys.modules.update({"tkinter": tk, "tkinter.messagebox": mb, "customtkinter": ctk, "pystray": st, "qrcode": qr})
    return mb


MB = install_stubs()
import core  # noqa: E402
import easy_power  # noqa: E402


class GuiLogicTests(unittest.TestCase):
    def setUp(self):
        core.cfg["language"] = "nl"
        core.cancel_timer("test")
        core.state.update(enabled=True, pending=None, last=None, timer=None)
        core.cfg["allow_shutdown"] = True
        while not core.events.empty():
            core.events.get_nowait()
        self.app = easy_power.App()

    def test_build_and_tick_in_both_languages(self):
        for lang in ("nl", "en"):
            self.app.lang = lang
            self.app.build()
            self.app.tick()
            self.app.anim()
        self.assertEqual(self.app.log_lbls[0].opts["text"], core.STR["en"]["log_empty"])

    def test_every_translation_key_is_used_or_valid(self):
        for lang in ("nl", "en"):
            for key, text in core.STR[lang].items():
                try:
                    text.format(action="x", ip="1.2.3.4", list="y", port=5050, time="1:00", min=5, who="z")
                except (KeyError, IndexError, ValueError) as e:  # onbekende placeholder / losse accolade
                    self.fail("%s/%s: %r" % (lang, key, e))

    def test_pause_toggle_updates_ui(self):
        self.app.toggle_pause()
        self.assertFalse(core.state["enabled"])
        self.app.tick()
        self.assertEqual(self.app.sub_lbl.opts["text"], core.STR["nl"]["paused"])
        self.assertIn(core.STR["nl"]["resume"], self.app.pause_btn.opts["text"])
        self.assertEqual(self.app.mode()[0], "paused")
        self.app.toggle_pause()
        self.app.tick()
        self.assertEqual(self.app.sub_lbl.opts["text"], core.STR["nl"]["ready"])

    def test_events_end_up_in_log(self):
        core.events.put(("cmd", ("shutdown", "192.168.1.50")))
        core.events.put(("badpin", "192.168.1.66"))
        core.events.put(("locked", "192.168.1.66"))
        self.app.tick()
        texts = [t for _, t in self.app.log]
        self.assertEqual(len(texts), 3)
        self.assertIn("Foute pincode van 192.168.1.66", texts)
        self.assertTrue(any("Afsluiten" in t and "192.168.1.50" in t for t in texts))

    def test_log_keeps_only_six(self):
        for i in range(10):
            self.app.add_log("regel %d" % i)
        self.assertEqual(len(self.app.log), 6)
        self.assertEqual(self.app.log[0][1], "regel 9")

    def test_busy_mode_after_shutdown_command(self):
        core.state["pending"] = ("shutdown", time.time())
        core.state["last"] = ("shutdown", "10.0.0.2", time.time())
        self.app.tick()
        self.assertEqual(self.app.mode()[0], "busy")
        self.assertIn("Afsluiten", self.app.sub_lbl.opts["text"])
        core.state["pending"] = ("shutdown", time.time() - 60)  # verlopen
        self.assertEqual(self.app.mode()[0], "ready")
        self.assertIsNone(core.state["pending"])

    def test_tick_does_not_swallow_errors_in_later_parts(self):
        """tick() heeft een brede try/except; controleer dat ook het laatste deel echt wordt uitgevoerd."""
        self.app.tick()
        self.assertEqual(self.app.last_lbl.opts["text"], "Laatste actie: Nog niets ontvangen")
        core.state["last"] = ("lock", "10.0.0.9", time.time())
        self.app.tick()
        self.assertTrue(self.app.last_lbl.opts["text"].startswith("Laatste actie: Vergrendelen · 10.0.0.9 · "))
        self.assertIn(core.STR["nl"]["pill_ready"], self.app.pill.opts["text"])
        calls = []
        self.app.refresh_adapters = lambda: calls.append("adapters")
        self.app.refresh_pair = lambda force=False: calls.append("pair")
        self.app.ticks = 99  # volgende tick is nummer 100 -> periodieke verversing
        self.app.tick()
        self.assertEqual(calls, ["adapters", "pair"])

    def test_language_switch_is_saved(self):
        self.app.change_lang("English")
        self.assertEqual(core.cfg["language"], "en")
        self.assertEqual(self.app.lang, "en")

    def test_allow_switch_changes_config(self):
        self.app.switch_page(core.STR["nl"]["settings"])
        self.app.allow_vars["sleep"].set(False)
        self.app.set_allow("sleep")
        self.assertFalse(core.cfg["allow_sleep"])
        self.app.allow_vars["sleep"].set(True)
        self.app.set_allow("sleep")

    def test_theme_and_accent_rebuild(self):
        for name in easy_power.THEME_ORDER:
            self.app.set_theme(name)
            self.assertEqual(core.cfg["theme"], name)
        self.app.set_accent(easy_power.ACCENTS[1])
        self.assertEqual(core.cfg["accent"], easy_power.ACCENTS[1])
        self.app.set_theme("aurora")

    def test_message_from_check_wake_is_shown(self):
        self.app.cmds.put(("msg", "titel", "tekst"))
        self.app.tick()
        self.assertIn(("titel", "tekst"), MB.shown)

    def test_pick_adapter_survives_unknown_label(self):
        self.app.pick_adapter("bestaat niet · 1.1.1.1")

    def test_settings_page_builds_and_back(self):
        self.app.switch_page(core.STR["nl"]["settings"])
        self.assertEqual(self.app.page, "settings")
        self.assertIn("media", self.app.allow_vars)
        self.app.tick()
        self.assertEqual(self.app.log_lbls, [])
        self.app.add_log("blijft bewaard")  # logboek gaat niet verloren op het andere tabblad
        self.app.switch_page(core.STR["nl"]["tab_start"])
        self.assertEqual(self.app.page, "start")
        self.assertEqual(self.app.log[0][1], "blijft bewaard")

    def test_timer_preset_and_cancel(self):
        self.app.start_timer(15)
        self.assertEqual(core.state["timer"][0], "shutdown")
        self.app.tick()
        self.assertEqual(self.app.timer_shown, "active")
        self.assertTrue(self.app.timer_lbl.opts["text"].startswith("Afsluiten over 1"))
        texts = [t for _, t in self.app.log]
        self.assertTrue(any("Slaaptimer" in t and "15 min" in t for t in texts))
        self.app.cancel_timer()
        self.app.tick()
        self.assertIsNone(core.state["timer"])
        self.assertEqual(self.app.timer_shown, "idle")

    def test_custom_timer_validation(self):
        self.app.timer_entry.get = lambda: "abc"
        self.app.start_custom_timer()
        self.assertIsNone(core.state["timer"])
        self.assertEqual(self.app.timer_msg.opts["text"], core.STR["nl"]["timer_bad"])
        self.app.timer_entry.get = lambda: " 14 "
        self.app.pick_timer_action(core.STR["nl"]["act_sleep"])
        self.app.start_custom_timer()
        self.assertEqual(core.state["timer"][0], "sleep")
        self.assertAlmostEqual(core.state["timer"][1] - time.time(), 14 * 60, delta=5)

    def test_timer_refused_when_action_not_allowed(self):
        core.cfg["allow_shutdown"] = False
        self.app.start_timer(30)
        self.assertIsNone(core.state["timer"])
        self.assertEqual(self.app.timer_msg.opts["text"], core.STR["nl"]["timer_off"])

    def test_fmt_left(self):
        self.assertEqual(easy_power.App.fmt_left(65), "1:05")
        self.assertEqual(easy_power.App.fmt_left(3725), "1:02:05")
        self.assertEqual(easy_power.App.fmt_left(-3), "0:00")

    def test_nolink_mode_when_service_unreachable(self):
        core.cfg["service"] = True
        core.link["run"], core.link["up"] = True, False
        try:
            self.app.tick()
            self.assertEqual(self.app.mode()[0], "nolink")
            self.assertEqual(self.app.sub_lbl.opts["text"], core.STR["nl"]["nolink"])
        finally:
            core.cfg["service"] = False
            core.link["run"] = False

    def test_old_events_from_service_are_logged_with_their_time(self):
        ts = time.time() - 3600
        core.events.put(("timer_fired", "shutdown", ts))
        self.app.tick()
        self.assertEqual(self.app.log[0][0], time.strftime("%H:%M", time.localtime(ts)))

    def test_lerp_and_gradient_helpers(self):
        self.assertEqual(easy_power.lerp("#000000", "#ffffff", 0.5), "#7f7f7f")
        self.assertEqual(easy_power.lerp("#102030", "#102030", 0.3), "#102030")


if __name__ == "__main__":
    unittest.main()
