# 갈림길

지금 들어오는 한국어 기사를 SQLite에 7일 창으로 쌓아, 하이브리드 군집화(MinHash/LSH + TF-IDF 코사인 + 평균연결 UPGMA)로 세부 사건을 묶고 언론사마다 다르게 보도한 지점을 대조한다. 어느 쪽이 사실인지는 정하지 않는다.

## 화면

- **이슈 데스크** (`/`): 분야 필터(정치·경제·사회·국제·IT과학·문화·스포츠·종합), 1면 대표 갈림 이슈, 분석 완료 이슈 목록, 오른쪽 분야별 보도량 순위.
- **이슈 비교 데스크** (`/issue/<id>`): Z.ai 2단계 비교(1단계 언론사별 구조화 프레임 추출 + 2단계 수치·결론·프레이밍 3유형 교차 비교 + 인용 원문 대조), 언론사별 보도, 시간순 타임라인.
- **분석 리포트** (`/analytics`, `/api/summary`): 베이스라인·하이브리드 군집 비교표, 분야별 수집·이슈 현황, 인용 일치율과 제외 사유, 언론사 쌍 갈림 히트맵, 인용 기사 간 게시 시차, 사람 검수 평가(갈림 정밀도·군집 정밀도/재현율·음성 대조군).
- **사람 검수** (`/review`, `/review/pairs`): 팀원이 이름을 넣고 갈림과 기사 쌍을 서로 보지 않은 채 판정한다. 판정은 `split_labels`, `pair_labels`에 저장된다.

## 평가 방법

- **인용 대조**는 인용 문장과 갈린 표현이 해당 언론사 원문에 그대로 있는지만 본다. 갈림이 맞는지는 확인하지 못하므로 정확도로 쓰지 않는다.
- **갈림 정밀도**: 갈림마다 검수자 과반 라벨(실제 갈림 / 기준 차이 / 표현만 다름 / 근거 부족)을 정하고, 유형별로 실제 갈림 비율을 낸다. 검수자 간 일치도는 Fleiss κ.
- **군집 정확도**: 기사 쌍을 네 층(두 방법 모두 같은 군집 / 베이스라인만 / 하이브리드만 / LSH 후보지만 둘 다 분리)에서 같은 수씩 뽑아 "같은 사건인가"를 판정하고, 층 크기로 역확률 가중해 정밀도·재현율을 추정한다. 재현율은 LSH 후보 안에서의 값이다.
- **임계값**: `tune`이 판정된 쌍으로 하이브리드 코사인·병합 임계값 격자를 채점한다.
- **음성 대조군**: 같은 기사 한 건을 두 매체 이름으로 복제해 넣는다. 여기서 나온 갈림은 모두 오탐이다. 동일 문서라 쉬운 대조군이다.
- TF-IDF 코사인 응집도는 하이브리드가 결합에 쓰는 지표와 같아 비교 근거로 쓰지 않는다.

## 순위 점수

RSS에는 조회수가 없어서 보도량으로 센다.

점수 = 언론사 수 × 3 + 기사 수 × 1

- 최근 7일 기사만 센다. 두 곳 이상이 보도한 이슈만 순위에 넣는다.
- 같은 언론사의 여러 기사는 언론사 수에 한 번만 들어간다. 출처를 알 수 없는 기사는 언론사로 세지 않는다.
- 가중치는 `galrim/rank.py`의 `OUTLET_WEIGHT`, `ARTICLE_WEIGHT`다.

## 아키텍처

1. **수집 (`galrim/collect.py`, `galrim/body.py`)**: 15개 언론사 분야 RSS + 구글 뉴스 9개 토픽 피드(피드당 최대 120건). 본문은 JSON-LD, Arc, 주 문단 영역, 메타 순으로 최대 2,500자 추출.
2. **저장소 (`galrim/store.py`)**: SQLite(`data/galrim.db`)에 기사 이력(`articles`), AI 비교 결과(`comparisons`), 군집 벤치마크 실행 기록(`cluster_runs`), 검수 라벨(`split_labels`, `pair_samples`, `pair_labels`), 음성 대조군 기록(`control_runs`)을 영속 보관.
3. **하이브리드 군집화 (`galrim/cluster.py`, `galrim/benchmark.py`)**: MinHash 128(64밴드 × 2행) LSH로 전체 쌍 비교를 98% 이상 줄인 뒤, TF-IDF 코사인 유사도(0.26)로 재검증하고 큰 연결 성분은 평균 연결(UPGMA 0.24)로 분할해 단일 연결(Union-Find)의 연쇄 병합을 억제한다.
4. **AI 다단계 비교 (`galrim/compose.py`, `prompts/extract.txt`, `prompts/synthesize.txt`)**:
   - 1단계: 언론사별 최장 본문 최대 8곳에서 강조 각도·논조·핵심 수치·주요 인용 주체를 구조화 추출.
   - 2단계: `수치 불일치(number)`, `결론 대립(conclusion)`, `프레이밍 차이(framing)` 3유형으로 교차 비교.
   - 3단계: 인용 문장과 갈린 표현(`raw`)이 해당 언론사 원문에 있는지, 양쪽 표현이 실제로 다른지, 설명의 숫자가 인용에 있는지 대조하고 제외 사유별 건수를 기록. 모델은 갈림마다 같은 기준이라고 보는 근거(`basis`)를 함께 낸다.
   - `galrim/.env`의 `ZAI_API_KEY`, `ZAI_MODEL`을 사용하며 `.env`는 저장소에 올리지 않는다.

## 실행

Python 3.11, `kiwipiepy`, `numpy`가 필요하다.

```powershell
..\issue-jongmok\.venv\Scripts\python.exe -m unittest discover -s tests
..\issue-jongmok\.venv\Scripts\python.exe -m galrim refresh
..\issue-jongmok\.venv\Scripts\python.exe -m galrim rebuild
..\issue-jongmok\.venv\Scripts\python.exe -m galrim analyze 16
..\issue-jongmok\.venv\Scripts\python.exe -m galrim control 10
..\issue-jongmok\.venv\Scripts\python.exe -m galrim sample-pairs 200
..\issue-jongmok\.venv\Scripts\python.exe -m galrim tune
..\issue-jongmok\.venv\Scripts\python.exe -m galrim evaluate
..\issue-jongmok\.venv\Scripts\python.exe -m galrim serve
```

- 사람 검수: http://127.0.0.1:8775/review

- 이슈 데스크: http://127.0.0.1:8775
- 분석 리포트: http://127.0.0.1:8775/analytics
- JSON 요약: http://127.0.0.1:8775/api/summary
