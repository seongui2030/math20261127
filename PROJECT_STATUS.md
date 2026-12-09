# PROJECT_STATUS — 수학 AI 튜터 (math20261127)

작성: 2026-12-07 (KST) · 갱신: 2026-12-08 (오류 신고 처리) · 코드·git 기록을 직접 확인해 작성. 확인하지 못한 것은 "미확인"으로 표시.
새 세션은 이 파일 → `AGENTS.md`(작업 규칙) → `docs/` 순서로 읽으면 됩니다.

---

## 1. 목적과 주요 기능

학교에서 학생이 쉬는 시간·점심시간 등에 휴대폰·패드로 매일 수학 문제를 풀게 하는 웹 앱입니다.

- 카드형 흐름: 영역 카드 → 단원 카드 → 난이도(하·중·상) 카드 → 풀이 → 결과
- 결정형 채점(LLM 미사용): 객관식 번호, 주관식은 LaTeX 정규화·수치·sympy 동치 비교
- 학습 사다리: 맞히면 난이도 up, 2연속 오답이면 down, 틀린 문제는 2문제 뒤 재도전, 반복 오답 표시
- 구글 로그인(허용 명단 기반) · 역할(학생/교사/관리자)
- 학생 대시보드(`/me`): 달력·연속 목표·태권도 띠(오늘의 띠·단원 띠)·멘토 신청·반복 오답 다시 풀기
- 교사 대시보드(`/teacher`): 학급 현황, 미접속·반복 오답, 상담 메모, 단원별 멘토/도움 필요 학생, 멘토 연결 켜기/끄기
- 관리자(`/admin`): 전체 통계, 명단 활성/역할 변경
- 문항 출처: AI Hub(중1~고1) + EBSi 모의고사 고1·고2·고3 (PDF → LaTeX 변환·해설 대조)

## 2. 폴더·파일 구조 (git 추적 기준 요약)

```
math20261127/
├─ app/            앱 코드 (아래 4절)
├─ scripts/        데이터 처리·적재·배포 스크립트 (04~22, deploy_hf.ps1)
├─ db/             Supabase SQL 001~007 (사용자가 SQL Editor 에서 직접 실행)
├─ configs/        curriculum_units.yaml(단원·영역), standard_unit_map.csv, EBSi 수식 변환표
├─ tests/          unittest 10개 파일 (2026-12-07 기준 110개 테스트 통과)
├─ tools/review/   EBSi·AI Hub 손 보정 도구 (문항 내용이 든 배치 파일은 .gitignore 로 제외)
├─ docs/           설계·인수인계·운영 문서 (004~008, 인수인계_EBSi_3단계.md 등)
├─ assets/         favicon 등
├─ AGENTS.md       ★ 작업 규칙 (기능 추가·수정 전 계획 설명 → 사용자 승인 → 테스트 먼저)
├─ DEPLOY.md       배포 안내 (Space 변수 이름 포함)
├─ Dockerfile      HF Space 실행 이미지 (python:3.11-slim, app/ 와 configs/ 만 복사)
└─ data/           (git 제외) 문항 JSONL·그림·임베딩 캐시 등
```
`data/`, `*.jsonl`, `*.csv`(configs 제외), `.env*`, `tools/review/aihub_ov_batch*.py`, `tools/review/aihub_b_ov*.py`, `tools/review/gen_h3_header.py` 등은 `.gitignore` 로 올리지 않음.

## 3. 구현 완료된 기능 (커밋 기준)

| 커밋 | 날짜 | 내용 |
|---|---|---|
| b6c17f9 | ~11/29 | 로그인·풀이 기록·학생/교사/관리자 대시보드·배포 설정 |
| d9ce07c | 12/03 | AI Hub 품질 보정(해설 채움·정답 1:1·원문자 제거), 주관식 기호 입력판, 채점기 부등호·단위 보강 |
| aac824e | 12/03 | 얇은 단원 규칙(단원 합계 10개 이상이면 카드 표시), AI Hub B(그림) 문항 912개, 난이도 화면 문항 수 표시, 해설 글꼴 통일 |
| 94e883a | 12/03 | 기호 입력판 6행 5열 |
| e6aa06a | 12/03 | 태권도 띠(오늘의 띠·단원 띠)·학급 멘토 연결 (`app/belts.py`, `db/007_mentoring.sql`) |
| 68acc2a | 12/04 | 학생 반복 오답 다시 풀기 (`/me/stuck`, `/me/stuck/question`, `/me/stuck/retry`) |
| ba036bd | 12/07 | 고른 난이도와 첫 문제 난이도 일치, 빈 난이도 카드 숨김, 자연어 시작 UI·`app/intent.py` 추가 |
| 5a64967 | 12/07 | 문서·멘토 안내물·AGENTS.md 추가 |
| 08f3fc2 | 12/07 | 배포 제외 목록에 ico 추가 |

