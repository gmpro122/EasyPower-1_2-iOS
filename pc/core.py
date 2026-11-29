"""
Easy Power - core (netwerkserver, stroomacties, instellingen, vertalingen).
De interface staat in easy_power.py. Dit bestand gebruikt alleen de standaardbibliotheek
(psutil en zeroconf worden optioneel gebruikt als ze geinstalleerd zijn).

PROTOCOL (TCP, poort 5050, regels JSON eindigend op \\n)
  server -> client direct na verbinden:
      {"app":"easypower","v":1,"name":"MIJN-PC","nonce":"<hex>","mac":"AA:BB:..","enabled":true,"actions":[...]}
  client -> server (optioneel; zonder commando = alleen een statuscheck):
      {"cmd":"shutdown","sig":"<hex>"}      sig = HMAC-SHA256(sleutel=pincode, bericht="<nonce>:<cmd>")
  server -> client:   {"ok":true}   of   {"ok":false,"err":"pin|paused|disabled|locked|unknown|bad|nouser"}
De pincode zelf wordt dus nooit verstuurd en een opgevangen bericht werkt niet opnieuw (nonce per verbinding).

Commando's: shutdown, restart, sleep, lock | play_pause, next, prev, vol_up, vol_down, mute |
            timer:<shutdown|sleep>:<minuten 1-1440>, timer_cancel | auth (alleen pincode controleren)
De hello bevat ook "timer": null of {"action":"shutdown","left":<seconden>}.
"actions" bevat de toegestane stroomacties, plus "media" en "timer" als die beschikbaar zijn.

ACHTERGRONDDIENST (starten vóór inloggen, zie service.py)
  De dienst draait als SYSTEM en doet het netwerk + afsluiten/herstarten/slaapstand + de timer.
  Vergrendelen en media moeten in de sessie van de gebruiker gebeuren: daarvoor verbindt de pc-app in het
  systeemvak met 127.0.0.1:5051 (ondertekend met dezelfde pincode) en voert die acties uit op verzoek van de dienst.
"""
import hashlib
import hmac
import ipaddress
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from urllib.parse import quote

APP = "Easy Power"
APP_VERSION = "1.1.0"
COPYRIGHT = "© 2026 Easy Power"
PORT = 5050
AGENT_PORT = 5051  # alleen 127.0.0.1: koppeling tussen achtergronddienst en pc-app
GUI_LOCK_PORT = 5052  # alleen 127.0.0.1: voorkomt dat de pc-app twee keer draait
SERVICE_TYPE = "_easypower._tcp.local."
ACTIONS = ("shutdown", "restart", "sleep", "lock")  # stroomacties (elk met een eigen schakelaar)
MEDIA = ("play_pause", "next", "prev", "vol_up", "vol_down", "mute")  # samen onder "allow_media"
USER_ACTIONS = ("lock",) + MEDIA  # moeten in de sessie van de ingelogde gebruiker gebeuren
TIMER_ACTIONS = ("shutdown", "sleep")
TIMER_MAX_MIN = 24 * 60
MAX_FAILS, FAIL_WINDOW = 5, 60  # 5 foute pogingen per minuut -> tijdelijk geblokkeerd

