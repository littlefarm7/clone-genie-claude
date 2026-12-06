"""Testes do Genie Dark (rodam no modo demonstração, sem chaves e sem rede)."""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from genie import (autopilot, dashboard, db, demo, hunt, mcp_server, media, molds, produce,  # noqa: E402
                   scheduler, styles)

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        db.reset_for_tests(self.tmp)
        db.conn()
        db.put("demo", "1")
        db.put("resolution", "360")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestHunt(Base):
    def test_score(self):
        self.assertEqual(hunt.score(100000, 1000000, 100), (10.0, 10000))

    def test_demo_search_filters_and_sorts(self):
        r = hunt.search("história", min_score=3)
        scores = [x["score"] for x in r["results"]]
        self.assertTrue(all(s >= 3 for s in scores))
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual(len(hunt.history()), 1)

    def test_empty_niche(self):
        with self.assertRaises(hunt.HuntError):
            hunt.search("  ")


class TestMolds(Base):
    def test_crud_and_slots(self):
        m = molds.create_mold({"name": "A", "niche": "x", "schedule_times": "09:00, 18:00"})
        self.assertEqual(m["schedule_times"], ["09:00", "18:00"])
        self.assertEqual(m["voice"], "pt-BR-AntonioNeural")
        now = datetime(2030, 1, 1, 10, 0)
        self.assertEqual(molds.next_slot(m, set(), now), "2030-01-01 18:00")
        self.assertEqual(molds.next_slot(m, {"2030-01-01 18:00"}, now), "2030-01-02 09:00")
        m = molds.update_mold(m["id"], {"tone": "sombrio"})
        self.assertEqual(m["tone"], "sombrio")
        molds.delete_mold(m["id"])
        self.assertEqual(molds.list_molds(), [])


class TestStyles(Base):
    def test_fourteen_builtin(self):
        self.assertEqual(len(styles.BUILTIN), 14)
        for s in styles.BUILTIN.values():
            self.assertEqual(len(s["palette"]), 3)

    def test_style_from_analysis(self):
        st = styles.style_from_analysis({"cuts_per_min": 30, "brightness": 60, "saturation": 70,
                                         "vertical": True, "palette": ["#000", "#111", "#222"]}, "X")
        self.assertEqual(st["transition"], "cut")
        self.assertTrue(st["vignette"])
        self.assertEqual(st["sub"]["pos"], "center")


class TestSubtitles(Base):
    def test_ass_and_srt(self):
        words = media.estimate_words("um dois três quatro cinco", 5.0)
        self.assertAlmostEqual(words[-1]["end"], 5.0, places=3)
        ass, srt = Path(self.tmp) / "a.ass", Path(self.tmp) / "a.srt"
        media.build_subtitles(words, styles.get_style("curiosidades"), (640, 360), ass, srt)
        self.assertIn("Dialogue:", ass.read_text())
        self.assertIn("UM DOIS", srt.read_text())
        self.assertEqual(media.ass_color("#FF8800"), "&H000088FF")


@unittest.skipUnless(HAS_FFMPEG, "ffmpeg ausente")
class TestPipeline(Base):
    def test_produce_queue_upload_dashboard(self):
        demo.seed()
        m = molds.list_molds()[0]
        molds.update_mold(m["id"], {"duration_min": 0.3})
        v = produce.produce(m["id"], "o farol abandonado", scenes_limit=2)
        self.assertEqual(v["status"], "ready")
        self.assertTrue(Path(v["video_path"]).exists())
        self.assertTrue(Path(v["thumb_path"]).exists())
        self.assertGreater(media.duration(v["video_path"]), 1)
        item = scheduler.enqueue(v["id"], publish_at=(datetime.now() + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M"))
        self.assertEqual(item["status"], "pending")
        self.assertEqual(scheduler.process(), {"uploaded": 1, "failed": 0})
        self.assertEqual(scheduler.process(), {"uploaded": 0, "failed": 0})
        dashboard.add_income("venda", 10, "teste")
        s = dashboard.summary()
        self.assertEqual(len(s["channels"]), 2)
        self.assertGreater(s["totals"]["revenue"], 10)

    def test_captions_without_libass(self):
        os.environ["GENIE_NO_LIBASS"] = "1"
        try:
            demo.seed()
            m = molds.list_molds()[1]
            v = produce.produce(m["id"], "reserva de emergência", scenes_limit=2)
        finally:
            os.environ.pop("GENIE_NO_LIBASS")
        self.assertEqual(v["status"], "ready")
        self.assertGreater(media.duration(v["video_path"]), 1)

    def test_reference_style(self):
        demo.seed()
        m = molds.list_molds()[1]
        v = produce.produce(m["id"], "juros compostos", scenes_limit=2)
        st = styles.create_from_reference(v["video_path"], "Ref")
        self.assertTrue(st["key"].startswith("ref_"))
        self.assertTrue(st["reference"]["vertical"])
        self.assertEqual(len(styles.all_styles()), 15)

    def test_autopilot(self):
        demo.seed()
        m = molds.list_molds()[0]
        molds.update_mold(m["id"], {"duration_min": 0.3, "autopilot": 1})
        rid = autopilot.run_mold(m["id"], 1)
        run = db.q1("SELECT * FROM agent_runs WHERE id=?", (rid,))
        self.assertEqual(run["status"], "done", run["log"])
        self.assertEqual(len(scheduler.list_queue()), 1)


class TestRobustness(Base):
    def test_claude_failure_falls_back(self):
        from genie import ai
        db.put("demo", "0")
        db.put("anthropic_key", "x")
        orig = ai.ask_json
        ai.ask_json = lambda *a, **k: {"title": "T", "scenes": []}
        try:
            out = ai.write_script("tema", {"niche": "n", "duration_min": 1})
        finally:
            ai.ask_json = orig
        self.assertTrue(out["source"].startswith("offline"))
        self.assertTrue(out["scenes"])

    def test_stale_upload_recovered(self):
        qid = db.insert("queue", {"video_id": 1, "channel_id": 1, "publish_at": "2030-01-01 10:00",
                                  "status": "uploading", "updated_at": 0})
        scheduler.recover_stale()
        self.assertEqual(db.q1("SELECT status FROM queue WHERE id=?", (qid,))["status"], "error")


class TestMCP(Base):
    def call(self, *msgs):
        out = io.StringIO()
        mcp_server.serve(io.StringIO("\n".join(json.dumps(m) for m in msgs) + "\n"), out)
        return [json.loads(x) for x in out.getvalue().splitlines()]

    def test_protocol(self):
        scheduler._thread = object()  # não iniciar a thread da fila no teste
        r = self.call({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                      {"jsonrpc": "2.0", "method": "notifications/initialized"},
                      {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                      {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                       "params": {"name": "create_mold", "arguments": {"name": "M", "niche": "n"}}},
                      {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope"}})
        self.assertEqual(len(r), 4)
        self.assertEqual(r[0]["result"]["serverInfo"]["name"], "genie-dark")
        self.assertEqual(len(r[1]["result"]["tools"]), 20)
        self.assertFalse(r[2]["result"]["isError"])
        self.assertIn("error", r[3])
        self.assertEqual(len(mcp_server.client_configs()), 7)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    unittest.main()
