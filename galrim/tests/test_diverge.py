import unittest

from galrim.collect import clean_summary, is_brief, resolve_source
from galrim.compose import accept_model, grounded_text
from galrim.diverge import divergences, mentions


def article(id, title, source, summary="", body=""):
    return {"id": id, "title": title, "summary": summary, "body": body, "source": source, "publishedAt": "", "url": ""}


class DivergeTests(unittest.TestCase):
    def test_different_death_counts_from_two_outlets(self):
        articles = [
            article("1", "서울역 화재로 사망 30명", "연합뉴스"),
            article("2", "서울역 화재로 사망 50명", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"서울역", "화재"}, {"서울역", "화재"}]}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertEqual({side["value"] for side in found[0]["sides"]}, {"30", "50"})
        self.assertIn("연합뉴스는", grounded_text(found[0]))
        self.assertIn("사망 30명", grounded_text(found[0]))

    def test_same_number_is_not_listed(self):
        articles = [
            article("1", "서울역 화재로 사망 30명", "연합뉴스"),
            article("2", "서울역 화재 사망 30명", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"서울역"}, {"서울역"}]}
        self.assertEqual(divergences(group), [])

    def test_same_outlet_is_not_a_split(self):
        articles = [
            article("1", "서울역 화재로 사망 30명", "연합뉴스"),
            article("2", "서울역 화재로 사망 50명", "연합뉴스"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"서울역"}, {"서울역"}]}
        self.assertEqual(divergences(group), [])

    def test_unrelated_accidents_are_dropped(self):
        articles = [
            article("1", "부산 침수로 사망 4명", "연합뉴스"),
            article("2", "대구 화재로 사망 9명", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"부산", "침수"}, {"대구", "화재"}]}
        self.assertEqual(divergences(group), [])

    def test_model_text_cannot_add_a_number(self):
        articles = [article("1", "서울역 화재로 사망 30명", "연합뉴스"), article("2", "서울역 화재로 사망 50명", "KBS")]
        rejected = accept_model({
            "text": "실제 사망자는 999명이다.",
            "quotes": [{"source": "연합뉴스", "sentence": "서울역 화재로 사망 30명"}],
        }, articles)
        self.assertIsNone(rejected)
        accepted = accept_model({
            "text": "연합뉴스는 사망 30명, KBS는 사망 50명으로 썼다.",
            "quotes": [
                {"source": "연합뉴스", "sentence": "서울역 화재로 사망 30명"},
                {"source": "KBS", "sentence": "서울역 화재로 사망 50명"},
            ],
        }, articles)
        self.assertEqual(accepted["model"], "zai")

    def test_korean_money_with_the_same_value_is_not_a_split(self):
        articles = [
            article("1", "노소영 위자료 9천440억원 지급", "연합뉴스"),
            article("2", "노소영 위자료 9440억원 지급", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"노소영", "위자료"}, {"노소영", "위자료"}]}
        self.assertEqual(divergences(group), [])

    def test_different_korean_money_is_a_split(self):
        articles = [
            article("1", "노소영 위자료 9천440억원 지급", "연합뉴스"),
            article("2", "노소영 위자료 8천억원 지급", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"노소영"}, {"노소영"}]}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertEqual({side["value"] + side["unit"] for side in found[0]["sides"]}, {"9440억원", "8000억원"})

    def test_closed_versus_under_review(self):
        articles = [
            article("1", "북한, 평양 주재 스위스 외교사무소 전격폐쇄", "연합뉴스"),
            article("2", "김여정, 스위스 제재에 평양 외교사무소 철수 검토", "경향신문"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"스위스", "사무소"}, {"스위스", "사무소"}]}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["topic"], "사무소")
        self.assertEqual({side["value"] for side in found[0]["sides"]}, {"폐쇄", "검토"})

    def test_status_words_about_different_targets_are_dropped(self):
        articles = [
            article("1", "여당, 조희대 탄핵 연대를 서두르고 혁신당은 일정 확정만 압박", "연합뉴스"),
            article("2", "김민석, 조희대 탄핵 신속 추진을 위한 야당 연대 제안", "경향신문"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"탄핵", "연대"}, {"탄핵", "연대"}]}
        self.assertEqual(divergences(group), [])

    def test_agreement_without_is_not_agreement(self):
        articles = [
            article("1", "여당 특위, 노사합의없이 종료", "연합뉴스"),
            article("2", "여당 특위, 노사합의로 종료", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"특위", "노사"}] * 2}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertEqual({side["raw"] for side in found[0]["sides"]}, {"합의없이", "합의"})

    def test_refusing_agreement_is_the_same_claim(self):
        articles = [
            article("1", "노소영, 최태원 화해 요청에 동의 못 해", "연합뉴스"),
            article("2", "노소영 측, 최태원 화해 요청 거부", "MBC"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"노소영", "최태원"}, {"노소영", "최태원"}]}
        self.assertEqual(divergences(group), [])

    def test_mixed_korean_units_read_as_one_number(self):
        found = mentions(article("1", "여야 예산 4조1천억원 순증", "연합뉴스"), {"예산"})
        self.assertEqual([item["raw"] for item in found], ["4조1천억원"])
        self.assertEqual(found[0]["amount"], 4_100_000_000_000)
        visitors = mentions(article("2", "외국인 관광객 1천480만명", "연합뉴스"), {"관광객"})
        self.assertEqual(visitors[0]["amount"], 14_800_000)

    def test_rounded_figures_are_not_a_split(self):
        articles = [
            article("1", "철도망 계획 103.6조 원 규모 확정", "YTN"),
            article("2", "철도망 계획 103조 확정", "KBS"),
            article("3", "철도망 계획 103조6천억 확정", "경향신문"),
        ]
        group = {"size": 3, "articles": articles, "tokens": [{"철도망", "계획"}] * 3}
        self.assertEqual(divergences(group), [])

    def test_shared_noun_anchors_a_number_split(self):
        articles = [
            article("1", "국제유가 5% 급등", "MBC"),
            article("2", "국제유가 4%대 급등", "KBS"),
            article("3", "국제유가 8% 급등", "연합뉴스"),
        ]
        group = {"size": 3, "articles": articles, "tokens": [{"국제유가", "급등"}] * 3}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["topic"], "유가")
        sides = found[0]["sides"]
        self.assertIn("8%", {side["raw"] for side in sides})
        self.assertEqual({side["source"] for side in sides} | {name for side in sides for name in side["also"]},
                         {"MBC", "KBS", "연합뉴스"})

    def test_different_figures_in_unrelated_sentences_are_not_paired(self):
        articles = [
            article("1", "버핏 별세", "경향신문", body="버크셔는 코카콜라 지분의 8.5% 이상을 가지고 있다."),
            article("2", "버핏 별세", "서울경제", body="버크셔는 포스코 지분 4%를 매입했다."),
        ]
        tokens = [{"버핏", "버크셔", "코카콜라", "지분"}, {"버핏", "버크셔", "포스코", "지분"}]
        group = {"size": 2, "articles": articles, "tokens": [{"버핏"}, {"버핏"}], "anchorTokens": tokens}
        self.assertEqual(divergences(group), [])

    def test_body_sentence_is_quoted_whole(self):
        articles = [
            article("1", "서울역 화재", "연합뉴스", body="불은 새벽에 났다. 서울역 화재로 30명이 사망했다. 경찰이 조사 중이다."),
            article("2", "서울역 화재", "KBS", body="서울역 화재로 50명이 사망했다."),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"서울역", "화재"}] * 2}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertIn("서울역 화재로 30명이 사망했다.", {side["sentence"] for side in found[0]["sides"]})

    def test_body_sentence_is_used_when_the_lead_is_truncated(self):
        articles = [
            article("1", "농협 과징금", "머니투데이",
                    summary="선지급 이자 2억8063억원을 떼고 지급한 것이다....",
                    body="농협유통은 선지급 이자 2억8063억원을 떼고 지급한 것이다. 공정위는 위법이라고 봤다."),
            article("2", "농협 과징금", "한겨레",
                    body="농협유통은 선지급 이자 2억8063만원을 공제하고 지급한 것으로 조사됐다."),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"농협", "선지급", "이자"}] * 2}
        found = divergences(group)
        self.assertEqual(len(found), 1)
        self.assertTrue(all("...." not in side["sentence"] and side["part"] == "body" for side in found[0]["sides"]))

    def test_truncated_lead_number_is_ignored(self):
        self.assertEqual(mentions(article("1", "예산 합의", "SBS", summary="정부 예산안에서 6조 2…"), {"예산"}), [])

    def test_hedged_figures_overlap(self):
        articles = [
            article("1", "AI주 반등에 국제유가 4%대 급등", "네이버페이"),
            article("2", "기뢰 피격에 국제유가 5% 가까이 급등", "MBC 뉴스"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"국제유가", "급등"}] * 2}
        self.assertEqual(divergences(group), [])

    def test_a_figure_the_other_outlet_also_wrote_is_not_a_split(self):
        articles = [
            article("1", "NH투자증권 해킹에 5102명 정보 유출…고객 60여명 피해", "JTBC"),
            article("2", "NH투자증권 해킹에 고객·임직원 등 5천102명 정보 유출", "MBC 뉴스"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"투자증권", "해킹", "고객", "유출"}] * 2}
        self.assertEqual(divergences(group), [])

    def test_unknown_outlet_is_not_a_side(self):
        articles = [
            article("1", "서울역 화재로 사망 30명", "출처 미상"),
            article("2", "서울역 화재로 사망 50명", "KBS"),
        ]
        group = {"size": 2, "articles": articles, "tokens": [{"서울역"}, {"서울역"}]}
        self.assertEqual(divergences(group), [])

    def test_age_is_not_a_count(self):
        self.assertEqual(mentions(article("1", "사찰 석탑을 무너뜨린 60대 징역 2년", "연합뉴스")), [])

    def test_yonhap_feed_keeps_its_outlet(self):
        title, source = resolve_source("북한 관련 속보", "(서울=연합뉴스) 기자 설명", "", "https://www.yna.co.kr/rss/news.xml")
        self.assertEqual(source, "연합뉴스")
        self.assertEqual(title, "북한 관련 속보")

    def test_byline_is_not_part_of_the_lead(self):
        lead = clean_summary("(서울=연합뉴스) 김정진 오규진 기자 = 더불어민주당이 25일 연대를 제안했다.", "https://www.yna.co.kr/rss/news.xml")
        self.assertEqual(lead, "더불어민주당이 25일 연대를 제안했다.")

    def test_google_related_links_are_not_a_lead(self):
        self.assertEqual(clean_summary("다른 기사 제목 목록", "https://news.google.com/rss?hl=ko"), "")

    def test_local_roundups_and_time_sources_are_dropped(self):
        self.assertTrue(is_brief("[전남광주소식] 농협광주본부, 성금 기탁"))
        self.assertTrue(is_brief("[연합뉴스 이 시각 헤드라인]"))
        self.assertFalse(is_brief("[속보] 여야, 예산안 합의"))
        self.assertEqual(resolve_source("제목 - 10:30", "", "", "https://news.google.com/rss")[1], "출처 미상")


if __name__ == "__main__":
    unittest.main()