# --------------------------------------------------------------------------- #
# Vertalingen
# --------------------------------------------------------------------------- #
STR = {
    "nl": {
        "subtitle": "Je pc, bediend vanaf je telefoon",
        "ready": "Klaar voor commando's van je telefoon",
        "paused": "Afstandsbediening gepauzeerd",
        "pending": "Bezig met: {action}…",
        "pill_ready": "Actief", "pill_paused": "Gepauzeerd", "pill_busy": "Bezig",
        "pause": "Afstandsbediening pauzeren", "resume": "Afstandsbediening hervatten",
        "last_action": "Laatste actie", "none_yet": "Nog niets ontvangen",
        "ip_line": "Adres", "mac_line": "MAC",
        "pair_title": "Koppel je telefoon",
        "pair_text": "Open Easy Power op je telefoon, tik op \"QR scannen\" en scan deze code. Of typ de pincode in de app.",
        "pin": "Pincode", "new_pin": "Nieuwe pincode", "pair_addr": "Adres",
        "net_title": "Netwerkkaart",
        "adapter_hint": "Kies de kaart waarmee deze pc met je router verbonden is (bij voorkeur een kabel).",
        "copy_mac": "Kopieer MAC", "copied": "✓ Gekopieerd",
        "warn_wifi": "Let op: dit lijkt een wifi-adapter. Aanzetten op afstand (Wake-on-LAN) werkt bijna alleen via een netwerkkabel.",
        "no_adapter": "Geen netwerkkaart gevonden",
        "wol_title": "Aanzetten op afstand (Wake-on-LAN)",
        "wol_text": ("Om je pc vanaf je telefoon aan te zetten stel je eenmalig dit in:\n"
                     "1. BIOS/UEFI: zet 'Wake on LAN' (of 'Power on by PCI-E') aan.\n"
                     "2. Apparaatbeheer → netwerkkaart → Energiebeheer: vink 'Dit apparaat mag de computer uit de "
                     "slaapstand halen' en 'Alleen een magic packet' aan.\n"
                     "3. Energiebeheer → 'Kies wat de aan/uit-knoppen doen': zet 'Snel opstarten' uit.\n"
                     "4. Gebruik een netwerkkabel (geen wifi) en zet bij Instellingen → Opstarten 'Starten vóór inloggen' aan."),
        "btn_devmgmt": "Apparaatbeheer", "btn_power": "Energiebeheer", "btn_check": "Controleer",
        "check_title": "Wake-on-LAN controle",
        "check_text": "Deze apparaten mogen je pc nu wakker maken:\n\n{list}\n\nStaat je netwerkkaart er niet bij? Volg dan stap 2 van de checklist.",
        "check_none": "(geen)", "check_failed": "De controle is mislukt.",
        "perm_title": "Wat mag je telefoon doen?",
        "act_shutdown": "Afsluiten", "act_restart": "Herstarten", "act_sleep": "Slaapstand", "act_lock": "Vergrendelen",
        "force": "Programma's geforceerd sluiten",
        "force_hint": "Aan: afsluiten lukt altijd, maar niet-opgeslagen werk gaat verloren. Uit: Windows kan wachten op open programma's.",
        "log_title": "Recente activiteit", "log_empty": "Nog geen activiteit",
        "log_cmd": "{action} (vanaf {ip})", "log_badpin": "Foute pincode van {ip}",
        "log_locked": "Te veel pogingen, tijdelijk geblokkeerd ({ip})",
        "theme": "Thema", "accent": "Accentkleur", "settings": "Instellingen", "language": "Taal",
        "autostart": "Starten met Windows", "start_min": "Starten in systeemvak",
        "close_tray": "Blijven draaien in systeemvak bij sluiten",
        "tray_open": "Openen", "tray_pause": "Afstandsbediening pauzeren", "tray_quit": "Afsluiten",
        "in_tray": "Easy Power blijft draaien in het systeemvak.",
        "already": "Easy Power draait al (poort {port} is in gebruik).",
        "notice_cmd": "{action} gevraagd door {ip}", "wrong_pin": "Foute pincode van {ip}",
        "tab_start": "Start", "general": "Algemeen", "startup_title": "Opstarten",
        "act_media": "Mediabediening (afspelen/pauze, volgende, volume)",
        "timer_title": "Slaaptimer",
        "timer_text": "Sluit de pc af of zet hem in slaapstand na een tijd die jij kiest. Kan ook vanaf je telefoon.",
        "timer_minutes": "Minuten", "timer_start": "Start timer", "timer_cancel": "Annuleren",
        "timer_left": "{action} over {time}", "timer_bad": "Vul een aantal minuten in tussen 1 en 1440.",
        "timer_off": "Deze actie staat uit bij \"Wat mag je telefoon doen?\".",
        "log_timer_set": "Slaaptimer: {action} over {min} min ({who})",
        "log_timer_cancel": "Slaaptimer geannuleerd ({who})", "log_timer_fired": "Slaaptimer: {action}",
        "timer_warn": "{action} over 1 minuut (slaaptimer). Annuleer in Easy Power als je dat niet wilt.",
        "tray_timer_cancel": "Slaaptimer annuleren", "who_pc": "deze pc", "who_pause": "gepauzeerd",
        "service": "Starten vóór inloggen (achtergronddienst)",
        "service_hint": ("Easy Power draait dan al op het inlogscherm. Zet je de pc met je telefoon aan, dan kun je hem "
                         "meteen ook weer afsluiten. Vergrendelen en media werken pas na inloggen. Vraagt eenmalig "
                         "om beheerdersrechten."),
        "service_busy": "Bezig… bevestig de Windows-vraag om beheerdersrechten.",
        "service_failed": "Dat is niet gelukt. Heb je de vraag om beheerdersrechten bevestigd?",
        "nolink": "Achtergronddienst niet bereikbaar", "pill_nolink": "Geen dienst",
        "via_service": "Via de achtergronddienst",
    },
    "en": {
        "subtitle": "Your PC, controlled from your phone",
        "ready": "Ready for commands from your phone",
        "paused": "Remote control paused",
        "pending": "Working on: {action}…",
        "pill_ready": "Active", "pill_paused": "Paused", "pill_busy": "Busy",
        "pause": "Pause remote control", "resume": "Resume remote control",
        "last_action": "Last action", "none_yet": "Nothing received yet",
        "ip_line": "Address", "mac_line": "MAC",
        "pair_title": "Connect your phone",
        "pair_text": "Open Easy Power on your phone, tap \"Scan QR\" and scan this code. Or type the PIN in the app.",
        "pin": "PIN", "new_pin": "New PIN", "pair_addr": "Address",
        "net_title": "Network adapter",
        "adapter_hint": "Pick the adapter that connects this PC to your router (preferably a cable).",
        "copy_mac": "Copy MAC", "copied": "✓ Copied",
        "warn_wifi": "Note: this looks like a Wi-Fi adapter. Waking a PC remotely (Wake-on-LAN) almost only works over a network cable.",
        "no_adapter": "No network adapter found",
        "wol_title": "Turn on remotely (Wake-on-LAN)",
        "wol_text": ("To turn your PC on from your phone, set this up once:\n"
                     "1. BIOS/UEFI: enable 'Wake on LAN' (or 'Power on by PCI-E').\n"
                     "2. Device Manager → network adapter → Power Management: tick 'Allow this device to wake the "
                     "computer' and 'Only allow a magic packet'.\n"
                     "3. Power Options → 'Choose what the power buttons do': turn off 'Fast startup'.\n"
                     "4. Use a network cable (not Wi-Fi) and turn on Settings → Startup → 'Start before sign-in'."),
        "btn_devmgmt": "Device Manager", "btn_power": "Power Options", "btn_check": "Check",
        "check_title": "Wake-on-LAN check",
        "check_text": "These devices may wake your PC right now:\n\n{list}\n\nIs your network adapter missing? Follow step 2 of the checklist.",
        "check_none": "(none)", "check_failed": "The check failed.",
        "perm_title": "What may your phone do?",
        "act_shutdown": "Shut down", "act_restart": "Restart", "act_sleep": "Sleep", "act_lock": "Lock",
        "force": "Force-close programs",
        "force_hint": "On: shutdown always works, but unsaved work is lost. Off: Windows may wait for open programs.",
        "log_title": "Recent activity", "log_empty": "No activity yet",
        "log_cmd": "{action} (from {ip})", "log_badpin": "Wrong PIN from {ip}",
        "log_locked": "Too many attempts, temporarily blocked ({ip})",
        "theme": "Theme", "accent": "Accent colour", "settings": "Settings", "language": "Language",
        "autostart": "Start with Windows", "start_min": "Start in tray",
        "close_tray": "Keep running in tray when closing",
        "tray_open": "Open", "tray_pause": "Pause remote control", "tray_quit": "Quit",
        "in_tray": "Easy Power keeps running in the system tray.",
        "already": "Easy Power is already running (port {port} is in use).",
        "notice_cmd": "{action} requested by {ip}", "wrong_pin": "Wrong PIN from {ip}",
        "tab_start": "Home", "general": "General", "startup_title": "Startup",
        "act_media": "Media control (play/pause, next, volume)",
        "timer_title": "Sleep timer",
        "timer_text": "Shut down or put the PC to sleep after a time you choose. Also works from your phone.",
        "timer_minutes": "Minutes", "timer_start": "Start timer", "timer_cancel": "Cancel",
        "timer_left": "{action} in {time}", "timer_bad": "Enter a number of minutes between 1 and 1440.",
        "timer_off": "This action is switched off under \"What may your phone do?\".",
        "log_timer_set": "Sleep timer: {action} in {min} min ({who})",
        "log_timer_cancel": "Sleep timer cancelled ({who})", "log_timer_fired": "Sleep timer: {action}",
        "timer_warn": "{action} in 1 minute (sleep timer). Cancel it in Easy Power if you don't want that.",
        "tray_timer_cancel": "Cancel sleep timer", "who_pc": "this PC", "who_pause": "paused",
        "service": "Start before sign-in (background service)",
        "service_hint": ("Easy Power then already runs on the sign-in screen. Turn the PC on with your phone and you "
                         "can shut it down again straight away. Lock and media only work after signing in. Asks for "
                         "administrator rights once."),
        "service_busy": "Working… confirm the Windows administrator prompt.",
        "service_failed": "That did not work. Did you confirm the administrator prompt?",
        "nolink": "Background service not reachable", "pill_nolink": "No service",
        "via_service": "Through the background service",
    },
}
LANG_NAMES = {"en": "English", "nl": "Nederlands"}

