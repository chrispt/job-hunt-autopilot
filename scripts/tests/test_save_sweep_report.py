import json, os, shutil, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import save_sweep_report as ssr

SAVED = "# Daily sweep, 2026-11-13: BLOCKED\n\nWhat the candidate needs to do: re-run.\n"
SENT = "# Daily sweep, 2026-11-13: blocked\n\nWhat you need to do: re-run.\n\nSaved to: x"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.reports = os.path.join(self.tmp, "Sweep Reports")
        self.config = os.path.join(self.tmp, "config.md")
        self.write_config(os.path.join(self.reports, "<YYYY-MM-DD>.md"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def write_config(self, path):
        with open(self.config, "w", encoding="utf-8") as fh:
            fh.write("| Binding | Value |\n|---|---|\n")
            fh.write(f"| Sweep reports | `{path}`, one per run |\n")

    def transcript(self, scheduled=True, own_write=True, final=SENT):
        recs = []
        if scheduled:
            recs.append({"type": "queue-operation", "timestamp": "2026-11-13T14:01:40.000Z",
                         "content": '<scheduled-task name="daily-job-sweep" file="x">run</scheduled-task>'})
        else:
            recs.append({"type": "user", "timestamp": "2026-11-13T14:01:40.000Z",
                         "message": {"content": [{"type": "text", "text": "hello"}]}})
        if own_write:
            recs.append({"type": "assistant", "timestamp": "2026-11-13T14:02:31.000Z", "message": {"content": [
                {"type": "tool_use", "id": "w", "name": "Write",
                 "input": {"file_path": os.path.join(self.reports, "2026-11-13-0901.md"), "content": SAVED}}]}})
        if final is not None:
            recs.append({"type": "assistant", "timestamp": "2026-11-13T14:02:44.000Z",
                         "message": {"content": [{"type": "text", "text": final}]}})
        path = os.path.join(self.tmp, "t.jsonl")
        with open(path, "w", encoding="utf-8") as fh:
            for r in recs:
                fh.write(json.dumps(r) + "\n")
        return path

    def read(self, name):
        with open(os.path.join(self.reports, name), encoding="utf-8") as fh:
            return fh.read()


class SavesWhatWasSent(Base):
    def test_overwrites_this_runs_own_file_with_the_sent_text(self):
        os.makedirs(self.reports)
        own = os.path.join(self.reports, "2026-11-13-0901.md")
        with open(own, "w", encoding="utf-8") as fh:
            fh.write(SAVED)
        t = self.transcript()
        path = ssr.run({"transcript_path": t, "last_assistant_message": SENT}, self.config)
        self.assertEqual(os.path.normcase(path), os.path.normcase(own))
        self.assertEqual(self.read("2026-11-13-0901.md"), SENT.strip() + "\n")

    def test_prefers_hook_field_over_transcript(self):
        t = self.transcript(own_write=False, final="# Daily sweep, 2026-11-13: stale copy")
        ssr.run({"transcript_path": t, "last_assistant_message": SENT}, self.config)
        self.assertEqual(self.read("2026-11-13.md"), SENT.strip() + "\n")

    def test_falls_back_to_transcript_when_field_missing(self):
        t = self.transcript(own_write=False)
        ssr.run({"transcript_path": t}, self.config)
        self.assertEqual(self.read("2026-11-13.md"), SENT.strip() + "\n")

    def test_never_overwrites_an_earlier_runs_file(self):
        os.makedirs(self.reports)
        with open(os.path.join(self.reports, "2026-11-13.md"), "w", encoding="utf-8") as fh:
            fh.write("morning run")
        t = self.transcript(own_write=False)
        path = ssr.run({"transcript_path": t, "last_assistant_message": SENT}, self.config)
        self.assertEqual(self.read("2026-11-13.md"), "morning run")
        name = os.path.basename(path)
        self.assertRegex(name, r"^2026-11-13-\d{4}\.md$")
        self.assertEqual(self.read(name), SENT.strip() + "\n")


class LeavesOtherSessionsAlone(Base):
    def test_non_sweep_session(self):
        t = self.transcript(scheduled=False, own_write=False)
        self.assertIsNone(ssr.run({"transcript_path": t, "last_assistant_message": SENT}, self.config))
        self.assertFalse(os.path.exists(self.reports))

    def test_final_message_is_not_a_report(self):
        t = self.transcript(final="Lock held by another session; stopping.")
        self.assertIsNone(ssr.run({"transcript_path": t, "last_assistant_message": "held: daily-sweep"}, self.config))

    def test_placeholder_folder_is_skipped(self):
        self.write_config(r"<your documents folder>\Sweep Reports\<YYYY-MM-DD>.md")
        t = self.transcript(own_write=False)
        self.assertIsNone(ssr.run({"transcript_path": t, "last_assistant_message": SENT}, self.config))

    def test_main_never_fails(self):
        self.assertEqual(ssr.main(["--transcript", os.path.join(self.tmp, "missing.jsonl"), "--config", self.config]), 0)


class HooksRegistered(unittest.TestCase):
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def test_stop_hook_runs_the_script_in_both_editions(self):
        # packaging/ exists only in the maintainer repo; the community build ships hooks/ from it
        self.assertTrue(os.path.exists(os.path.join(self.ROOT, "hooks", "hooks.json")))
        for rel in ("hooks/hooks.json", "packaging/templates/hooks/hooks.json"):
            if not os.path.exists(os.path.join(self.ROOT, rel)):
                continue
            with open(os.path.join(self.ROOT, rel), encoding="utf-8") as fh:
                cfg = json.load(fh)
            cmds = [h["command"] for g in cfg["hooks"]["Stop"] for h in g["hooks"]]
            self.assertTrue(any("save_sweep_report.py" in c for c in cmds), rel)


if __name__ == "__main__":
    unittest.main()