## 4. 주요 Python 파일의 역할

| 파일 | 역할 |
|---|---|
| `app/server.py` | Starlette 서버. 로그인(`/login`, `/auth/callback`, `/logout`), 보호 경로 Guard(`/app`, `/me`, `/teacher`, `/admin`), 대시보드 라우트 등록, Gradio 를 `/app` 에 마운트 |
| `app/main.py` | Gradio 풀이 화면: 영역·단원·난이도 카드, 문제·채점·해설, 기호 입력판, 멘토 안내, 자연어 시작(`natural_start`) |
| `app/engine.py` | 결정형 엔진: `grade`·`normalize_answer`·`to_latex`, `Pool`(단원·난이도 묶음, `usable_levels`), 세션 사다리·재도전·종료 규칙 |
| `app/tutor.py` | 엔진을 화면용으로 감싼 `Tutor`, 문제·결과·요약 Markdown 만들기 |
| `app/data_source.py` | 문항 불러오기(local 적재 파일 또는 Supabase), 학생 공개 필터(`published`+`cleared`), 단원·영역 목록 |
| `app/store.py` | Supabase REST(service key, 서버 전용): `answer_log` 기록·조회, 명단·학급, 상담 메모, 멘토 표. 달력·연속일·반복 오답 순수 집계 |
| `app/belts.py` | 오늘의 띠·단원 띠·단(멘토 횟수)·학급 멘토 표 계산 (순수 함수) |
| `app/dashboards.py` | `/me`, `/me/stuck*`, `/me/mentor`, `/teacher*`, `/admin*` HTML 화면 |
| `app/intent.py` | 자연어 요청 → 난이도 표현·단원 순위·문항 단어 일치 순위 (외부 API 없음) |
| `app/images.py` | 문제·해설 그림 불러오기 (`FIGURE_BASE_URL` 또는 로컬 `data/ebsi/figures`, `data/aihub_normalized/figures`) |
| `app/auth.py` | 구글 OAuth(PKCE)·세션 쿠키 서명·허용 명단 확인 |
| `scripts/06_load_supabase.py` | 적재 파일 → `questions` 표 (기본 새 문항만 추가, `--refresh`/`--with-solution` 로 갱신) |
| `scripts/07_retire_missing.py` | 파일에 없는 AI Hub 문항을 `retired` 로. **A·B 두 파일을 쉼표로 함께 줄 것** |
| `scripts/21_aihub_fix.py` | AI Hub A 세트 보정 규칙 R1~R6 + 손 보정 → `aihub_A_fixed.jsonl` |
| `scripts/22_aihub_b_figures.py` | AI Hub B(그림 문항) 선택·보정·그림 자르기 → `aihub_B_sel.jsonl` + `figures/` |
| `scripts/deploy_hf.ps1` | 커밋된 main 을 그림 파일 없이 HF Space(`space` 원격)에 강제 배포 |

## 5. 최근 수정한 파일

### 12/09 — 초등 3~6학년 추가 (커밋 전, DB 반영은 사용자)