# --------------------------------------------------------------------------- #
# Thema's (de telefoon-app heeft precies dezelfde paletten). Standaard "aurora".
# --------------------------------------------------------------------------- #
THEMES = {
    "aurora": dict(light=True, bg="#EEEAFB", card="#FBFAFF", card2="#E5E0F6", text="#2E2F6B", muted="#726F9A",
                   accent="#8E7CF0", accent2="#5BC4E8", accent3="#F58FB4", green="#27B79A", warn="#EE9F45",
                   bad="#E5567F", gray="#C6C1E2"),
    "aurora_dark": dict(light=False, bg="#151230", card="#1F1B42", card2="#2D2858", text="#F2EFFF", muted="#A9A4D0",
                        accent="#9D8CFF", accent2="#5ED3F0", accent3="#F58FB4", green="#34D3A8", warn="#F5A94F",
                        bad="#F2698E", gray="#413C74"),
    "midnight": dict(light=False, bg="#0B0E14", card="#141925", card2="#1D2535", text="#E6E9F2", muted="#8B93A7",
                     accent="#6366F1", accent2="#22D3EE", accent3="#A78BFA", green="#10B981", warn="#F59E0B",
                     bad="#EF4444", gray="#3B4256"),
    "ocean": dict(light=False, bg="#08171F", card="#0E2531", card2="#16394A", text="#E4F4F8", muted="#86A9B8",
                  accent="#1FA5E0", accent2="#4FE0C8", accent3="#6C8CFF", green="#22C55E", warn="#F59E0B",
                  bad="#EF4466", gray="#2D5568"),
    "sunset": dict(light=False, bg="#1C1117", card="#2A1822", card2="#3B2332", text="#FCEDEF", muted="#BE9AA6",
                   accent="#F2607E", accent2="#FFB067", accent3="#C77DFF", green="#2DD4A0", warn="#FBBF24",
                   bad="#FF5A5F", gray="#5A3A4C"),
    "mint": dict(light=True, bg="#E5F5EE", card="#F7FDFA", card2="#D2EBE0", text="#16382F", muted="#5E8378",
                 accent="#2DB58C", accent2="#4AC5E3", accent3="#8BD87A", green="#1FA971", warn="#E8963A",
                 bad="#E04F6B", gray="#B5D6CB"),
}
THEME_ORDER = ["aurora", "aurora_dark", "midnight", "ocean", "sunset", "mint"]
ACCENTS = ["#8E7CF0", "#F58FB4", "#5BC4E8", "#2DB58C", "#F5A04B", "#EF5B6F", "#3B82F6"]

