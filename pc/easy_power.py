"""
Easy Power - pc-app (moderne interface)
Je telefoon zet deze pc aan (Wake-on-LAN) en uit / herstart / slaapstand / vergrendeld (via deze app).
"""
import os
import sys


def _early_args():
    """Dienst- en installatiemodus: zonder scherm, dus vóór customtkinter e.d. geladen worden."""
    a = sys.argv
    if "--appdata" in a and a.index("--appdata") + 1 < len(a):
        os.environ["APPDATA"] = a[a.index("--appdata") + 1]  # de instellingenmap van de gebruiker
    if "--install-service" in a:
        import service
        sys.exit(service.install(os.environ.get("APPDATA", "")))
    if "--uninstall-service" in a:
        import service
        sys.exit(service.uninstall())
    if "--service" in a:
        import service
        service.run_service()
        sys.exit(0)


if __name__ == "__main__":
    _early_args()

import base64  # noqa: E402
import io  # noqa: E402
import math  # noqa: E402
import queue  # noqa: E402
import socket  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402

import customtkinter as ctk  # noqa: E402
import pystray  # noqa: E402
import qrcode  # noqa: E402
from PIL import Image  # noqa: E402

import core  # noqa: E402
from core import (ACCENTS, ACTIONS, APP, APP_VERSION, CFG_DIR, COPYRIGHT, LANG_NAMES, PORT, STR, THEME_ORDER,  # noqa: E402
                  THEMES, TIMER_ACTIONS, TIMER_MAX_MIN, adapters, cfg, events, hostname, new_pin, pair_uri, save_cfg,
                  selected_adapter, set_autostart, start_mdns, state)
from icon_data import ICON_PNG_B64  # noqa: E402

# ------------------------------------------------------------------ thema --
# De kleuren worden gevuld door apply_theme() (zie THEMES in core.py).
BG = CARD = CARD2 = TEXT = MUTED = ACCENT = ACCENT2 = ACCENT3 = GREEN = WARN = BAD = GRAY = ""
ACCENT_HOVER = IDLE = ONACCENT = ""
LIGHT = True
BUSY_SECONDS = 8  # zolang tonen we "bezig" na een afsluit/herstart/slaap-commando
LOG_MAX = 6
TIMER_PRESETS = (15, 30, 45, 60, 90)


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lerp(a, b, t):
    ra, rb = _rgb(a), _rgb(b)
    return "#%02x%02x%02x" % tuple(int(ra[i] + (rb[i] - ra[i]) * t) for i in range(3))


def apply_theme():
    t = dict(THEMES.get(cfg["theme"], THEMES["aurora"]))
    if cfg.get("accent"):
        t["accent"] = cfg["accent"]
    g = globals()
    g["LIGHT"] = t["light"]
    for key in ("bg", "card", "card2", "text", "muted", "accent", "accent2", "accent3", "green", "warn", "bad", "gray"):
        g[key.upper()] = t[key]
    g["ACCENT_HOVER"] = lerp(t["accent"], "#000000", 0.14)
    g["IDLE"] = lerp(t["gray"], t["muted"], 0.55)
    g["ONACCENT"] = "#ffffff"
    ctk.set_appearance_mode("light" if t["light"] else "dark")


_ICON = None


def make_icon(size=64):
    """Het app-icoon (afgeronde hoeken, transparant buiten het icoon)."""
    global _ICON
    if _ICON is None:
        _ICON = Image.open(io.BytesIO(base64.b64decode(ICON_PNG_B64))).convert("RGBA")
    return _ICON.resize((size, size), Image.LANCZOS)


def make_qr_image(data, px=190):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=1)
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1c1a45", back_color="white").convert("RGB")
    return img.resize((px * 2, px * 2), Image.NEAREST)


# ------------------------------------------------------- geanimeerde widgets --
class Orb(tk.Canvas):
    """Pulserende aan/uit-bol: groen = klaar, grijs = gepauzeerd, oranje = bezig. Pulseert bij elk commando."""

    def __init__(self, master, size=250):
        super().__init__(master, width=size, height=size, bg=CARD, highlightthickness=0)
        self.size = size
        self.t = 0.0
        self.pulse = 0.0
        self.color = IDLE

    def draw(self, mode, pulse):
        self.t += 0.033
        self.pulse += (pulse - self.pulse) * 0.25
        target = {"ready": GREEN, "paused": IDLE, "busy": WARN, "nolink": IDLE}[mode]
        self.color = lerp(self.color, target, 0.12)
        self.delete("all")
        c = self.size / 2
        base = 56
        speed = 4.0 if mode == "busy" else 2.0
        breathe = 4 if mode == "ready" else 2
        for i in range(3):
            r = base + 16 + i * 17 + self.pulse * 22 * (1 - i * 0.25) + math.sin(self.t * speed + i * 0.9) * breathe
            self.create_oval(c - r, c - r, c + r, c + r, outline=lerp(self.color, CARD, 0.45 + i * 0.17), width=2)
        r = base + self.pulse * 6 + math.sin(self.t * 3) * 1.5
        self.create_oval(c - r, c - r, c + r, c + r, fill=self.color, outline=lerp(self.color, "#ffffff", 0.3), width=2)
        if mode == "busy":  # draaiende boog
            rr = r + 9
            self.create_arc(c - rr, c - rr, c + rr, c + rr, start=-(self.t * 240) % 360, extent=90, style="arc",
                            outline="white", width=3)
        # aan/uit-symbool: cirkel met opening boven + streepje
        R, cy = 24, c + 3
        self.create_arc(c - R, cy - R, c + R, cy + R, start=125, extent=290, style="arc", outline="white", width=5)
        for ang in (125, 55):
            x, y = c + R * math.cos(math.radians(ang)), cy - R * math.sin(math.radians(ang))
            self.create_oval(x - 2.5, y - 2.5, x + 2.5, y + 2.5, fill="white", outline="white")
        self.create_line(c, cy - R - 9, c, cy - 3, fill="white", width=5, capstyle="round")


