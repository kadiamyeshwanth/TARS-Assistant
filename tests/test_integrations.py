"""Integrations: switches, activity history, reminders that survive restarts,
contacts, calls/messages/email with confirmations, Home Assistant, screen OCR."""
import json
import random
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from support import IsolatedTarsTestCase
from test_brain import FakeManager, FakeProvider, call

from tars import integrations
from tars.actions.productivity import ProductivityAction
from tars.brain.brain import Brain
from tars.brain.tools import ToolRegistry
from tars.core.activity import ActivityLog, activity_log, mask
from tars.core.assistant import Assistant
from tars.integrations import comms
from tars.integrations.commands import handle_integration_command
from tars.integrations.contacts import ContactBook, normalize_phone
from tars.integrations.home_assistant import HomeAssistant


class SwitchesTest(IsolatedTarsTestCase):
    def test_defaults_screen_on_everything_that_reaches_out_off(self):
        self.assertTrue(integrations.is_enabled("screen"))
        for off in ("vision", "camera", "phone", "whatsapp", "email", "telegram", "home"):
            self.assertFalse(integrations.is_enabled(off), off)

    def test_switched_off_tools_are_not_offered_and_refused_if_called(self):
        reg = ToolRegistry()
        offered = {s["function"]["name"] for s in reg.schemas()}
        self.assertIn("read_screen", offered)
        self.assertNotIn("call_contact", offered)
        self.assertNotIn("look_through_camera", offered)
        result = reg.run("call_contact", {"who": "+919876543210"})
        self.assertFalse(result.ok)
        self.assertIn("switched off", result.content)
        self.assertEqual(self.opened, [])
        integrations.set_enabled("phone", True)
        self.assertIn("call_contact", {s["function"]["name"] for s in reg.schemas()})

    def test_spoken_switches(self):
        self.assertIn("is on", handle_integration_command("enable whatsapp"))
        self.assertTrue(integrations.is_enabled("whatsapp"))
        self.assertIn("is off", handle_integration_command("turn the whatsapp off"))
        self.assertFalse(integrations.is_enabled("whatsapp"))
        self.assertIn("needs TARS_HA_URL", handle_integration_command("enable home assistant"))
        # Not ours: the monitor, the lights.
        self.assertIsNone(handle_integration_command("turn off the screen"))
        self.assertIsNone(handle_integration_command("turn on the lights"))
        self.assertTrue(integrations.is_enabled("screen"))

    def test_revoke_all(self):
        integrations.set_enabled("email", True)
        handle_integration_command("revoke all permissions")
        self.assertFalse(any(integrations.is_enabled(i) for i in integrations.INTEGRATIONS))

    def test_no_tool_can_switch_an_integration_on(self):
        names = set(ToolRegistry().tools)
        self.assertFalse({n for n in names if "enable" in n or "permission" in n or "integration" in n})


