import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from gst_reminder import llm

from gst_reminder.agent import decide, run
from gst_reminder.calendar_rules import current_cycle, latest_cycle
from gst_reminder.config import IST, get_settings
from gst_reminder.dashboard import handle_post, handle_send, render
from gst_reminder.db import Database
from gst_reminder.llm import parse_decision

SEND = lambda facts, settings: {"action": "send", "tone": "gentle", "reason": "t"}
WAIT = lambda facts, settings: {"action": "wait", "tone": "gentle", "reason": "t"}


def down(facts, settings):
    raise OSError("router down")


class CalendarTests(unittest.TestCase):
    def test_january_chases_december(self):
        c = current_cycle(date(2027, 1, 5), "monthly")
        self.assertEqual((c.period, c.target, c.days_left), ("2026-12", "GSTR-1", 6))

    def test_moves_to_3b_then_stops(self):
        self.assertEqual(current_cycle(date(2027, 1, 12), "monthly").target, "GSTR-3B")
        self.assertIsNone(current_cycle(date(2027, 1, 21), "monthly"))

    def test_overdue_still_shown(self):
        c = latest_cycle(date(2026, 12, 29), "monthly")
        self.assertEqual((c.period, c.target), ("2026-11", "GSTR-3B"))
        self.assertLess(c.days_left, 0)

    def test_quarterly(self):
        self.assertEqual(current_cycle(date(2027, 1, 5), "quarterly").period, "2026-10..2026-12")
        self.assertIsNone(current_cycle(date(2027, 2, 5), "quarterly"))


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        csv = Path(self.tmp.name, "c.csv")
        csv.write_text("code,name,phone,filing,opt_in\nA,Ann,919800000001,monthly,yes\n"
                       "B,Bob,919800000002,monthly,no\n")
        self.db = Database(Path(self.tmp.name, "t.db"))
        self.db.import_csv(csv)
        self.settings = replace(get_settings(), dry_run=True)

    def at(self, day, ask=SEND, **kw):
        return run(self.db, kw.pop("settings", self.settings),
                   datetime(2027, 1, day, 11, tzinfo=IST), ask=ask, **kw)

    def test_opt_in_and_no_double_send(self):
        self.assertEqual(self.at(5)["dry_run"], 1)
        self.assertEqual(self.at(5)["dry_run"], 0)

    def test_received_bills_are_not_chased(self):
        self.db.set_submitted("A", "2026-12", "2027-01-02")
        self.assertEqual(self.at(5)["dry_run"], 0)

    def test_dry_run_does_not_block_live(self):
        self.at(5)
        sent = []
        result = self.at(5, settings=replace(self.settings, dry_run=False),
                         send=lambda *a: sent.append(a) or "id1")
        self.assertEqual((result["sent"], len(sent)), (1, 1))

    def test_model_cannot_wait_near_deadline(self):
        self.assertEqual(self.at(9, ask=WAIT)["dry_run"], 1)

    def test_fallback_when_model_down(self):
        self.assertEqual(decide({"days_left": 5}, self.settings, down)[1], "fallback")

    def test_message_names_client_and_company(self):
        self.db.add_client({"code": "C", "name": "Acme", "contact": "Ravi",
                            "phone": "9800000003", "filing": "monthly", "opt_in": "yes"})
        self.at(5)
        detail = self.db.history("C", "2026-12", False)[0]["detail"]
        self.assertIn("'Ravi', 'Acme (December 2026)'", detail)

    def test_send_now_button_and_no_repeat(self):
        now = datetime(2027, 1, 5, 11, tzinfo=IST)
        form = {"code": "A", "month": "2026-12"}
        self.assertIn("Send to all pending (1)",
                      render(self.db, self.settings, now.date(), "2026-12"))
        self.assertIn("dry run: 1", handle_send(self.db, self.settings, "/send", form, now))
        self.assertIn("already sent today", handle_send(self.db, self.settings, "/send", form, now))
        self.assertEqual(self.at(5)["dry_run"], 0)

    def test_send_all_skips_received_and_retries_failed(self):
        live = replace(self.settings, dry_run=False)
        now = datetime(2027, 1, 5, 11, tzinfo=IST)
        form = {"month": "2026-12"}

        def broken(*args):
            raise RuntimeError("no internet")

        self.assertIn("failed: 1", handle_send(self.db, live, "/send-all", form, now, broken))
        self.assertIn("Sent: 1", handle_send(self.db, live, "/send-all", form, now, lambda *a: "id"))
        self.db.set_submitted("A", "2026-12", "2027-01-05")
        self.assertIn("Sent: 0", handle_send(self.db, live, "/send-all", form, now, lambda *a: "id"))

    def test_old_database_is_upgraded(self):
        path = Path(self.tmp.name, "old.db")
        # Close explicitly: Windows cannot delete a database that is still open.
        with closing(sqlite3.connect(path)) as con, con:
            con.execute("CREATE TABLE clients (code TEXT PRIMARY KEY, name TEXT, phone TEXT,"
                        " filing TEXT, opt_in INTEGER)")
            con.execute("INSERT INTO clients VALUES ('O','Old Co','919800000004','monthly',1)")
        self.assertEqual(Database(path).clients()[0]["contact"], "")

    def test_bad_csv_saves_nothing(self):
        bad = Path(self.tmp.name, "bad.csv")
        bad.write_text("code,name,phone,filing,opt_in\nZ,Zed,123,monthly,yes\n")
        with self.assertRaises(ValueError):
            self.db.import_csv(bad)
        self.assertEqual(len(self.db.clients()), 2)


