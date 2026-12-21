import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from galrim import reviewcloud


def issue(**extra):
    base = {
        "id": "i1", "headline": "금리 동결",
        "articles": [
            {"source": "A일보", "url": "http://a/1", "body": "기준금리를 3.5%로 동결했다."},
            {"source": "B신문", "url": "http://b/1", "finalUrl": "http://b/final", "body": "금리는 3.5%에서 유지됐다."},
            {"source": "B신문", "url": "http://b/2", "body": "총재는 인하 가능성을 언급했다."},
        ],
    }
    return base | extra


def queue_item(key="k1"):
    split = {
        "type": "number", "topic": "금리", "text": "설명", "basis": "같은 기준일",
        "sides": [
            {"source": "A일보", "sentence": "기준금리를 3.5%로 동결했다.", "raw": "3.5%"},
            {"source": "B신문", "sentence": "총재는 인하 가능성을 언급했다.", "raw": "인하"},
        ],
    }
    return {"key": key, "issue": issue(), "split": split}


class ItemsTest(unittest.TestCase):
    def test_split_items_carry_text_and_links(self):
        items = reviewcloud.split_items([queue_item("k2"), queue_item("k1")])
        self.assertEqual([item["key"] for item in items], ["k1", "k2"])
        self.assertEqual([item["ord"] for item in items], [0, 1])
        payload = items[0]["payload"]
        self.assertEqual((payload["issueId"], payload["type"], payload["headline"]), ("i1", "number", "금리 동결"))
        # 문장이 실린 기사 주소를 고른다(같은 매체의 첫 기사가 아니라).
        self.assertEqual([side["url"] for side in payload["sides"]], ["http://a/1", "http://b/2"])

    def test_side_link_falls_back_to_first_article_of_source(self):
        side = {"source": "B신문", "sentence": "본문에 없는 문장"}
        self.assertEqual(reviewcloud._side_link(issue(), side), "http://b/final")
        self.assertEqual(reviewcloud._side_link(issue(), {"source": "없는매체", "sentence": "x"}), "")

    def test_pair_items_hide_stratum_and_cosine(self):
        samples = [
            {"pairKey": "b|c", "leftId": "b", "rightId": "c", "stratum": "both", "stratumSize": 9, "cosine": 0.9},
            {"pairKey": "a|b", "leftId": "a", "rightId": "b", "stratum": "neither", "stratumSize": 3, "cosine": 0.1},
        ]
        articles = {x: {"source": x.upper(), "title": f"제목{x}", "body": "가" * 400, "publishedAt": "2026-12-01T09:30:00+09:00"} for x in "abc"}
        items = reviewcloud.pair_items(samples, articles, limit=1)
        self.assertEqual([item["key"] for item in items], ["a|b"])
        text = json.dumps(items, ensure_ascii=False)
        for secret in ("stratum", "cosine", "both", "neither", "baseline", "hybrid"):
            self.assertNotIn(secret, text)
        left = items[0]["payload"]["left"]
        self.assertTrue(left["excerpt"].endswith("…"))
        self.assertEqual(left["stamp"], "2026-12-01 09:30")

    def test_missing_article_is_marked(self):
        items = reviewcloud.pair_items([{"pairKey": "a|b", "leftId": "a", "rightId": "b"}], {}, limit=5)
        self.assertIn("찾을 수 없음", items[0]["payload"]["left"]["title"])


class PullTest(unittest.TestCase):
    def test_payloads_group_by_annotator(self):
        rows = [
            {"kind": "split", "key": "s1", "annotator": "hk", "label": "real", "note": "m", "issueId": "i1", "type": "number", "at": "2026-12-19T10:00:00+00:00"},
            {"kind": "pair", "key": "a|b", "annotator": "hk", "label": "same", "note": "", "issueId": "", "type": "", "at": "2026-12-19T10:01:00+00:00"},
            {"kind": "split", "key": "s1", "annotator": "aa", "label": "basis", "note": "", "issueId": "i1", "type": "number", "at": "2026-12-19T10:02:00+00:00"},
        ]
        out = reviewcloud.to_payloads(rows, "now")
        self.assertEqual(list(out), ["aa", "hk"])
        self.assertEqual(out["hk"]["splitLabels"][0]["splitKey"], "s1")
        self.assertEqual(out["hk"]["pairLabels"][0]["pairKey"], "a|b")
        self.assertEqual(out["aa"]["pairLabels"], [])
        self.assertEqual(out["hk"]["version"], 1)

    def test_payload_is_importable(self):
        from galrim import labelsync, store
        rows = [{"kind": "split", "key": "s1", "annotator": "hk", "label": "real", "note": "", "issueId": "i1", "type": "number", "at": "2026-12-19T10:00:00+00:00"}]
        payload = reviewcloud.to_payloads(rows, "now")["hk"]
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "d.db"
            stats = labelsync.import_labels(payload, {"s1"}, set(), {"real"}, set(), db)
            self.assertEqual(stats["splitAdded"], 1)
            self.assertEqual(store.load_split_labels(db)[0]["label"], "real")

    def test_save_files_sanitizes_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = reviewcloud.save_files({"a/b:c": {"annotator": "a/b:c"}}, Path(tmp))
            self.assertEqual(paths[0].parent, Path(tmp))
            self.assertTrue(paths[0].exists())


class RpcTest(unittest.TestCase):
    def test_config_requires_all_values(self):
        with mock.patch.dict("os.environ", {"REVIEW_SUPABASE_URL": "https://x.supabase.co"}, clear=True), \
                mock.patch("galrim.reviewcloud.load_local_env"):
            with self.assertRaises(reviewcloud.CloudError) as caught:
                reviewcloud.config()
        self.assertIn("REVIEW_SUPABASE_KEY", str(caught.exception))
        self.assertIn("REVIEW_ADMIN_PASS", str(caught.exception))
        self.assertNotIn("x.supabase.co", str(caught.exception))

    def test_push_chunks_and_prunes(self):
        calls = []

        def fake(name, args, timeout=60):
            calls.append((name, args))
            return len(args.get("p_items", []))

        items = [{"key": f"k{i}", "ord": i, "payload": {}} for i in range(95)]
        with mock.patch("galrim.reviewcloud.config", return_value=("u", "k", "ADMIN")), mock.patch("galrim.reviewcloud.rpc", side_effect=fake):
            sent = reviewcloud.push("split", items, prune=True)
        self.assertEqual(sent, 95)
        names = [name for name, _ in calls]
        self.assertEqual(names, ["review_seed"] * 3 + ["review_prune"])
        self.assertEqual(calls[-1][1]["p_keys"][:2], ["k0", "k1"])

    def test_error_message_never_contains_key(self):
        import urllib.error
        error = urllib.error.HTTPError("u", 403, "x", {}, mock.Mock(read=lambda: b'{"message":"nope"}'))
        with mock.patch("galrim.reviewcloud.config", return_value=("https://x", "SECRETKEY", "ADMIN")), \
                mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(reviewcloud.CloudError) as caught:
                reviewcloud.rpc("review_export", {"p_admin": "ADMIN"})
        self.assertNotIn("SECRETKEY", str(caught.exception))
        self.assertNotIn("ADMIN", str(caught.exception))
        self.assertIn("403", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
