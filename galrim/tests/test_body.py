import unittest

from galrim.body import extract
from galrim.collect import outlet_name, resolve_source

PAGE = """
<html><head><meta property="og:description" content="요약 문장입니다. 이 문장은 메타 설명이다."></head>
<body>
<nav><p>정치 경제 사회 국제 문화 스포츠 메뉴가 길게 이어지는 부분입니다. 메뉴다.</p></nav>
<div id="article">
  <p>(서울=연합뉴스) 김기자 기자 = 공정거래위원회는 2일 농협유통에 과징금 42억원을 부과했다고 밝혔다.</p>
  <figure><figcaption>지난 1일 서울 시내 모습이다. 2026.12.01. [email protected]</figcaption></figure>
  <p>농협유통은 선지급 이자 명목으로 2억8063만원을 상품대금에서 공제한 것으로 조사됐다.</p>
</div>
<aside><p>많이 본 기사 목록에 들어 있는 다른 기사 제목이 여기에 길게 들어갑니다. 다른 기사다.</p></aside>
</body></html>
"""


class BodyTests(unittest.TestCase):
    def test_main_region_keeps_article_paragraphs_only(self):
        text = extract(PAGE)
        self.assertTrue(text.startswith("공정거래위원회는 2일"))
        self.assertIn("2억8063만원", text)
        self.assertNotIn("메뉴", text)
        self.assertNotIn("많이 본", text)
        self.assertNotIn("2026.12.01", text)

    def test_meta_description_when_body_is_rendered_by_script(self):
        page = '<html><head><meta property="og:description" content="여야가 내년도 예산안에 합의했습니다. 국회는 오늘 본회의를 엽니다."></head><body><div id="app"></div></body></html>'
        self.assertEqual(extract(page), "여야가 내년도 예산안에 합의했습니다. 국회는 오늘 본회의를 엽니다.")

    def test_outlet_feed_owner_wins_over_reporter_name(self):
        title, source = resolve_source("예산안 합의", "", "홍길동 기자", "https://rss.donga.com/total.xml")
        self.assertEqual(source, "동아일보")
        self.assertEqual(outlet_name("SBS 뉴스"), "SBS")
        self.assertEqual(outlet_name("연합뉴스TV"), "연합뉴스TV")


if __name__ == "__main__":
    unittest.main()