class ActivityTest(IsolatedTarsTestCase):
    def test_tool_runs_are_logged_with_risk_and_confirmation(self):
        integrations.set_enabled("phone", True)
        reg = ToolRegistry()
        pending = reg.run("call_contact", {"who": "9876543210"})
        self.assertTrue(pending.needs_confirmation)
        self.assertEqual(self.opened, [])
        pending.pending()
        events = activity_log().recent(5)
        self.assertEqual(events[0]["tool"], "call_contact")
        self.assertTrue(events[0]["confirmed"])
        self.assertEqual(events[0]["risk"], "confirm")
        self.assertIn("awaiting confirmation", events[1]["outcome"])
        self.assertEqual(self.opened, ["tel:+919876543210"])

    def test_secrets_are_masked(self):
        self.assertNotIn("hunter2", mask("my password is hunter2"))
        log = ActivityLog(Path(self.tars_home) / "a.jsonl")
        log.record("x", "low", "token=abc123", "api key: sk-999", True)
        line = (Path(self.tars_home) / "a.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("abc123", line)
        self.assertNotIn("sk-999", line)


class RemindersTest(IsolatedTarsTestCase):
    def test_reminders_survive_a_restart(self):
        first = ProductivityAction()
        self.assertTrue(first.set_reminder("call mom", "2 hours").success)
        first._active_timers[0].cancel()   # the "old process" goes away
        second = ProductivityAction()
        self.assertEqual([r["message"] for r in second.list_reminders()], ["call mom"])
        fired = []
        self.assertEqual(second.restore(fired.append), [])
        self.assertEqual(len(second._active_timers), 1)
        second.cancel_reminders()
        self.assertEqual(second.list_reminders(), [])

    def test_missed_reminders_are_announced_once_and_old_ones_dropped(self):
        prod = ProductivityAction()
        now = datetime.now()
        prod._save_reminders([
            {"id": "a", "message": "stand-up", "due": (now - timedelta(hours=1)).isoformat()},
            {"id": "b", "message": "ancient", "due": (now - timedelta(days=3)).isoformat()},
        ])
        fired = []
        prod.restore(fired.append, now=now)
        self.assertEqual(len(fired), 1)
        self.assertIn("Missed reminder", fired[0])
        self.assertIn("stand-up", fired[0])
        self.assertEqual(prod.list_reminders(), [])

    def test_firing_removes_it(self):
        prod = ProductivityAction()
        entry = {"id": "z", "message": "tea", "due": datetime.now().isoformat()}
        prod._save_reminders([entry])
        got = []
        with patch("threading.Timer") as timer:
            prod._arm(entry, 1, got.append)
            fire = timer.call_args[0][1]
        fire()
        self.assertEqual(got, ["Reminder: tea"])
        self.assertEqual(prod.list_reminders(), [])


class ContactsTest(IsolatedTarsTestCase):
    def test_normalize(self):
        self.assertEqual(normalize_phone("98765 43210", "91"), "+919876543210")
        self.assertEqual(normalize_phone("098765-43210", "91"), "+919876543210")
        self.assertEqual(normalize_phone("+1 (415) 555-0100", "91"), "+14155550100")
        self.assertEqual(normalize_phone("12", "91"), "")

    def test_save_find_alias_fuzzy(self):
        book = ContactBook()
        book.save("Ravi Kumar", phone="9876543210", alias="bro")
        book.save("Priya Sharma", email="priya@example.com")
        self.assertEqual(book.find("ravi")[0].phone, "+919876543210")
        self.assertEqual(book.find("my bro")[0].name, "Ravi Kumar")
        self.assertEqual(book.find("Priya Sharmaa")[0].name, "Priya Sharma")
        self.assertEqual(book.find("nobody"), [])
        with self.assertRaises(ValueError):
            book.save("Bad", phone="12")

    def test_vcf_import(self):
        vcf = Path(self.tars_home) / "c.vcf"
        vcf.write_text("BEGIN:VCARD\nVERSION:3.0\nFN:Anil Rao\nTEL;TYPE=CELL:+91 90000 11111\nEND:VCARD\n"
                       "BEGIN:VCARD\nN:Das;Meera;;;\nEMAIL:meera@example.com\nEND:VCARD\n"
                       "BEGIN:VCARD\nFN:No Details\nEND:VCARD\n", encoding="utf-8")
        self.assertEqual(ContactBook().import_vcf(vcf), 2)
        self.assertEqual(ContactBook().find("meera das")[0].email, "meera@example.com")


class MessagingTest(IsolatedTarsTestCase):
    def setUp(self):
        super().setUp()
        for name in ("phone", "whatsapp", "email", "telegram"):
            integrations.set_enabled(name, True)
        ContactBook().save("Ravi Kumar", phone="9876543210", email="ravi@example.com")
        ContactBook().save("Ravi Teja", phone="9000000000")
        self.reg = ToolRegistry()

    def test_ambiguous_name_asks_which(self):
        result = self.reg.run("call_contact", {"who": "ravi"})
        self.assertFalse(result.ok)
        self.assertIn("Several contacts", result.content)
        self.assertIsNone(result.pending)

    def test_call_asks_first_and_names_the_number(self):
        result = self.reg.run("call_contact", {"who": "Ravi Kumar"})
        self.assertIn("+919876543210", result.needs_confirmation)
        self.assertEqual(self.opened, [])
        self.assertTrue(result.pending().ok)
        self.assertEqual(self.opened, ["tel:+919876543210"])

    def test_whatsapp_types_the_message_but_does_not_send(self):
        result = self.reg.run("whatsapp_message", {"who": "Ravi Kumar", "text": "Running late & sorry"})
        self.assertTrue(result.ok)
        self.assertIn("NOT sent", result.content)
        self.assertEqual(self.opened, ["whatsapp://send?phone=919876543210&text=Running%20late%20%26%20sorry"])

    def test_email_send_needs_setup_then_confirmation(self):
        self.assertFalse(self.reg.run("email_send", {"to": "Ravi Kumar", "subject": "Hi", "body": "Yo"}).ok)
        env = {"TARS_SMTP_HOST": "smtp.example.com", "TARS_SMTP_USER": "me@example.com", "TARS_SMTP_PASSWORD": "pw"}
        with patch.dict("os.environ", env), patch("smtplib.SMTP") as smtp:
            result = self.reg.run("email_send", {"to": "Ravi Kumar", "subject": "Hi", "body": "Yo"})
            self.assertIn("ravi@example.com", result.needs_confirmation)
            smtp.assert_not_called()
            self.assertTrue(result.pending().ok)
            sent = smtp.return_value.__enter__.return_value.send_message.call_args[0][0]
            self.assertEqual(sent["To"], "ravi@example.com")

    def test_email_draft_opens_mailto(self):
        self.reg.run("email_draft", {"to": "ravi@example.com", "subject": "Plan", "body": "Hi Ravi"})
        self.assertEqual(self.opened, ["mailto:ravi@example.com?subject=Plan&body=Hi%20Ravi"])

    def test_telegram_needs_setup(self):
        result = self.reg.run("telegram_notify_me", {"text": "done"})
        self.assertFalse(result.ok)
        self.assertIn("TARS_TELEGRAM_BOT_TOKEN", result.content)


class HomeTest(IsolatedTarsTestCase):
    def setUp(self):
        super().setUp()
        integrations.set_enabled("home", True)
        self.env = patch.dict("os.environ", {"TARS_HA_URL": "http://ha.local:8123", "TARS_HA_TOKEN": "t"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.reg = ToolRegistry()

    def _resp(self, payload):
        r = MagicMock(status_code=200, content=b"x")
        r.json.return_value = payload
        return r

    def test_light_runs_lock_asks(self):
        with patch("requests.request", return_value=self._resp([])) as req:
            self.assertTrue(self.reg.run("home_control", {"entity_id": "light.desk", "action": "turn_on",
                                                          "value": 40}).ok)
            self.assertEqual(req.call_args[0][1], "http://ha.local:8123/api/services/light/turn_on")
            self.assertEqual(req.call_args[1]["json"], {"entity_id": "light.desk", "brightness_pct": 40})
            req.reset_mock()
            result = self.reg.run("home_control", {"entity_id": "lock.front_door", "action": "unlock"})
            self.assertTrue(result.needs_confirmation)
            req.assert_not_called()
            result.pending()
            self.assertEqual(req.call_args[0][1], "http://ha.local:8123/api/services/lock/unlock")

    def test_devices_filter(self):
        states = [{"entity_id": "light.desk", "state": "on", "attributes": {"friendly_name": "Desk lamp"}},
                  {"entity_id": "sensor.temp", "state": "24", "attributes": {"friendly_name": "Room",
                                                                              "unit_of_measurement": "°C"}}]
        with patch("requests.request", return_value=self._resp(states)):
            out = self.reg.run("home_devices", {"search": "desk"}).content
        self.assertIn("light.desk", out)
        self.assertNotIn("sensor.temp", out)

    def test_unconfigured(self):
        self.assertFalse(HomeAssistant(url="", token="").configured)


class ScreenTest(IsolatedTarsTestCase):
    def test_read_screen_returns_ocr_lines(self):
        with patch("tars.integrations.vision.grab_screen"), \
                patch("tars.integrations.vision.ocr_image", return_value=["ImportError: no module named foo"]):
            result = ToolRegistry().run("read_screen", {})
        self.assertIn("ImportError", result.content)

    def test_camera_without_vision_only_reads_text(self):
        integrations.set_enabled("camera", True)
        with patch("tars.integrations.vision.capture_camera"), \
                patch("tars.integrations.vision.ocr_image", return_value=[]), \
                patch("tars.integrations.vision.describe_image") as describe:
            result = ToolRegistry().run("look_through_camera", {})
        describe.assert_not_called()
        self.assertIn("Vision is switched off", result.content)


class BrainConfirmationTest(IsolatedTarsTestCase):
    def test_exact_question_reaches_the_user_even_if_the_model_paraphrases(self):
        integrations.set_enabled("phone", True)
        fake = FakeProvider("groq", [[call("call_contact", who="9876543210")], "Shall I ring them?"])
        brain = Brain(Assistant(dry_run=True), providers=FakeManager([fake]), rng=random.Random(1))
        result = brain.respond("call 9876543210")
        self.assertTrue(result.needs_confirmation)
        self.assertIn("Call +919876543210 through Phone Link?", result.text)
        self.assertEqual(self.opened, [])
        brain.respond("yes")
        self.assertEqual(self.opened, ["tel:+919876543210"])

    def test_permission_commands_never_reach_the_model(self):
        fake = FakeProvider("groq", ["should not be used"])
        brain = Brain(Assistant(dry_run=True), providers=FakeManager([fake]), rng=random.Random(1))
        self.assertIn("is on", brain.respond("enable the camera").text)
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()


class VadEndpointerTest(unittest.TestCase):
    """The neural VAD decides what counts as voice (scripted probabilities here; the real model is
    measured in docs: noise rejected, speech over a fan ends ~0.6 s after the voice instead of ~3 s)."""

    class ScriptedVad:
        def __init__(self, probs):
            self.probs = list(probs)
            self.recent = []

        def reset(self):
            self.recent = []

        def feed(self, frame):
            self.recent.append(self.probs.pop(0) if self.probs else 0.0)
            return self.recent[-1]

        def peak(self, n=6):
            return max(self.recent[-n:], default=0.0)

    def _run(self, levels, probs):
        import numpy as np

        from tars.voice.endpointer import Endpointer

        ep = Endpointer(noise_floor=150, vad=self.ScriptedVad(probs), start_timeout_ms=len(levels) * 30 - 60)
        state = "waiting"
        for level in levels:
            state = ep.process(np.full(480, level, dtype=np.int16))
            if state not in ("waiting", "speaking"):
                break
        return state

    def test_loud_noise_without_voice_never_starts(self):
        self.assertEqual(self._run([3000] * 80, [0.05] * 80), "timeout")

    def test_voice_over_noise_is_captured_and_ends_when_the_voice_stops(self):
        levels = [400] * 10 + [900] * 40 + [400] * 60      # the fan never stops
        probs = [0.0] * 10 + [0.95] * 40 + [0.05] * 60
        self.assertEqual(self._run(levels, probs), "done")


class BrainSafetyTest(IsolatedTarsTestCase):
    def setUp(self):
        super().setUp()
        integrations.set_enabled("phone", True)

    def test_a_second_action_in_the_turn_cannot_replace_the_pending_one(self):
        fake = FakeProvider("groq", [[call("call_contact", who="9876543210"),
                                      call("run_command", command="Remove-Item x -Recurse")], "Ok?"])
        brain = Brain(Assistant(dry_run=True), providers=FakeManager([fake]), rng=random.Random(1))
        result = brain.respond("call 9876543210")
        self.assertEqual(result.tools, ["call_contact"])
        brain.respond("yes")
        self.assertEqual(self.opened, ["tel:+919876543210"])

    def test_confirmed_action_is_reported_even_if_the_model_is_then_offline(self):
        from tars.brain.providers import ProviderError

        fake = FakeProvider("groq", [[call("call_contact", who="9876543210")], "Shall I?"])
        brain = Brain(Assistant(dry_run=True), providers=FakeManager([fake]), rng=random.Random(1))
        brain.respond("call 9876543210")
        fake.error = ProviderError("groq", "network", "down")
        reply = brain.respond("yes")
        self.assertEqual(self.opened, ["tel:+919876543210"])
        self.assertIn("Phone Link", reply.text)
        self.assertNotIn("offline", reply.text)