class Swatch(tk.Canvas):
    """Kleine ronde kleurknop voor de thema- en accentkeuze."""

    def __init__(self, master, outer, inner, selected, command, size=38):
        super().__init__(master, width=size, height=size, bg=CARD, highlightthickness=0, cursor="hand2")
        pad = 4
        self.create_oval(pad, pad, size - pad, size - pad, fill=outer, outline=TEXT if selected else GRAY,
                         width=3 if selected else 1)
        if inner:
            m = size * 0.31
            self.create_oval(m, m, size - m, size - m, fill=inner, outline="")
        self.bind("<Button-1>", lambda e: command())


def soft_btn(parent, text, command, **kw):
    return ctk.CTkButton(parent, text=text, command=command, fg_color=CARD2, hover_color=GRAY, text_color=TEXT,
                         corner_radius=12, **kw)


# --------------------------------------------------------------------- app --
class App:
    def __init__(self):
        apply_theme()
        self.root = ctk.CTk()
        self.root.title(APP)
        self.root.geometry("960x760")
        self.root.minsize(920, 700)
        self.root.configure(fg_color=BG)
        self.lang = cfg["language"]
        self.page = "start"  # "start" of "settings"
        self.cmds = queue.Queue()
        self.log = []  # [(hh:mm, tekst)] nieuwste eerst
        self.notified_tray = False
        self.ticks = 0
        self.orb = None
        self.adapters = []
        self.last_uri = None
        self.qr_img = None
        self.timer_action = "shutdown"
        self.timer_warned = None
        self.svc_busy = False
        self.build()

        try:  # venster-/taakbalkicoon
            os.makedirs(CFG_DIR, exist_ok=True)
            ico = os.path.join(CFG_DIR, "icon.ico")
            make_icon(256).save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])
            self.root.after(300, lambda: self.root.iconbitmap(ico))
        except Exception:
            pass

        self.icon = pystray.Icon("easypower", make_icon(64), APP, pystray.Menu(
            pystray.MenuItem(lambda item: self.T("tray_open"), lambda icon, item: self.cmds.put("show"), default=True),
            pystray.MenuItem(lambda item: self.T("tray_pause"), lambda icon, item: self.cmds.put("pause"),
                             checked=lambda item: not state["enabled"]),
            pystray.MenuItem(lambda item: self.T("tray_timer_cancel"), lambda icon, item: self.cmds.put("timer_cancel"),
                             visible=lambda item: state["timer"] is not None),
            pystray.MenuItem(lambda item: self.T("tray_quit"), lambda icon, item: self.cmds.put("quit")),
        ))
        self.icon.run_detached()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        if cfg["start_min"] or "--minimized" in sys.argv:
            self.root.withdraw()
        else:
            self.root.attributes("-alpha", 0.0)
            self.fade()
        self.tick()
        self.anim()

    def T(self, key, **kw):
        s = STR[self.lang][key]
        return s.format(**kw) if kw else s

    def fade(self, a=0.0):
        a = min(1.0, a + 0.07)
        try:
            self.root.attributes("-alpha", a)
        except Exception:
            return
        if a < 1.0:
            self.root.after(15, lambda: self.fade(a))

    # ---------------------------------------------------------------- UI ----
    def card(self, parent, title=None):
        f = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=18)
        if title:
            ctk.CTkLabel(f, text=title, font=("Segoe UI Semibold", 15), text_color=TEXT).pack(
                anchor="w", padx=18, pady=(14, 6))
        return f

    def hint(self, parent, text, color=None, **pack):
        lbl = ctk.CTkLabel(parent, text=text, font=("Segoe UI", 11), text_color=color or MUTED, wraplength=470,
                           justify="left")
        lbl.pack(anchor="w", padx=18, **pack)
        return lbl

    def menu(self, parent, command, **kw):
        return ctk.CTkOptionMenu(parent, values=["-"], fg_color=CARD2, button_color=CARD2, button_hover_color=ACCENT,
                                 text_color=TEXT, dropdown_fg_color=CARD2, dropdown_text_color=TEXT,
                                 dropdown_hover_color=GRAY, command=command, **kw)

    def segmented(self, parent, values, command):
        return ctk.CTkSegmentedButton(parent, values=values, command=command, selected_color=ACCENT,
                                      selected_hover_color=ACCENT_HOVER, unselected_color=CARD2,
                                      unselected_hover_color=GRAY, text_color=TEXT)

    def switch(self, parent, text, var, command):
        return ctk.CTkSwitch(parent, text=text, variable=var, command=command, progress_color=ACCENT, fg_color=GRAY,
                             button_color="#ffffff", button_hover_color="#f1f1f6", text_color=TEXT,
                             font=("Segoe UI", 12))

    def build(self):
        self.root.configure(fg_color=BG)
        for w in self.root.winfo_children():
            w.destroy()
        r = self.root
        # widgets die maar op één tabblad staan
        self.ad_menu = self.pin_lbl = self.qr_lbl = self.timer_card = None
        self.log_lbls = []

        # ---- kop
        head = ctk.CTkFrame(r, fg_color="transparent")
        head.pack(fill="x", padx=24, pady=(18, 8))
        logo = ctk.CTkImage(light_image=make_icon(112), dark_image=make_icon(112), size=(52, 52))
        ctk.CTkLabel(head, image=logo, text="").pack(side="left")
        tb = ctk.CTkFrame(head, fg_color="transparent")
        tb.pack(side="left", padx=12)
        ctk.CTkLabel(tb, text=APP, font=("Segoe UI Semibold", 24), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(tb, text=self.T("subtitle"), font=("Segoe UI", 12), text_color=MUTED).pack(anchor="w")
        self.pill = ctk.CTkLabel(head, text="", width=140, height=32, corner_radius=16,
                                 font=("Segoe UI Semibold", 13), fg_color=CARD2, text_color=TEXT)
        self.pill.pack(side="right")
        self.tabs = self.segmented(head, [self.T("tab_start"), self.T("settings")], self.switch_page)
        self.tabs.set(self.T("tab_start") if self.page == "start" else self.T("settings"))
        self.tabs.pack(side="right", padx=16)

        body = ctk.CTkFrame(r, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=(4, 20))
        body.grid_columnconfigure(0, weight=0)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # ---- links: status van deze pc (op beide tabbladen)
        left = self.card(body)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        self.orb = Orb(left)
        self.orb.pack(padx=18, pady=(14, 0))
        self.name_lbl = ctk.CTkLabel(left, text=hostname(), font=("Segoe UI Semibold", 20), text_color=TEXT)
        self.name_lbl.pack()
        self.sub_lbl = ctk.CTkLabel(left, text="", font=("Segoe UI", 12), text_color=MUTED, wraplength=300)
        self.sub_lbl.pack(pady=(2, 14))
        self.pause_btn = ctk.CTkButton(left, text="", height=46, width=300, corner_radius=14, text_color=ONACCENT,
                                       font=("Segoe UI Semibold", 14), command=self.toggle_pause)
        self.pause_btn.pack(pady=(0, 14))
        self.last_lbl = ctk.CTkLabel(left, text="", font=("Segoe UI", 11), text_color=TEXT, wraplength=300,
                                     justify="center")
        self.last_lbl.pack(padx=14, pady=(0, 6))
        self.addr_lbl = ctk.CTkLabel(left, text="", font=("Segoe UI", 11), text_color=MUTED, wraplength=300,
                                     justify="center")
        self.addr_lbl.pack(padx=14, pady=(0, 16))

        # ---- rechts: het gekozen tabblad (scrollbaar)
        right = ctk.CTkScrollableFrame(body, fg_color="transparent", scrollbar_button_color=GRAY,
                                       scrollbar_button_hover_color=ACCENT)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        cards = self.start_cards(right) if self.page == "start" else self.settings_cards(right)
        for i, c in enumerate(cards):
            c.grid(row=i, column=0, sticky="ew", pady=(0, 12))

        if self.ad_menu:
            self.refresh_adapters()
        self.refresh_pair(force=True)

    # ------------------------------------------------------- tabblad Start ----
    def start_cards(self, right):
        # slaaptimer
        tc = self.card(right, self.T("timer_title"))
        self.timer_card = tc
        self.hint(tc, self.T("timer_text"), pady=(0, 8))
        self.timer_idle = ctk.CTkFrame(tc, fg_color="transparent")
        names = [self.T("act_" + a) for a in TIMER_ACTIONS]
        self.timer_seg = self.segmented(self.timer_idle, names, self.pick_timer_action)
        self.timer_seg.set(self.T("act_" + self.timer_action))
        self.timer_seg.pack(anchor="w", padx=18, pady=(0, 10))
        prow = ctk.CTkFrame(self.timer_idle, fg_color="transparent")
        prow.pack(anchor="w", padx=18)
        for m in TIMER_PRESETS:
            soft_btn(prow, "%d min" % m, lambda m=m: self.start_timer(m), width=72, height=32).pack(
                side="left", padx=(0, 8))
        crow = ctk.CTkFrame(self.timer_idle, fg_color="transparent")
        crow.pack(anchor="w", padx=18, pady=(10, 0))
        self.timer_entry = ctk.CTkEntry(crow, width=120, height=32, placeholder_text=self.T("timer_minutes"),
                                        fg_color=CARD2, border_color=GRAY, text_color=TEXT, corner_radius=10)
        self.timer_entry.pack(side="left")
        self.timer_entry.bind("<Return>", lambda e: self.start_custom_timer())
        ctk.CTkButton(crow, text=self.T("timer_start"), command=self.start_custom_timer, fg_color=ACCENT,
                      hover_color=ACCENT_HOVER, text_color=ONACCENT, corner_radius=12, width=120, height=32).pack(
            side="left", padx=8)
        self.timer_msg = self.hint(self.timer_idle, "", color=BAD, pady=(6, 12))
        self.timer_active = ctk.CTkFrame(tc, fg_color="transparent")
        self.timer_lbl = ctk.CTkLabel(self.timer_active, text="", font=("Segoe UI Semibold", 26), text_color=ACCENT)
        self.timer_lbl.pack(anchor="w", padx=18)
        soft_btn(self.timer_active, "✕  " + self.T("timer_cancel"), self.cancel_timer, width=160, height=32).pack(
            anchor="w", padx=18, pady=(6, 16))
        self.timer_shown = None
        self.render_timer()

        # koppelkaart: QR + pincode
        pc = self.card(right, self.T("pair_title"))
        prow = ctk.CTkFrame(pc, fg_color="transparent")
        prow.pack(fill="x", padx=18, pady=(0, 16))
        qrbox = ctk.CTkFrame(prow, fg_color="#ffffff", corner_radius=16)
        qrbox.pack(side="left")
        self.qr_lbl = ctk.CTkLabel(qrbox, text="", fg_color="transparent")
        self.qr_lbl.pack(padx=8, pady=8)
        info = ctk.CTkFrame(prow, fg_color="transparent")
        info.pack(side="left", fill="both", expand=True, padx=(18, 0))
        ctk.CTkLabel(info, text=self.T("pair_text"), font=("Segoe UI", 12), text_color=MUTED, wraplength=270,
                     justify="left").pack(anchor="w")
        ctk.CTkLabel(info, text=self.T("pin").upper(), font=("Segoe UI Semibold", 11), text_color=MUTED).pack(
            anchor="w", pady=(12, 0))
        self.pin_lbl = ctk.CTkLabel(info, text="", font=("Segoe UI Semibold", 36), text_color=ACCENT)
        self.pin_lbl.pack(anchor="w")
        self.pair_addr = ctk.CTkLabel(info, text="", font=("Segoe UI", 11), text_color=MUTED)
        self.pair_addr.pack(anchor="w", pady=(0, 8))
        soft_btn(info, "⟳  " + self.T("new_pin"), self.make_new_pin, height=30, width=160).pack(anchor="w")
        self.last_uri = None

        # recente activiteit
        lc = self.card(right, self.T("log_title"))
        for _ in range(LOG_MAX):
            lb = ctk.CTkLabel(lc, text="", font=("Segoe UI", 12), text_color=TEXT, anchor="w", justify="left")
            lb.pack(anchor="w", padx=18, pady=1)
            self.log_lbls.append(lb)
        ctk.CTkLabel(lc, text="", height=8).pack()
        self.render_log()
        return [tc, pc, lc]

    # ------------------------------------------------- tabblad Instellingen ----
    def settings_cards(self, right):
        # netwerkkaart + MAC-adres
        nc = self.card(right, self.T("net_title"))
        self.ad_menu = self.menu(nc, self.pick_adapter, dynamic_resizing=False)
        self.ad_menu.pack(fill="x", padx=18)
        self.hint(nc, self.T("adapter_hint"), pady=(6, 6))
        mrow = ctk.CTkFrame(nc, fg_color="transparent")
        mrow.pack(fill="x", padx=18)
        self.mac_lbl = ctk.CTkLabel(mrow, text="", font=("Consolas", 14), text_color=TEXT)
        self.mac_lbl.pack(side="left")
        soft_btn(mrow, self.T("copy_mac"), self.copy_mac, height=28, width=120).pack(side="left", padx=10)
        self.copy_lbl = ctk.CTkLabel(mrow, text="", font=("Segoe UI", 11), text_color=GREEN)
        self.copy_lbl.pack(side="left")
        self.wifi_warn = ctk.CTkLabel(nc, text="⚠ " + self.T("warn_wifi"), font=("Segoe UI", 11), text_color=WARN,
                                      wraplength=470, justify="left")
        ctk.CTkLabel(nc, text="", height=8).pack()

        # Wake-on-LAN checklist
        wc = self.card(right, self.T("wol_title"))
        ctk.CTkLabel(wc, text=self.T("wol_text"), font=("Segoe UI", 12), text_color=TEXT, wraplength=470,
                     justify="left").pack(anchor="w", padx=18, pady=(0, 8))
        wrow = ctk.CTkFrame(wc, fg_color="transparent")
        wrow.pack(anchor="w", padx=18, pady=(0, 14))
        soft_btn(wrow, self.T("btn_devmgmt"), lambda: self.open_tool("devmgmt.msc"), width=130).pack(side="left", padx=(0, 8))
        soft_btn(wrow, self.T("btn_power"), lambda: self.open_tool("powercfg.cpl"), width=130).pack(side="left", padx=(0, 8))
        ctk.CTkButton(wrow, text=self.T("btn_check"), command=self.check_wake, fg_color=ACCENT, hover_color=ACCENT_HOVER,
                      text_color=ONACCENT, corner_radius=12, width=110).pack(side="left")

        # rechten: wat mag de telefoon?
        gc = self.card(right, self.T("perm_title"))
        self.allow_vars = {}
        for a in ACTIONS + ("media",):
            v = tk.BooleanVar(value=cfg["allow_" + a])
            self.allow_vars[a] = v
            self.switch(gc, self.T("act_" + a), v, lambda a=a: self.set_allow(a)).pack(anchor="w", padx=18, pady=5)
        self.force_var = tk.BooleanVar(value=cfg["force"])
        self.switch(gc, self.T("force"), self.force_var, lambda: self.set_flag("force", self.force_var)).pack(
            anchor="w", padx=18, pady=(10, 2))
        self.hint(gc, self.T("force_hint"), pady=(0, 14))

        # opstarten: achtergronddienst + met Windows starten
        sc = self.card(right, self.T("startup_title"))
        self.svc_var = tk.BooleanVar(value=cfg["service"])
        self.switch(sc, self.T("service"), self.svc_var, self.set_service).pack(anchor="w", padx=18, pady=5)
        self.hint(sc, self.T("service_hint"), pady=(0, 2))
        self.svc_msg = self.hint(sc, self.T("service_busy") if self.svc_busy else "", pady=(0, 8))
        self.auto_var = tk.BooleanVar(value=cfg["autostart"])
        self.min_var = tk.BooleanVar(value=cfg["start_min"])
        self.tray_var = tk.BooleanVar(value=cfg["close_tray"])
        for text, var, cmd in ((self.T("autostart"), self.auto_var, self.set_auto),
                               (self.T("start_min"), self.min_var, lambda: self.set_flag("start_min", self.min_var)),
                               (self.T("close_tray"), self.tray_var, lambda: self.set_flag("close_tray", self.tray_var))):
            self.switch(sc, text, var, cmd).pack(anchor="w", padx=18, pady=5)
        ctk.CTkLabel(sc, text="", height=6).pack()

        # thema
        tc = self.card(right, self.T("theme"))
        trow = ctk.CTkFrame(tc, fg_color="transparent")
        trow.pack(anchor="w", padx=18, pady=(0, 4))
        for name in THEME_ORDER:
            t = THEMES[name]
            Swatch(trow, t["bg"], t["accent"], cfg["theme"] == name,
                   lambda n=name: self.set_theme(n)).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(tc, text=self.T("accent"), font=("Segoe UI", 12), text_color=MUTED).pack(
            anchor="w", padx=18, pady=(8, 2))
        arow = ctk.CTkFrame(tc, fg_color="transparent")
        arow.pack(anchor="w", padx=18, pady=(0, 16))
        for hexcol in ACCENTS:
            Swatch(arow, hexcol, None, cfg.get("accent", "").lower() == hexcol.lower(),
                   lambda h=hexcol: self.set_accent(h)).pack(side="left", padx=(0, 10))

        # algemeen: taal + versie
        gen = self.card(right, self.T("general"))
        lrow = ctk.CTkFrame(gen, fg_color="transparent")
        lrow.pack(fill="x", padx=18, pady=(0, 8))
        ctk.CTkLabel(lrow, text=self.T("language"), text_color=MUTED, font=("Segoe UI", 12)).pack(side="left")
        seg = self.segmented(lrow, list(LANG_NAMES.values()), self.change_lang)
        seg.set(LANG_NAMES[self.lang])
        seg.pack(side="left", padx=10)
        ctk.CTkLabel(gen, text=f"{APP} {APP_VERSION}  ·  {COPYRIGHT}", font=("Segoe UI", 10), text_color=MUTED).pack(
            anchor="w", padx=18, pady=(8, 14))
        return [nc, wc, gc, sc, tc, gen]

    def switch_page(self, label):
        page = "start" if label == self.T("tab_start") else "settings"
        if page != self.page:
            self.page = page
            self.build()

    # --------------------------------------------------- koppelen / netwerk ----
    def refresh_adapters(self):
        self.adapters = adapters()
        if not self.ad_menu:  # netwerkkaart staat op het tabblad Instellingen
            return
        sel = selected_adapter()
        labels = ["%s · %s" % (a["name"], a["ip"]) for a in self.adapters]
        self.ad_menu.configure(values=labels or [self.T("no_adapter")])
        if sel:
            self.ad_menu.set("%s · %s" % (sel["name"], sel["ip"]))
            self.mac_lbl.configure(text="MAC  " + sel["mac"])
            if sel["wifi"]:
                self.wifi_warn.pack(anchor="w", padx=18, pady=(6, 0))
            else:
                self.wifi_warn.pack_forget()
        else:
            self.ad_menu.set(self.T("no_adapter"))
            self.mac_lbl.configure(text="")
            self.wifi_warn.pack_forget()

    def pick_adapter(self, label):
        for a in self.adapters:
            if label == "%s · %s" % (a["name"], a["ip"]):
                cfg["adapter"] = a["name"]
                save_cfg()
        self.refresh_adapters()
        self.refresh_pair(force=True)

    def refresh_pair(self, force=False):
        sel = selected_adapter()
        addr = f"{sel['ip']}:{PORT}" if sel else self.T("no_adapter")
        lines = (f"{self.T('ip_line')}: {addr}\n{self.T('mac_line')}: {sel['mac']}" if sel else addr)
        if core.link["run"]:
            lines += "\n" + self.T("via_service")
        self.addr_lbl.configure(text=lines)
        if not self.pin_lbl:  # QR-code staat op het tabblad Start
            return
        pin = cfg["pin"]
        self.pin_lbl.configure(text=f"{pin[:3]} {pin[3:]}")
        self.pair_addr.configure(text=f"{self.T('pair_addr')}: {addr}")
        uri = pair_uri()
        if uri == self.last_uri and not force:
            return
        self.last_uri = uri
        img = make_qr_image(uri)
        self.qr_img = ctk.CTkImage(light_image=img, dark_image=img, size=(190, 190))
        self.qr_lbl.configure(image=self.qr_img)

    def make_new_pin(self):
        new_pin()
        self.refresh_pair(force=True)

    def copy_mac(self):
        sel = selected_adapter()
        if not sel:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(sel["mac"])
        self.copy_lbl.configure(text=self.T("copied"))
        self.root.after(2000, lambda: self.copy_lbl.configure(text=""))

    def open_tool(self, name):
        try:
            os.startfile(name)  # Windows
        except Exception:
            pass

    def check_wake(self):
        """Laat Windows zien welke apparaten de pc nu wakker mogen maken (powercfg, geen beheerder nodig)."""
        def work():
            try:
                res = subprocess.run(["powercfg", "/devicequery", "wake_armed"], capture_output=True, text=True,
                                     errors="replace", timeout=15, creationflags=0x08000000)
                lines = [x.strip() for x in res.stdout.splitlines() if x.strip()]
                text = self.T("check_text", list="\n".join(lines) or self.T("check_none"))
            except Exception:
                text = self.T("check_failed")
            self.cmds.put(("msg", self.T("check_title"), text))
        threading.Thread(target=work, daemon=True).start()

    # --------------------------------------------------------- slaaptimer ----
    def pick_timer_action(self, label):
        for a in TIMER_ACTIONS:
            if label == self.T("act_" + a):
                self.timer_action = a

    def start_timer(self, minutes):
        if not cfg.get("allow_" + self.timer_action, True):
            self.timer_msg.configure(text=self.T("timer_off"))
            return
        self.timer_msg.configure(text="")
        core.request_timer(self.timer_action, minutes)
        self.render_timer()

    def start_custom_timer(self):
        try:
            minutes = int(str(self.timer_entry.get()).strip())
        except (TypeError, ValueError):
            minutes = 0
        if not 1 <= minutes <= TIMER_MAX_MIN:
            self.timer_msg.configure(text=self.T("timer_bad"))
            return
        self.start_timer(minutes)

    def cancel_timer(self):
        core.request_cancel_timer()
        self.render_timer()

    @staticmethod
    def fmt_left(secs):
        secs = max(0, int(secs))
        h, rest = divmod(secs, 3600)
        return "%d:%02d:%02d" % (h, rest // 60, rest % 60) if h else "%d:%02d" % (rest // 60, rest % 60)

    def render_timer(self):
        t = state["timer"]
        if t and t[1] - time.time() <= 60 and self.timer_warned != t[1]:  # waarschuwing 1 minuut van tevoren
            self.timer_warned = t[1]
            self.notify(self.T("timer_warn", action=self.T("act_" + t[0])))
        if not self.timer_card:
            return
        shown = "active" if t else "idle"
        if shown != self.timer_shown:
            self.timer_shown = shown
            (self.timer_idle if t else self.timer_active).pack_forget()
            (self.timer_active if t else self.timer_idle).pack(fill="x")
        if t:
            self.timer_lbl.configure(text=self.T("timer_left", action=self.T("act_" + t[0]),
                                                 time=self.fmt_left(t[1] - time.time())))

    # ------------------------------------------------------------- thema ----
    def restyle(self):
        apply_theme()
        self.build()

    def set_theme(self, name):
        cfg["theme"] = name
        cfg["accent"] = ""  # een preset heeft zijn eigen accentkleur
        save_cfg()
        self.restyle()

    def set_accent(self, hexcol):
        cfg["accent"] = hexcol
        save_cfg()
        self.restyle()

    # --------------------------------------------------------- callbacks ----
    def set_allow(self, action):
        cfg["allow_" + action] = self.allow_vars[action].get()
        save_cfg()

    def set_flag(self, key, var):
        cfg[key] = var.get()
        save_cfg()

    def set_auto(self):
        cfg["autostart"] = self.auto_var.get()
        set_autostart(cfg["autostart"])
        save_cfg()

    def set_service(self):
        """Achtergronddienst aan/uit. Windows vraagt om beheerdersrechten; dat gebeurt in een apart proces."""
        want = bool(self.svc_var.get())
        if self.svc_busy or want == cfg["service"]:
            return
        self.svc_busy = True
        self.svc_msg.configure(text=self.T("service_busy"), text_color=MUTED)
        threading.Thread(target=self._service_work, args=(want,), daemon=True).start()

    def _service_work(self, want):
        import service
        appdata = os.path.dirname(CFG_DIR)
        if want:
            core.stop_local_server()  # poort 5050 vrijgeven voor de dienst
            ok = service.run_elevated(["--install-service", "--appdata", appdata]) == 0
            if ok:
                cfg["service"] = True
                save_cfg()
                core.start_link()
            else:
                core.start_local_server(tries=5)
        else:
            ok = service.run_elevated(["--uninstall-service"]) == 0
            if ok:
                core.stop_link()
                cfg["service"] = False
                save_cfg()
                if core.start_local_server(tries=10):
                    ensure_mdns()
        self.cmds.put(("svc", ok))

    def change_lang(self, name):
        for code, n in LANG_NAMES.items():
            if n == name:
                self.lang = code
                cfg["language"] = code
        save_cfg()
        self.build()

    def toggle_pause(self):
        core.request_pause(state["enabled"])
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def show(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def on_close(self):
        save_cfg()
        if cfg["close_tray"]:
            self.root.withdraw()
            if not self.notified_tray:
                self.notified_tray = True
                self.notify(self.T("in_tray"))
        else:
            self.quit()

    def quit(self):
        save_cfg()
        try:
            self.icon.stop()
        except Exception:
            pass
        self.root.destroy()
        os._exit(0)

    def notify(self, msg):
        try:
            self.icon.notify(msg, APP)
        except Exception:
            pass

    # ------------------------------------------------------------- logboek ----
    def add_log(self, text, ts=None):
        self.log.insert(0, (time.strftime("%H:%M", time.localtime(ts)), text))
        del self.log[LOG_MAX:]
        self.render_log()

    def render_log(self):
        for i, lb in enumerate(self.log_lbls):
            if i < len(self.log):
                lb.configure(text="%s    %s" % self.log[i], text_color=TEXT)
            else:
                lb.configure(text=self.T("log_empty") if (i == 0 and not self.log) else "", text_color=MUTED)

    def who(self, w):
        return {"pc": self.T("who_pc"), "pause": self.T("who_pause")}.get(w, w)

    def handle_event(self, ev):
        kind, arg = ev[0], ev[1]
        ts = ev[2] if len(ev) > 2 else None
        fresh = ts is None or time.time() - ts < 10  # oude gebeurtenissen (na opnieuw verbinden): geen melding
        msg = note = None
        if kind == "cmd":
            action, ip = arg
            name = self.T("act_" + action)
            msg, note = self.T("log_cmd", action=name, ip=ip), self.T("notice_cmd", action=name, ip=ip)
        elif kind == "badpin":
            msg, note = self.T("log_badpin", ip=arg), self.T("wrong_pin", ip=arg)
        elif kind == "locked":
            msg = note = self.T("log_locked", ip=arg)
        elif kind == "timer_set":
            action, minutes, who = arg
            msg = note = self.T("log_timer_set", action=self.T("act_" + action), min=minutes, who=self.who(who))
        elif kind == "timer_cancel":
            msg = note = self.T("log_timer_cancel", who=self.who(arg))
        elif kind == "timer_fired":
            msg = note = self.T("log_timer_fired", action=self.T("act_" + arg))
        if msg:
            self.add_log(msg, ts)
        if note and fresh:
            self.notify(note)

    # ----------------------------------------------------------- animatie ----
    def mode(self):
        if cfg["service"] and core.link["run"] and not core.link["up"]:
            return "nolink", None
        pend = state["pending"]
        if pend and time.time() - pend[1] < BUSY_SECONDS:
            return "busy", pend
        if pend:
            state["pending"] = None
        return ("ready" if state["enabled"] else "paused"), None

    def anim(self):
        try:
            mode, _ = self.mode()
            last = state["last"]
            pulse = max(0.0, 1.0 - (time.time() - last[2]) / 1.5) if last else 0.0
            self.orb.draw(mode, pulse)
        except Exception:
            pass
        self.root.after(33, self.anim)

    # -------------------------------------------------------------- tick ----
    def tick(self):
        self.ticks += 1
        while not self.cmds.empty():
            c = self.cmds.get_nowait()
            if c == "show":
                self.show()
            elif c == "pause":
                self.toggle_pause()
            elif c == "timer_cancel":
                self.cancel_timer()
            elif c == "quit":
                self.quit()
            elif isinstance(c, tuple) and c[0] == "msg":
                messagebox.showinfo(c[1], c[2])
            elif isinstance(c, tuple) and c[0] == "svc":
                self.svc_busy = False
                if self.page == "settings":
                    self.svc_var.set(cfg["service"])
                    self.svc_msg.configure(text="" if c[1] else self.T("service_failed"),
                                           text_color=MUTED if c[1] else BAD)
                self.refresh_pair()
        while not events.empty():
            self.handle_event(events.get_nowait())
        try:
            self.render_timer()
            mode, pend = self.mode()
            if mode == "busy":
                self.sub_lbl.configure(text=self.T("pending", action=self.T("act_" + pend[0])))
                self.pill.configure(text="●  " + self.T("pill_busy"), fg_color=lerp(WARN, CARD, 0.82), text_color=WARN)
            elif mode == "nolink":
                self.sub_lbl.configure(text=self.T("nolink"))
                self.pill.configure(text="●  " + self.T("pill_nolink"), fg_color=lerp(WARN, CARD, 0.82),
                                    text_color=WARN)
            elif mode == "paused":
                self.sub_lbl.configure(text=self.T("paused"))
                self.pill.configure(text="●  " + self.T("pill_paused"), fg_color=CARD2, text_color=MUTED)
            else:
                self.sub_lbl.configure(text=self.T("ready"))
                self.pill.configure(text="●  " + self.T("pill_ready"), fg_color=lerp(GREEN, CARD, 0.82), text_color=GREEN)
            paused = not state["enabled"]
            self.pause_btn.configure(text=("▶  " + self.T("resume")) if paused else ("⏸  " + self.T("pause")),
                                     fg_color=GREEN if paused else ACCENT,
                                     hover_color=lerp(GREEN, "#000000", 0.14) if paused else ACCENT_HOVER)
            last = state["last"]
            if last:
                src = self.T("timer_title") if last[1] == "timer" else last[1]
                self.last_lbl.configure(text="%s: %s · %s · %s" % (
                    self.T("last_action"), self.T("act_" + last[0]), src, time.strftime("%H:%M", time.localtime(last[2]))))
            else:
                self.last_lbl.configure(text="%s: %s" % (self.T("last_action"), self.T("none_yet")))
            if self.ticks % 100 == 0:  # netwerk kan veranderd zijn (ander wifi/kabel) -> nieuwe QR-code
                self.refresh_adapters()
                self.refresh_pair()
        except Exception:
            pass
        self.root.after(100, self.tick)

    def run(self):
        self.root.mainloop()


_mdns = []
_guard = []


def ensure_mdns():
    if not _mdns:
        zc = start_mdns()
        if zc:
            _mdns.append(zc)


def main():
    guard = socket.socket()  # voorkomt dat de pc-app twee keer draait
    try:
        guard.bind(("127.0.0.1", core.GUI_LOCK_PORT))
    except OSError:
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror(APP, STR[cfg["language"]]["already"].format(port=core.GUI_LOCK_PORT))
        return
    _guard.append(guard)
    if cfg["service"]:
        core.start_link()  # de achtergronddienst doet het netwerk; deze app doet vergrendelen/media
    elif core.start_local_server():
        ensure_mdns()
    else:
        import service
        if service.is_installed():  # dienst draait al (bijv. instellingen gewist): daarmee verbinden
            cfg["service"] = True
            save_cfg()
            core.start_link()
        else:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(APP, STR[cfg["language"]]["already"].format(port=PORT))
            return
    set_autostart(cfg["autostart"])  # houdt het pad ook goed als je de exe verplaatst
    App().run()


if __name__ == "__main__":
    main()
