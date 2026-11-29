"""
Easy Power - achtergronddienst ("starten vóór inloggen").

Een geplande taak van Windows start  "Easy Power.exe --service --appdata <map>"  bij het opstarten als SYSTEM,
dus al op het inlogscherm. Die dienst luistert op poort 5050, doet afsluiten / herstarten / slaapstand en de
slaaptimer, en geeft vergrendelen en media door aan de pc-app in het systeemvak (zie core.py, "Koppeling").

Waarom een geplande taak en geen klassieke Windows-service? Hetzelfde resultaat (draait als SYSTEM vanaf het
opstarten, herstart na een crash), maar zonder extra bibliotheken of een apart programma in de installer.

Dit bestand mag NIET customtkinter of andere schermbibliotheken importeren: het draait zonder bureaublad.
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from xml.sax.saxutils import escape

TASK = "EasyPower Service"
NO_WINDOW = 0x08000000


def _app_command(args):
    """[programma, argumenten] om deze app opnieuw te starten (exe of python-script)."""
    if getattr(sys, "frozen", False):
        return [sys.executable] + args
    exe = sys.executable
    pyw = exe.replace("python.exe", "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    return [exe, os.path.abspath(os.path.join(os.path.dirname(__file__), "easy_power.py"))] + args


def task_xml(appdata):
    cmd = _app_command(["--service", "--appdata", appdata])
    args = subprocess.list2cmdline(cmd[1:])
    return """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Easy Power: bediening vanaf je telefoon, al voor het inloggen.</Description></RegistrationInfo>
  <Triggers><BootTrigger><Enabled>true</Enabled></BootTrigger></Triggers>
  <Principals><Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <IdleSettings><StopOnIdleEnd>false</StopOnIdleEnd><RestartOnIdle>false</RestartOnIdle></IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>5</Priority>
    <RestartOnFailure><Interval>PT1M</Interval><Count>999</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author"><Exec><Command>%s</Command><Arguments>%s</Arguments></Exec></Actions>
</Task>
""" % (escape(cmd[0]), escape(args))


def _schtasks(*args):
    return subprocess.run(["schtasks"] + list(args), capture_output=True, text=True, errors="replace",
                          creationflags=NO_WINDOW if sys.platform == "win32" else 0)


def install(appdata):
    """Maakt de geplande taak en start hem meteen. Moet als beheerder draaien. Geeft 0 bij succes."""
    path = os.path.join(tempfile.gettempdir(), "easypower_task.xml")
    with open(path, "w", encoding="utf-16") as f:
        f.write(task_xml(appdata))
    try:
        res = _schtasks("/create", "/tn", TASK, "/xml", path, "/f")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if res.returncode != 0:
        return res.returncode
    return _schtasks("/run", "/tn", TASK).returncode


def uninstall():
    """Stopt en verwijdert de geplande taak. Moet als beheerder draaien. Geeft 0 bij succes (ook als hij er niet was)."""
    _schtasks("/end", "/tn", TASK)
    res = _schtasks("/delete", "/tn", TASK, "/f")
    return 0 if res.returncode == 0 or not is_installed() else res.returncode


def is_installed():
    return sys.platform == "win32" and _schtasks("/query", "/tn", TASK).returncode == 0


def run_elevated(args):
    """Start deze app met beheerdersrechten (Windows vraagt toestemming) en wacht. Geeft de exitcode (-1 = geweigerd)."""
    cmd = _app_command(args)

    def ps(s):
        return "'" + s.replace("'", "''") + "'"
    script = ("try { $p = Start-Process -FilePath %s -ArgumentList %s -Verb RunAs -Wait -PassThru -WindowStyle Hidden; "
              "exit $p.ExitCode } catch { exit -1 }" % (ps(cmd[0]), ps(subprocess.list2cmdline(cmd[1:]))))
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                             creationflags=NO_WINDOW, timeout=300)
        return res.returncode
    except Exception:
        return -1


def log_error(core, text):
    try:
        with open(os.path.join(core.CFG_DIR, "service.log"), "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except Exception:
        pass


def _bind(host, port):
    """Probeert te blijven binden: bij het opstarten kan een oude instantie nog even de poort hebben."""
    while True:
        s = socket.socket()
        try:
            s.bind((host, port))
            s.listen(5)
            return s
        except OSError:
            s.close()
            time.sleep(3)


def run_service():
    import core  # pas hier: APPDATA is dan al goed gezet (zie easy_power.py)
    core.SERVICE = True
    try:
        srv = _bind("0.0.0.0", core.PORT)
        threading.Thread(target=core.server_loop, args=(srv,), daemon=True).start()
        agent = _bind("127.0.0.1", core.AGENT_PORT)
        threading.Thread(target=core.agent_server_loop, args=(agent,), daemon=True).start()

        def mdns():  # bij het opstarten is het netwerk er soms nog niet: blijf het proberen
            while not core.adapters() or core.start_mdns() is None:
                time.sleep(30)
        threading.Thread(target=mdns, daemon=True).start()
        core.service_pump()
    except Exception:
        log_error(core, traceback.format_exc())
        raise
