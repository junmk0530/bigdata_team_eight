import unittest
from datetime import datetime, timedelta, timezone

from galrim.archive import merge
from galrim.collect import FEEDS, LIMIT, prefer_category
from galrim.page import marked, render_home, render_issue
from galrim.pipeline import build
from galrim.rank import issue_category, ranking, rankings, score

try:
    from sandbox import IsolatedData
except ImportError:
    from tests.sandbox import IsolatedData

_DATA = IsolatedData()


def setUpModule():
    _DATA.start()


def tearDownModule():
    _DATA.stop()


NOW = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)


def article(id, title, source, hours_ago=1, summary=""):
    return {
        "id": id,
        "title": title,
        "summary": summary,
        "source": source,
        "publishedAt": (NOW - timedelta(hours=hours_ago)).isoformat(),
        "url": "",
    }


class RankTests(unittest.TestCase):
    def test_outlets_count_three_and_articles_count_one(self):
        rows = [article("1", "a", "KBS"), article("2", "b", "KBS"), article("3", "c", "MBC")]
        self.assertEqual(score(rows), 2 * 3 + 3 * 1)

    def test_unknown_outlet_is_not_an_outlet(self):
        rows = [article("1", "a", "출처 미상"), article("2", "b", "KBS")]
        self.assertEqual(score(rows), 1 * 3 + 2 * 1)

    def test_ranking_keeps_top_ten_by_score(self):
        issues = [{"id": str(i), "score": i, "outlets": ["a", "b"], "lastAt": ""} for i in range(15)]
        top = ranking(issues)
        self.assertEqual(len(top), 10)
        self.assertEqual(top[0]["id"], "14")


class ArchiveTests(unittest.TestCase):
    def test_old_articles_drop_after_seven_days(self):
        stored = merge({}, [article("old", "a", "KBS", hours_ago=24 * 8), article("new", "b", "KBS")], NOW)
        self.assertEqual(set(stored), {"new"})

    def test_first_seen_survives_a_second_fetch(self):
        first = merge({}, [article("1", "a", "KBS")], NOW)
        later = merge(first, [article("1", "a", "KBS")], NOW + timedelta(hours=2))
        self.assertEqual(later["1"]["firstSeen"], NOW.isoformat())


class IssueTests(unittest.TestCase):
    def test_single_outlet_story_is_not_an_issue(self):
        rows = [article("1", "서울역 화재", "KBS"), article("2", "서울역 화재 속보", "KBS")]
        tokens = [{"서울역", "화재"}, {"서울역", "화재"}]
        self.assertEqual(build(rows, tokens), [])

    def test_issue_orders_articles_by_time_and_asks_on_demand(self):
        rows = [
            article("1", "서울역 화재로 사망 50명", "KBS", hours_ago=1),
            article("2", "서울역 화재로 사망 30명", "연합뉴스", hours_ago=3),
        ]
        tokens = [{"서울역", "화재"}, {"서울역", "화재"}]
        issues = build(rows, tokens)
        self.assertEqual(len(issues), 1)
        issue = issues[0]
        self.assertEqual([row["id"] for row in issue["articles"]], ["2", "1"])
        self.assertEqual(issue["score"], 2 * 3 + 2)
        self.assertNotIn("divergences", issue)
        page = render_issue({"issues": issues, "ranking": [issue["id"]], "weights": {"outlet": 3, "article": 1}}, issue)
        self.assertIn("갈린 말 찾기", page)
        self.assertIn("언론사별 보도", page)
        self.assertIn("시간순 타임라인", page)
        self.assertLess(page.index("<time>"), page.rindex("<time>"))


class FieldTests(unittest.TestCase):
    def test_section_feeds_cover_each_field_and_raise_the_cap(self):
        fields = {category for _, category in FEEDS}
        for name in ("정치", "경제", "사회", "국제", "IT과학", "문화", "스포츠"):
            self.assertIn(name, fields)
        self.assertGreaterEqual(len(FEEDS), 80)
        self.assertGreaterEqual(LIMIT, 120)

    def test_a_section_feed_replaces_the_general_label(self):
        self.assertEqual(prefer_category("종합", "정치"), "정치")
        self.assertEqual(prefer_category("정치", "종합"), "정치")

    def test_issue_keeps_the_field_with_more_articles(self):
        rows = [
            article("1", "예산안 처리", "KBS", summary="국회 예산"),
            article("2", "예산안 처리", "MBC", summary="국회 예산"),
        ]
        rows[0]["category"] = "정치"
        rows[1]["category"] = "종합"
        self.assertEqual(issue_category(rows), "정치")
        issues = build(rows, [{"예산", "국회"}, {"예산", "국회"}])
        self.assertEqual(issues[0]["category"], "정치")
        grouped = rankings(issues)
        self.assertEqual(grouped["정치"][0]["id"], issues[0]["id"])
        page = render_home({
            "issues": issues,
            "ranking": [issues[0]["id"]],
            "rankings": {"정치": [issues[0]["id"]]},
            "weights": {"outlet": 3, "article": 1},
            "categoryCounts": {"정치": 2},
            "fetchedAt": NOW.isoformat(),
            "windowCount": 2,
        })
        self.assertIn("<h3>정치</h3>", page)
        self.assertIn("예산안 처리", page)


class MarkTests(unittest.TestCase):
    def test_marks_are_escaped(self):
        self.assertEqual(marked("<b>사망 30명</b>", ["30명"]), "&lt;b&gt;사망 <mark>30명</mark>&lt;/b&gt;")


if __name__ == "__main__":
    unittest.main()
