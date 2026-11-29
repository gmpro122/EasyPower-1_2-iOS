"""
Tests voor het netwerkprotocol van Easy Power (alleen standaardbibliotheek).
Draai:  python -m unittest discover -s tests -v
De hulpfunctie `phone()` doet precies wat de Android-app doet.
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

os.environ["APPDATA"] = tempfile.mkdtemp()  # instellingen van de tests komen niet in je echte map
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pc"))
import core  # noqa: E402


def phone(port, pin, cmd=None, sig=None, read_reply=True):
    """Gedraagt zich als de telefoon: verbinden, hello lezen, (optioneel) commando met handtekening sturen."""
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    f = s.makefile("rwb")
    hello = json.loads(f.readline())
    reply = None
    if cmd is not None:
        sig = sig if sig is not None else core.sign(pin, hello["nonce"], cmd)
        f.write((json.dumps({"cmd": cmd, "sig": sig}) + "\n").encode())
        f.flush()
        if read_reply:
            reply = json.loads(f.readline())
    s.close()
    return hello, reply


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = socket.socket()
        cls.srv.bind(("127.0.0.1", 0))
        cls.srv.listen(5)
        cls.port = cls.srv.getsockname()[1]
        threading.Thread(target=core.server_loop, args=(cls.srv,), daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def tearDown(self):
        time.sleep(0.4)  # de server voert acties 0,2 s na het antwoord uit; laat die eerst afronden

    def setUp(self):
        self.ran = []
        core.runner = lambda a: self.ran.append(a) or True
        core._fails.clear()
        core.cancel_timer("test")
        core.SERVICE = False
        core.state.update(enabled=True, pending=None, last=None, timer=None)
        for a in core.ACTIONS + ("media",):
            core.cfg["allow_" + a] = True
        core.cfg["pin"] = "123456"
        while not core.events.empty():
            core.events.get_nowait()

    def test_status_check_without_command(self):
        hello, reply = phone(self.port, "123456")
        self.assertEqual(hello["app"], "easypower")
        self.assertEqual(hello["v"], 2)
        self.assertEqual(len(hello["nonce"]), 32)
        self.assertTrue(hello["enabled"])
        self.assertEqual(set(hello["actions"]), set(core.ACTIONS) | {"media", "timer"})
        self.assertIsNone(hello["timer"])
        self.assertIsNone(reply)
        self.assertEqual(self.ran, [])

    def test_each_action_runs_with_right_pin(self):
        for act in core.ACTIONS:
            _, reply = phone(self.port, "123456", act)
            self.assertEqual(reply, {"ok": True}, act)
        time.sleep(0.6)
        self.assertEqual(sorted(self.ran), sorted(core.ACTIONS))

    def test_auth_does_not_run_anything(self):
        _, reply = phone(self.port, "123456", "auth")
        self.assertEqual(reply, {"ok": True})
        time.sleep(0.4)
        self.assertEqual(self.ran, [])

    def test_wrong_pin_refused(self):
        t0 = time.time()
        _, reply = phone(self.port, "000000", "shutdown")
        self.assertEqual(reply, {"ok": False, "err": "pin"})
        self.assertGreaterEqual(time.time() - t0, 0.9)  # 1 seconde vertraging
        time.sleep(0.4)
        self.assertEqual(self.ran, [])
        self.assertEqual(core.events.get(timeout=1)[0], "badpin")

    def test_signature_cannot_be_replayed(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        f = s.makefile("rwb")
        h1 = json.loads(f.readline())
        s.close()
        old_sig = core.sign("123456", h1["nonce"], "shutdown")
        _, reply = phone(self.port, "123456", "shutdown", sig=old_sig)  # nieuwe verbinding = nieuwe nonce
        self.assertEqual(reply, {"ok": False, "err": "pin"})
        time.sleep(0.4)
        self.assertEqual(self.ran, [])

    def test_signature_is_bound_to_command(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        f = s.makefile("rwb")
        h = json.loads(f.readline())
        sig_lock = core.sign("123456", h["nonce"], "lock")
        f.write((json.dumps({"cmd": "shutdown", "sig": sig_lock}) + "\n").encode())
        f.flush()
        self.assertEqual(json.loads(f.readline()), {"ok": False, "err": "pin"})
        s.close()
        self.assertEqual(self.ran, [])

    def test_paused(self):
        core.state["enabled"] = False
        hello, reply = phone(self.port, "123456", "shutdown")
        self.assertFalse(hello["enabled"])
        self.assertEqual(reply, {"ok": False, "err": "paused"})
        self.assertEqual(self.ran, [])

    def test_disabled_action(self):
        core.cfg["allow_shutdown"] = False
        hello, reply = phone(self.port, "123456", "shutdown")
        self.assertNotIn("shutdown", hello["actions"])
        self.assertEqual(reply, {"ok": False, "err": "disabled"})
        _, ok = phone(self.port, "123456", "lock")
        self.assertEqual(ok, {"ok": True})

    def test_unknown_command(self):
        _, reply = phone(self.port, "123456", "format_c")
        self.assertEqual(reply, {"ok": False, "err": "unknown"})
        self.assertEqual(self.ran, [])

    def test_garbage_input_does_not_crash_server(self):
        for payload in (b"not json\n", b"[]\n", b'{"cmd":1,"sig":2}\n', b"\xff\xfe\n", b"x" * 5000):
            s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
            s.makefile("rb").readline()
            s.sendall(payload)
            s.settimeout(2)
            try:
                s.recv(200)
            except OSError:
                pass
            s.close()
        hello, _ = phone(self.port, "123456")  # server leeft nog
        self.assertEqual(hello["app"], "easypower")

    def test_lockout_after_too_many_failures(self):
        for _ in range(core.MAX_FAILS):
            core._fails.append(time.time())
        _, reply = phone(self.port, "123456", "shutdown")  # zelfs met goede pincode
        self.assertEqual(reply, {"ok": False, "err": "locked"})
        self.assertEqual(self.ran, [])
        core._fails.clear()
        _, reply = phone(self.port, "123456", "lock")
        self.assertEqual(reply, {"ok": True})

    def test_pending_state_set_for_shutdown_only(self):
        phone(self.port, "123456", "lock")
        self.wait_for(lambda: core.state["last"] is not None)
        self.assertEqual(core.state["last"][0], "lock")
        self.assertIsNone(core.state["pending"])
        phone(self.port, "123456", "shutdown")
        self.wait_for(lambda: core.state["pending"] is not None)
        self.assertEqual(core.state["pending"][0], "shutdown")
        self.assertEqual(core.state["last"][0], "shutdown")

    # ---- slaaptimer ----
    def test_timer_from_phone_shows_in_hello_and_cancels(self):
        _, reply = phone(self.port, "123456", "timer:shutdown:30")
        self.assertEqual(reply, {"ok": True})
        hello, _ = phone(self.port, "123456")
        self.assertEqual(hello["timer"]["action"], "shutdown")
        self.assertTrue(29 * 60 <= hello["timer"]["left"] <= 30 * 60)
        self.assertEqual(core.events.get(timeout=1), ("timer_set", ("shutdown", 30, "127.0.0.1")))
        _, reply = phone(self.port, "123456", "timer_cancel")
        self.assertEqual(reply, {"ok": True})
        self.assertIsNone(core.state["timer"])
        self.assertEqual(core.events.get(timeout=1), ("timer_cancel", "127.0.0.1"))
        self.assertEqual(self.ran, [])

    def test_timer_rejects_bad_values(self):
        for cmd in ("timer:shutdown:0", "timer:shutdown:1441", "timer:restart:10", "timer:shutdown:abc",
                    "timer:shutdown:-5", "timer:sleep"):
            _, reply = phone(self.port, "123456", cmd)
            self.assertEqual(reply, {"ok": False, "err": "bad"}, cmd)
        self.assertIsNone(core.state["timer"])

    def test_timer_respects_permissions_and_pause(self):
        core.cfg["allow_sleep"] = False
        _, reply = phone(self.port, "123456", "timer:sleep:10")
        self.assertEqual(reply, {"ok": False, "err": "disabled"})
        core.cfg["allow_sleep"] = True
        core.cfg["allow_shutdown"] = False
        hello, _ = phone(self.port, "123456")
        self.assertIn("timer", hello["actions"])  # slaapstand mag nog
        core.cfg["allow_shutdown"] = True
        core.state["enabled"] = False
        _, reply = phone(self.port, "123456", "timer:sleep:10")
        self.assertEqual(reply, {"ok": False, "err": "paused"})

    def test_timer_fires_and_runs_action(self):
        core.set_timer("sleep", 1, "pc")
        core._timer["obj"].cancel()  # niet 60 s wachten: zelf laten afgaan
        core._timer_fire("sleep")
        self.assertEqual(self.ran, ["sleep"])
        self.assertIsNone(core.state["timer"])
        self.assertEqual(core.state["pending"][0], "sleep")
        self.assertEqual(core.state["last"][1], "timer")

    def test_cancelled_timer_does_not_fire(self):
        core.set_timer("shutdown", 5, "pc")
        core.cancel_timer("pc")
        core._timer_fire("shutdown")
        self.assertEqual(self.ran, [])

    def test_pausing_cancels_timer(self):
        core.set_timer("shutdown", 5, "pc")
        core.set_enabled(False)
        self.assertIsNone(core.state["timer"])

    # ---- media ----
    def test_media_commands_run_without_log(self):
        for cmd in core.MEDIA:
            _, reply = phone(self.port, "123456", cmd)
            self.assertEqual(reply, {"ok": True}, cmd)
        self.wait_for(lambda: len(self.ran) == len(core.MEDIA))
        self.assertEqual(sorted(self.ran), sorted(core.MEDIA))
        self.assertTrue(core.events.empty())  # geen logregel/melding per volumetik
        self.assertIsNone(core.state["last"])

    def test_media_can_be_switched_off(self):
        core.cfg["allow_media"] = False
        hello, reply = phone(self.port, "123456", "vol_up")
        self.assertNotIn("media", hello["actions"])
        self.assertEqual(reply, {"ok": False, "err": "disabled"})

    # ---- achtergronddienst ----
    def test_service_without_user_app_refuses_lock_and_media(self):
        core.SERVICE = True
        hello, reply = phone(self.port, "123456", "lock")
        self.assertNotIn("lock", hello["actions"])
        self.assertNotIn("media", hello["actions"])
        self.assertEqual(reply, {"ok": False, "err": "nouser"})
        _, reply = phone(self.port, "123456", "play_pause")
        self.assertEqual(reply, {"ok": False, "err": "nouser"})
        _, reply = phone(self.port, "123456", "shutdown")  # stroomacties doet de dienst zelf
        self.assertEqual(reply, {"ok": True})
        self.wait_for(lambda: self.ran)
        self.assertEqual(self.ran, ["shutdown"])

    def test_service_forwards_user_actions_to_pc_app(self):
        """Dienst + pc-app in één proces: lock/media gaan via de 127.0.0.1-koppeling naar de pc-app."""
        agent_srv = socket.socket()
        agent_srv.bind(("127.0.0.1", 0))
        agent_srv.listen(5)
        old_port = core.AGENT_PORT
        core.AGENT_PORT = agent_srv.getsockname()[1]
        threading.Thread(target=core.agent_server_loop, args=(agent_srv,), daemon=True).start()
        try:
            core.SERVICE = True
            core.start_link()
            self.wait_for(lambda: core.link["up"] and core._agent["conn"] is not None, 3)
            self.assertTrue(core.link["up"])
            hello, reply = phone(self.port, "123456", "lock")
            self.assertIn("media", hello["actions"])
            self.assertEqual(reply, {"ok": True})
            phone(self.port, "123456", "next")
            self.wait_for(lambda: len(self.ran) == 2)
            self.assertEqual(sorted(self.ran), ["lock", "next"])
            # de pc-app kan via de koppeling een timer zetten en pauzeren
            self.assertTrue(core.request_timer("sleep", 20))
            self.wait_for(lambda: core.state["timer"] is not None)
            self.assertEqual(core.state["timer"][0], "sleep")
            self.assertTrue(core.request_pause(True))
            self.wait_for(lambda: not core.state["enabled"])
            self.assertFalse(core.state["enabled"])
            self.assertIsNone(core.state["timer"])
        finally:
            core.stop_link()
            agent_srv.close()
            core.AGENT_PORT = old_port
            self.wait_for(lambda: core._agent["conn"] is None)

    def test_agent_link_needs_right_pin(self):
        agent_srv = socket.socket()
        agent_srv.bind(("127.0.0.1", 0))
        agent_srv.listen(5)
        threading.Thread(target=core.agent_server_loop, args=(agent_srv,), daemon=True).start()
        s = socket.create_connection(agent_srv.getsockname(), timeout=5)
        f = s.makefile("rwb")
        h = json.loads(f.readline())
        f.write((json.dumps({"sig": core.sign("000000", h["nonce"], "agent")}) + "\n").encode())
        f.flush()
        self.assertEqual(json.loads(f.readline()), {"ok": False})
        s.close()
        agent_srv.close()
        self.assertIsNone(core._agent["conn"])

    @staticmethod
    def wait_for(cond, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end and not cond():
            time.sleep(0.02)


class HelperTests(unittest.TestCase):
    def test_sign_known_vector(self):
        # Vector berekend met `openssl dgst -sha256 -hmac 123456` over "<32 nullen>:shutdown".
        # De Android-app (Net.kt) moet exact dezelfde waarde geven (HMAC-SHA256, hex, kleine letters).
        self.assertEqual(
            core.sign("123456", "0" * 32, "shutdown"),
            "9606155a8d96d3623c3820d931e27720c85b305358b5726990cfe743b3b96735")

    def test_calc_bc(self):
        self.assertEqual(core.calc_bc("192.168.1.20", "255.255.255.0"), "192.168.1.255")
        self.assertEqual(core.calc_bc("10.0.5.9", "255.255.0.0"), "10.0.255.255")
        self.assertEqual(core.calc_bc("x", "y"), "255.255.255.255")

    def test_fmt_mac(self):
        self.assertEqual(core.fmt_mac("aa-bb-cc-dd-ee-ff"), "AA:BB:CC:DD:EE:FF")
        self.assertEqual(core.fmt_mac("nonsense"), "")

    def test_is_wifi(self):
        self.assertTrue(core.is_wifi("Wi-Fi"))
        self.assertFalse(core.is_wifi("Ethernet"))

    def test_pair_uri_contains_everything(self):
        uri = core.pair_uri()
        self.assertTrue(uri.startswith("easypower://connect?"))
        for key in ("ip=", "port=5050", "pin=" + core.cfg["pin"], "mac=", "bc=", "name="):
            self.assertIn(key, uri)

    def test_new_pin_is_6_digits(self):
        for _ in range(20):
            core.new_pin()
            self.assertRegex(core.cfg["pin"], r"^\d{6}$")

    def test_translations_have_same_keys(self):
        self.assertEqual(set(core.STR["nl"]), set(core.STR["en"]))

    def test_parse_timer_cmd(self):
        self.assertEqual(core.parse_timer_cmd("timer:shutdown:15"), ("shutdown", 15))
        self.assertEqual(core.parse_timer_cmd("timer:sleep:1440"), ("sleep", 1440))
        self.assertIsNone(core.parse_timer_cmd("timer:sleep:1441"))
        self.assertIsNone(core.parse_timer_cmd("timer:lock:5"))

    def test_service_task_xml(self):
        import service
        xml = service.task_xml(r"C:\Users\Jan & Piet\AppData\Roaming")
        self.assertIn("<UserId>S-1-5-18</UserId>", xml)
        self.assertIn("<BootTrigger>", xml)
        self.assertIn("<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>", xml)  # anders stopt Windows hem na 3 dagen
        self.assertIn("--service --appdata", xml)
        self.assertIn("Jan &amp; Piet", xml)

    def test_run_action_is_noop_off_windows(self):
        if sys.platform != "win32":
            self.assertFalse(core.run_action("shutdown"))


if __name__ == "__main__":
    unittest.main()