- 결과: AI Hub 초등 8,052문항 → **3,381문항**(글자 A 1,571 + 그림 B 1,810, 그림 1,985장). 영역 4개(초등 3~6학년), 단원 48개 E01~E48 '이름 (n학기)'. 47개 단원 카드 표시(E10 분수(2학기)는 6문항이라 숨김). 난이도 대부분 하.
- 검증: 샘플 140문항 직접 풀이(1차 80 → 결함 ~10% → 점검 S5~S9 추가, 2차 40 → 해설 계산 오류 1 → S9 등식 검산, 3차 20 → 결함 0). 전 문항 정답 자기 채점 통과, 숫자+단위 정답은 숫자만 써도 정답.
- **A** `scripts/23_elementary_units.py`: docs/초등_단원목록_2022.md → YAML 초등 구역 + `configs/elementary_unit_map.csv`((학년, 학기, 2022 성취기준) → 단원, 109줄, medium 4)
- **A** `configs/elementary_unit_map.csv`, `tests/test_elementary.py`(36개)
- **M** `configs/curriculum_units.yaml`: 영역 e3~e6, 단원 E01~E48 (자동 생성 구역)
- **M** `scripts/04_normalize_aihub.py`: 초등 학년 코드, `.zip.part0`, `--school`, `--elem-map`, 단원 id 정규식 E
- **M** `scripts/21_aihub_fix.py`: `--src/--out/--ov`, `--strict`(초등): S1 해설 없음, S2 $ 짝, S3 정답이 해설에 없음, S4 보기 찌꺼기, S5 깨진 글자, S6 연산자로 끝난 지문, S7 지문 수가 해설에 없음/자료 없음, S8 여러 줄 정답, S9 해설 등식 검산(`eval_latex`·`wrong_equality`), R6b 원본 번호, R7 정답 정리(끝 쉼표·기호 정답·숫자만). 중·고등(기본 실행) 결과는 바이트 단위로 동일 확인.
- **M** `scripts/22_aihub_b_figures.py`: 같은 인자 + `--units all`, `--strict`(보기 없는 객관식 살림 + S1~S9). 중·고등 결과 동일 확인.
- **M** `scripts/07_retire_missing.py`: `retire_targets` — **주어진 파일의 학년만 퇴역 대상**(A·B 만 줘도 초등은 안전)
- **M** `scripts/gen_seed_units.py` → `db/002_seed_units.sql` 재생성(units_level_check 에 elementary, 단원 125개), `db/001_schema.sql` 제약
- **M** `app/data_source.py`(DEFAULT_LOCAL 에 초등 2파일), `app/main.py`(영역 아이콘), `tests/test_area_names.py`
- 데이터(git 제외): `data/aihub_elementary/`(aihub_A/B/C, elementary_A_fixed, elementary_B_sel, 제외 목록), `data/aihub_normalized/figures/e3~e6_*.png`
- 재생성 순서: `23_elementary_units.py --count` → `04 --root <AIHub 1.데이터> --school 초등학교 --out data/aihub_elementary` → `21 --strict --src …/aihub_A.jsonl --out …/elementary_A_fixed.jsonl --ov …/review/elementary_overrides.jsonl` → `22 --strict --units all --src …/aihub_B.jsonl --out …/elementary_B_sel.jsonl --ov …/review/elementary_b_overrides.jsonl`

### 12/09 오후 — 초등 신고 1건 처리 (E01 '지문 앞 숫자 8')

- 원인: 원본 소문항 번호가 지문 수식 앞에 남음. 같은 결함 4문항 + 대분수처럼 보이는 1문항 함께 고침 (지문만 5개 변경, 문항 수 그대로)
  - S3_초등_3_012048 '8 $678-353$', 012071 '8 $35÷5$', 012075 '12 $24÷4$', 012044 '$8342+146$'(정답 488 과 어긋나 오답 처리되던 것)
  - S3_초등_5_004911 '7 $\frac{2}{3}$' -> '$7$, $\frac{2}{3}$'
- **M** `scripts/21_aihub_fix.py` `rule_leftover_number`(R1b, --strict), `scripts/22_aihub_b_figures.py` 같은 규칙 / **A** `tools/review/elementary_ov1.py`(초등 손 보정) / `tests/test_elementary.py` 3개 추가 (전체 320 통과, 중·고등 결과 동일)
- DB 반영(사용자): `06 --file data\aihub_elementary\elementary_A_fixed.jsonl --refresh --with-solution` -> /admin/reports 에서 수정 완료 + 다시 공개 (앱 재시작 필요)

### 12/08 — 문항 오류 신고 11건 처리 (커밋 전)

- 판정: `data/review/report_triage_20261208.md` (신고 CSV `data/review/question_reports.csv`)
  - 원문자 정답(② 음의 상관관계) 2건: 로컬 `aihub_A_fixed.jsonl` 은 이미 수정됨 → DB 미반영이 원인
  - 산점도 그림 없음 8건: 로컬 그림은 모두 있음 → DB·Storage·`FIGURE_BASE_URL` 쪽 확인 필요(사용자)
  - M16 보기 줄 바꿈 1건: 화면 단계에서 처리(아래)
- **U** `app/tutor.py`: `break_bogi()` 추가, `break_sentences()` 가 호출 → 보기 `ㄱ. ㄴ. ㄷ.` 을 항목마다 줄 바꿈(학생 풀이·해설·교사/관리자 `md_html` 모두). `|보기|` 머리말은 `보기` 로. 수식 안·`① ㄱ, ㄴ` 은 그대로. 실제 데이터 기준 지문 156개·해설 123개에 적용.
- **U** `tests/test_tutor.py`: `BogiBreakTest` 4개
- **U** `app/images.py`: 그림 실패(None)를 캐시에 기억하던 문제 수정 → 실패는 다음 요청 때 다시 시도, 성공만 기억. 요청에 User-Agent 붙임, 실패 시 HF Logs 에 `[그림 실패] 경로: 오류` 출력.
  - 원인 확인: 신고 8건 qid 를 SQL 로 확인 → B 013133·013134·013135·013138·013156, EBSi h1 2021_03_q12·2023_03_q05·2026_03_q10. DB 의 그림 경로·`SUPABASE_EBSI_COLUMNS=on`·Storage 공개 주소 모두 정상이었음.