# --------------------------------------------------------------------------- #
# Instellingen (%APPDATA%\EasyPower\config.json)
# --------------------------------------------------------------------------- #
CFG_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "EasyPower")
CFG_FILE = os.path.join(CFG_DIR, "config.json")


def default_language():
    try:
        import ctypes
        return "nl" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x13 else "en"
    except Exception:
        return "en"


DEFAULT_CFG = {
    "language": "",
    "theme": "aurora",
    "accent": "",
    "pin": "",
    "adapter": "",
    "allow_shutdown": True,
    "allow_restart": True,
    "allow_sleep": True,
    "allow_lock": True,
    "allow_media": True,
    "force": False,
    "service": False,  # starten vóór inloggen (achtergronddienst geinstalleerd)
    "autostart": True,
    "start_min": False,
    "close_tray": True,
}
_first_save = []


def load_cfg():
    c = dict(DEFAULT_CFG)
    try:
        with open(CFG_FILE, "r", encoding="utf-8") as f:
            c.update(json.load(f))
    except Exception:
        pass
    if c["language"] not in STR:
        c["language"] = default_language()
    if c["theme"] not in THEMES:
        c["theme"] = "aurora"
    if not (isinstance(c["pin"], str) and c["pin"].isdigit() and len(c["pin"]) == 6):
        c["pin"] = "%06d" % secrets.randbelow(10 ** 6)
        _first_save.append(True)
    return c


def save_cfg():
    try:
        os.makedirs(CFG_DIR, exist_ok=True)
        tmp = CFG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, CFG_FILE)
    except Exception:
        pass


cfg = load_cfg()
if _first_save:
    save_cfg()


_cfg_mtime = [None]


def reload_cfg_if_changed():
    """De achtergronddienst leest de instellingen opnieuw als de pc-app ze heeft gewijzigd (pincode, rechten...)."""
    try:
        m = os.path.getmtime(CFG_FILE)
    except OSError:
        return False
    if m == _cfg_mtime[0]:
        return False
    _cfg_mtime[0] = m
    new = load_cfg()
    cfg.clear()
    cfg.update(new)
    return True


def new_pin():
    cfg["pin"] = "%06d" % secrets.randbelow(10 ** 6)
    save_cfg()


# --------------------------------------------------------------------------- #
# Netwerkkaarten / adressen
# --------------------------------------------------------------------------- #
HIDE = ("vethernet", "vmware", "virtualbox", "vbox", "loopback", "vpn", "tailscale", "hamachi", "bluetooth", "wsl",
        "docker", "npcap")
WIFI = ("wi-fi", "wifi", "wlan", "wireless", "wlp")


def hostname():
    return socket.gethostname()


def primary_ip():
    try:  # de kaart waarmee je het internet op gaat (er wordt niets verstuurd)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def calc_bc(ip, mask):
    try:
        return str(ipaddress.IPv4Network("%s/%s" % (ip, mask), strict=False).broadcast_address)
    except Exception:
        return "255.255.255.255"


