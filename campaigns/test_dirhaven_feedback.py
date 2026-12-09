import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import dirhaven_feedback as feedback


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.campaigns = Path(temp.name) / "campaigns"
        self.backend = Path(temp.name) / "backend"
        self.campaigns.mkdir()
        self.backend.mkdir()
        shutil.copy(feedback.HERE / "dirhaven_feedback_seed.json", self.campaigns)
        self.seed = json.loads((self.campaigns / "dirhaven_feedback_seed.json").read_text())

    def stored(self, table):
        with sqlite3.connect(self.campaigns / ".dirhaven-feedback/ledger.sqlite3") as db:
            return db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]

    def apply(self, **changes):
        source = self.seed["observations"][0]
        packet = {"reviewed_at": feedback.timestamp(), "observations": [dict(source, **changes)]}
        f = self.campaigns / "review.json"
        f.write_text(json.dumps(packet))
        return feedback.refresh(self.campaigns, self.backend, f)

    def test_preserves_seven_sources_and_idempotent_snapshot(self):
        report = feedback.refresh(self.campaigns, self.backend)
        export = self.campaigns / "dirhaven_feedback.json"
        modified = export.stat().st_mtime_ns
        self.assertEqual(report["reader_comments_reviewed"], 7)
        self.assertEqual(report["positive_comments_observed"], 5)
        self.assertEqual(report["positive_comment_net_score"], {"sum": 36, "comments": 5})
        self.assertIsNone(report["exact_positive_comment_upvotes"]["sum"])
        self.assertIsNone(report["weighted_score"])
        self.assertIsNone(report["documented_followup_threads"])
        self.assertIsNone(report["documented_recommendations"])
        self.assertEqual(report["recommended_angle"], "browser_playback")
        self.assertEqual(sum(report["weights_percent"].values()), 100)
        self.assertEqual(report["weights_percent"]["raw_traffic"], 0)
        self.assertEqual(set(json.loads(export.read_text())), {"recommended_angle", "feedback_summary"})
        self.assertEqual(feedback.refresh(self.campaigns, self.backend), report)
        self.assertEqual((self.stored("observations"), self.stored("snapshots")), (7, 1))
        self.assertEqual(modified, export.stat().st_mtime_ns)

    def test_measured_zero_differs_from_missing_and_mixed_projects(self):
        self.assertIsNone(feedback.read_x(self.backend)["measured"])
        with sqlite3.connect(self.backend / "dircomedia.db") as db:
            db.execute("CREATE TABLE broadcasts(project_slug TEXT,results TEXT)")
            for slug, key in [("dirhaven_app", "101"), ("dirhaven_app", "101"), ("dirhaven_app", "102"), ("dirhaven_rp", "999")]:
                db.execute("INSERT INTO broadcasts VALUES(?,?)", (slug, json.dumps({"twitter": {"data": {"id": key}}})))
        (self.backend / "learn_stats.json").write_text(json.dumps({"tweets": {"101": {"reply_count": 0}, "999": {"reply_count": 5}}}))
        x = feedback.read_x(self.backend)
        self.assertEqual((x["receipts"], x["measured"]), (2, 1))
        self.assertEqual(x["reported"]["reply_count"], {"sum": 0, "covered_receipts": 1})
        self.assertIsNone(x["reported"]["impression_count"]["sum"])

    def test_manual_recoding_retains_history_and_retracts_angle(self):
        feedback.refresh(self.campaigns, self.backend)
        report = self.apply(author_role="publisher")
        self.assertEqual(report["positive_comments_observed"], 4)
        self.assertIsNone(report["recommended_angle"])
        self.assertEqual(self.stored("observations"), 8)

    def test_no_promoting_a_public_score_to_exact_upvotes(self):
        feedback.refresh(self.campaigns, self.backend)
        with self.assertRaises(ValueError):
            self.apply(exact_upvotes=27)
        self.assertEqual(self.stored("observations"), 7)

    def test_owner_reply_or_duplicate_followup_does_not_add_conversations(self):
        root = self.seed["observations"][0]
        first = root["campaign"] + "comment/ptest1/"
        f = self.campaigns / "review.json"
        rows = [dict(root, source=root["campaign"]+"comment/"+i+"/", author_role=role,
                     in_reply_to=earlier, followup_thread=root["source"], recommends_to_others=recommend)
                for i,role,earlier,recommend in [("ptest1","publisher",root["source"],True),("ptest2","reader",first,True),("ptest3","reader",first,False)]]
        f.write_text(json.dumps({"reviewed_at":feedback.timestamp(),"observations":rows}))
        report=feedback.refresh(self.campaigns,self.backend,f)
        self.assertEqual(report["documented_followup_threads"],1)
        self.assertEqual(report["documented_recommendations"],1)

    def test_accepts_canonical_web_links_and_rejects_private_or_tracked_urls(self):
        self.assertEqual(feedback.public_link("https://x.com/example/status/123"), "https://x.com/i/web/status/123")
        for link in ["https://example.com/foo","https://example@reddit.com/r/test/comments/a/comment/b/", "https://reddit.com/message/inbox", "https://reddit.com/r/test/comments/a/comment/b/?private=yes"]:
            with self.assertRaises(ValueError):
                feedback.public_link(link, comment=True)


if __name__ == "__main__":
    unittest.main()