- **A** `tests/test_images.py`: 5개 (실패 미캐시, 성공 캐시·User-Agent, 잘못된 경로, 주소 공백 제거, 실패 이유 로그)
- **U** `app/images.py` (2차): 배포 후에도 HF Logs 에 `[그림 실패] aihub/b/m3_013134_1.png: HTTPError 400` → `FIGURE_BASE_URL` 앞뒤 공백·줄바꿈 제거, 실패 로그에 Storage 응답 본문·요청 주소 추가. (Supabase Storage 는 파일·버킷이 없을 때 400 을 돌려줌 → 주소가 다르면 로그로 바로 보임)
- **U** `app/engine.py` `Pool.usable_levels`: 단원 카드 기준(min_pool 10)에 **오류 신고로 숨긴 문항도 셈**(사용자 결정 12-08). 난이도는 숨기지 않은 문항이 있어야 씀. 원인: M33(11개)에서 신고로 2개가 숨겨져 9개 → 학생 화면에서 단원 카드가 사라짐. `tests/test_engine.py` 2개 추가.
- **A** `tools/review/aihub_ov_batch25.py`: A `014560`(보기 ㄹ 에 빠진 `=0`), `014357`(보기 ⑤ ㄹ 중복·옛한글 자모), `014384`(옛한글 자모) → `aihub_A_fixed.jsonl` 재생성 (5555행 유지, 3문항만 변경)
- **A** `tools/review/aihub_b_ov2.py`: B `013156`(학생 12중 명), `013138`(야원→야윈) → `aihub_B_sel.jsonl` 재생성 (912행 유지, 2문항만 변경). `aihub_b_ov1.py` 다음에 실행.

### 12/07

- `app/main.py`, `app/intent.py`, `app/engine.py`, `tests/test_main_levels.py`, `tests/test_engine.py` (ba036bd): 난이도 일치·빈 카드 숨김·자연어 시작 UI
- 문서·안내물 (5a64967), `scripts/deploy_hf.ps1` (08f3fc2)
- 작업 폴더는 2026-12-07 확인 시 커밋되지 않은 변경 없음.

## 6. 현재 정상 작동하는 기능 (확인 범위)

- 자체 테스트: `python -m unittest discover -s tests` → **320개 통과** (2026-12-09). 테스트는 FakeStore 등 가짜 저장소를 쓰며 운영 DB 검증은 아님.
- HF Space 배포본: `space/main` = `79c4b93 deploy 2026-12-07 11:11` (12/07 커밋까지 반영된 것으로 보임). 운영 화면의 기능별 동작은 미확인.

## 7. 해결되지 않은 문제

1. ~~자연어로 시작하기 입력상자가 입력되지 않음~~ → **해결됨** (커밋 c0d931b·53044ed: `intent_query` 에 `interactive=True`, `intent_query.submit(natural_start, …)` 연결, '찾아서 시작'은 입력칸 안 버튼). 12-09 코드로 확인.
2. `d:\math2026113-_pdf\PROJECT_STATUS.md]` (상위 폴더, 파일 이름 끝에 `]`) — 이전 요청 문구가 저장된 잘못된 파일로 보임. 지우지 않았음(사용자 확인 필요).
3. **운영 DB·배포가 로컬 보정본보다 뒤처짐** (12/08 신고로 드러남): 신고된 정답이 원본 `aihub_A.jsonl` 값이고, 산점도 그림이 화면에 안 나옴. 배포된 `/admin/reports.csv` 에 `source_ref` 열이 없어 앱도 예전 버전으로 보임. 확인 SQL·순서는 `data/review/report_triage_20261208.md`.
4. 운영 확인이 필요한 항목(미확인): Storage `figures/aihub/b/` 그림 950장 업로드 여부, `db/007_mentoring.sql` 실행 여부(12/04 Codex 기록상 RLS 확인됨), A 세트 23차 보정분 `06 --refresh --with-solution` 반영 여부.

## 8. 앞으로 할 일·계획