def is_wifi(name):
    n = name.lower()
    return any(w in n for w in WIFI)


def fmt_mac(raw):
    raw = raw.replace("-", ":").upper()
    return raw if len(raw.split(":")) == 6 else ""


def adapters():
    """[{name, ip, mac, bc, wifi}] van actieve IPv4-netwerkkaarten (voorkeurskaart eerst)."""
    out = []
    prim = primary_ip()
    try:
        import psutil
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            st = stats.get(name)
            if st is not None and not st.isup:
                continue
            ip = mask = mac = None
            for a in addrs:
                if a.family == socket.AF_INET and a.address and not a.address.startswith(("127.", "169.254.")):
                    ip, mask = a.address, a.netmask
                elif a.family == psutil.AF_LINK and a.address:
                    mac = fmt_mac(a.address)
            if ip and mac and (ip == prim or not any(h in name.lower() for h in HIDE)):
                out.append(dict(name=name, ip=ip, mac=mac, bc=calc_bc(ip, mask or "255.255.255.0"), wifi=is_wifi(name)))
    except Exception:
        pass
    if not out and prim:  # zonder psutil: beste gok
        h = "%012X" % uuid.getnode()
        mac = ":".join(h[i:i + 2] for i in range(0, 12, 2))
        out.append(dict(name="LAN", ip=prim, mac=mac, bc=calc_bc(prim, "255.255.255.0"), wifi=False))
    out.sort(key=lambda a: a["ip"] != prim)
    return out


def selected_adapter():
    lst = adapters()
    for a in lst:
        if a["name"] == cfg["adapter"]:
            return a
    return lst[0] if lst else None


def pair_uri():
    """Wat de QR-code bevat: adres, poort, pincode, MAC (voor Wake-on-LAN), broadcast en pc-naam."""
    a = selected_adapter() or {}
    return "easypower://connect?ip=%s&port=%d&pin=%s&mac=%s&bc=%s&name=%s" % (
        a.get("ip", ""), PORT, cfg["pin"], quote(a.get("mac", "")), a.get("bc", ""), quote(hostname()))


# --------------------------------------------------------------------------- #
# Stroomacties en media
# --------------------------------------------------------------------------- #
# pending = (actie, tijdstip); timer = (actie, tijdstip waarop hij afgaat)
state = {"enabled": True, "pending": None, "last": None, "timer": None}
events = queue.Queue()  # ("cmd", (actie, ip)) / ("badpin", ip) / ("locked", ip) / ("timer_set", (actie, min, wie)) ...
lock = threading.Lock()
SERVICE = False  # True in de achtergronddienst (service.py)

MEDIA_VK = {"play_pause": 0xB3, "next": 0xB0, "prev": 0xB1, "vol_up": 0xAF, "vol_down": 0xAE, "mute": 0xAD}


def _popen(args):
    flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    subprocess.Popen(args, creationflags=flags, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def press_key(vk, times=1):
    """Drukt een media-/volumetoets in, alsof je hem op je toetsenbord indrukt (werkt met elke mediaspeler)."""
    import ctypes
    user32 = ctypes.windll.user32
    for _ in range(times):
        user32.keybd_event(vk, 0, 1, 0)  # KEYEVENTF_EXTENDEDKEY
        user32.keybd_event(vk, 0, 1 | 2, 0)  # + KEYEVENTF_KEYUP


def run_action(action):
    """Voert de actie uit op Windows. Geeft False als dit geen Windows is."""
    if sys.platform != "win32":
        return False
    force = ["/f"] if cfg["force"] else []
    if action == "shutdown":
        _popen(["shutdown", "/s", "/t", "5", "/c", APP] + force)
    elif action == "restart":
        _popen(["shutdown", "/r", "/t", "5", "/c", APP] + force)
    elif action == "sleep":  # echte slaapstand (ook als slaapstand/hibernate aan staat)
        _popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                "Add-Type -AssemblyName System.Windows.Forms; "
                "[System.Windows.Forms.Application]::SetSuspendState('Suspend',$false,$false)"])
    elif action == "lock":
        _popen(["rundll32.exe", "user32.dll,LockWorkStation"])
    elif action in MEDIA_VK:
        press_key(MEDIA_VK[action], 2 if action in ("vol_up", "vol_down") else 1)  # 2 stappen = 4% volume
    else:
        return False
    return True


runner = run_action  # (tests vervangen dit)


def user_session_ok():
    """Kunnen vergrendelen en media nu? In de dienst alleen als de pc-app van de gebruiker verbonden is."""
    return not SERVICE or _agent["conn"] is not None


def dispatch(action):
    """Voert een actie uit, of laat de pc-app in de gebruikerssessie dat doen (vanuit de dienst)."""
    if SERVICE and action in USER_ACTIONS:
        agent_send({"run": action})
    else:
        runner(action)


