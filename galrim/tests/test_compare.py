import unittest

from galrim.compose import accept_splits, pack_issue


def packed():
    return [
        {"source": "한겨레", "title": "농협 과징금", "publishedAt": "", "text": "선지급 이자 총 2억8063만원을 공제했다."},
        {"source": "머니투데이", "title": "농협 과징금", "publishedAt": "", "text": "선지급 이자 2억8063억원을 떼고 지급한 것이다."},
    ]


class CompareTests(unittest.TestCase):
    def test_a_quote_must_be_in_that_outlets_text(self):
        raw = {"splits": [{
            "topic": "이자",
            "text": "머니투데이는 2억8063억원, 한겨레는 2억8063만원으로 썼다.",
            "sides": [
                {"source": "머니투데이", "sentence": "선지급 이자 2억8063억원을 떼고 지급한 것이다.", "raw": "2억8063억원"},
                {"source": "한겨레", "sentence": "이 문장은 입력에 없다.", "raw": "2억8063만원"},
            ],
        }]}
        self.assertIsNone(accept_splits(raw, packed()))

    def test_grounded_split_is_kept(self):
        raw = {"splits": [{
            "topic": "이자",
            "text": "머니투데이는 2억8063억원, 한겨레는 2억8063만원으로 썼다.",
            "sides": [
                {"source": "머니투데이", "sentence": "선지급 이자 2억8063억원을 떼고 지급한 것이다.", "raw": "2억8063억원"},
                {"source": "한겨레", "sentence": "선지급 이자 총 2억8063만원을 공제했다.", "raw": "2억8063만원"},
            ],
        }]}
        found = accept_splits(raw, packed())
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["model"], "zai")

    def test_a_number_missing_from_the_quotes_drops_the_split(self):
        raw = {"splits": [{
            "topic": "이자",
            "text": "실제 금액은 999원이다.",
            "sides": [
                {"source": "머니투데이", "sentence": "선지급 이자 2억8063억원을 떼고 지급한 것이다.", "raw": "2억8063억원"},
                {"source": "한겨레", "sentence": "선지급 이자 총 2억8063만원을 공제했다.", "raw": "2억8063만원"},
            ],
        }]}
        self.assertIsNone(accept_splits(raw, packed()))

    def test_no_split_is_a_valid_answer(self):
        self.assertEqual(accept_splits({"splits": []}, packed()), [])

    def test_pack_keeps_the_longest_article_per_outlet(self):
        issue = {"articles": [
            {"id": "1", "source": "한겨레", "title": "짧게", "summary": "", "body": "짧다.", "publishedAt": ""},
            {"id": "2", "source": "한겨레", "title": "길게", "summary": "", "body": "본문이 더 긴 기사다.", "publishedAt": ""},
            {"id": "3", "source": "출처 미상", "title": "미상", "summary": "", "body": "긴 본문이지만 출처가 없다.", "publishedAt": ""},
        ]}
        rows = pack_issue(issue)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "길게")


if __name__ == "__main__":
    unittest.main()