- **초등 3~6학년 추가** (12-09 시작): 원본 `D:\AIHub_Data\download\…\TS_/TL_/VS_/VL_01~04`. 라벨에 학년·학기·2022 성취기준 코드가 있어 `standard_unit_map.csv` 방식으로 단원 연결. 손볼 곳: `04` 의 `PATTERNS`(zip.part0)·`GRADE_CODE`·단원 id 정규식, `curriculum_units.yaml`, `standard_unit_map.csv`, `gen_seed_units.py` 의 `EXPECTED`, `data_source.DEFAULT_LOCAL`.
- **위키독스 전자책** "선생님이 만드는 수학 AI 튜터": 저장소 `D:\math20261127_wikidocs` (표지·TOC 14장·뼈대 68쪽 12-09 생성). 페이지마다 핵심 소스코드+설명 필수.
- 자연어 의미 검색(임베딩): `docs/008_자연어_의미검색_설계서.md` (설계만 있음).
- 교과 확장: `docs/006_교과AI튜터_확장_설계와_절차.md`.
- EBSi 확률과 통계 외 과목 확장, AI Hub B 세트 나머지 단원은 필요 시 `22` 의 `--units` 로.

## 9. Hugging Face 배포·실행 설정

- 원격: `origin` = GitHub `seongui2030/math20261127`, `space` = HF Space `lilyjeongwon/math-tutor`. **git push 만으로는 앱이 바뀌지 않음.**
- 배포: 커밋 후 `powershell -ExecutionPolicy Bypass -File scripts\deploy_hf.ps1` (미커밋 변경이 있으면 중단). 빌드는 Space → Logs 에서 `Uvicorn running on http://0.0.0.0:7860` 확인.
- Dockerfile 기본 환경: `HOST=0.0.0.0 PORT=7860 TUTOR_AUTH=on DATA_SOURCE=supabase`, 실행 `python -m app.server`.
- Space 변수 이름(값은 Space 설정에만 있음, 여기 기록하지 않음):
  Secret `SUPABASE_SERVICE_KEY`, `APP_SECRET` / Variable `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `BASE_URL`, `STUDENT_POOL`, `FIGURE_BASE_URL`.
  그 밖에 코드가 읽는 이름: `SUPABASE_EBSI_COLUMNS`, `CONCURRENCY`, `LOCAL_QUESTIONS`, `TEACHER_PASSWORD`(개발용), `HOST`, `PORT`.
- DB 변경·Storage 업로드·git push 는 **사용자가 직접**(작업 원칙). 로컬 개발 실행: `python -m app.main` (로그인 없는 교사 시험 모드).
- DB 반영 순서 예: `python scripts\06_load_supabase.py --file <적재 파일> --dry-run` 확인 → `--dry-run` 빼고 실행 → Space Restart.

## 10. 다음 작업에서 가장 먼저 할 일

0. **12/08 신고 처리 마무리 상태** (12-08 저녁 기준)
   - 끝남: 06 적재, 07 미리보기(퇴역 0), 단원 카드 규칙 배포, 숨김 2개(013134·013156) 다시 공개 → M33 카드 하 6·중 4·상 1 복구.
   - 확인 필요: `app/images.py` 2차(주소 공백 제거·실패 이유 로그) 배포 여부와 HF 에서 산점도 그림 표시. 안 보이면 Logs `[그림 실패]` 줄(요청 주소·Storage 응답 포함) 확인. HF 변수 `FIGURE_BASE_URL` 은 `…/storage/v1/object/public/figures` 형태여야 함.
   - 사용자: `/admin/reports` 에서 11건 상태를 수정 완료로(그림 신고는 그림 표시 확인 뒤).
   - 신고 목록 '끝난 신고 숨김'은 사용자가 보류(12-09, 필요할 때 다시 요청).
1. **초등 3~6학년 DB 반영 (사용자)** — Claude 쪽 완료(12-09). ① SQL Editor 에서 `db/002_seed_units.sql` 실행(제약 변경+단원 125) ② Storage figures 버킷 `aihub/b/` 에 `data/aihub_normalized/figures/e3~e6_*.png` 업로드 ③ 06 으로 `data/aihub_elementary/elementary_A_fixed.jsonl`, `elementary_B_sel.jsonl` 적재(--dry-run 먼저) ④ 커밋·deploy_hf.ps1·Space 재시작 ⑤ 학생 계정으로 초등 영역 확인. 이후 07 은 초등 파일도 함께 주거나(정리할 때), A·B 만 줘도 초등은 건드리지 않음.
2. 위키독스 책 본문 작성(초등 추가 작업 기록을 07장에).
3. 7-4 의 운영 확인 항목 점검.