class DashboardTests(AgentTests.__bases__[0]):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(Path(self.tmp.name, "t.db"))
        self.today = date(2026, 12, 29)

    def post(self, path, **form):
        return handle_post(self.db, path, form, self.today)

    def add(self):
        return self.post("/add", code="A", name="<b>Ann</b>", phone="9800000001",
                         filing="monthly", opt_in="yes")

    def test_edit_keeps_ticks_and_sets_contact(self):
        self.add()
        self.post("/received", code="A", month="2026-11", done="1")
        self.assertIn("Edit client", render(self.db, get_settings(), self.today, "", edit="A"))
        self.assertEqual(self.post("/edit", code="A", name="Acme", contact="Ravi",
                                   phone="9800000001", filing="monthly"), "")
        self.assertEqual(self.db.clients()[0]["contact"], "Ravi")
        self.assertTrue(self.db.is_submitted("A", "2026-11"))

    def test_code_can_change_and_history_moves(self):
        self.add()
        self.post("/received", code="A", month="2026-11", done="1")
        form = dict(old_code="A", code="B", name="Acme", contact="Ravi",
                    phone="9800000001", filing="monthly")
        self.assertEqual(self.post("/edit", **form), "")
        self.assertTrue(self.db.is_submitted("B", "2026-11"))
        self.assertEqual([c["code"] for c in self.db.clients()], ["B"])

    def test_other_years_can_be_selected(self):
        page = render(self.db, get_settings(), self.today, "2027-03")
        self.assertIn("<option selected>2027</option>", page)

    def test_add_tick_delete(self):
        self.assertEqual(self.add(), "")
        self.assertIn("already used", self.add())
        self.post("/received", code="A", month="2026-11", done="1")
        self.assertTrue(self.db.is_submitted("A", "2026-11"))
        page = render(self.db, get_settings(), self.today, "2026-11")
        self.assertIn(" checked", page)
        self.assertNotIn("<b>Ann", page)
        self.post("/received", code="A", month="2026-11")
        self.assertFalse(self.db.is_submitted("A", "2026-11"))
        self.post("/delete", code="A")
        self.assertEqual(self.db.clients(), [])


class FailoverTests(unittest.TestCase):
    def test_backup_used_when_main_fails(self):
        settings = replace(get_settings(), llm_base_url="http://main",
                           backup_base_url="http://backup")

        def fake(url, key, model, facts):
            if url == "http://main":
                raise OSError("429")
            return {"action": "send", "tone": "gentle", "reason": "ok"}

        with mock.patch.object(llm, "_ask_one", fake):
            self.assertEqual(llm.ask_llm({}, settings)["action"], "send")


class ParseTests(unittest.TestCase):
    def test_fenced_json(self):
        out = parse_decision('```json\n{"action":"send","tone":"urgent","reason":"x"}\n```')
        self.assertEqual(out["tone"], "urgent")

    def test_rejects_junk(self):
        with self.assertRaises(ValueError):
            parse_decision('{"action":"delete","tone":"gentle"}')


if __name__ == "__main__":
    unittest.main()