def available_actions():
    """Wat de telefoon mag laten zien (staat in de hello)."""
    user = user_session_ok()
    out = [a for a in ACTIONS if cfg.get("allow_" + a, True) and (a != "lock" or user)]
    if cfg.get("allow_media", True) and user:
        out.append("media")
    if any(cfg.get("allow_" + a, True) for a in TIMER_ACTIONS):
        out.append("timer")
    return out


def set_enabled(flag):
    """Afstandsbediening aan/uit. Pauzeren annuleert ook een lopende slaaptimer."""
    state["enabled"] = bool(flag)
    if not flag:
        cancel_timer("pause")


# --------------------------------------------------------------------------- #
# Slaaptimer
# --------------------------------------------------------------------------- #
_timer = {"obj": None}


def set_timer(action, minutes, who):
    """Start (of vervangt) de slaaptimer. Geeft False bij een ongeldige actie of tijd."""
    if action not in TIMER_ACTIONS or not isinstance(minutes, int) or not 1 <= minutes <= TIMER_MAX_MIN:
        return False
    with lock:
        if _timer["obj"]:
            _timer["obj"].cancel()
        t = threading.Timer(minutes * 60, _timer_fire, args=(action,))
        t.daemon = True
        _timer["obj"] = t
        state["timer"] = (action, time.time() + minutes * 60)
        t.start()
    events.put(("timer_set", (action, minutes, who)))
    return True


def cancel_timer(who):
    with lock:
        had = _timer["obj"] is not None
        if had:
            _timer["obj"].cancel()
        _timer["obj"] = None
        state["timer"] = None
    if had:
        events.put(("timer_cancel", who))
    return had


def _timer_fire(action):
    with lock:
        if _timer["obj"] is None:  # net geannuleerd
            return
        _timer["obj"] = None
        state["timer"] = None
    now = time.time()
    state["last"] = (action, "timer", now)
    state["pending"] = (action, now)
    events.put(("timer_fired", action))
    dispatch(action)


def timer_info():
    t = state["timer"]
    return {"action": t[0], "left": max(0, int(round(t[1] - time.time())))} if t else None


def parse_timer_cmd(cmd):
    """'timer:shutdown:30' -> ('shutdown', 30), anders None."""
    parts = cmd.split(":")
    if len(parts) != 3 or parts[0] != "timer" or parts[1] not in TIMER_ACTIONS or not parts[2].isdigit():
        return None
    minutes = int(parts[2])
    return (parts[1], minutes) if 1 <= minutes <= TIMER_MAX_MIN else None


# --------------------------------------------------------------------------- #
# Netwerkserver
# --------------------------------------------------------------------------- #
_fails = deque()


def sign(pin, nonce, cmd):
    return hmac.new(pin.encode("utf-8"), ("%s:%s" % (nonce, cmd)).encode("utf-8"), hashlib.sha256).hexdigest()


def locked_out():
    now = time.time()
    while _fails and now - _fails[0] > FAIL_WINDOW:
        _fails.popleft()
    return len(_fails) >= MAX_FAILS


