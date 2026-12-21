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
   - 모델 공급자는 `galrim/.env`의 `LLM_PROVIDER`로 고르고 각자 자기 키를 넣는다. `.env`는 저장소에 올리지 않는다.

## 모델 키 설정

`.env.example`을 `.env`로 복사한 뒤 쓰는 공급자 하나만 채운다.

| `LLM_PROVIDER` | 필요한 값 | 비고 |
|---|---|---|
| `cursor` | `CURSOR_API_KEY`, `CURSOR_MODEL`(기본 `composer-2.5`) | Cursor 대시보드 Integrations에서 키 발급. `cursor-sdk` 필요 |
| `zai` | `ZAI_API_KEY`, `ZAI_MODEL` | `LLM_PROVIDER`가 없고 Z.ai 키만 있으면 자동으로 Z.ai |
| `openai` | `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` | OpenAI 호환 API면 무엇이든 (Gemini, Groq, Ollama 등) |

Cursor는 도구를 모두 끈 채 빈 폴더(`data/llm_sandbox`)에서 실행해, 모델이 프로젝트 파일이나 `.env`를 읽지 못한다. 설정 뒤 `python -m galrim health`로 연결을 확인한다.

- Windows에서는 Python `cursor-sdk`가 실행되지 않아(`os.get_blocking`) 같은 SDK의 Node 판을 `cursor_bridge.mjs`로 부른다. Node.js를 설치하고 `galrim` 폴더에서 `npm install`을 한 번 실행한다.
- 이 Cursor 계정은 시스템 프롬프트 교체가 막혀 있어, 지시문을 메시지 앞에 붙여 보낸다.
- 터미널에서 먼저 지정한 값이 `.env`보다 우선한다. 명령 한 번만 다른 모델로 돌릴 때는 `$env:LLM_PROVIDER="cursor"`처럼 지정한다.
- Gemini 무료 키는 `LLM_PROVIDER=openai`, `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, `LLM_MODEL`(예: `gemini-3.5-flash-lite`)로 쓴다. 분당 한도(429)에 걸리면 안내된 시간만큼 쉬었다 다시 부른다.

## 사람 검수

라벨 정의와 판정 순서는 [docs/labeling-guide.md](docs/labeling-guide.md)에 있다. 팀원 모두가 같은 기준으로 독립 판정한다.

이번 검수는 `review-web/`(Supabase + Vercel 정적 페이지)에서 했다. 담당자가 `push-review`로 항목을 올리고, 팀원은 링크와 팀 암호로 들어가 서로의 판정을 보지 않은 채 판정했다. `pull-labels --save data/labels`로 내려받아 합쳤고, 원본 라벨 파일은 `data/labels/`에 있다. 키 없이도 `import-labels data/labels/*.json`으로 다시 합칠 수 있으며 같은 파일을 다시 합쳐도 결과가 같다.

인터넷 없이 각자 PC에서 판정할 때는 같은 데이터로 `serve`를 켜 `/review`에서 판정하고 `export-labels 파일.json 이름`으로 내보낸다. 자세한 절차는 가이드의 3절.

## 모델 비교와 대조군

- `analyze 40 --run 이름`: 결과를 화면용 저장분과 따로 실행 기록에 저장한다. 모델마다 이름을 달리해 같은 이슈를 돌린다.
- `runs`: 실행 기록끼리 갈림 발견율, 검증 통과율, 지연 시간과 "같은 입력"에서의 일치율·Cohen kappa를 비교한다. 입력(이슈의 `stamp`)이 같은 이슈만 비교한다.
- `use-run 이름`: 고른 실행 기록을 서비스 화면에 올린다. `snapshot 이름 모델앞부분`은 이미 화면용으로 저장된 결과를 실행 기록으로 복사한다.
- `control N`: 음성 대조군. 같은 기사를 두 매체로 복제해 넣으므로 갈림이 나오면 모두 오탐이다.
- `plant N`: 양성 대조군. 기사 한 건에서 연도·날짜·시각을 뺀 첫 숫자(10 이상)를 1.5배로 바꾼 복사본을 만들어, 모델이 그 차이를 찾는지 잰다. 정답이 만들 때 정해지므로 사람 라벨이 필요 없다. 양쪽 인용이 원래 숫자와 바뀐 숫자를 정확히 짚으면 `strict`, 다른 갈림만 내면 `loose`, 검증에서 탈락하면 `dropped`로 센다. 호출 한 번의 결과이므로 모델 출력의 편차가 있다.

## 실행

Python 3.11에서 확인했다. 모든 명령은 이 `galrim` 폴더에서 실행한다. 아래 1~3단계는 API 키도, 인터넷 수집도 필요 없다.

### 1. 설치

```powershell
# Windows PowerShell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### 2. 테스트와 데이터 복원

```bash
python -m unittest discover -s tests
python -m galrim restore-data
```

- 테스트는 데이터·키 없이 돈다(`Ran 142 tests ... OK`).
- `restore-data`는 저장소에 든 `snapshot/galrim-data.zip`(40MB)을 `data/`에 풀고 SHA-256을 대조한다. 2026-12-19에 수집한 최근 7일 기사 10,765건, AI 비교 결과, 군집 벤치마크 기록, 팀원 3명의 검수 라벨이 들어 있다. 다시 풀 때는 `--force`.

### 3. 결과 재현 (키 불필요)

```bash
python -m galrim evaluate     # 사람 검수 기준 갈림 정밀도·κ, 군집 정밀도/재현율, 대조군
python -m galrim runs         # 모델별 실행 기록 비교 (같은 입력 40건)
python -m galrim rebuild      # 저장된 7일 기사로 하이브리드 군집화·벤치마크 재계산 (수 분)
python -m galrim serve        # http://127.0.0.1:8775 (수집 끔)
```

`python -m galrim tune`은 판정된 기사 쌍으로 하이브리드 임계값 격자(코사인 5 × 병합 4)를 채점한다. 칸마다 10,765건을 다시 군집화해 1시간 가까이 걸리므로 재현 확인에서는 생략해도 된다.

- 이슈 데스크: http://127.0.0.1:8775
- 분석 리포트: http://127.0.0.1:8775/analytics
- JSON 요약: http://127.0.0.1:8775/api/summary

`serve`는 기본으로 수집을 끈다. 새 기사를 받으면 7일 창이 현재 시각으로 옮겨져 스냅샷과 결과가 달라지기 때문이다. 키가 없으면 이미 분석된 이슈는 그대로 보이고, 새 비교 요청만 "모델 연결 불가"로 안내한다.

### 4. 실시간 수집과 AI 비교 (선택, 키 필요)

[모델 키 설정](#모델-키-설정)대로 `.env`를 만든 뒤 실행한다. 수집은 인터넷만, 비교는 모델 키가 필요하다.

```bash
python -m galrim health                      # 모델 연결 확인
python -m galrim refresh                     # RSS 수집 → 본문 → 군집화
python -m galrim analyze 16                  # 상위 이슈 배치 비교
python -m galrim control 10                  # 음성 대조군
python -m galrim plant 10                    # 양성 대조군
python -m galrim analyze 40 --run 이름        # 모델별 실행 기록
python -m galrim sample-pairs 200            # 검수용 기사 쌍 추가
python -m galrim serve 8775 30               # 30분마다 수집하며 서비스
```

Cursor 공급자는 `pip install -r requirements-cursor.txt`(Windows는 `npm install`)가 추가로 필요하다.

## 결과 (스냅샷 기준)

| 항목 | 값 |
|---|---|
| 최근 7일 기사 / 본문 확보 | 10,765건 / 9,510건(88.3%) |
| 최대 군집 크기 (베이스라인 → 하이브리드) | 2,330건 → 95건 |
| 군집 정밀도 / 재현율 (베이스라인) | 0.283 / 0.841 |
| 군집 정밀도 / 재현율 (하이브리드) | 0.853 / 0.312 |
| 기사 쌍 검수자 일치도 (2명, Fleiss κ) | 0.96 |
| 갈림 정밀도 (3명 과반, 49건) | 73.5% (프레이밍 85.2%, 결론 60.0%, 수치 58.3%) |
| 갈림 검수자 일치도 (3명, Fleiss κ) | 0.111 |
| 음성 대조군 오탐 | 0/10 (Cursor composer-2.5, Gemini 3.5 flash-lite 각각) |
| 양성 대조군 정확 탐지 | Cursor 9/10, Gemini 7/9 |

- 하이브리드는 정밀도를 크게 올리는 대신 재현율이 낮다. 군집이 잘게 나뉘어 같은 사건이 둘로 갈리는 경우가 있다.
- 기사 쌍은 층마다 23~27쌍만 판정돼 재현율 추정의 오차가 크다. 한 명(SJH)은 기사 쌍을 판정하지 않았다.
- 갈림 κ가 낮다. 네 라벨(실제 갈림 / 기준 차이 / 표현만 다름 / 근거 부족)의 경계가 사람에게도 모호하다는 뜻이다. 특히 수치 갈림은 기준 시점·지표 차이(`basis`)와 구분이 어렵다.
- 인용 대조 통과율 100%는 인용이 원문에 있다는 뜻일 뿐, 갈림이 맞다는 뜻이 아니다.
