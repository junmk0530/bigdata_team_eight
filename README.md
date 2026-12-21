# 갈림길 — 같은 사건, 언론사마다 다른 보도 기록

## 팀 정보

- **팀 이름:** eight_team
- **팀장:** 이준목 (2024270681)
- **팀원:**
  - 송정훈 (2022270693)
  - 최대환 (2024270676)
  - 이윤서 (2022270684)

## 개요

같은 사건을 여러 언론사가 보도하면 숫자, 결론, 강조점이 조금씩 다르다. 독자가 이를 확인하려면 기사를 하나하나 열어 비교해야 한다.

갈림길은 국내 15개 언론사와 구글 뉴스 RSS에서 기사를 모아 최근 7일 창으로 쌓는다. 그다음 같은 사건끼리 묶고, 사용자가 원할 때 LLM을 불러 언론사별 보도가 갈리는 지점을 원문 인용과 함께 보여 준다. 어느 쪽이 사실인지는 판정하지 않는다.

1. **수집:** 언론사 분야별 RSS와 구글 뉴스 토픽 피드에서 기사를 받고, 기사 본문을 최대 2,500자 추출한다. 저장소는 SQLite다.
2. **군집화:** MinHash/LSH로 후보 쌍을 98% 이상 줄인다. 이어 TF-IDF 코사인으로 재검증하고, 평균 연결(UPGMA)로 큰 덩어리를 나눈다. 단순 Union-Find 베이스라인과 같은 코퍼스에서 비교한다.
3. **AI 비교:** 1단계에서 언론사별 보도 프레임을 추출하고, 2단계에서 수치 불일치·결론 대립·프레이밍 차이를 교차 비교한다. 3단계에서는 인용문이 실제 원문에 있는지 대조한다. 갈림 조건을 규칙으로 하드코딩하지 않고 LLM이 판단한다. 공급자는 Cursor, Z.ai, OpenAI 호환(Gemini 등) 가운데 고를 수 있다.
4. **평가:** 팀원 3명이 서로의 판정을 보지 않고 갈림과 기사 쌍을 판정했다. 이를 바탕으로 정밀도, 재현율, Fleiss κ를 계산한다. 음성 대조군(같은 기사 복제)과 양성 대조군(숫자 변조)으로 모델의 오탐과 탐지율도 측정한다.

## 처음부터 실행하기

Python 3.11에서 확인했다. API 키와 인터넷 수집 없이, 저장소에 든 데이터 스냅샷으로 결과를 재현한다.

```powershell
git clone https://github.com/junmk0530/bigdata_team_eight.git
cd bigdata_team_eight/galrim

python -m venv .venv
.\.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements.txt

python -m unittest discover -s tests  # 142개 테스트
python -m galrim restore-data         # snapshot/galrim-data.zip → data/ (SHA-256 대조)
python -m galrim evaluate             # 사람 검수 기반 평가 결과 (JSON)
python -m galrim runs                 # 모델별 비교
python -m galrim serve                # http://127.0.0.1:8775
```

- 화면은 이슈 데스크(`/`), 이슈 비교(`/issue/<id>`), 분석 리포트(`/analytics`)로 나뉜다.
- 실시간 수집, AI 비교 호출, 대조군 실험 같은 키가 필요한 명령은 [galrim/README.md](galrim/README.md)에 정리했다.

## 주요 결과 (2026-12-19 수집 스냅샷)

| 항목 | 값 |
|---|---|
| 최근 7일 기사 | 10,765건 (본문 확보 88.3%) |
| 최대 군집 크기 (베이스라인 → 하이브리드) | 2,330건 → 95건 |
| 군집 정밀도 (베이스라인 → 하이브리드) | 0.283 → 0.853 |
| 군집 재현율 (베이스라인 → 하이브리드) | 0.841 → 0.312 |
| 갈림 정밀도 (검수자 3명 과반) | 73.5% (프레이밍 85.2%, 결론 60.0%, 수치 58.3%) |
| 음성 대조군 오탐 | 0/10 (두 모델 각각) |
| 양성 대조군 정확 탐지 | Cursor composer-2.5 9/10, Gemini 3.5 flash-lite 7/9 |

이 결과의 한계도 분명하다.

- 하이브리드는 정밀도가 높은 대신 재현율이 낮다.
- 갈림 판정의 검수자 간 일치도는 κ=0.111로 낮다.
- 기사 쌍은 층마다 23~27쌍만 판정돼 재현율 추정의 오차가 크다.

자세한 해석은 [galrim/README.md](galrim/README.md#결과-스냅샷-기준)에 있다.

## 저장소 구조

```text
galrim/
  galrim/          수집·군집화·AI 비교·평가·웹 서버 (Python 표준 라이브러리 + kiwipiepy, numpy)
  prompts/         LLM 단계별 프롬프트
  tests/           단위·통합 테스트
  snapshot/        재현용 데이터 스냅샷 (SQLite + JSON, zip)
  data/labels/     팀원별 검수 라벨 원본
  docs/            라벨링 가이드
  review-web/      팀 검수용 웹 (Supabase + Vercel 정적 페이지)
  deploy/          Docker / Hugging Face Spaces 배포 스크립트
docs/weekly/       주간 진행 보고서 (1~6주차)
```

## 주제 변경 이력

처음 계획은 UCI News Aggregator의 영어 헤드라인으로 MinHash/LSH 유사 뉴스를 묶는 NewsLens(SameStory)였다. 진행 중에 실시간 한국어 뉴스에서 언론사 간 보도 차이를 찾는 갈림길로 주제를 옮겼다. MinHash/LSH는 갈림길 군집화의 첫 단계로 이어진다. NewsLens 코드는 커밋 `536d663`까지의 기록에 남아 있다.