def _send(conn, obj):
    conn.sendall((json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8"))


def _read_line(conn, limit=1024):
    buf = b""
    try:
        while b"\n" not in buf and len(buf) < limit:
            chunk = conn.recv(256)
            if not chunk:
                break
            buf += chunk
    except OSError:
        return b""
    return buf.split(b"\n")[0]


def _execute(cmd, ip):
    """Een geldig ondertekend commando: geeft (antwoord voor de telefoon, actie om daarna uit te voeren of None)."""
    if cmd == "auth":  # alleen de pincode controleren
        return {"ok": True}, None
    is_timer = cmd.startswith("timer:")
    if cmd not in ACTIONS and cmd not in MEDIA and cmd != "timer_cancel" and not is_timer:
        return {"ok": False, "err": "unknown"}, None
    if not state["enabled"]:
        return {"ok": False, "err": "paused"}, None
    if cmd == "timer_cancel":
        cancel_timer(ip)
        return {"ok": True}, None
    if is_timer:
        t = parse_timer_cmd(cmd)
        if not t:
            return {"ok": False, "err": "bad"}, None
        if not cfg.get("allow_" + t[0], True):
            return {"ok": False, "err": "disabled"}, None
        set_timer(t[0], t[1], ip)
        return {"ok": True}, None
    if not cfg.get("allow_media" if cmd in MEDIA else "allow_" + cmd, True):
        return {"ok": False, "err": "disabled"}, None
    if cmd in USER_ACTIONS and not user_session_ok():
        return {"ok": False, "err": "nouser"}, None
    if cmd in MEDIA:
        return {"ok": True}, cmd  # media: geen logboek/melding (anders spam bij elke volumetik)
    state["last"] = (cmd, ip, time.time())
    if cmd in ("shutdown", "restart", "sleep"):
        state["pending"] = (cmd, time.time())
    events.put(("cmd", (cmd, ip)))
    return {"ok": True}, cmd


def handle(conn, addr):
    ip = addr[0]
    try:
        conn.settimeout(4)
        nonce = secrets.token_hex(16)
        a = selected_adapter()
        _send(conn, {"app": "easypower", "v": 2, "name": hostname(), "nonce": nonce,
                     "mac": a["mac"] if a else "", "enabled": state["enabled"],
                     "actions": available_actions(), "timer": timer_info()})
        raw = _read_line(conn)
        if not raw:  # alleen een statuscheck
            return
        try:
            req = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            return
        cmd = req.get("cmd") if isinstance(req, dict) else None
        sig = req.get("sig") if isinstance(req, dict) else None
        if not isinstance(cmd, str) or not isinstance(sig, str):
            _send(conn, {"ok": False, "err": "bad"})
            return
        with lock:
            blocked = locked_out()
        if blocked:
            _send(conn, {"ok": False, "err": "locked"})
            return
        if not hmac.compare_digest(sig.encode("utf-8"), sign(cfg["pin"], nonce, cmd).encode("utf-8")):
            with lock:
                _fails.append(time.time())
                now_blocked = locked_out()
            time.sleep(1)
            _send(conn, {"ok": False, "err": "pin"})
            events.put(("locked" if now_blocked else "badpin", ip))
            return
        reply, action = _execute(cmd, ip)
        _send(conn, reply)  # eerst antwoorden, daarna uitvoeren
        if action:
            if action not in MEDIA:
                time.sleep(0.2)
            dispatch(action)
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def server_loop(srv):
    while True:
        try:
            conn, addr = srv.accept()
        except OSError:
            break
        threading.Thread(target=handle, args=(conn, addr), daemon=True).start()


_local = {"srv": None}


def start_local_server(tries=1):
    """De pc-app zonder achtergronddienst: zelf luisteren op poort 5050. Geeft False als de poort bezet is."""
    for i in range(tries):
        srv = socket.socket()
        try:
            srv.bind(("0.0.0.0", PORT))
        except OSError:
            srv.close()
            if i + 1 < tries:
                time.sleep(1)
            continue
        srv.listen(5)
        _local["srv"] = srv
        threading.Thread(target=server_loop, args=(srv,), daemon=True).start()
        return True
    return False


def stop_local_server():
    srv, _local["srv"] = _local["srv"], None
    if srv:
        try:
            srv.close()
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# Koppeling achtergronddienst <-> pc-app (alleen 127.0.0.1)
#   dienst -> app:  {"nonce":..}  daarna  {"state":{..}} / {"ev":[tijd, soort, arg]} / {"run":"lock"}
#   app -> dienst:  {"sig": sign(pin, nonce, "agent")}  daarna  {"pause":true} / {"timer":["shutdown",30]} / {"timer":null}
# --------------------------------------------------------------------------- #
_agent = {"conn": None}
_agent_lock = threading.Lock()
history = deque(maxlen=6)  # laatste gebeurtenissen, voor als de pc-app (opnieuw) verbindt


def agent_send(obj):
    with _agent_lock:
        conn = _agent["conn"]
        if conn is None:
            return False
        try:
            _send(conn, obj)
            return True
        except OSError:
            _agent["conn"] = None
            return False


def snapshot():
    return {"enabled": state["enabled"], "pending": state["pending"], "last": state["last"], "timer": state["timer"]}


def _agent_session(conn):
    try:
        conn.settimeout(5)
        nonce = secrets.token_hex(16)
        _send(conn, {"app": "easypower-agent", "nonce": nonce})
        try:
            req = json.loads(_read_line(conn).decode("utf-8", "replace") or "null")
        except ValueError:
            req = None
        sig = req.get("sig") if isinstance(req, dict) else None
        if not isinstance(sig, str) or not hmac.compare_digest(
                sig.encode("utf-8"), sign(cfg["pin"], nonce, "agent").encode("utf-8")):
            _send(conn, {"ok": False})
            return
        _send(conn, {"ok": True})
        conn.settimeout(None)
        with _agent_lock:
            old, _agent["conn"] = _agent["conn"], conn
        if old:
            _hard_close(old)
        for item in list(history):
            agent_send({"ev": item})
        agent_send({"state": snapshot()})
        for line in conn.makefile("rb"):
            try:
                msg = json.loads(line.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if "pause" in msg:
                set_enabled(not msg["pause"])
            elif "timer" in msg:
                t = msg["timer"]
                if t is None:
                    cancel_timer("pc")
                elif isinstance(t, list) and len(t) == 2:
                    set_timer(t[0], t[1], "pc")
            agent_send({"state": snapshot()})
    except Exception:
        pass
    finally:
        with _agent_lock:
            if _agent["conn"] is conn:
                _agent["conn"] = None
        _hard_close(conn)


def agent_server_loop(srv):
    while True:
        try:
            conn, _ = srv.accept()
        except OSError:
            break
        threading.Thread(target=_agent_session, args=(conn,), daemon=True).start()


def service_pump(stop=None):
    """In de dienst: gebeurtenissen en de toestand doorgeven aan de pc-app, en gewijzigde instellingen inlezen."""
    n = 0
    while not (stop and stop.is_set()):
        while not events.empty():
            kind, arg = events.get_nowait()[:2]
            item = [time.time(), kind, arg]
            history.append(item)
            agent_send({"ev": item})
        if n % 4 == 0:
            agent_send({"state": snapshot()})
            reload_cfg_if_changed()
        n += 1
        time.sleep(0.25)


# ---- kant van de pc-app ---------------------------------------------------- #
link = {"conn": None, "up": False, "run": False}
_link_lock = threading.Lock()


def _tup(x):
    return tuple(_tup(i) for i in x) if isinstance(x, list) else x


def _link_session():
    s = socket.create_connection(("127.0.0.1", AGENT_PORT), timeout=3)
    try:
        f = s.makefile("rb")
        hello = json.loads(f.readline().decode("utf-8"))
        s.sendall((json.dumps({"sig": sign(cfg["pin"], hello["nonce"], "agent")}) + "\n").encode("utf-8"))
        if not json.loads(f.readline().decode("utf-8")).get("ok"):
            return
        s.settimeout(None)
        with _link_lock:
            link["conn"], link["up"] = s, True
        for line in f:
            if not link["run"]:
                break
            msg = json.loads(line.decode("utf-8", "replace"))
            if "state" in msg:
                st = msg["state"]
                state.update(enabled=st["enabled"], pending=_tup(st["pending"]), last=_tup(st["last"]),
                             timer=_tup(st["timer"]))
            elif "ev" in msg:
                ts, kind, arg = msg["ev"]
                events.put((kind, _tup(arg), ts))
            elif "run" in msg and msg["run"] in USER_ACTIONS:
                threading.Thread(target=runner, args=(msg["run"],), daemon=True).start()
    finally:
        with _link_lock:
            link["conn"], link["up"] = None, False
        _hard_close(s)


def _link_loop():
    while link["run"]:
        try:
            _link_session()
        except Exception:
            pass
        if link["run"]:
            time.sleep(2)


def start_link():
    """De pc-app als 'agent' van de achtergronddienst (verbindt opnieuw als de dienst herstart)."""
    if link["run"]:
        return
    link["run"] = True
    threading.Thread(target=_link_loop, daemon=True).start()


def _hard_close(s):
    """Echt sluiten, ook als er nog een makefile() aan hangt (anders blijft de verbinding open)."""
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        s.close()
    except OSError:
        pass


def stop_link():
    link["run"] = False
    with _link_lock:
        s = link["conn"]
    if s:
        _hard_close(s)


def _link_send(obj):
    with _link_lock:
        s = link["conn"]
        if s is None:
            return False
        try:
            s.sendall((json.dumps(obj) + "\n").encode("utf-8"))
            return True
        except OSError:
            return False


def request_pause(paused):
    """Vanuit de pc-app: via de dienst als die er is, anders hier."""
    if link["run"]:
        return _link_send({"pause": paused})
    set_enabled(not paused)
    return True


def request_timer(action, minutes):
    if link["run"]:
        return _link_send({"timer": [action, minutes]})
    return set_timer(action, minutes, "pc")


def request_cancel_timer():
    if link["run"]:
        return _link_send({"timer": None})
    cancel_timer("pc")
    return True


def start_mdns():
    """Meldt deze pc op het netwerk aan, zodat de telefoon hem terugvindt als het IP-adres verandert."""
    try:
        from zeroconf import ServiceInfo, Zeroconf
        a = selected_adapter()
        host = hostname()
        info = ServiceInfo(
            SERVICE_TYPE, "%s.%s" % (host, SERVICE_TYPE),
            addresses=[socket.inet_aton(x["ip"]) for x in adapters()] or [socket.inet_aton("127.0.0.1")],
            port=PORT,
            properties={"v": "1", "name": host, "mac": a["mac"] if a else ""},
            server="%s.local." % host,
        )
        zc = Zeroconf()
        zc.register_service(info)
        return zc
    except Exception:
        return None


def set_autostart(enable):
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                             winreg.KEY_SET_VALUE)
        if enable:
            if getattr(sys, "frozen", False):
                cmd = '"%s" --minimized' % sys.executable
            else:
                pyw = sys.executable.replace("python.exe", "pythonw.exe")
                cmd = '"%s" "%s" --minimized' % (pyw, os.path.abspath(sys.argv[0]))
            winreg.SetValueEx(key, "EasyPower", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, "EasyPower")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass
