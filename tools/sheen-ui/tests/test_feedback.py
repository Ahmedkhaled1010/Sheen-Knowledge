"""Optional workflow feedback: local JSONL only, no inputs, no secrets, nothing sent unless the person presses Send."""
import contextlib
import datetime as dt
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fakes import REPO  # noqa: F401  (puts sheen_ui on sys.path)

from sheen_ui import feedback

NOW = dt.datetime(2026, 12, 12, 9, 30, tzinfo=dt.timezone.utc)


class Note(unittest.TestCase):
    def test_plain_text_is_kept(self):
        self.assertEqual(feedback.clean_note("The approval box was hard to find."), ("The approval box was hard to find.", False))

    def test_whitespace_and_control_characters_are_collapsed(self):
        self.assertEqual(feedback.clean_note("a\x00b\n\n  c\t d")[0], "a b c d")

    def test_private_looking_text_is_removed(self):
        for text in ["mail me at jane.doe@example.com please", "token = abcDEF123456", "Authorization: Bearer abcdef123456789",
                     "key AKIAIOSFODNN7EXAMPLE leaked", "https://user:hunter2@host/x", "AbCdEf0123456789AbCdEf0123456789",
                     "-----BEGIN RSA PRIVATE KEY-----"]:
            out, changed = feedback.clean_note(text)
            self.assertTrue(changed, text)
            self.assertIn(feedback.REDACTED, out, text)
            for leaked in ("jane.doe", "abcDEF123456", "abcdef123456789", "AKIAIOSFODNN7", "hunter2", "AbCdEf0123456789", "PRIVATE KEY"):
                self.assertNotIn(leaked, out, text)

    def test_user_name_in_a_windows_path_is_removed(self):
        out, changed = feedback.clean_note(r"It failed in C:\Users\jdoe\project\src")
        self.assertTrue(changed)
        self.assertNotIn("jdoe", out)

    def test_a_secret_typed_in_this_session_is_removed_wherever_it_appears(self):
        out, changed = feedback.clean_note("my phrase was open sesame ok", secrets=["open sesame"])
        self.assertTrue(changed)
        self.assertNotIn("sesame", out)

    def test_length_is_capped_and_huge_input_is_refused(self):
        self.assertLessEqual(len(feedback.clean_note("word " * 200)[0]), feedback.MAX_NOTE)
        with self.assertRaises(feedback.FeedbackError):
            feedback.clean_note("x" * (feedback.MAX_NOTE_INPUT + 1))


class Entry(unittest.TestCase):
    def test_entry_has_exactly_the_agreed_fields(self):
        e, changed = feedback.make_entry("test-planning", "completed", "yes", "no", "ignored when there was no problem", now=NOW)
        self.assertEqual(set(e), {"v", "timestamp", "workflow", "status", "helped", "problem", "note"})
        self.assertEqual((e["timestamp"], e["problem"], e["note"], changed), ("2026-12-12T09:30:00Z", False, "", False))

    def test_a_note_is_kept_only_when_there_was_a_problem(self):
        e, _ = feedback.make_entry("w", "failed", "no", "yes", "It crashed at the lint step", now=NOW)
        self.assertEqual((e["problem"], e["note"]), (True, "It crashed at the lint step"))

    def test_only_allowed_answers_and_finished_statuses(self):
        for args in [("w", "completed", "maybe", "no"), ("w", "completed", "yes", "perhaps"), ("w", "running", "yes", "no"),
                     ("w", "cancelled", "yes", "no"), ("w", "error", "yes", "no")]:
            with self.assertRaises(feedback.FeedbackError, msg=str(args)):
                feedback.make_entry(*args)


class Store(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.project = Path(self._t.name)

    def test_append_read_and_summarize(self):
        for helped, problem, note in [("yes", "no", ""), ("partial", "yes", "slow"), ("no", "yes", "broken")]:
            feedback.append(self.project, feedback.make_entry("test-planning", "completed", helped, problem, note, now=NOW)[0])
        feedback.append(self.project, feedback.make_entry("secrets-scan", "failed", "yes", "no", now=NOW)[0])
        lines = feedback.path_for(self.project).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(json.loads(x) for x in lines), "one JSON object per line")
        s = feedback.summarize(feedback.read_all(self.project))
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["workflows"]["test-planning"], {"count": 3, "yes": 1, "partial": 1, "no": 1, "problems": 2})

    def test_stored_under_the_project_dot_specify_folder(self):
        feedback.append(self.project, feedback.make_entry("w", "completed", "yes", "no", now=NOW)[0])
        self.assertTrue((self.project / ".specify" / "sheen" / "feedback.jsonl").is_file())

    def test_damaged_lines_are_skipped(self):
        p = feedback.path_for(self.project)
        p.parent.mkdir(parents=True)
        p.write_text('not json\n{"workflow":"w","helped":"yes"}\n[1]\n', encoding="utf-8")
        self.assertEqual(len(feedback.read_all(self.project)), 1)

    def test_a_full_file_is_not_appended_to(self):
        p = feedback.path_for(self.project)
        p.parent.mkdir(parents=True)
        p.write_text("x" * (feedback.MAX_FILE + 1), encoding="utf-8")
        with self.assertRaises(feedback.FeedbackError):
            feedback.append(self.project, feedback.make_entry("w", "completed", "yes", "no", now=NOW)[0])

    def test_reading_nothing_is_not_an_error_and_writes_nothing(self):
        self.assertEqual(feedback.read_all(self.project), [])
        self.assertIn("No feedback yet", feedback.render_text(self.project, []))
        self.assertFalse((self.project / ".specify").exists())


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        from sheen_ui import __main__ as m
        out = io.StringIO()
        with mock.patch.object(m, "Env", lambda root: mock.Mock()), mock.patch.object(m, "refresh_path", lambda e: None), \
                mock.patch.object(m, "Registry") as R, contextlib.redirect_stdout(out):
            R.load.return_value = mock.Mock()
            code = m.main(list(argv))
        return code, out.getvalue()

    def test_feedback_command_reviews_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            feedback.append(Path(d), feedback.make_entry("test-planning", "completed", "partial", "yes", "Slow to start", now=NOW)[0])
            code, text = self.run_cli("feedback", "--project", d)
            self.assertEqual(code, 0)
            self.assertIn("test-planning", text)
            self.assertIn("Slow to start", text)
            code, js = self.run_cli("feedback", "--project", d, "--json")
            self.assertEqual(json.loads(js)["summary"]["total"], 1)


if __name__ == "__main__":
    unittest.main()
