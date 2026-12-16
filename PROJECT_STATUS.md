# PROJECT_STATUS — 수학 AI 튜터 (math20261127)

작성: 2026-12-07 (KST) · 갱신: 2026-12-14 (EBSi h3 DB 적재 확인, stale 해설 9문항 재대조, 1권 14·14-1~14-4, 학교 공인 IP 확인) · 이전 갱신 2026-12-11 오후 (점심 카드 614f03e·나이스 학사일정 862270e 커밋·배포(space 09:15) / 일부 학년 시험=시험 eaac015 커밋·배포(space 10:58), 482개 통과 / 연간 일정 평가 과제·평가 문서 4종·1권 15-8·2권 10-9, teacher 폴더 비공개 / 1권 15-9·2권 10-10 데이터 부록(JSON·JSONL·관계형 DB·Storage)) · 코드·git 기록을 직접 확인해 작성. 확인하지 못한 것은 "미확인"으로 표시.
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

### 12/16 — 판매용 A4 표지: `make_cover.py --a4` (앱 코드 변경 없음, 사용자 B안 승인, 테스트 먼저, 커밋 전)
- 결정: 판매 표지에 QR 넣음, 희망 가격 1권 12,000원·2권 10,000원(위키독스 전자책 6,500~14,000원 조사, 저자 몫 80%; 수수료·세금·정산은 판매 메일로 문의).
- 전자책 v2(1권·2권) 받아 확인: 고친 곳 반영, 자동 검사 통과, 고친 그림 21쪽 눈 확인. 순서 배움: push(웹훅 자동 동기화) → [전자책 검증] → [전자책 개정 신청] 1번 → 개정 완료 메일 → 재발송 화면에서 v2 확인 → 재발송.
- **M** 1·2권 `tools/make_cover.py`(같은 파일): `ScaledDraw`(그리는 좌표·굵기·글자 크기 × 배율, 상자는 922x1200 단위로 돌려줌), `make(book, boxes, scale, size)`·`add_extras(..., scale)`·`paper(size, s)`·`make_qr(url, min_px)`, `--a4`(2480x3508, 위아래는 바탕), 매번 같은 볼펜 떨림(`rnd.seed`), 큰 그림의 입체 그림자 촘촘히. 옵션 없으면 예전과 같음.
- 테스트 먼저: **M** `tests/test_make_cover.py` + A4 5개(크기, 배치가 기본과 3px 안, 제목이 실제로 그려짐, 동물·QR 이 글자 안 가림·작게 줄여도 QR 읽힘, `--a4` 명령) — 빨강 확인 뒤 초록. 1권 `Ran 35 OK`, 2권 `Ran 30 OK`(qrcode·zxing-cpp 있는 파이썬), 두 저장소 check_publish "올려도 됨".
- 결과(저장소 밖): `D:\ebook\cover\book1-a4.png`·`book2-a4.png`, QR 다시 읽기 같음.

### 12/16 — 전자책 v1 초본 검토 → 1·2권 원고 수정 (앱 코드 변경 없음, 사용자 승인 "제안대로", 1권 5639b5f·2권 7b36e39)
- v1 PDF(1권 834쪽·2권 477쪽) 전 쪽 자동 검사: 본문에 남은 마크다운·수식 기호·깨진 글자 0, 08-2 정규식 줄 정상. 눈 검사는 일부 쪽만.
- 찾은 것: 코드 상자 속 ┌─┐ 그림에서 한글 폭(코드 글자 약 1.53칸)이 달라 오른쪽 테두리·세로선 어긋남, 81칸 넘으면 ↪ 줄바꿈 / 코드 글꼴에 ①~⑩·★·⏭·∛·∠ 없음(빈 네모) / 본문 글꼴에 Ⅰ·Ⅱ·🖼·🗑 없음.
- **M** 1권 28쪽: 상자 그림을 테두리 없는 흐름·목록으로(01-introduction 두 그림, 02-architecture, 05-4, 07, 09-5, 10, 12, 12-3, 13-1, 14, 15-7, 15-9 두 그림, 16, 16-8), 설명·단계용 코드 상자의 ①~⑩ → (1)~(10)(04, 04-3, 06-3, 08-1, 15-7, 15-8, 16-5, 16-6), 01-4 ★ → (중요), 본문 Ⅰ·Ⅱ → I·II(06·06-1·06-2·11-3·14-6), 13-1 🖼 → [그림], 13-2 🗑 → [휴지통], 01-introduction 규모 표 "2026년 12월 10일 기준".
- **M** 2권 15쪽: 01-start 두 그림, 02-5, 04, 05, 05-3, 06, 07, 08, 08-3, 09-3, 10-7, 10-8, 10-10 두 그림, 07-2·08-5 명령 주석 (1)~, 09-3 🗑 → [휴지통].
- 그대로 둔 것: 실제 코드·JSON·실행 출력·정규식 속 ①·℃·∛ 등(코드와 같아야 함 → 위키독스에 코드 대체 글꼴 문의), .gitignore 발췌의 긴 주석.
- 두 저장소 check_publish "올려도 됨"(1권 경고 1: 10-3 예시 메일, 전부터), 테스트 OK. 진행표 `D:\ebook\status.md`.

### 12/16 — 전자책 판매 준비: `/ebook-release` 스킬 (앱 코드 변경 없음, ec5e8c1 커밋)
- 위키독스 메일: 1·2권 전자책 출판 가능, 초본 v1(1권 12-15 21:29·2권 21:43) 발송. "전자책 개정 → 재발송(3회까지) → PDF 확인" 을 반복해 완성 → 메일로 알리면 가격·ISBN 정하고 판매. 표지는 A4 PDF·JPG·PNG.
- **A** 1·2권 `.claude/skills/ebook-release/SKILL.md`(같은 내용): 상황 보기(`D:\ebook\status.md`) → 사용자가 7-Zip 으로 풀기 → pypdf·pdfplumber 글자 검사 → Read 로 모든 쪽 보기 → 고칠 곳 목록(책에서 고침/변환 한계/그대로 둠) → /book-publish 로 올리기 → 사용자 동기화·개정·재발송 → A4 표지(make_cover 수정은 승인·테스트 먼저) → 판매 요청 메일 초안. 비밀번호는 어디에도 적지 않음, 초본 PDF 는 저장소 밖. 두 저장소 check_publish "올려도 됨".
- **A** `D:\ebook\status.md`(저장소 밖 진행표). 사용자 12-16 재발송 요청, PDF 도착 대기.

### 12/15 밤 — 1권 `/book-slides` 스킬 + 생성기 상대 경로 (앱 코드 변경 없음, 사용자 승인, 테스트 먼저, 커밋 전)
- 사용자 승인("그래줄래"): 에이전트 대신 스킬. **A** 1권 `.claude/skills/book-slides/SKILL.md` (숫자는 pages 에서만 → 만들기 → validate·비밀 값 검사 → PowerPoint 렌더로 모든 장 확인 → slides/ 에 두기 → 사용자 커밋).
- **M** `slides/src/common.js`: `D:\` 절대 경로 → 파일 자리 기준(`BOOK1`, 옆 폴더 2권 또는 `BOOK2_DIR`), `loadApplyTheme()`(PPTX_SKILL·NODE_PATH 없으면 한글 안내), `outPath()`(+`SLIDES_OUT` 시험 폴더). **M** deck1·deck2 가 각 책 slides/ 에 바로 씀. **A** `package.json`(pptxgenjs 4.0.1)·`render.ps1`(PowerPoint COM → PNG, UTF-8 BOM)·`sheet.py`(네 장씩 묶기). **M** `.gitignore`(node_modules·package-lock·`~$*`).
- 테스트 먼저: **A** `tests/test_slides_src.py` 5개 — 빨강(절대 경로) 확인 뒤 고쳐 초록. 1권 전체 `Ran 30 tests OK`, check_publish "올려도 됨"(경고 1: 10-3 예시 메일, 전부터 있던 것).
- 다시 만든 두 PPT 의 글자(slide_text)가 처음 만든 것과 같음, validate 통과.

### 12/15 밤 — 1·2권 교사 연수 PowerPoint (앱 코드 변경 없음, 커밋 전)
- 사용자 요청: "powerpoint 파일 직접, 교사연수, 책마다 따로". Gamma 대신 pptxgenjs 로 직접 만들고 PowerPoint 로 그림을 뽑아 모든 장을 눈으로 확인, validate 통과.
- **A** 1권 `slides/math-biseo-book1-workshop.pptx` (25장: 여는 말 / 데이터 03~07 / 앱 08~12 / 운영과 확장 13~16 / 맺음), **A** `slides/src/common.js`·`deck1.js`·`deck2.js` (생성기, 그림 경로는 D:\ 절대 경로).
- **A** 2권 `slides/math-biseo-book2-workshop.pptx` (26장: 10-1 의 3시간 과정 순서, 체험·멘토·담임·통계·데이터·배포·운영·부록).
- 숫자는 책 본문에서 다시 확인(491, SQL 001~011, +7.9%p·p 0.032·d 0.33, A 114·B 20·C 26 등). 장마다 발표자 노트에 책 쪽 번호. 15-9 QR(Space 주소)은 넣지 않음, 아이디·IP 없음 확인.
- 1권 01-introduction·11-3 의 테스트 수 536 → 537 (옛 숫자 고침).
- 남은 것: 1·2권 커밋·push 는 사용자. `slides/` 를 저장소에 올릴지(용량 약 2MB씩)는 사용자 결정.

### 12/15 — 1·2권 압축파일 100% 시험 시작 (앱 코드 변경 없음, 커밋 전)
- 확인: q05·q14 그림 보기 수정(`09da2d4`)은 12-14 22:20 배포본(`space/main` 842781c)과 `app/` 이 같음 → 커밋·push·배포 끝. 남은 것은 앱 화면 확인.
- 시험 방법: 두 압축파일을 스크래치패드에 풀고, 책 `pages/*.md` 의 powershell·bash 코드 영역을 점검표로 뽑음(2권 103개 중 외부 쓰기 12, 1권 160개 중 18). 2권 01장(압축 풀기→새 가상환경→설치→테스트→체험 모드→git init·커밋·check-ignore)을 책 그대로 실행.
- **해결 1 — 새 가상환경에서 `pip install -r requirements.txt` 실패**: Python 3.12.1 의 pip 23.2.1 이 한국어 Windows 에서 `requirements.txt` 첫 줄 한글 주석을 cp949 로 읽어 `UnicodeDecodeError` → 아무것도 설치 안 됨 → 테스트 `Ran 152 … FAILED (failures=1, errors=20)`. pip 26.3.1 은 정상. 그동안 OK 였던 것은 패키지가 이미 깔린 시스템 Python 으로 돌렸기 때문. 고침(문서): 설치 줄 앞에 `python -m pip install --upgrade pip` — **M** `practice/README.md`(2곳, 옛 숫자 376→473→489), **M** `scripts/make_book1_zip.py` README, 2권 01-2·01-3(오류 메시지·까닭 설명 추가)·01-4·02-1·10-3 표, 1권 01-2(2곳)·15-6 표. `requirements.txt` 자체는 그대로(HF Docker 는 UTF-8 이라 영향 없음).
- **해결 2 — 2권 압축을 다시 만들면 테스트 ERROR 2**: 12-14 밤 커밋의 1권 16장 전용 `tests/test_ops_state.py`·`tests/test_ebsi_add_check.py` 가 2권 압축에 들어가는데 그 모듈(`tools/review/`)은 없음. **U** 테스트 `test_book1_only_files_go_to_book1_not_practice` 먼저(실패 확인) → **M** `scripts/make_practice_zip.py`(`BOOK1_ONLY`·`BOOK1_ONLY_PREFIX`: 위 테스트 2개와 `.claude/skills/ops/`·`ebsi-add/` 는 2권에서 뺌) → **M** `scripts/make_book1_zip.py`(1권엔 넣음).
- 결과: 2권 `math-ai-tutor-2022.zip` 170개·풀어서 **489 OK**·첫 커밋 112파일, 1권 `math-ai-tutor-book1.zip` 182개·**532 OK**, 저장소 **548 OK**. 2권 책 숫자 473→489·168/110→170/112, 1권 11-3 의 2권 숫자 424→489. 두 책 check_ebook 문제 없음.
- 발견(앱 코드, 미수정·결정 대기): `demo.ps1 -Port 7895` 로 띄워도 시작 안내가 `http://localhost:7860/login` 으로 나옴(서버는 7895 에서 정상).
- 2권 02장 끝: 새 폴더에서 489 OK, 체험 서버로 학생·담임·관리자 화면과 학생의 /admin 403, 명단 밖 계정 403, 운영 변수가 있으면 "[중단] …" 으로 멈춤 확인. 실제 출력·포트 안내 설명을 2권 02-1·02-5 에 추가.
- 2권 03장 끝(앱 코드 변경 없음): 코드 발췌 13개가 압축 파일과 같음(책은 코드 안 이모지를 `\U…` 로, `unit_belts`·`dan` 사이 `next_step` 생략). `dan` 한 줄 → `[1, 1, 2, 2, 3, 4, 4]`. 가상 학교: 1반 정수와 유리수 신청 멘토 류지율(4단)·안결주(1단), 류지율 가르친 49회(+1=50), 박아예 좌표평면 검은띠·미신청, 기본 도형 멘토 류지율뿐, 3반 꺼짐 — 책과 같음. 체험 서버 담임 화면에서 끄기·켜기 303, 남의 반 403, 다른 사이트 Origin 403.
- **해결 3 — 03장 책과 실제 화면이 달라 보이던 것**: 새 가상 학교에서 신찬솔은 정수와 유리수 반복 오답 1개(EX_중등_1_000015 = $(-1.6)+1.4$, 원래 11-27 세 번 오답)가 처음부터 있어 담임 표 맨 앞에 "신찬솔(1)". 원인 분석: 이 단원 '상' 문제는 2개뿐이고 다음 문제는 예전에 푼 문제끼리 무작위라, 02-2 4번째 문제로 이 문제가 나와 맞히면(필자 캡처 12-09) 해결됨 = 반반. 03-3 ② 는 한 세션에 상 문제 2개를 다 내므로 반드시 해결 → 03-4 원래 글·그림이 맞음(처음엔 (2)로 는다고 잘못 고쳤다가 되돌림). 고침(문서만): 2권 03-2 에 "다음 단계에 '반복 오답 해결하기'가 붙을 수도 있는 까닭" 단락·검은띠 조건 한 줄·`dan` 결과, 03-4 에 "03-3 전엔 맨 앞에 신찬솔(1)이 보일 수 있고 ② 뒤 해결" 설명. 그림 02-s-me·03-teacher-mentors 는 책 흐름 그대로의 화면이라 다시 찍지 않음.
- 2권 04장 끝(앱 코드 변경 없음): 발췌 6개 일치. 체험 서버(HTML 화면)로 전 과정 실행 — 이솔서 🔁 목록 13문항·그림과 같음, 정답 제출 "맞혔어요!…🥳" 13→12, 오답 "⬆ 방금 +1"(4→5번), 남의 문항 stuck_bad, 담임 학급 표 4→4, 상담 메모 저장·📌 오늘까지 다시 만날 학생에 추가, 내일 날짜는 안 뜸, 다른 반 학생·다른 사이트 403.
- **해결 4 — 체험 숫자가 켠 요일마다 다름**: 가상 기록 마지막 날을 '이번 주 월요일'로 옮기므로(`demo.shift_dates`) 1반 숫자 카드가 월 16/25·16·미접속 5·반복 16, 화 0·0·5·15, 수 0·0·7·15(책 캡처), 목 …9·13, 금 …25·11. 고침(문서): 2권 04-1 요일별 표·설명, 02-3 "지난주까지"→"이번 주 월요일까지"·월요일 예외·반복 오답 15→14 까닭. 04-2 "정수와 유리수에만 13문항" → "네 단원 13문항, 정수와 유리수 3".
- 발견(앱·데이터, 미수정·결정 대기): ① 월요일에 체험 모드를 켜면 가상 기록이 '오늘'에 들어가 "오늘" 숫자가 처음부터 채워짐(연수를 월요일에 하면 혼동) → `shift_dates` 가 마지막 기록을 오늘 이전 평일로 옮기게 바꿀지. ② 이솔서 반복 오답 목록에 EX_중등_1_000005(문항 난이도 상)가 "중"으로 나옴(가상 기록의 level 값), 다시 풀기 화면은 "난이도 상".
- 2권 05장 끝(앱 코드 변경 없음): 발췌는 책이 덧붙인 설명 주석 말고 같음. 05-4 `try_stats.py` 를 책에서 그대로 뽑아 실행 → 89·86·+6.8·-1.1·p 0.032·d 0.33, k=5(p 0.216)·trigger=3(82, +11.8, p 0.002)·k=20(+10.5/+0.8, p 0.002)·6명 예(0.2004, 2.0)·gains.csv 175행 모두 책과 같음. 엑셀 검산 값(0.0676·-0.0112·0.2603·0.2180·0.2404·d 0.33·웰치 p 0.031)도 같음. 담임으로 /admin/stats.csv 403, CSV 맨 앞 BOM·파일 이름 확인.
- **해결 5 — 05장 달별 숫자는 켠 주마다 다름(책은 "끝난 달은 같다"고 잘못 적음)**: `shift_dates` 가 7일 단위로 옮겨 달 경계에 걸리는 기록이 바뀜. 12-15 에 켜면 1반 9월 915·50%, ② 반 비교 +11.8%p·p 0.003(판단 문장 뒤집힘). 시험 스크립트에서만 today 를 12-10 으로 고정(`zt/pinned.py`, TestClient)하니 책 숫자(1196·0.5410, ② +7.1%p·p 0.098)가 그대로 나옴 → 원인 확정. ① 멘토링 효과는 언제나 같음. 고침(문서): 05 첫머리 설명·예, 05-5 ② 설명(기간 자르기에 따라 결론 뒤집힘), 05-2 CSV 예시·코드에 `앱사용일` 열(학사 일정 기능 뒤 코드가 `stats_data` 7개 반환·열 추가로 바뀜, 값은 12-10 고정 실행).
- 발견(앱, 결정 대기): 책과 같은 숫자를 다시 보려면 체험 날짜 고정(예: `DEMO_TODAY=2026-12-10`) 옵션이 있으면 좋음 — 위 월요일 문제와 함께 `app/demo.py`·`store.today_kst` 변경, 승인 필요.
- 2권 06장 끝(앱 코드 변경 없음): 새로 복사한 폴더(`zt/연수6`)에서 책 명령 17개를 순서대로 실행해 출력 비교(`zt/run06.py`). 06-1 예시 데이터(160문항·zip 32), 06-2 04 정제(A 114·B 20·C 26, 해설 없음 16), 06-3 21 기본·--strict(114→93)·초등 나누기(32→28, 82→82)·손 보정(82→81, 해설 없음 10), 06-4 22 그림(남김 16·뺌 4, 그림 16장), 06-5 sim_session M04·M17·A+B 합친 M17, make_demo_school(13507줄·385번), 효과 0.0(14308·507, ① p 0.745)·1.0(12940·326, ① p 0.001, ② p 0.035)·시드 3(① p 0.458) — 모두 책과 글자까지 같음. 42번째 줄 수정 위치도 맞음(실험 뒤 0.5 로 되돌림 확인).
- 고침(문서): 06-5 make_demo_school 출력에 둘째 줄 "체험 모드 실행: …" 추가·설명, 직접 해 보기 3 의 효과 1.0 학교 ② p = 0.150 은 12-10 에 켠 값이고 켠 날마다 달라짐(12-15 는 p = 0.010)으로 고침.
- 2권 07장 끝(앱 코드 변경 없음): 이 PC 의 실제 AI Hub 데이터(`D:\AIHub_Data`, 읽기만, 수정 시각 그대로)로 시험 폴더 `zt/연수6` 에서 실행. 07-1: aihubshell v0.6 스크립트 동작(curl -C -, tar, part 합치기, download.tar 정리)이 책 설명과 같음, 64개·869 MB, `.zip.part0` 복사 후 Expand-Archive 됨(풀 곳은 스크래치로 바꿈). 내려받기(-mode d)는 API 키·외부 요청이라 하지 않음. 07-2: 04(9157·A 4820·B 3819·C 518 보고서 전부)·21(4820→4752, 해설 없음 421)·22(1555/391, 그림 1572장) 글자까지 같음, 빈 해설 442=218+59+165, 고1 1071·A 854, 기본 단원에 M30 없음, `.gitignore:2:data/`. 07-3: unit_grade(M18·M28), coverage, 21 뒤 M22·M25 9, A+B 합 표, M33 7(안 열림)·sim, 중1 13단원 1774+753·그림 763, M04 sim(끝 줄까지), dry-run 두 번 — 모두 같음.
- 고침(문서): 07-3 6절 결과의 22 가운데 줄을 생략 표시 없이 뺐던 것에 `…` 줄 추가. (시험 결과물 87 MB 는 스크래치 `zt/연수6/data` 에만 있음, AI Hub 원문 포함이라 다른 곳에 옮기지 않음)
- 2권 08장 끝(배포): 외부 쓰기(Supabase 적재·Storage·HF push)는 실행하지 않고 대조만 함. 명단 --dry-run(틀린 행·정상), check_figs.py(가짜 Storage 760/763), 06 dry-run(1774·753, 한 번에 114/16), 서버 시작 검사 [중단] 3종, wrong_host 303, 로그인 거절 로그 2종, Dockerfile·deploy_hf.ps1 발췌, 커밋 안 한 변경 시 deploy 중단까지 책과 같음.
  - 고침: 08-1 SQL 줄 수 표 — 윈도 PowerShell 5.1 이 BOM 없는 UTF-8 을 CP949 로 읽어 007~010 이 1~2줄 적게 나옴 → 명령에 -Encoding utf8, 표를 실제 값(007 46·008 46·009 127·010 30)으로, 압축에 들어 있는 011(16줄) 줄·설명 추가, 002 점검 SQL 발췌에 빠진 고등 42 줄 보충. 001~010 → 001~011 (01-2·01-start·08-deploy·08-1·10-2·10-3·TOC).
- 2권 09장 끝(운영): 체험 서버에서 신고(학생 신고·중복·학생 2명 자동 숨김·관리자 숨김/문제 없음/다시 공개·CSV), report_lookup, 학년도 전환(파기 순서 막기·학교 이름 확인·zip 13개 파일·BOM·명단 미리보기), 학사 일정(미리보기·틀린 줄·거꾸로 날짜·겹친 날·CP949·저장·통계), 접속 제한(학생·교사 403, 관리자 화면, 교사 허락·취소, 127.0.0.1 허용, 틀린 값 → 모두 막힘, 시작 로그), 단위 시험 5종(16·10·24·23·25) 모두 책과 같음.
  - 고침: 09-2 — 06-3 의 손 보정 두 줄이 이미 있어 실제 결과는 114→113, ov_solution_md 2, 남은 13, 06 dry-run 113개(m1 47·mid 55) → 출력·설명·실습 2(113→112)·10-3 표 수정. 09-4 — 구분에 '표시만'(info, 011) 반영(오류 문구·표·kind_of 발췌 2줄 보충·store 설명), 겹친 날 예를 신정으로(성탄절은 방학 밖), 통계 9월·12월 '앱을 쓰는 날' 이 켠 날마다 다름(12-15: 10·9일) 설명, 나이스 불러오기 한 줄. 09-3 — 명단 미리보기 그림은 08-2 명단+2반 1명. 09-1 — 묶음 파일 날짜는 실행한 날.
  - 발견(앱 코드, 승인 대기): 체험 DB(app/demo.py)가 allowed_users 의 active 기본값(true)을 흉내 내지 않아, 학년도 전환 ④ 로 올린 전입생이 담임 화면에 안 나옴(09-3 실습 3 이 체험에서 안 됨). 운영 DB 는 정상.
- 앱 수정(사용자 승인, 테스트 먼저): app/demo.py — 체험 DB 가 새 allowed_users 행에 active=true 기본값을 넣음(merge 갱신은 보낸 열만). tests/test_demo.py 에 test_new_roster_row_is_active_like_db_default 추가 → 빨강 확인 → 고침 → 전체 549 OK. 체험 서버에서 전입생이 담임 화면에 '로그인 전'으로 나옴 확인. dist\math-ai-tutor-2022.zip 다시 만듦(170개 파일, 새로 풀어 설치·테스트 490 OK). 커밋은 아직(사용자).
- 2권 10장 끝(부록): 10-10 data-basics 4단계 출력·압축 다시 만들기, 10-8 급식 카드(빨강 16·초록 16·망가뜨리기 F 2·미리보기·3_practice 빨강 6/23·풀이 23 OK), 10-9 학사일정 과제(빨강 8·내 테스트 5 더해 13 → 교사 풀이 13 OK·show 17일·숨은 테스트 13 OK·앱 코드와 같은 결과), 10-7 층화 순열 검정(+6.1/+3.4, d 0.37, p 0.138/0.153), 10-3 명령 전부 실제 스크립트·옵션 존재, 10-6 숫자 일치.
  - 고침: 10-8 폴더 구조에 5_schedule_task, 3.11+ 의 ^^^^ 줄 안내. 10-7 가상 데이터 생성 코드(씨앗 7)를 책에 넣고 설명을 코드에 맞춤(등급 번호가 작을수록 더 오름). 10-6 신뢰구간 +0.8 → +0.7 ~ +15.0(Welch). 테스트 수 489 → 490: 2권 01-2·01-3·01-4·01-start·02-1·10-1·10-2·10-3·10-5·10-8, 1권 11-3 의 2권 안내 2곳.
- 1권 압축 다시 만듦: dist\math-ai-tutor-book1.zip (182개 파일, 검사 통과, test_book1_zip OK). 새로 풀어 설치·테스트 533 OK(532 → 533, test_demo 1개 추가), demo.py 고친 줄 들어 있음. 1권 본문 숫자(01-4 433 '12-10 기준', 01-introduction 433, 11-3 482·표의 test_demo (28))는 날짜 붙은 개발 기록이라 그대로 둠 → 1권 시험 때 사용자에게 물어 정함.
- 1권 압축파일 시험 01장(12-15): 실행·명령은 모두 일치 — 01-1 `python -m app.main`(키 없이 200), 01-2 버전 `6.32.0 1.14.0`, 01-3 비밀 검사 git grep 출력 없음·키 없이 서버 `[중단] 환경변수가 필요합니다: …`, 01-4 `git check-ignore` → `.gitignore:2:data/`, 01-5 환경변수 표(코드에서 읽는 곳 일치, MEAL_SCHOOL 은 NEIS_SCHOOL 대체값이라 표에 없음). 1권 12-1 에는 SQL 줄 수 표가 없어 인코딩 문제 해당 없음.
- 1권 01장에서 본문과 코드가 어긋난 곳(기록 내용이라 사용자 결정 대기): 01-1 create_app 발췌가 옛 코드(demo·NetworkGuard 없음), engine 설명문 발췌에 생략 표시 없이 빠진 줄, 01-2 "pdfplumber 를 함수 안에서" (13·14 는 맨 위에서 import), 01-intro 규모 표(앱 20·테스트 433 → 압축파일 22·533), 01-4 "지금 320개"(같은 쪽 433 과 모순)·db 절 "009 까지"·app 표에 demo·network·meal 등 없음, 압축파일 독자는 git 저장소가 아니어서 01-4 의 `git ls-files`·`git check-ignore` 가 그대로는 안 됨.
- 위 7가지 사용자 승인(12-15)으로 1권 고침: 01-1 create_app 발췌를 지금 코드로(demo 분기·NetworkGuard)+설명 5번 NetworkGuard 추가, engine 설명문 3번 규칙 두 줄 채움, 01-2 pdfplumber 문장 사실대로(13·14 는 맨 위 import → 설치 안 하면 ModuleNotFoundError, 실행 확인), 01-4 "320개" → "12-10 에 433개", db 절 011 까지, app 표에 새 파일 4줄, 압축파일 독자용 git init·git add . 안내(추적 100개·533 OK 확인), 01-introduction·11-3 에 "1권 압축파일 12-15 판 533개" 안내(날짜 붙은 기록 숫자는 그대로), 11-3 의 2권 489 → 490 남은 한 곳. 발췌 대조 OK, check_publish "올려도 됨".
- 1권 압축파일 시험 02장(12-15): --help 3개·grade True·test_engine 31 OK·load_questions(학교 저장소 local 12788 0 = 책, 압축 130 0), 흐름도 숫자(5674·5555·912 등)가 실제 파일 줄 수와 같음. 고침: 02-3 DEFAULT_LOCAL 발췌 → default_local() 함수(예시 데이터로 돌아가는 줄)+설명, main.py STORE 발췌에 체험 모드 줄+설명, 압축 출력 `local 130 0` 안내; 02-1 07 설명문 끝 두 줄 채움; 02-2 server 발췌에 NetworkGuard 자리 `...`. check_publish 올려도 됨.
- 1권 압축파일 시험 03장(12-15, 실제 AI Hub 원본 읽기만, 라벨 복사본은 scratchpad): 03-1 64개·869 MB, 03-2 라벨 32개·is_zipfile True·짝 확인, 03-3 peek --schema 출력이 가린 줄 빼고 같음·class_name 표·난이도·성취기준·좌표 같음, 03-4 중·고 16개로 돌리면 책 출력과 같음. 발췌 모두 일치.
- 발견(미수정, 승인 대기): `scripts/survey_aihub_labels_v3.py` 의 load_all_units 가 id 는 U·M 만, name 은 전부 세어 초등 단원(E01~E48, 9284be9) 추가 뒤 개수가 달라져 단원 목록을 버림 → `[알림] curriculum_units.yaml 를 읽지 못했습니다` + 고등 단원 재고가 42개·126칸·91·0개 23 대신 19·57·22·0. 초등 뺀 yaml 로는 책과 같음(원인 확인). 1권 zip 에만 들어 있는 도구.
- 사용자 승인(12-15)으로 survey 결함 고침(테스트 먼저): **N** `tests/test_survey_labels.py` 3개(빨강 2 확인) → **U** `scripts/survey_aihub_labels_v3.py` load_all_units 가 id·name 을 한 단원씩 짝지어 읽고 E 는 건너뜀(id 뒤 `# CHECK` 주석 5개도 허용) → 초록, 전체 552 OK. 실제 라벨 16개로 `단원 42개 x 3 = 126칸 중 … 91개, 0개 23개`(책과 같음). **U** `scripts/make_practice_zip.py` BOOK1_ONLY 에 새 테스트(2권은 490 그대로). 두 zip 다시 만듦: 2권 170파일 490 OK, 1권 183파일 536 OK·git 추적 101. 1권 본문 533→536(01-introduction·01-4·11-3), 테스트 파일 30→31, 추적 100→101.
- 1권 압축파일 시험 04장(12-15): 발췌 모두 일치. 실제 원본으로 맛보기 500(A 221·B 235·C 44)·--inspect·추론 정답 확인·--dump-tables 실행, 중·고 16개 전체 실행 보고서가 02-1·04-4 와 같고 aihub_A·B·C.jsonl 이 학교 저장소 파일과 바이트까지 같음. 04-2 표 변환 예시 3개·04-3 tidy/clean_box 표가 실제 함수 결과와 같음. 고침: 04-1 코드 상자 닫는 ``` 뒤에 본문이 붙어 있던 줄(화면 깨짐). 참고: 학교 저장소 coverage_after.csv 는 12-01 옛 파일(초등 0행 없음·합계 줄 있음), 새 실행과 단원 행은 같음. 04 장 첫 쪽 normalize_one 예시 JSON 은 입력이 책에 없어 재현 안 함.
- 1권 압축파일 시험 05장(12-15, 학교 저장소 data·손 보정 묶음을 scratchpad 복사본에 넣어 실행): aihub_ov_all 830줄·21 결과(5674 -> 5555, 해설 없음 0)·22 결과(남김 912/뺌 258)·잘라 낸 그림 923장이 저장소 파일과 바이트까지 같음. R1~R6 예시표·05-3 단원표·sim_session 출력 3개 글자까지 같음. 연습 묶음 90차 흐름(반영·`0곳` 멈춤·ov_all 로 되돌리기) 확인.
  - 고침: 05-1 R6 주석(`다음은`), 05-1 에 압축파일 독자(손 보정 묶음 없음) 출력 `5674 -> 5606행`·R6 88·해설 없음 719 안내, 05-4 반복문·05-1 직접 해 보기에 `[Console]::OutputEncoding = UTF8`(PYTHONIOENCODING=utf-8 창에서 파이썬 출력을 변수·파이프로 받으면 PS 5.1 이 cp949 로 읽어 한글 깨짐, 실제 재현·해결 확인), 03-2 "RAW 고정" → `--raw`·`--fig-dir` 인자 있음(04-1 참조 문장도).
- 1권 압축파일 시험 06장(12-15): 고칠 곳 없음. test_area_names 5 OK, 대응표 통계(105행·middle 64/high 41·high 100/medium 5·단원 54), gen_seed_units 출력·MD5 c4fac232… 같음, validate 오류 4가지 메시지 글자까지 같음, 영역별 단원 수·pilot 102·U05 선수, 신뢰도 낮음 단원별(M02 183·U02 45·U08 30·U06 18·U11 16=292)·대응표 중복 줄 모두 같음. SQL 발췌 2곳은 … 생략.
- 1권 압축파일 시험 07장(12-15, 실제 원본·저장소 data 복사본): 04 --school 초등학교(8052, A 2562·B 3449·C 2041, 신뢰도 낮음 108)·21 --strict(1571행)·22 --strict(1810/1639, 그림 1985장)·초등 손 보정 결과가 저장소 파일·그림과 바이트까지 같음. 06 dry-run 학년·난이도 분포, gen_seed·test_elementary 38 OK, 07-1 조사표(문항·유형·난이도·그림 비율·89종·109조합·4수01-04), 영역 버튼·학년별 단원 수, 07-4 검산기 예시 같음.
  - 고침: 07-5 옛 DEFAULT_LOCAL 발췌 → default_local 끝부분, 07-5 E10 남은 문항 6 → 5(하 3·중 2, 12-15 파일 기준), 07-1 조사 코드에 출력 줄과 실제 출력 추가(원래 출력 없음), 07-6 찾기 출력은 고치기 전 파일 기준이라는 안내.
  - 발견(→ 아래 줄에서 승인 뒤 고침): 1권 압축파일에 `docs/초등_단원목록_2022.md` 가 없어 `23_elementary_units.py --count` 가 FileNotFoundError. 파일을 넣으면 책 출력 3줄과 같고 YAML·대응표도 원래와 같음(교육과정 단원 목록이라 공개해도 됨).
- 사용자 승인(12-15)으로 docs 결함 고침(테스트 먼저): **U** `tests/test_book1_zip.py` 에 test_keeps_elementary_unit_list_doc_only(빨강 확인) → **U** `scripts/make_book1_zip.py` EXTRA_EXACT 에 `docs/초등_단원목록_2022.md`, README 의 docs 설명 문장 → 초록, 전체 553 OK·test_book1_zip·test_practice_zip OK. 1권 zip 다시 만듦: 184파일, 새로 풀어 536 OK, docs/ 2개, `23 --count` 책 3줄과 같음, YAML·대응표 해시 저장소와 같음.
- 1권 압축파일 시험 08장(12-15): test_engine 31 OK. 08-1 객관식·정규화 표 9줄·단위·분수·grade 10줄, 08-2 to_latex 13줄·_group 5줄·_latex_to_expr 9줄·_sym_equal 5줄·25가지 입력, 08-3 Pool 5줄·숨김 2개 뒤·_nearest_usable(start_moved·thin), 저장소 데이터 12788·열림 124·99·M33 등·E10, 08-4 세션 따라가기 8줄(씨앗 1)·stuck/recovered, 커밋 aac824e·ba036bd·9d27ba9 날짜 모두 책과 같음.
  - 고침: 08-1 정규화 발췌의 마이너스·대시 글자를 코드와 같은 유니코드 이스케이프(u2212·u2013·u2014) 표기로, 08-3 실제 데이터 아래 압축파일 독자 안내(예시 130문항 → 단원 8개 모두 열림). check_publish 올려도 됨.
- 1권 압축파일 시험 09장(12-15): 발췌는 09-3 '고치기 전 코드'(일부러 다름)와 09-4 routes 1곳 빼고 모두 일치. test_images 5 OK·test_reports+test_main_report 29 OK, 09-2 current 열쇠·fix_math 2줄·보기 줄 바꿈·결과/요약 Markdown, 09-4 연속 기록 3줄·띠 6줄(stuck_items·dan 포함), 09-5 DAILY_MAX 10·AUTO_HIDE_STUDENTS 2·008 unique 모두 책과 같음(책은 이모지를 [V]·■ 로 적음).
  - 고침: 09-4 routes 발췌를 지금 코드(dashboards.py 의 한 줄, `\` 줄 이음 없음)로, 09-4 테스트 출력 Ran 95 → 101(12-11 점심 카드·나이스 커밋에서 늘어남). check_publish 올려도 됨.
  - 참고(미수정): app/dashboards.py routes 줄 가운데 `+         school_calendar` 공백 9칸 — 예전 줄 이음이 합쳐진 흔적, 동작 영향 없음.
- 1권 압축파일 시험 10장(12-15): 고칠 곳 없음. 발췌 모두 일치, test_auth 18·test_roster 6 OK, 08_import_roster --dry-run 세 경우(정상·틀린 CSV 3가지·관리자 없음) 출력 글자까지 같음, PKCE 길이 64/43·authorize 주소·서명 쿠키 4줄·problems() 목록·직접 해 보기 명령 같음, SESSION_TTL 12시간·PKCE 10분·1MB/3000명·grade 1~3 제약(여전히 미해결)·f829f5a 11-29 같음.
- 1권 압축파일 시험 11장(12-15): 발췌 일치(11-3 실패 시연·가린 이메일은 의도). app.main 실행 안내 2줄·200, TEACHER_PASSWORD 로그인 문(틀림 400·맞음 200), LOCAL_QUESTIONS 상대 경로, 11-2 가짜 키로 [중단] 안내·있음/없음 표·확인 1 응답표 8줄·[로그인 거절] 3줄·127.0.0.1→localhost·DEMO 거부 모두 같음(실제 구글 로그인 5절은 외부라 안 함). 11-3 test_engine 31·test_images -v·-k student_cannot·실패 시연·-f 536 OK 같음.
  - 고침: 11-3 파일별 표 아래 압축파일 안내를 정확히(표 482 → zip 536: test_demo 29, 표에 없는 question_picture 16·ebsi_add_check 25·ops_state 18·survey_labels 3, practice_zip 9 없음), 11장 첫 쪽 `Ran 433` 에 12-10 기준 표시. check_publish 올려도 됨.
- 1권 압축파일 시험 12장(12-15, 외부 쓰기 단계는 시험 안 함): 발췌 모두 일치. 06 --dry-run 세 가지(A 5555·A+B 제외 912·B 912 figure_paths)가 저장소 data 로 글자까지 같음, 19_check_storage 변수 없음 [중단]·가짜 Storage(폴더 하나+두 장 뺌) 1371/1325/46·폴더별 줄·모두 정상 줄 같음, 배포 전 비밀 키 git grep 압축 폴더에서 0건, db 001~011·Dockerfile·참조 쪽 있음. 책 고칠 곳 없음.
  - 발견(→ 아래 줄에서 승인 뒤 고침): 1권·2권 압축파일의 README.md 에 HF Space 머리말(`---` sdk: docker, app_port: 7860 …)이 없음. 저장소 README 에는 있음(12-4 1-1 설명). 압축 폴더에서 deploy_hf.ps1(--orphan 강제 push)로 배포하면 Space 의 README 가 머리말 없는 것으로 바뀌어 Space 설정을 못 읽을 가능성 큼(실제 Space 에서 미확인). 2권 08-6 도 README 언급 없음.
- 사용자 승인(12-15)으로 압축 README Space 머리말 고침(테스트 먼저): **U** `tests/test_practice_zip.py`(BuildTest README 머리말·SpaceHeaderTest 2개)·`tests/test_book1_zip.py`(readme_bytes) 4개 빨강 확인 → **U** `scripts/make_practice_zip.py` `space_header()`(저장소 README 맨 위 `---`…`---` 를 원본 하나로 읽음)·`with_space_header()`, 2권 README 에 붙임 / **U** `scripts/make_book1_zip.py` `readme_bytes()` → 초록, 전체 557 OK. 두 zip 다시 만듦: 2권 170파일 490 OK·1권 184파일 536 OK, 바뀐 파일은 두 zip 모두 README.md 하나뿐(파이썬으로 내용 비교). 2권 08-6 4절에 README 머리말 지우지 말 것 한 줄. 두 책 check_publish 올려도 됨.
- 1권 압축파일 시험 13장(12-15, 새 zip b4, 외부 쓰기·DB 단계는 시험 안 함): 고칠 곳 없음. 발췌 일치(13-4 의 `...` 생략·uvicorn 소스 인용은 의도). 13-3 학년별 건수(h1 845·m1 2174·m2 2040·m3 1408) PowerShell 명령 그대로 같음, 13-2 token_urlsafe 43자, 13-1 report_lookup.py 가 예시 CSV(찾음 2·못 찾음 1)로 묶음 .md(+.json) 만듦, test_report_lookup·admin_year·school_calendar(23)·network(25)·reports 98 OK. 13-4 7절 `Ran 433` 은 12-10 기록이라 둠.
- 1권 압축파일 시험 14장(12-15, b4 + 저장소 data/ebsi, 시험 venv 최신 패키지와 필자 판 둘 다, 외부 쓰기는 시험 안 함): 발췌는 주석 머리·`...` 생략 말고 같음(14-5 main.py 발췌만 옛 코드 → 고침). 14-1 selftest 는 필자 판(pypdf 6.16.2)으로 책과 같고 pypdf 7.4.0 이면 고1 높음 10/10·고3 28개(88%)·높음 16/16. 14-2 단일 PDF·98회차 전체 OK(PUA 81/84/90), 저장소 chunks 중 2025_03_hs2 만 쪽 번호 글자 낀 옛 결과(14-2 4절에 이미 적힘, 적재 파일 stem_md 는 깨끗해 학생 영향 없음). 14-3 eqmap 2940·E07C 등 각 2, latex 840 중 2/0/0·1260 중 0, latex 98파일 저장소와 같음. 14-4 13 --show 2 22·14 show/status(2940/2940) 같음, 13 --dir h1 은 840/840·28파일 저장소와 같음. 14-5 15·18(17문항 23장·해설 14문항 18장, 메타 저장소와 같음)·LOCAL_MAP h1 만(실패 2줄 같음)·가짜 Storage 고3 **2046**. 14-6 16 show·status(high 2492/mid 437/low 11)·build(A 1891/B 1047/C 2)·17 --limit 5·06 dry-run(h3 1260, 갱신 13행)·20_coverage_all 같음.
  - 고침(책 1권만): 14-5 main.py 발췌를 지금 코드(`question_picture_paths`·`load_stack`·그림 보기 원본 우선)로 + `question_picture_paths` 발췌, 원본 이미지 문항 수 고1 112(12-14 전 110)·고2 118·고3 247 / 14-5 6절 표 아래와 7절에 "해설 그림 11장 반영 뒤 고3 2,046(해설 그림 488)" 안내 / 14-4 직접 해 보기에 해설지 한 개만 돌리면 2024_03_hs1 `재대조 필요: [11]`(어절 빈도가 그 회차만으로 세어짐) 안내와 `--dir data\ebsi\h1` 명령 / 14-2 3-4 영역 목록에 6·7번 줄 추가(본문 "앞 7문항"과 맞춤) / 14-1 `pip install pypdf==6.16.2` 고정·pypdf 7.4.0 숫자 안내. check_publish 올려도 됨.
- 1권 압축파일 시험 15장(12-15, b4 사본 + 저장소 data 읽기만): 되돌리기 실험이 모두 책과 같음 — 15-1 strip 지움·순서 바꿈·_load_one lru_cache 각 실패 1, 15-2 옛 usable_levels 실패 2(31개), 15-4 interactive 지움 1·submit 지움 2(11개)와 gr_serve 헤드리스 크롬 B 만 disabled(출력에서 빼면 풀림), 15-5 학년 조건 지움 ['e-1','m-2'], 15-8 일부 학년 시험 info 로 되돌림 실패 1(27개). 15-2 경계 단원(12788·124·M30·M33), 15-3 check_sql 출력, 15-5 retire_sim ①~⑦(⑦ 5555) 같음. 나이스 미리보기(키 필요)는 안 함.
  - 고침(책 1권만): 15-7 today_card·설정 없음 테스트 발췌를 지금 코드(NEIS_SCHOOL 먼저)로 + 안내, `Ran 86` 에 압축판 89 안내 / 15장 첫 쪽 `Ran 482` 에 압축판 536 안내 / 15-6 명령표에 `pip install pypdf==6.16.2 pypdfium2`(14-1·14-4). check_publish 올려도 됨.
  - 확인 필요(사용자): 15-9 '앱 바로가기 QR' 은 네이버 단축 주소(m.site.naver.com/…)로 운영 앱에 연결됨 — 표지 QR 에 운영 주소를 넣지 않기로 한 결정과 맞출지.
- 1권 압축파일 시험 16장(12-15, b4·w6 사본, 외부 쓰기·AI 작업자 리허설 본문은 재현 대상 아님): 16-2 test_ebsi_add_check 25 OK·new --grade 1/3 새 회차 없음·items 2024_06_hs3 두 조각 22·23번·98회차 ready 막힘 {}·IGNORE=() 면 test_embedding_difference_ignored 실패·리허설(17 --out, 임베딩 캐시) 고1 새 30행 같음+기존 4행 stale→verified 로 멈춤·고3 새 30행 같음·업로드 61장·06 dry-run 30. 16-3 ops_state 18 OK·연습 명령(멈춤 1/시작 가능 0) 같음. 16-5 상태 파일 리허설(대기 4·check·잠금 충돌·done) 같음, q05 적재 행(B·그림 2장·빈 보기) 같음. 16-7 test_question_picture 16 OK·items 알림 [14]·[5]·빈 보기 문항 h1 2·9407 중 바뀌는 문항 2·원본 크기 같음, `bool(choices) and` 지우면 실패 2.
  - 고침(책 1권만): 16-2 직접 해 보기에 `Ran 25`(16-7 의 2개 포함) 안내, 16-5 옛 main.py 발췌에 '16-7 에서 고치기 전' 표시, 16-7 8절 비교 코드에 `_finish` (빠지면 적재 파일 행에 show_item_image 가 위로 안 올라와 0개가 나옴). check_publish 올려도 됨.
- 사용자 승인(12-15, "체험용은 빼고 싶네" → 체험 Space 만들지 않음)으로 체험 모드 중단 안내에서 "별도 Space" 를 뺌(테스트 먼저): **M** `tests/test_demo.py` DemoSafetyTest.test_refusal_message_points_to_local_window_only 빨강 확인 → **M** `app/demo.py` refuse_on_production 문장을 "…Supabase 변수가 없는 PowerShell 창에서 실행하세요." 로 → 초록, 전체 558 OK. 두 zip 다시 만듦: 2권 170파일 **491** OK·1권 184파일 **537** OK(test_demo 30), 바뀐 파일은 두 zip 모두 demo.py·test_demo.py 뿐. 책: 1권 11-2 출력·11-3(491·537·test_demo 30)·01-4·15 첫 쪽, 2권 02-5 두 곳·490→491(01-2·01-3·01-4·01-start·02-1·10-1·10-2·10-3·10-5·10-8). 두 책 check_publish 올려도 됨.
- 표지 QR 은 위키독스 책 주소(A) 하나만(12-15 결정 ④). 무료 조직·새 개인 계정은 Docker Space 를 못 만들어 체험 Space 는 만들지 않음. 계획서 `D:\math20261127_wikidocs\tools\cover_critters_plan.md`(승인 대기, 결정 2~6 남음).
- **1권 압축파일 01~16장 시험 끝.** 남은 것: 사용자 확인(15-9 앱 QR), 사용자 커밋·push(앱·1권·2권), 그 뒤 16-8·critters.py·표지 QR 계획(승인 먼저).
- 15-9 앱 QR 은 그대로 두기로(사용자). 1권 커밋 b96acbb(사용자) 뒤, "계획서대로 진행"(12-15)으로 **책 1권 저장소만** 작업(앱 저장소 코드 변경 없음, 1권 커밋 전): 테스트 먼저 **N** `tests/test_critters.py` 12개·`tests/test_make_cover.py` 9개(빨강 확인) → **N** `tools/critters.py`(베지어 직접 계산·3배로 그려 줄이기·투명 PNG 부품, 햄스터 멍함·고양이 억울함·곰 귀찮음, 씨앗 고정) → **M** `tools/make_cover.py`(글자 상자 기록, `add_extras`: `--critters` 부품 폴더만 읽어 PLACES 에 붙이고 `--qr` 책 주소 QR(qrcode, 오류 정정 M, 140px 이상) → zxing-cpp 로 다시 읽기, 글자와 겹치면 멈춤, 옵션 없으면 한 점도 안 바뀜) → 초록 **Ran 21 OK**(시험 venv). 가짜 주소로 cover-v2 시험판 확인(QR 다시 읽기 같음, 154×200 썸네일에서 제목 읽힘). 문서: `tools/cover_prompt.md`(캐릭터 규칙·확인 항목), `book-publish` 스킬 5절(새 명령), **N** `.claude/skills/critter/SKILL.md`, **N** `pages/16-8-wikidocs-book.md`(점검 도구 2개·스킬·표지·베지어·부품/합성 나누기·QR·고등학생 실습·출간 전 100% 시험, 직접 해 보기 3개는 복사본에서 실행해 확인), TOC·16장 첫 쪽 구성, **N** `assets/16-8-critters-sheet.png`·`assets/16-8-cover-critters.png`·`assets/critters/*.png`, **N** `.gitignore`(__pycache__). 계획서 결정 2~6 기록. 1권 check_publish 올려도 됨(본문 약 A4 299쪽, 쪽 파일 92). 2권은 바꾸지 않음.
- 남은 것: 위키독스 책 주소가 생기면 `make_cover.py --qr 〈책 주소〉 --out assets/cover-v2.png`(Claude 가 만들고 사용자가 책 설정에서 올림), 1권 커밋·push(사용자 완료 32868ff, `pip install qrcode zxing-cpp` 는 표지 만들 때만).
- 12-15 Gamma 50장(사용자 질문: 무료 10장씩 5회 → Google Slides 병합 가능?) → 가능, 1권 저장소에 테스트 먼저: **N** `tests/test_gamma_rounds.py` 18개(빨강 확인, node 에서 가짜 SlidesApp 으로 merge.gs 3가지 포함) → **N** `tools/gamma_rounds.py`(회차 10장·제목·글머리 5·표 6·화면 280자·회차 사이 제목 겹침·빠진 회차 점검, 회차별 지시문, 다섯 회차면 merge.gs: appendSlide NOT_LINKED + 50장 제목 순서 대조) → 초록 18 OK. **N** `.claude/skills/gamma-rounds/SKILL.md`("gamma: 회차별…" 요청, 카드 배분 기본값), **N** `pages/16-9-gamma-rounds.md`·TOC·16장 구성, `tools/gamma_slides_prompt.md` 안내 한 줄. 직접 해 보기 복사본 확인. 1권 check_publish 올려도 됨(쪽 93·약 A4 303쪽). 회차 원고(round-1~5.md)는 아직 안 씀(요청 때 스킬로). Gamma·Google 실제 실행은 사용자 몫·미확인.
- 12-15 사용자 결정: Gamma 유료 결제 후 예전 방식(gamma_upload_slides.md 한 번에) → 16-9 빼고 1권 올리기. 16-9 는 사용자가 이미 커밋·push(92d67bf) → 작업 폴더에서 그 커밋을 정확히 되돌림(7파일, 결과가 32868ff 와 같음, 쪽 파일 92·check_publish 올려도 됨). 되돌림 커밋·push·위키독스 동기화는 사용자. QR 표지(cover-v2.png)는 위키독스 책 주소를 받으면 만듦.
- 사용자 16-9 빼기 커밋·push(f96a09f). 위키독스 책 주소(독자용 /book/ 주소)로 `assets/cover-v2.png` 생성: 캐릭터 3 + QR, "QR 다시 읽기: 같음", 썸네일 제목 읽힘, 주소는 어떤 파일에도 안 적음, check_publish 올려도 됨. 남은 것(사용자): cover-v2 커밋·push, 위키독스 동기화·표지 올리기·휴대폰으로 QR 확인·전자책 만들기.
- 사용자 휴대폰 QR 확인: 크롬 앱 하나로는 읽힘(다른 하나는 인식 못 함) → 그대로 넘어감. 시험: 표지를 가로 500px 이상으로 보면 zxing 으로 읽히고 300px 이하(QR 48px 이하)면 안 읽힘.
- 위키독스 1권 전자책 경고 3건(각주 이름 `[^$]`·`[^{}]`·`[^}]` 중복): 모두 코드 상자 안 정규식(03-4·09-2·14-3, 04-3·08-2·14-6, 07-3·07-4)을 각주로 착각한 것, 실제 각주 없음 → 코드 발췌는 바꾸지 않음. 남은 확인: 심사 뒤 1일 지나 PDF 를 받으면 08-2 의 `\frac\{([^{}]*)\}` 줄이 그대로인지 보기(그대로면 book-publish 스킬에 '무시해도 됨' 한 줄).
- 사용자 확인(12-15 밤): 1권 위키독스 동기화 확인(목차 16-8 끝·16-9 없음), 표지 cover-v2 QR 읽힘. 2권 3c4b8f1 push. 1권 출간 남은 것: PDF 각주 경고 확인뿐.
- 2권 표지 캐릭터(사용자 요청 12-15 밤, 테스트 먼저): 1권 도구로 2권에 얹으니 `cat 가 label 글자를 가립니다`(2권 라벨 x 578 까지) → **M** 1권 `tests/test_make_cover.py` 4개 추가(1권 자리 그대로·2권 글자 안 가림·동물끼리 안 겹침·main --book 2) 빨강 확인 → **M** 1권 `tools/make_cover.py` `PLACES_BY_BOOK`(2권 cat (600,206,120)·hamster (744,206,104)), `add_extras(places=)` → 초록 25 OK. 1권 16-8 쪽(2권 자리 설명·테스트 13개·Ran 25) 고침. 2권 저장소에 critters.py·make_cover.py·tests 2개·assets/critters 3장 복사(25 OK), cover_prompt 캐릭터 규칙·book-publish 5절 새 명령. 가짜 주소 시험판으로 2권 표지·QR 다시 읽기 같음·썸네일 확인. 두 책 check_publish 올려도 됨(2권 쪽 62·약 A4 130쪽). 2권 cover-v2.png 는 2권 위키독스 책 주소를 받으면 QR 과 함께 만듦. 두 책 커밋 전.
- 사용자 커밋·push: 1권 2d5e39c, 2권 29306d2. 2권 위키독스 책 주소(독자용 /book/…)로 2권 `assets/cover-v2.png` 생성: QR 다시 읽기 같음, 가로 400·500·700px 로 줄여도 읽힘, 썸네일 제목 읽힘, 주소는 파일에 안 적음, 2권 check_publish 올려도 됨(커밋 전).
- 사용자 확인: 2권 cover-v2 push·위키독스 동기화·QR 읽힘. **표지·캐릭터 계획 1·2권 모두 끝.** 남은 것: 1권 PDF 각주 경고 확인(심사+1일), 2권 전자책 경고가 나오면 확인.

### 12/14 밤 — 1권 따라 하기 소스코드 압축파일 `dist/math-ai-tutor-book1.zip` (앱 코드 변경 없음, 테스트 먼저, 커밋 전)
- **U** `tests/test_book1_zip.py` 6개 먼저(스크립트 없을 때 실패 확인) → **U** `scripts/make_book1_zip.py`(2권 `make_practice_zip` 의 고르기·개인 정보 치환·비밀 키 검사·예시 데이터 생성을 그대로 쓰고, `.claude/agents/`·`tools/review/{ebsi_add_check,ops_state,regress,install}.py`·`tools/` 계획서·프롬프트 4개를 더 넣음. `assets/QR.png` 빼고, 1권 장별 파일 지도 README를 넣음) → **M** `scripts/make_practice_zip.py` `AUTHOR_ONLY` 에 새 두 파일 추가(2권 zip 에는 들어가지 않게).
- 결과: `dist/math-ai-tutor-book1.zip` 2.7 MB, 파일 182개, 검사 통과. 압축을 풀고 그 폴더에서 `python -m unittest` 를 돌리면 **532 OK**(저장소 547에서 압축파일을 만드는 쪽 테스트 15개를 뺀 수). 저장소 전체 **547 OK**. 2권 zip(`math-ai-tutor-2022.zip`, 168개·473 테스트)은 다시 만들지 않음.
- 빠진 것: `data/`(AI Hub·EBSi 원문은 독자가 직접 받기), 학교 운영 문서, 손 보정 묶음.
- 남은 일: 사용자 시험 → 커밋. 1권에 내려받기 안내를 넣을지는 결정 대기. 1권 11-3 의 "424 테스트"는 실제 473 이라 고쳐야 함.

### 12/14 밤 — 보기가 그림인 문항: 문제 풀기 화면에 원본 문항 이미지 (사용자 승인 A안, 테스트 먼저, 커밋·배포 전)
- 계획서 **U** `tools/choice_figure_fix_plan.md`. 결함: 보기 ①~⑤ 가 그림인 객관식 2문항(`2023_03_hs1_q05` 산점도, `2020_03_hs1_q14` 이차함수 그래프)이 `/app` 에서 번호 없는 그림 조각(①③⑤ / ②④)으로 보임. 적재 파일 5개 9,407행 전수 확인 결과 이 2개뿐. 정답은 원본으로 직접 풀어 확인(q05 ②, q14 ①). 반복 오답 화면(`dashboards.question_figure`)은 원래부터 원본 이미지 우선이라 정상.
- **U** `tests/test_question_picture.py` 16개 먼저 → 13 ERROR + 1 FAIL(화면 테스트가 결함 재현: fig1·fig2 를 불러옴) 확인 → **M** `app/images.py`(`choices_are_pictures`: 보기가 모두 번호뿐이면 참, `question_picture_paths`: 그때는 원본 문항 이미지·'원본 문항', 아니면 지금과 같음) → **M** `app/main.py` `render_question` 그림 고르기 교체(그림을 못 읽으면 원본으로 한 번 더 시도하는 동작 유지) → 통과.
- 점검 도구 알림: **M** `tools/review/ebsi_add_check.py` `items` 참고에 '보기가 그림인 문항' (latex 의 choices 가 모두 빈칸) + **M** `tests/test_ebsi_add_check.py` 2개(먼저 실패 확인). 98회차 중 알림은 2020_03_hs1 14·2023_03_hs1 5 두 곳.
- 확인: 새 규칙 vs 옛 규칙을 9,407행에 돌려 바뀌는 문항이 정확히 2개, 실제 데이터·실제 그림으로 `render_question` → 두 문항 모두 '원본 문항' + 원본 이미지와 같은 크기(908×1187, 922×1756). 전체 **541 OK**(523 + 18). DB·Storage·데이터·scripts 변경 없음.
- 1권 기록: `pages/16-7-choice-figure-fix.md`(범위 조사·세 안 비교·테스트 먼저와 실패 1개가 결함 재현·전수 비교·실제 화면 크기 비교) + 16 첫 쪽 파일 표·구성, 16-5 5-4절 연결, 16-6 7절 대화 기록, TOC. check_ebook 91쪽 문제 없음.
- 사용자 남은 일: 커밋 → `deploy_hf.ps1` → 학생 계정으로 고1 M33(중) q05 확인 → 12-08 신고 dfc3628e 의 qid 가 q05 로 확인되면 `/admin/reports` 수정 완료 + 다시 공개.

### 12/14 밤 — 운영 비서(/ops) 멀티 에이전트 오케스트레이션 + 1권 16장 (앱 코드 변경 없음, 사용자 승인, 테스트 먼저)
- 계획서 **U** `tools/ops_orchestration_plan.md` → 승인 → **U** `tests/test_ops_state.py` 18개 먼저(모듈 없을 때 실패 확인) → **U** `tools/review/ops_state.py`(잠금 R1, 같은 영역 미반영이면 멈춤 R2·'결정' 항목은 막지 않음, 같은 영역 신고 먼저 R3, 임시 파일→os.replace 저장, 상태 파일 `data/review/ops_state.json`) → 전체 **523 OK**.
- **U** `.claude/skills/ops/SKILL.md`(지휘자: 분류·check·lock·Agent 로 작업자 부르기·완료는 직접 확인 R5·pending 기록), **U** `.claude/agents/ebsi-adder.md`·`report-fixer.md`(기존 스킬을 읽고 따름, 관문에서 멈추고 고정 형식 보고), **M** `.claude/skills/ebsi-add/SKILL.md`·`report-triage/SKILL.md` 맨 앞에 'ops_state check' 한 줄.
- 리허설(스크래치 상태 파일, data/ 쓰기 없음): A 미반영 후보 3 + 결정 1 등록·status / B 고1 새 회차 없음 + h1 미반영으로 멈춤, aihub 시작 가능 / D 잠금 중 다른 작업 거절, 완료 처리 뒤 시작 가능 / C general-purpose 가 report-fixer.md 역할로 12-08 CSV 를 독립 재판정(약 4분, 도구 37회) → 12-08 과 같은 결론(조회 0개·후보 동일, 그림 7건 사람 확인, 원문자 2건 로컬 수정됨, 줄바꿈은 방법 결정). 차이: 줄바꿈 문항 수 167(12-08) vs 104(세는 범위 다름).
- 리허설 C 에서 드러난 것 ① 작업자의 판정표 파일 쓰기가 도구에 막힘(우회 안 하고 보고에 전체 내용) → report-fixer.md·ops SKILL 에 '판정표는 지휘자가 저장' 규칙 추가, '새 결함 발견 시 지휘자가 직접 확인 후 결정 항목 등록' 추가 ② 아래 7절 2023_03_hs1_q05 결함 ③ report_lookup.py 가 source_ref 없는 예전 CSV 에 안내를 안 냄(제안만, 미변경).
- `.claude/settings.json` 거부 규칙(git push·deploy 막기)은 Bash·PowerShell 두 도구에 같은 규칙이 먹는지 확인하지 못해 넣지 않음. 외부 쓰기 금지는 지시서 + 사람이 실행하는 단계로 유지.
- 1권 **16장**(부록 뒤, 사용자 결정): `pages/16-orchestration.md`, `16-1-orchestration-concepts.md`, `16-2-ebsi-add-skill.md`, `16-3-ops-state.md`, `16-4-conductor-workers.md`, `16-5-rehearsal.md`, `16-6-vibe-log.md` + TOC. check_ebook 90쪽 문제 없음.

### 12/14 밤 — `/ebsi-add` 스킬(새 모의고사 회차 추가) · 파비콘 프롬프트 · 1권 QR (앱 코드 변경 없음, 사용자 승인, 테스트 먼저)
- **U** `.claude/skills/ebsi-add/SKILL.md`: 새 회차 PDF → 10·11·12·13(`--pdf` 만) → 14 원본 대조 30/30(고칠 때는 승인) → 15·18 → 16 태깅 → `ready` 관문 → 17 `--out _new_ebsi_hN.jsonl`(기존 파일 덮지 않음) → `split`(기존 행 그대로·새 회차 30행만 `ebsi_hN_add_<회차>.jsonl`) → 06 `--dry-run` → `upload` 폴더. DB·Storage·push 는 사용자. 계획서 **U** `tools/ebsi_add_skill_plan.md`.
- **U** `tools/review/ebsi_add_check.py`: `new`(새 회차·PDF 짝, 적재된 회차의 보조 파일 `_problem_odd.pdf` 는 건너뜀) / `items`·`ready`(번호 1~30, 정답 빈칸, visual_check, 단원 태그 = 막음 · needs_review, answer_check=mismatch, 두 조각 이미지, 확신도 low = 참고) / `split`(임베딩 빼고 기존 행 비교, 다른 회차·30행 아님·stale 막음) / `upload`(item_image_path·figure_path·figure_paths·solution_figure_paths 를 Storage 경로대로 복사).
- **U** `tests/test_ebsi_add_check.py` 23개 먼저 작성(모듈 없을 때 실패 확인) → 구현 → 통과. 전체 **505 OK**(482 + 23).
- 실제 데이터 확인(읽기만): 98회차 `items` 막힘 0. mismatch 6문항(2020_03_hs2 25, 2021_10_hs3 22, 2023_09_hs2 29, 2023_09_hs3 30, 2024_09_hs3 20, 2026_06_hs2 30)은 해설 끝 [보충 설명]·경우 나누기 때문이고 모두 대조 완료 → 막음에서 참고로 바꿈(테스트 추가).
- 리허설(스크래치패드): 17 `--grade 1·3 --out` 으로 다시 만들고 회차 하나를 '새 회차인 척' `split`. 고3 `2024_06_hs3` → 문제 0, 새 30행이 저장본과 모두 같음, `upload` 61장, 06 `--dry-run` 정상. 고1 `2025_10_hs1` → 새 30행은 같지만 **기존 4행이 바뀜으로 멈춤**(2021_11_hs1 q30, 2022_09_hs1 q30, 2023_11_hs1 q15·q30 의 `visual_check` stale→verified = 7절의 알려진 미반영 갱신). 스킬은 이때 멈추고 사용자에게 묻도록 적음.
- **U** `tools/favicon_app_icon_prompt.md`: `assets/favicon.ico`(실제 WEBP 1024×1024)를 32·180·192·512 PNG 로 바꿔 base64 로 담고 `/favicon.ico`·`/apple-touch-icon.png`·`/manifest.webmanifest` 로 내보내는 작업 지시문(deploy_hf.ps1 이 *.ico·*.png 를 빼는 문제 반영). 앱 코드는 아직 안 바꿈.
- 1권: `pages/15-9-data-basics.md` 끝에 '앱 바로가기 QR' 절 + `assets/15-9-app-qr.png`(원본 `assets/QR.png`, 네이버 단축 주소 m.site.naver.com/2mouk — 목적지는 사용자 말로 학생용 앱, 이 PC 에서 미확인). check_ebook 83쪽 문제 없음.

### 12/14 — EBSi 적재 확인 · stale 해설 9문항 재대조 · 1권 14장 (앱 코드 변경 없음)
- 실습 압축파일 다시 만듦(12-14 19:20): `python scripts\make_practice_zip.py` → `dist\math-ai-tutor-2022.zip`(2.6 MB, 파일 168개, 검사 통과). 12-10 판 대비 추가 6개(app/meal.py·app/neis_schedule.py·db/011_calendar_info.sql·scripts/neis_schedule_preview.py·tests/test_meal.py·tests/test_neis_schedule.py), 변경 4개(app/dashboards.py·school_calendar.py·store.py·tests/test_dashboards.py). 새로 풀어 시험: 테스트 **473 OK**(예전 424), 체험 모드 학생·담임·관리자 화면 응답 정상(권한 밖 403), git 첫 커밋 110파일. 예전 판 백업은 스크래치패드.
- 2권 숫자 갱신(424→473, 01-4 압축 168개·커밋 110개), 10-8 6·7단계에 '새 판에는 점심 카드가 이미 있음 → Copy-Item 금지' 안내, 10-9 선생님께에 '압축파일에 app/neis_schedule.py 가 있으니 평가 땐 5_schedule_task 폴더만' 안내.
- 위키독스 ebook-maker 오류·경고 해결(1·2권): 쪽 제목 줄 삭제·절 ## 부터, 코드 영역 이모지·가로 구분선 제거, 코드 밖 역슬래시, 09-1 그림 5장 새 이름(-v2). 두 권 tools/check_ebook.py·wikidocs_book_prompt.md 5절 추가. 2권 push 는 사용자 완료(2d02b80까지).

- 학교 와이파이 `gc_su_hs` 공인 IP 확인(사용자 휴대폰 ipinfo, 경북교육청 AS9871). Secret `ALLOWED_NETWORKS` 설정·확인은 사용자(10절).
- EBSi h3 적재: 사용자가 06 실행(재부팅 뒤 환경변수 다시 설정), SQL 집계 h1 840·h2 840·h3 1260 정상, `19_check_storage.py --grade 3` 정상 2035 / 문제 0.
- **stale 해설 9문항**(1권 14-4 집필 중 13 재실행으로 발견): 2021_11_hs1 30, 2022_09_hs1 30, 2023_11_hs1 15·30, 2020_11_hs2 20, 2022_09_hs3 3, 2024_09_hs3 3, 2025_05_hs3 29, 2025_06_hs3 3. 대조 뒤 규칙 변경(cases `&`, 빠진 글 복구)으로 글이 바뀌어 있었음. `14_ebsi_review.py show` 이미지와 한 줄씩 비교 → **9개 모두 원본과 같음** → `ok` 기록(`data/ebsi/review/solution_review.jsonl` 9줄 추가).
- 13 재실행(스크래치패드 출력)과 저장본 비교: 바뀐 값은 9문항의 `visual_check`(stale→verified)·`needs_review` 뿐, 본문·해설·정답 변경 0 → **U** `data/ebsi/solutions/` 8파일(2020_11_hs2, 2021_11_hs1, 2022_09_hs1, 2022_09_hs3, 2023_11_hs1, 2024_09_hs3, 2025_05_hs3, 2025_06_hs3). stale 0.
- 남음: `data/ebsi/load/ebsi_h1·h1_update·h2·h3.jsonl` 과 DB `source_meta` 의 `visual_check` 가 아직 stale(9). 해설 글은 DB 와 같아 학생 화면 영향 없음. 지우려면 17 재생성(그 전에 regress→install) → 사용자 06 `--refresh` — 승인 대기.
- 책 1권: `14-ebsi`·`14-1`~`14-6` 작성(실행 결과로 숫자 확인, 14장 완료), 15장 첫 쪽·15-1 작성(12-08 그림 400 사례: 고친 곳을 사본에서 되돌려 테스트 실패 확인), 15-2 작성(12-08 단원 카드 사라짐: 숨김 규칙과 min_pool 이 같은 counts 를 씀, 되돌리면 테스트 2개 빨강, 옛 규칙이었다면 숨김 2개에 닫힐 단원은 M33 하나·3개면 M30 까지), 15-5 작성(사고 전에 막은 07 함정: 12-03 aac824e 여러 파일·12-09 9284be9 학년 범위, 가짜 DB 흉내 ①A만 912 ②A,B 0 ③학년 범위 전 초등 3381 ⑤초등A만 1810 ⑥원본 DB 119, 되돌리기 실험 1 FAIL, 06 은 status 를 안 보내 퇴역은 06 으로 안 풀림; 12-2 의 '실수를 겪고' 표현 고침) → **1권 본문 '작성 예정' 0쪽**, 15-4 작성(12-07 입력칸 읽기 전용: 출력으로만 쓰인 Textbox 를 Gradio 가 disabled 로 그림 — 헤드리스 크롬으로 4가지 칸 실험, 연결 없는 칸은 입력 가능; 사본 되돌리기 ①interactive 지움 1 FAIL ②submit 지움 2 FAIL; 09-1·15장 첫 쪽의 '연결 없으면' 표현을 '출력으로만'으로 고침, app/main.py 주석은 미변경), 15-3 작성(12-08 DB 뒤처짐: 로컬·DB·배포 세 곳, 06 기본 insert-only 는 '성공'이어도 변화 없음, --refresh 가 안 보내는 열 표(solution_md 는 --with-solution, figure_path·verified·status·intent 는 안 감), 원본→보정본 1,367행(정답 363) 비교와 표본 SQL, 지금 남은 h3 갱신 13행 확인 SQL), 09-3·12-3 의 "Logs 에 찍힌 주소를 보니" 를 사실대로(주소 로그는 같은 커밋에서 추가) 고침, 14-4 6-2절에 재대조 기록. 14-5 집필 중 15·18 을 스크래치패드에 재생성해 비교 → 7절의 새 문제 4건(원본 문항 이미지 머리글, LOCAL_MAP h1 만, 고3 해설 그림 11장 빠짐, 18 의 손 자른 그림 삭제 위험) 발견, 코드·데이터는 그대로. 2권은 사용자가 push 완료(12-14), 1권 push 는 남은 쪽 완성 뒤.

### 12/11 — 🍱 오늘 점심(중식) 카드: /me·/teacher·/admin (사용자 승인, 테스트 먼저, 사용자 커밋 614f03e·배포)

- 사용자 결정(12-11): 학생·교사·관리자 세 화면에 넣고, **열량**과 **알레르기 정보**(접힌 줄, 메뉴별 알레르기 이름)도 표시.
- 자료: 나이스 교육정보 개방포털 `mealServiceDietInfo`(공식 API). skoologic 화면은 긁지 않음(구조 변경·남의 사이트 자동 수집 문제). 보내는 값은 학교 코드·날짜뿐.
- **U** `app/meal.py`: `MEAL_SCHOOL`(예: `R10:8750450`, 비우면 카드 끔)·`NEIS_KEY`(선택). 메뉴 정리(`<br/>` 나눔, 표시 `m`·`s`·`*` 제거, 알레르기 번호 `(1.5.6)`·옛 형식 `5.6.10.` → 1~19 이름), (학교, 날짜)마다 **하루 한 번** 받아 메모리에 기억(급식 없는 날도 기억), 실패하면 카드만 숨기고 10분 뒤 재시도, 응답 3초 넘으면 포기, 예외를 밖으로 내지 않음. 로그 `[급식 실패]`.
- **M** `app/dashboards.py`: `with_meal(body)` — 카드를 첫 `<h1>` 바로 아래에 넣음(/me·/teacher·/admin 만). 카드 CSS `.meal`.
- **U** `tests/test_meal.py`(16개), **M** `tests/test_dashboards.py`(TestMealCard 3개). 전체 452개 통과.
- 실제 API 확인(12-11, 키 없이): 12-11·12-01 중식·열량·알레르기 정상(12-01 은 skoologic 화면과 일치), 일요일 12-13 은 '급식 없음'.
- 운영 반영(사용자): 커밋 → `deploy_hf.ps1` → Space **Variable** `MEAL_SCHOOL=R10:8750450` (선택: Secret `NEIS_KEY`) → Restart.

### 12/11 — 일부 학년만의 시험도 '시험' (사용자 결정, 테스트 먼저, 사용자 커밋 eaac015·배포 10:58)

- 사용자 결정(12-11): '2학기 기말고사(1,2)'처럼 일부 학년만 Y 인 일정도 이름에 고사·시험·평가가 있으면 **exam**(앱을 쓰지 않는 날). 그 밖의 일부 학년 일정은 그대로 info.
- **M** `tests/test_neis_schedule.py`: `test_some_grades_exam_is_exam` 추가(빨강 FAIL 1 확인), 일부 학년 info 테스트를 시험 아닌 일정으로, 초등 6개 학년 테스트를 재량휴업일로. **M** `app/neis_schedule.py`: `classify` 의 일부 학년 줄 한 줄. **M** `app/school_calendar.py`(설명 문장·주석), `db/011_calendar_info.sql`(주석만, SQL 동작 같음). 전체 **482개 통과**.
- 함께 고침: 2권 5_schedule_task 규칙표 R2·teacher 풀이·숨은 테스트(M4 12-08 → exam), 1권 15-8 장면 10 추가·그림 다시 찍음, 2권 10-9, 평가 문서 01·02·03(논술 1 사례를 '기말고사(1,2) exam / 3학년 현장체험학습 info'로) PDF 다시 만듦, zip 다시 만듦. 키트 빨강 8 · 풀이 21 OK · 풀이 = 앱 merge(예시 20행) 확인.

### 12/11 오후 — 🏫 나이스 학사일정 불러오기 + 달력에 일정 이름 (사용자 승인, 테스트 먼저, 사용자 커밋 862270e·배포 09:15)

- 사용자 결정(12-11, 추천안 셋 다): ① 수업하는 날의 행사 = **표시만**(info, 앱 사용일 계산에 넣음) ② 일부 학년 일정 = **표시만** ③ 관리자 **[나이스에서 불러오기] → 미리보기(저장분과 비교) → 저장**(자동 동기화 아님). CSV 업로드는 보충용으로 유지.
- 확인한 사실: 나이스 `SchoolSchedule` 은 **인증키 없이는 5건만**(쪽을 넘겨도 같은 5건). 이 학교 2026학년도 170건. 사용자가 Space Secret `NEIS_KEY` 저장·Restart 완료(12-11). 이 PC 에는 키가 없어 실제 일정 대조는 배포 뒤 미리보기에서.
- **U** `app/neis_schedule.py`: 분류(공휴일→휴일, 휴업일→휴일/방학, 해당없음+방학(방학식 제외)→방학, 해당없음+고사·시험·평가→시험, 그 밖·일부 학년→info, 토요휴업일 뺌, 학년 표시 없으면 전체로 봄, 초등은 6개 학년), 하루 한 줄로 합치기(방학>휴일>시험>행사>표시만, 이름 ' · '), 쪽 나눠 받기(1000건씩), 학년도 3/1~2월 말, 비교(새로 생김·바뀜·없어짐·같음), 오류 문구에 키 넣지 않음.
- **U** `db/011_calendar_info.sql`: kind 에 'info' 추가(실행은 사용자). 실행 전엔 표시만 일정이 든 저장이 실패 안내로 끝남.
- **M** `app/school_calendar.py`: 나이스 카드(설정 없으면 NEIS_SCHOOL·NEIS_KEY 안내, 올해·다음 학년도 고르기), `/admin/calendar/neis`(관리자·같은 사이트만), 미리보기 → 기존 `/admin/calendar/apply` 로 저장(체크하면 **그 학년도만** 지우고 바꿈, 안 하면 같은 날짜만 덮어써 CSV 보충분 유지), 감사 기록 `calendar_neis`. `KIND_KO` 에 표시만, `off_days()`, `month_summary` 는 info 제외, CSV 구분에 '표시만'/'일정'.
- **M** `app/store.py`: `exceptions()` 는 `kind=neq.info`(010 전이면 예전 방식), `save_calendar(..., span)` 기간 삭제, `month_cells` 의 titles 가 {title, kind} 도 받음. **M** `app/dashboards.py`: `/me`·담임 학생 상세 달력 칸에 일정 이름(6글자+…, 전체는 title, 구분 색), 관리자 통계 분모는 `off_days`. **M** `app/meal.py`: `NEIS_SCHOOL` 을 먼저 읽고 없으면 `MEAL_SCHOOL`. **M** `DEPLOY.md`: 변수 표.
- **U** `scripts/neis_schedule_preview.py`: 이 PC 에서 키를 환경변수로 주고 분류 결과·CSV 와 비교(DB 에 안 씀).
- **U** `tests/test_neis_schedule.py`(26개), **M** `tests/test_dashboards.py`(달력 이름 3개), `tests/test_meal.py`(설정 끔 시험에 NEIS_SCHOOL 도 비움). 전체 **481개 통과**.
- (12-11 해결: 일부 학년 시험 = 시험으로 결정, 위 절) ~~결정 ②의 결과: 나이스에 '2학기 기말고사(1,2)'처럼 **1·2학년만** 표시된 시험은 '표시만'이 되어 앱 사용일에서 빠지지 않음(지금 CSV 에서는 시험으로 뺐음). 사용자 확인 필요 — 바꾸려면 '시험은 일부 학년이어도 시험' 규칙 한 줄. 지금은 CSV 로 같은 날을 시험으로 다시 올리면 덮어씀(단, 나이스를 다시 불러오면 또 덮어씀).~~
- 운영 반영(사용자): Supabase `011` 실행 → 커밋 → deploy_hf.ps1 → Space Variable `NEIS_SCHOOL` → `/admin/calendar` 나이스 불러오기 → 미리보기 비교 확인 → 저장.

### 12/11 — 점심 카드 개발 기록을 1·2권 부록에 수록 + 실습 zip (앱 코드는 예시 값만 변경)

- **M** `app/meal.py`·`tests/test_meal.py`: 예시 학교 코드를 실제 값에서 `X00:0000000` 으로 바꿈(공개 저장소·책·실습 압축파일에 들어가므로). 동작 변경 없음, 테스트 통과. 운영은 Space 변수 `MEAL_SCHOOL` 에 실제 코드를 넣음.
- 1권 `D:\math20261127_wikidocs`: **U** `pages/15-7-vibe-tdd-meal.md`(약 3.4만 자, 장면 1~11 + TDD·BDD·역할 표), **U** `assets/15-7-*.png` 3장, **M** `TOC.md`·`pages/15-appendix-troubleshooting.md`.
- 2권 `D:\math20261127_wikidocs_handon`: **U** `pages/10-8-tdd-meal-lab.md`(약 2.5만 자, 고등학생 실습 0~6단계 + 수업안·평가 기준·진로 용어), **U** `assets/10-8-*.png` 4장, **U** `downloads/meal-card-tdd/`(1_red·2_green·3_practice·3_practice_solution·4_app_integration, README·AGENTS·PROMPTS) + `downloads/meal-card-tdd.zip`(19파일 41KB), **U** `tools/make_meal_zip.py`(학교 코드·키 검사 후 압축), **M** `TOC.md`·`10-appendix.md`·`10-4-book1-map.md`·`10-5-vibe-coding.md`·`.gitignore`.
- 확인(12-11): zip 을 Expand-Archive 로 풀어 1_red `FAILED (errors=16)` · 2_green `OK` 16 · 3_practice `FAILED (errors=6)` · 풀이 `OK` 23 · preview --offline 정상. 4단계는 실습 압축파일(dist, 424)에 적용해 빨강 3 → 초록 19 → 전체 443 OK, 체험 모드 /me·/teacher·/admin 카드 확인. 망가뜨리기(쇠고기→소고기)는 FAIL 2개.
- 배포 순서(테스트→커밋→deploy_hf.ps1→Space Variable MEAL_SCHOOL→확인표→되돌리기→GitHub push)를 1권 15-7 장면 11(11-1~11-5)·2권 10-8 7단계(7-1~7-5)·zip 4_app_integration/README 6절에 추가. 2권 명령은 압축파일을 git 저장소로 만든 뒤 status 4파일·443 OK 로 확인.
- 참고: Git Bash `unzip` 으로 실습 압축파일을 풀면 한글 파일 이름이 깨져 `make_demo_school.py` 가 실패함(Expand-Archive 는 정상, 책 안내대로면 문제없음).

### 12/11 — 학교 연간 일정: 1·2권 부록 + 학생 평가 과제 + 평가 문서 4종 (이 저장소 코드 변경 없음)

- 사용자 요청(12-11): 연간 일정을 1·2권에 추가, 점심 카드 다음에 학생이 연간 일정을 바이브 코딩할 수 있는지 평가하는 자료(교육과정·교사 질문·이원목적분류표·논술형·채점 기준표), 예시 파일 3개(과정안내서·CNN 수행평가·생성형AI프로젝트 인정교과서)의 **서식을 그대로** 사용.
- 1권 `D:\math20261127_wikidocs`: **U** `pages/15-8-vibe-tdd-schedule.md`(나이스 학사일정 개발 기록, 장면 1~9 + 남은 질문·역할 표·되돌아보기, 실제 코드와 설명), **U** `assets/15-8-neis-preview.png`·`15-8-me-calendar.png`, **M** `TOC.md`·`pages/15-appendix-troubleshooting.md`.
- 2권 `D:\math20261127_wikidocs_handon`: **U** `pages/10-9-schedule-assessment.md`(학생 1~6단계 + 선생님: 평가 문서·차시·채점 방법), **U** `assets/10-9-*.png` 2장, **M** `TOC.md`·`pages/10-appendix.md`.
- 학생 과제 **U** `downloads/meal-card-tdd/5_schedule_task/`: `README.md`(규칙표 R1~R9·M1~M4), `schedule.py`(빈 틀), `test_schedule.py`(예시 8개), `show.py`, `활동지.md`, `samples/schedule_sample.json`(가짜 학교 20행). **M** `downloads/meal-card-tdd/README.md`(폴더 표), zip 다시 만듦(25파일 49KB, 코드·키 검사 통과).
- 교사용 **U** `downloads/schedule-assessment/`: `01_교육과정`·`02_교사질문예시`·`03_수행평가_이원목적분류표_채점기준`·`04_교사연수_과정안내서`(각 .html·.pdf, Edge 로 PDF), `README.md`, `teacher/`(풀이·숨은 테스트 13개·예시 json). 학교 이름·연수원·문의처는 ○○ 빈칸.
- 확인(12-11): 5_schedule_task 처음 `FAILED (errors=8)`, 풀이로 예시 8 + 숨은 13 = 21 `OK`, 책의 예시 테스트 2개 통과, show.py 20행 → 17일. **풀이와 앱 `app/neis_schedule.merge` 가 예시 20행에서 같은 결과**. 1권 15-8 의 회귀 숫자는 실제 실행 `Ran 481 tests in 16.694s OK`. 03 수행평가 1쪽 표는 원본처럼 한 쪽에 들어가게 조정.
- **U** `docs/011_연간일정_평가자료_교육과정_교육공학_교육평가.md`: 평가 자료 영역별 정리(파일 위치·서식·연결·확인할 곳·고칠 때), 사용자 검토용(12-11).
- 2권 `.gitignore` 에 `downloads/schedule-assessment/teacher/` 추가(12-11 사용자 요청, 주석 포함) → 풀이·숨은 테스트는 push 되지 않음(git check-ignore 로 확인). 10-9·schedule-assessment/README 에 '공개본에는 없음' 안내. 배포 방식은 사용자 결정(12-11) **1번: 요청한 선생님에게 교사 확인 뒤 메일로 보냄**(책에 메일 주소는 적지 않음). 원본은 이 PC 에만 있으므로 사용자가 USB 에 복사해 보관(`Copy-Item -Recurse …\teacher E:\평가자료\schedule-teacher`). 성취기준 [12생인02-02]·[12생인02-05]는 인정 교과서 문구 인용, [12학일…]은 학교 자율 성취기준 **예시**로 표시.

### 12/11 — 1·2권 부록: JSON·JSONL, 관계형 데이터베이스, Storage (이 저장소 코드 변경 없음)

- 사용자 요청(12-11): Supabase 의 관계형 DB·Storage 와 JSON·JSONL 설명이 두 책에 빠져 있어 부록으로 추가. 데이터베이스를 처음 배우는 고등학생도 이해하도록 쉽게, 그러나 용어는 정확하게.
- 1권 `D:\math20261127_wikidocs`: **U** `pages/15-9-data-basics.md`(데이터 흐름도, JSON 값 6종·직렬화, JSONL 과 그 까닭, 표·행·열·스키마·기본/합성/대리/자연 키·외래 키·참조 무결성·제약 조건·정규화·SQL(DDL/DML)·조인·UPSERT·인덱스·jsonb, PostgREST 주소↔SQL 표, RLS·Secret key, Storage 버킷·객체·경로, 그릇 고르기 표, 용어표. 실제 코드 `db/001_schema.sql`·`06_load_supabase.read_rows/post_rows`·`store.get/exceptions`·`images._fetch` 발췌와 설명), **M** `TOC.md`·`pages/15-appendix-troubleshooting.md`.
- 2권 `D:\math20261127_wikidocs_handon`: **U** `pages/10-10-data-basics-lab.md`(설치 없이 Python 만: 1 JSON → 2 JSONL → 3 표(SQLite) → 4 Storage, 실제 출력, SQLite↔PostgreSQL 오류 메시지 대응표, 연습 문제 5개와 답, 2차시 수업안), **U** `downloads/data-basics/`(step1~4·units.json·questions_sample.jsonl·broken.jsonl·그림 1장·README) + `downloads/data-basics.zip`(9파일 8KB), **U** `tools/make_data_zip.py`, **M** `TOC.md`·`pages/10-appendix.md`(구성·배울 것·이렇게 쓰세요)·`pages/10-4-book1-map.md`.
- 확인(12-11): step1~4 모두 실행해 책의 출력과 일치(제약 조건 오류 4종, UPSERT 뒤 문항 수 5 유지 등), 연습 문제 답 4개를 새 표에서 실행해 확인. 책이 가리키는 쪽은 이미 쓴 쪽(1권 09-3·10-3, 2권 02-2·07장·08-5·08-6)으로 맞춤. 앱 코드·테스트 변경 없음.
- 추가(12-11 사용자 요청): 실습 파일 전체 경로 표(`downloads` 폴더·zip·원본 폴더·본문·make_data_zip.py)와 `explorer`·`Expand-Archive` 명령을 2권 10-10 의 0절 '파일 위치'와 1권 15-9 '직접 해 보기'에 수록.

### 12/11 — 1권 남은 쪽 채우기 시작: 11장 완료 (이 저장소 코드 변경 없음)

- 사용자 요청(12-11): 1권 '작성 예정' 25쪽을 11-2 → 11-3 → 12장 → 13장 → 14장 → 15장 순서로 장별 작성.
- **M** `pages/11-2-run-server-local.md`: 세 실행 방법 비교, 준비, 환경변수를 창에만(값 대신 있음/없음 확인), `from_env`·`problems`, `[중단]` 메시지, `TUTOR_AUTH` 는 create_app 이 켬(AUTH_ON·STORE), curl.exe 주소별 응답표, 브라우저 확인 순서, `[로그인 거절] 사유=` 표, 포트 바꾸기, 끝낼 때·체험 모드 거부. 출력은 가짜 Supabase 주소로 실제 실행해 확인(키 없음).
- **M** `pages/11-3-unittest.md`: 482 OK(17.6초), `-v`·`-k`·`-f`, 실패 출력 읽기(저장소 밖 일부러 틀린 테스트로 실제 출력), 백슬래시 `` 함정, FakeStore·cookie_for·make_app·권한 테스트, mock 으로 그림·나이스, 파일 구성표(28개 파일 482개).
- **12장 완료**: `12-production.md`(흐름도·순서표·비밀 값 위치·DEPLOY.md 와 달라진 점), `12-1`(SQL 001~011 표, 멱등 문법, RLS·정책, answer_log·신고·학년도·010/011 마이그레이션, 확인 SQL), `12-2`(06 dry-run 실제 출력 5555·A+B 한 번에 주면 912 제외·B 912, validate·check_key·refresh 열, 07 퇴역·두 파일, 공개 SQL), `12-3`(버킷·경로 규칙·FIGURE_BASE_URL·LOCAL_MAP, 19_check_storage 를 가짜 Storage 서버로 실행: 1371 중 46 누락 탐지, 응답 코드 표), `12-4`(Space 설정·Dockerfile 줄별·Secret/Variable 표·Redirect URL·액자), `12-5`(deploy_hf.ps1 줄별·orphan 까닭·space/main 커밋 1개 152파일 vs main 50커밋 159파일, git diff 로 배포 확인, Logs 진단 줄 표, revert 되돌리기).
- 함께 고친 곳(틀린 것 바로잡기): **비밀 키 검사 명령**이 키 이름 설명 28줄에 걸려 '아무것도 안 나와야 함'이 거짓 → 키 모양 검사 `git grep -n -E "sb_secret_[A-Za-z0-9_-]{30,}|eyJ…|hf_…"` 로 교체(저장소 0줄·긴 가짜 키는 잡힘, PowerShell 확인): 1권 01-3·12-5·15-6(표 밖으로). 1권 01-5 환경변수 표에 NEIS_SCHOOL·NEIS_KEY·ALLOWED_NETWORKS·TRUSTED_PROXY_HOPS 추가. 1권 TOC·01-4(001~011, 파일 수 app 22·scripts 32·tests 29), 2권 05-stats·08-1('SQL 10개', 1권 12-1 제목).
- **앱 저장소 `DEPLOY.md` 는 고치지 않음(사용자 결정 필요)**: 0절 검사 명령(위와 같은 문제)·`Ran 76 tests`·3절 `git push space main`(지금은 deploy_hf.ps1)이 옛 내용.
- 남은 '작성 예정': 13장 첫 쪽·13-1~13-3, 14장 전체(7쪽), 15장 첫 쪽·15-1~15-5 → 17쪽.

### 12/11 — 1권 13장 완료 (이 저장소 코드 변경 없음)

- **M** `pages/13-operations.md`: 운영의 한 해 표(매일·신고·매주·학기·방학·학년말), 운영 원칙 네 가지, 개인정보 자료 두 가지(신고 CSV·내보내기 zip), 2권 09-1~09-5 연결.
- **M** `pages/13-1-report-triage.md`: 흐름도, `should_hide`(학생 2명·교사 1명·처리 중만 셈·하루 10건), `/admin/reports` 버튼·CSV 열(원본 번호로 로컬 찾기), `report_lookup.py`, 유형별 확인법·판정 4종, **12-08 실제 기록**(그림 8건=주소 공백·캐시, 원문자 2건=DB 뒤처짐, 보기 줄 바꿈=167문항 공통 → 화면 단계 `break_bogi`, CSV 에 source 없던 까닭=옛 배포, 신고 밖 결함 5개), 반영 명령(21·22 → A·B 따로 06 → 07 미리보기/`--apply` → Restart → 상태), 스킬의 '절대 하지 않는 것' 원문.
- **M** `pages/13-2-year-rollover.md`: 일정표, 앱(`audited` 로 ①·② 확인, `same_site`)과 DB(`rollover_purge` 이름·학년도 재확인, 한 트랜잭션, 상담 메모 먼저 지우는 까닭)의 이중 확인, `rollover_targets`, EXPORTS 필수/선택, 익명 통계 SQL, 남는 것/지워지는 것(010 의 `remote_access` cascade 포함), 비밀 값 교체(+`secrets.token_urlsafe(32)` 명령), **가이드 뒤 생긴 학교별 설정**(`NEIS_SCHOOL`·`ALLOWED_NETWORKS`·점심 카드), 명단 미리보기 10분 토큰, 테스트 30개 실제 실행 OK(0.126초). 실제 전환은 아직(2027-02 예정)이라고 명시.
- **M** `pages/13-3-checklist.md`: 세 층(Space·Supabase·데이터), `/healthz` 는 DB 를 보지 않음·와이파이 제한 예외, 시험 학생 계정 확인 순서, 잠드는 서비스 표(방학 중 Supabase 7일 일시 중지 주의), 로컬↔DB 대조(PowerShell 학년별 건수 실제 출력 h1 845·m1 2174·m2 2040·m3 1408 = 6467, 읽기 전용 SQL, 고친 문항 내용 대조), 매일·매주·매달·학기 점검표.
- 함께 고친 곳: 1권 **`12-5` Logs 표에 `[접속 제한] 교사 외부 접속 허락을 조회하지 못해 막았어요.`·`[급식 실패]` 두 줄 추가**(앱이 찍는 줄인데 빠져 있었음).
- 남은 '작성 예정': 14장 전체(7쪽), 15장 첫 쪽·15-1~15-5 → 13쪽.

### 12/11 — 학사 일정·와이파이 운영 상태 (코드 변경 없음)

- `cffd804` 배포 확인(space/main 과 app·configs·Dockerfile 차이 0), 010 실행됨(구분 색 표시), 학사 일정 105일 업로드 완료(사용자 직접 고친 CSV). 2025-05-24 줄은 사용자 확인 '오타 아님'. 제헌절은 2026-07-17 로 사용자가 고쳐 다시 올릴 예정(07-07 행은 '모두 지우고 바꾸기'로만 지워짐).
- 학사 일정 검사기가 **경고 없이 넘기는 경우**(고칠지 사용자 결정 대기): 닫히지 않은 따옴표가 뒤의 줄을 한 칸으로 삼킴, 이름에 쉼표가 있어 열이 5개 이상이면 이름이 잘림.
- 와이파이 테스트: 12-11 13시 예정이었으나 **2026-12-14(월)로 미룸**(사용자 12-11). 그때까지 `ALLOWED_NETWORKS` 를 넣지 않아 접속 제한은 꺼짐 → 학생·교사 모두 학교 밖(집·LTE)에서도 사용 가능. 코드 변경·배포 불필요(`app/server.py` 는 이 값이 있을 때만 NetworkGuard 를 붙임).

### 12/10 저녁 — ③ 학사 일정 CSV 업로드 · ④ 학교 와이파이에서만 접속 (사용자 승인, 테스트 먼저, 커밋 전)

- 사용자 결정(12-10): ③ 시험 기간은 통계에 '시험'으로 **표시**하고, '앱을 쓰지 않는 날'에도 **포함**(목표 달성률 분모·연속일·미접속에서 뺌) ④ 관리자는 어디서나, **교사는 관리자 허락(기한)이 있을 때만** 학교 밖 접속, 학생은 학교 안에서만.
- **U** `db/010_calendar_network.sql`: `calendar_exceptions.kind`(holiday·vacation·exam·event, 기본 holiday) + `remote_access`(email → allowed_users on delete cascade, until). 여러 번 실행 안전. **실행은 사용자**.
- **U** `app/school_calendar.py`: `/admin/calendar` — CSV `시작일,종료일,구분,이름`(영문 머리글·`2026.10.5` 형식·CP949 도) → 미리보기(저장 안 함, 겹친 날 안내, 문제 있으면 행 번호와 함께 막음) → '이대로 저장'(같은 날짜 덮어쓰기 또는 '모두 지우고 바꾸기'). 구분 낱말: 중간고사·기말고사→시험, 여름·겨울방학→방학, 공휴일·대체공휴일·재량휴업일→휴일, 행사·대회 등→행사. 한 줄 최대 120일·파일 최대 1000일. 감사 기록 `calendar_upload`(일 수만).
- **U** `app/network.py`: `ALLOWED_NETWORKS`(CIDR, 비우면 꺼짐)·`TRUSTED_PROXY_HOPS`(기본 1). `NetworkGuard` 가 /app·/me·/teacher·/admin 에서 역할별로 막음(로그인 화면·/healthz 는 그대로). 접속 IP 는 X-Forwarded-For **오른쪽에서 hops 번째**만 믿음(uvicorn `forwarded_allow_ips="*"` 는 맨 왼쪽=위조 가능 값을 쓰므로 쓰지 않음). 설정값을 못 읽으면 학생·교사 막음(관리자는 들어와 고칠 수 있음). 교사 허락 조회 60초 기억, 조회 실패는 막음.
- **U** `app/admin_network.py`: `/admin/network` — 켜짐/꺼짐, 허용 주소, '내 접속 IP'(프록시 경로 전체, 학교 안/밖), 교사별 외부 접속 허락(오늘 하루·7일·날짜 지정 최대 90일, 그날 23:59 KST 까지)·취소. 학생에게는 허락 불가. 감사 기록 `remote_grant`(일 수만, 이메일 없음)·`remote_revoke`.
- **M** `app/store.py`: `calendar_ready`·`calendar_rows`(010 전이면 모두 holiday)·`save_calendar`·`remote_until`·`remote_grants`·`grant_remote`·`revoke_remote`. `exceptions()` 를 1000행 넘어도 다 읽게(`get_all`).
- **M** `app/dashboards.py`: 관리자 메뉴 '📅 학사 일정'·'🏫 접속 제한', `/admin/stats` 에 '📅 앱을 쓰지 않는 날' 표(월별 앱을 쓰는 날, 시험 n일·방학 n일…), CSV 에 `앱사용일` 열, 새 화면 라우트 연결.
- **M** `app/server.py`: `ALLOWED_NETWORKS` 가 있을 때만 `NetworkGuard` 연결(체험 모드도 같음).
- **U** `tests/test_school_calendar.py`(23)·`tests/test_network.py`(25). 학교 저장소 433 통과, 체험 모드 서버로 학생/교사/관리자 × 학교 안/밖 확인(학생·교사 밖 403, 관리자 200).
- 문서: `practice/docs/연수_Supabase_구글_설정.md`·`practice/README.md` 의 SQL 001~009 → 001~010. 압축파일 다시 만듦(162개, 비밀 검사 통과), 풀어서 424 통과. 교재 2권 01-start·01-2·08-deploy·08-1 도 001~010 으로(1권 12-1 등은 개발 기록이라 그대로).
- 책(12-10 사용자 요청 "오늘 요청한 내용을 책에도"): 2권 새 쪽 `09-4-calendar.md`(CSV 만들기·미리보기·통계 읽기·핵심 코드)·`09-5-network.md`(공인 IP 확인과 LTE 실수·Secret `ALLOWED_NETWORKS`·`TRUSTED_PROXY_HOPS`·교사 허락·한계), 그림 `assets/09-4-*`(4)·`09-5-*`(5)는 압축파일 체험 모드를 `ALLOWED_NETWORKS=203.0.113.0/24` 로 띄워 캡처. 2권 TOC·09-operate·08-6 변수 표 갱신(TOC 08-1 제목 001~010 도 고침). 1권 새 쪽 `13-4-calendar-network.md`(개발 기록: 요청·결정·010·uvicorn 맨 왼쪽 값 문제·테스트가 잡은 오류 3개·공인 IP 확인 실수), 1권 TOC·13-operations 갱신.
- 2권 부록 10-6·10-7 추가(12-10 밤, 사용자 요청): `10-6-stats-terms`(다섯 질문, 표본·비교 집단·무작위·층화·군집·오염, p 값과 오해, 1·2종 오류·검정력·표본 수 표, 모수 vs 비모수 짝 표·순열 검정의 자리·리커트, d·신뢰구간(①의 어림 +0.8~+15.0%p), 함정 11가지, 결과 문장 읽기), `10-7-study-design`(참여 학생만 보는 설계의 문제, 설계 A 등급별 층화 무작위+대기자(명단으로 배정), 설계 B 6개 반 교대(멘토링), 표본 수, 측정 도구·일정, 등급 안 순열 검정 코드와 실제 실행 출력(앱 +6.1 대 대기 +3.4, d=0.37, p=0.138/전체 0.153), 앱으로 되는 것·안 되는 것, 윤리·승인, 보고서 점검표). 05-stats·TOC·10-appendix·10-4·01-1 연결. 2권 누계 약 308k자.
- 2권 부록 추가(12-10 밤, 사용자 요청): `10-3` 8절 네트워크 확인 명령(ipconfig·curl ipinfo·curl.exe 별명·사설/공인 IP·ping 쓰지 않음, 예시 주소만), `10-2` 증상 3줄, 새 쪽 `10-5-vibe-coding`(대화 한도·자동 요약·/context·/compact·/clear·/memory, 기억은 파일에, 계획→승인→테스트 먼저, 믿기 전에 확인 사례, 외부 쓰기는 사람이, 키·개인정보, 권한 창, Windows 함정, 하루 점검표). TOC·10-appendix·10-4·01-1 연결.
- 1권 10장 완료(12-10 밤): `10-login-roster`(전체 흐름·login_user 명단 이중 확인), `10-1-oauth`(PKCE 열쇠/자물쇠·exchange_code·서명 쿠키 위조/만료 실측·쿠키 속성), `10-2-guard`(callback·실패 로그 사유 표·wrong_host·iframe target=_top·순수 ASGI Guard·create_app 순서, test_auth 18 OK), `10-3-roster`(allowed_users RLS·handle_new_user·sync_roster·CSV 형식·08 dry-run 실측(가상 CSV)·스크립트 vs 관리자 화면 업로드 비교, test_roster 6 OK). 09-screens 의 'Starlette 앱' → 'FastAPI 앱(Starlette 기반)' 정정. 소스코드 변경 없음.
- 1권 09장 완료(12-10 밤): `09-screens`(Gradio /app vs HTML 대시보드 역할 분리·mount_gradio_app·Column 구성·queue 30), `09-1-card-flow`(gr.State ctx·view 사전·card_visibility·render_question·on_submit 교사 풀이 통계 제외·lambda 기본값 인자), `09-2-tutor-format`(Tutor·fix_math·break_bogi 12-08 신고·결과/요약 실측), `09-3-images`(12-08 실패 캐시·400 공백 두 번의 수정 이력, test_images), `09-4-dashboards`(라우트/순수 함수 분리·same_site·streak 실측·태권도 띠 실측·class_today 표, 95 tests OK), `09-5-report-button`(on_report_send 스냅숏·submit_report 결과 코드·unique 중복 방지·should_hide·Apps Script, 29 tests OK). 08-4 에 엔진 stuck → mentor_offer 보충. 소스코드 변경 없음.
- 1권 08장 완료(12-10 밤): `08-grading-engine`(결정형 판정 이유·Rules 표·엔진은 DB 모름·test_engine 31 OK), `08-1-grade`(grade 4단계·parse_choice_set·normalize_answer 표·_unitless/_as_fraction·accepted_answers 는 21 이 넣는 실제 예, ㉠=ㄱ 은 NFKC 덕분), `08-2-latex-sympy`(to_latex 순서·_group·_latex_to_expr 안전장치 4겹·_sym_equal), `08-3-pool`(Pool·usable_levels·로컬 12,788문항 실측 카드 124 열림/1 안 열림·얇은 단원 규칙 변경 이력 12-03 aac824e→12-07 ba036bd→12-08 9d27ba9 M33), `08-4-ladder`(next_question·record_answer·한 세션 따라가기 실측·종료 규칙·public_view 허용 목록·엔진 stuck 과 대시보드 stuck_items 차이). 소스코드 변경 없음.
- 1권 06장 완료(12-10 밤, 사용자 "1권 남은쪽 이어서 써줘"): `06-curriculum`(결과 표·단일 출처 그림), `06-1-units-yaml`(영역·단원 필드·pilot 과 load_units·test_area_names 5 OK), `06-2-standard-map`(매핑표 열·숫자 105행/54단원·medium 5줄·load_unit_map/normalize_one·보고서 읽기·집필 중 발견한 결함 기록), `06-3-seed-units`(gen_seed_units 실행 결과·validate 검사 4가지 일부러 틀린 YAML 실측 오류·DFS 순환 검사·002 SQL 멱등성과 do $$ 점검·난이도 low/mid/high·반영 순서). gen_seed_units 재실행 결과 동일(md5 c4fac2327a1d8655921002b49f759bc7). 소스코드 변경 없음. 1권 남은 뼈대: 08~12, 13-1~13-3·13 첫 쪽, 14, 15-1~15-5·15 첫 쪽.
- 2권 10장 부록 완료 → **2권 본문 01~10장 전부 완료**(12-10 밤, 사용자 "10장 진행해줘"): `10-1-workshop`(3시간·6시간 시간표, 진행자 준비물, 사전 안내문), `10-2-troubleshooting`(단계별 증상·원인·해결 표, 본문 근거만), `10-3-commands`(5절의 A·B 한 번에 06 명령은 08-5 가 '안 되는 예' 로 든 것이라 파일마다 따로로 고침, 9장 명령·테스트 수 추가), `10-4-book1-map`(각 쪽 '1권에서 더 보기' 를 모아 양방향 표), `10-appendix`. 함께 고친 것: 2권 테스트 수 376 → 424(현재 압축파일 실측), 1권 01-introduction 규모 표(테스트 파일 26·테스트 433, app 20·scripts 28 파일, 약 1만 4천 줄)·01-4 `Ran 433`. 2권 누계 약 283k자(≈A4 103쪽).
- 2권 09장 완료(12-10 밤, 사용자 "9장 남은쪽 진행해줘"): `09-operate`(관리자 달력·원칙), `09-1-reports`(학생 신고·자동 숨김 규칙·관리자 상세·판정은 직접 풀기·신고 CSV + `report_lookup.py` 실행 결과·`/report-triage`·Gmail 알림), `09-2-refresh`(손 보정 → 21 `ov_solution_md` → 06 `--refresh --with-solution --dry-run` 실제 출력, CONTENT_COLS, 07 퇴역은 DB 필요라 미확인 표시, 재시작이 필요한 까닭), `09-3-rollover`(①~④, 내보내기 zip 실제 파일 12개, 파기 범위·학교 이름 확인 SQL, 명단 미리보기). 그림 `assets/09-1-*`(6)·`09-3-*`(2) 체험 모드(포트 7872)에서 실제로 신고→숨김→문제 없음 처리하며 캡처. 2권 누계 약 267k자(≈A4 97쪽, 그림 제외).
- 교재 1권 03-1 공개 SQL 수정(사용자 승인): `verified = true` + 해설 있는 문항만, "처음 안내문은 틀렸고 나중에 고쳤다" 설명 추가.
- 운영 반영(사용자): ① SQL Editor 에서 010 실행 ② 커밋·`deploy_hf.ps1` ③ (와이파이 제한을 쓸 때) Space Variable `ALLOWED_NETWORKS`=학교 공인 IP, 필요하면 `TRUSTED_PROXY_HOPS` → Restart ④ 학교 와이파이에서 관리자로 `/admin/network` 를 열어 '학교 안' 확인, LTE 휴대폰 학생 계정으로 막히는지 확인.

### 12/10 — 교재 2권 본문 04~07장 (이 저장소 코드 변경 없음)

- 모두 `D:\math20261127_wikidocs_handon\pages` 의 책 페이지만 씀. 실행은 `dist\math-ai-tutor-2022.zip` 을 임시 폴더에 풀어서 함(이 저장소 무변경).
- 04장(담임: 오늘·반복 오답·상담 메모, `assets/04-*.png` 7장), 05장(관리자 통계·순열 검정, `assets/05-a-*.png` 9장), 06장(예시 데이터 04→21→22→sim→가상 학교, 효과 크기·시드 실험), 07장(실제 AI Hub: 07-2 `--school 중학교` 로 04·21·22, 07-3 단원 고르기).
- 07장 실제 데이터(중학교) 결과: 04 A 4820 / B 3819 / C 518 → 21 4752행(R4 제외 68, 해설 없음 421) → 22(9개 단원) 남김 1555 / 뺌 391. 21 뒤 A 가 10개 미만이라 그림 문항이 필요한 단원: M17·M22·M25·M26·M30·M33. M33 은 A 2 + B 5 = 7 로 열리지 않음.
- 책에 넣은 보조 스크립트(연수생이 프로젝트 폴더에 저장해 쓰는 것, 저장소에는 없음): `split_elem.py`(06-3), `school_stats.py`(06-5), `unit_grade.py`·`pick_units.py`(07-3, 단원 골라 A·B 파일을 따로 저장).
- 08장(내 학교에 배포, 08·08-1~08-6, 약 40k자): Supabase 키 3개·SQL 001~009·003 트리거, 명단 08_import_roster(가짜 CSV 로 --dry-run 검사 결과), 구글 로그인 두 단계 복귀·PKCE(가짜 Supabase 주소로 서버를 띄워 /login/start·wrong_host·healthz 확인), 내 PC 시험(`python -m app.main` 에 07장 중1 파일 → 중학교 복습 영역 하나·단원 13개 캡처), 그림 먼저·`check_figs.py`(가짜 Storage 서버로 시험)·06 을 파일별로·공개 SQL, Space 변수·Dockerfile·deploy_hf.ps1·Logs. 그림 `assets/08-login·08-login-denied·08-local-area·08-local-cards.png`.
- 2권 누계 약 237k자(≈A4 86쪽, 그림 제외, 뼈대 쪽 포함).
- (12-10 사용자 요청) 책 이름 변경(최종): 「수학 비서 1권」·「수학 비서 2권」(표지 제목 "수학 비서" + 배지 1권/2권), 부제 "적응형 문항 엔진과 결정형 채점으로 만드는 학교 AI 튜터". 표지 새로 만듦(두 저장소 같은 `tools/make_cover.py --book 1|2`: 크래프트지 바탕·파란 볼펜 선화 아이콘·짙은 갈색 입체 제목·연두 형광펜·하단 '초등학교 ∞ 중학교 ∞ 고등학교'), `cover_prompt.md`·README·제목 언급 갱신. 위키독스 사이트의 책 제목은 사용자가 바꿈.
- (12-10 사용자 요청) ③ 관리자 학사 일정 CSV 업로드 ④ 교내 와이파이에서만 접속 → 같은 날 저녁 구현(위 절).

### 12/09 — 교재 2권 표지·목차, demo.ps1 한글 깨짐 수정

- 연수 시험(사용자)에서 `scripts\demo.ps1` 의 한글 안내가 깨짐(PowerShell 5.1 이 BOM 없는 UTF-8 .ps1 을 cp949 로 읽음) → **M** `scripts/demo.ps1` UTF-8 BOM 추가, `tests/test_demo.py` 에 BOM 확인 테스트, 압축파일 다시 만듦(안에도 BOM 확인).
- 교재 2권 추가(사용자 요청): `tools/wikidocs_book_prompt.md`(표지·목차·pages 뼈대 만드는 프롬프트), `pages/01-start.md` 전체 흐름도(일의 흐름·데이터 흐름), 새 쪽 `01-5-env-settings.md`(설정 위치 목록 + 환경변수 20개: 값 예·넣는 곳·코드에서 읽는 곳·쓰임), `07-1-apply.md`(AI Hub 경로 aihub.or.kr > AI 데이터찾기 > 교육 > 조회 > 데이터 > 파일 목록(API다운로드) > AI허브 shell다운로드, aihubshell 은 bash 스크립트 v0.6 → Git Bash, -mode l / l 71859 / d, AIHUB_APIKEY, 조각 합치기, 필요한 zip 만 Expand-Archive), `10-3-commands.md` 명령 모음 표. TOC 54쪽. 데이터셋 키 71859 는 사이트에서 직접 확인 못 함(이 환경에서 AI Hub 접속 불가) → 책에 확인 단계를 넣음.
- 교재 2권 본문 03장(03~03-5, 멘토·멘티 협동학습) 작성: 체험 모드에서 멘토 장면을 실제로 재현해 캡처(`assets/03-*.png` 8장) — 1반 학생이 같은 문제를 세 번 틀려 반복 오답 → 같은 반 검은띠·신청 멘토(류지율·안결주) 안내 → 배웠어요 기록, 3반(연결 꺼짐)은 "선생님이나 친구에게" 안내, 검은띠 학생의 멘토 신청, 담임 켜기·끄기. 사용자 설계 문서(docs/mentor_mentee_가르치면_배운다.md, 멘티_멘토요청_조건과_절차.md)의 기준(5조건, 순위표 없음, 알림 없음)과 맞춤. 수업 운영 아이디어·안내 문구 예시 포함. 코드 변경 없음.
- 교재 2권 본문 02장(02~02-5) 작성: 체험 모드를 실제로 띄워 Edge(헤드리스, CDP)로 학생 세션(카드→풀이→오답→두 문제 뒤 재도전→결과·내 기록)과 담임·관리자·통계 화면을 캡처해 `assets/02-*.png` 15장. **캡처 중 발견·수정**: 체험 모드 학생 화면에 "공개된 문제가 없어요"만 나옴(예시 문항이 모두 draft) → **M** `app/demo.py` `setup()` 에 `STUDENT_POOL=draft` 기본값(빈 값을 직접 주면 존중), **M** `tests/test_demo.py` 테스트 추가(그림 폴더 설정 원복 포함). 이전 시험은 응답 코드만 봐서 놓쳤음. 테스트 학교 385·연수생 376 통과, 압축파일 다시 만듦, 문서의 375→376.
- 교재 2권 본문 01장(01-1~01-4) 작성: 새로 푼 압축파일에서 실제 실행한 출력 사용(테스트 Ran 375 OK, git 첫 커밋 98파일, 같은 곳 재압축 오류와 -Force). 가상환경(.venv) 권장으로 바꾸고 **M** `practice/README.md` 명령 상자·3단계에 `python -m venv .venv` · `Activate.ps1` 추가, 압축파일 다시 만듦. 연수 테스트 수 374→375(BOM 테스트) 반영, 2권 목차 제목에서 숫자 뺌. 주의: 연수생 폴더 시험 중 가상환경 없이 `pip install -r requirements.txt` 를 실행해 이 PC 전역 패키지가 고정 버전(gradio 6.32.0 등)으로 설치됨 — 학교 저장소 테스트 384 통과 확인.
- 교재 1권에도 같은 내용(사용자 요청): `tools/wikidocs_book_prompt.md`, `01-introduction.md` 전체 흐름도(01~15장·데이터 흐름), 새 쪽 `01-5-env-settings.md`, `03-1-download.md` 에 AI Hub 메뉴 경로 + "2-1. aihubshell 로 내려받고 압축 풀기", 새 쪽 `15-6-commands.md`(장별 명령 표). 1권 TOC 79쪽.
- 교재 2권 「선생님이 만드는 수학 AI 튜터 실습편」: 사용자가 만든 저장소 `D:\math20261127_wikidocs_handon`(clone 되어 있음)에 README·TOC(10장 53쪽)·pages 뼈대 53개(배울 것·명령·1권 연결, 01-2·02-1 에 Expand-Archive 명령)·표지(`tools/make_cover.py`, 파랑 바탕 1권과 짝)·`tools/cover_prompt.md`·`.gitignore`. 커밋·push 는 사용자.

### 12/09 — 실습 압축파일 4단계: `math-ai-tutor-2022.zip` 만들기 (커밋 전)

- **U** `scripts/make_practice_zip.py`: `python scripts\make_practice_zip.py` → `dist\math-ai-tutor-2022.zip`(2.6 MB, 156개, 맨 위 폴더 하나). 넣는 것: app·scripts·db·configs·tests·assets·Dockerfile·requirements·AGENTS.md·.gitignore·.dockerignore·`.claude/skills`·`tools/review/aihub_ov_all.py`·`report_lookup.py` + `practice/` 연수생 파일 + 새로 만든 `practice_data/`. 빼는 것: data/, 손 보정 묶음·`elementary_ov1.py`(AI Hub 지문 조각), 학교 운영 문서(docs/, PROJECT_STATUS, DEPLOY), 사진·안내물, 만드는 도구와 그 테스트. 검사(걸리면 안 만듦): Supabase secret·publishable 키, JWT, HF 토큰, 실제 프로젝트 주소 모양, 이 PC 의 git 이름·이메일·원격 아이디(스크립트에 적지 않고 실행 때 읽음). 테스트 속 '아이디@gmail.com' 은 압축파일 안에서만 `admin.example@gmail.com` 으로.
- **U** `practice/`: 연수생용 `README.md`(압축 풀기→설치→테스트→git init/push, 체험 모드, 데이터 실습 명령·예상 결과, 실제 AI Hub 로 바꾸는 법, 폴더 지도), `PROJECT_STATUS.md`(빈 틀), `.env.example`(이름만), `docs/연수_Supabase_구글_설정.md`(각자 Supabase·구글·명단·로컬 로그인·06 적재·Storage 그림·Space 배포 7단계).
- (사용자 요청) 연수생 README 의 압축 풀기·체험 모드에 `Expand-Archive` → `cd D:\연수\math-ai-tutor-2022` → `pip install` → 테스트(374 OK) → `scripts\demo.ps1` 명령을 반드시 기록. 탐색기 '압축 풀기'의 폴더 겹침, 다른 git 저장소 안에 풀지 말 것, 다시 풀 때 `-Force` 안내. `test_practice_zip` 이 README 에 이 명령이 있는지 확인.
- **U** `scripts/demo.ps1`: 가상 학교 없으면 만들고, 그 창에서만 운영 Supabase 변수 빼고 `DEMO=on` 실행, 끝나면 DEMO 지움.
- **M** `app/data_source.py`: `default_local()` — 실제 적재 파일(data/)이 없으면 예시 문항(practice_data/norm)을 기본으로(학교 PC 는 그대로 12,788문항 확인). 연수생 저장소에서 `python -m app.main`·화면 테스트가 바로 돎.
- **M** `.gitignore`: `!.env.example`, `!practice/.env.example`, `dist/`.
- **U** `tests/test_practice_zip.py` 9개 + `tests/test_demo.py` 기본 문항 3개. 전체 **383개 통과**.
- 연수생처럼 검증: 압축을 다른 폴더에 풀어 테스트 **374개 통과**(만드는 도구 테스트 9개 제외), `scripts\demo.ps1` 로 체험 모드 실행 → 관리자 `/admin/stats`·담임 `/teacher`·학생 `/me`·`/app/` 200, 담임·학생의 통계 403.
- 사용자 확인 필요: 원본 저장소(GitHub)에 `tests/*.py` 의 관리자 시험용 이메일(사용자 gmail)과 `tools/review/elementary_ov1.py`(AI Hub 지문 조각, .gitignore 대상 아님)가 들어 있음. 압축파일에는 없음.

### 12/09 — 문서: 집에서 작업 이어 하기 (사용자 요청으로 docs 추가)

- **U** `docs/010_집에서_작업을_이어서_하려면.md`: ① 학교 PC 재부팅 뒤 Claude 와 대화하기까지(폴더 `D:\math2026113-_pdf` 열기 — memory 가 경로에 묶임, 상태 확인, 작업별 준비, Supabase 키는 창 안에만 있어 재부팅 시 사라짐) ② 집 노트북 환경 만들기(떠나기 전 커밋·push·데이터 복사, 설치, 같은 폴더 구조, clone, 패키지, 데이터, 배포 원격, memory·`CLAUDE.md` 옮기기, 마칠 때 반대로) ③ 자주 막히는 곳. 확인: Supabase 키 3개는 Windows 환경 변수·프로필·`.env`·VS Code 설정 어디에도 없음(창 안에만). `CLAUDE.md` 는 저장소 바깥이라 따로 복사해야 함.

### 12/09 밤 — 실습 압축파일 3단계: 관리자 통계 `/admin/stats` (커밋 전)

- **U** `app/stats.py` (순수 함수): 반×월 표(참여율·정답률·목표 달성률·멘토링, 학교 날짜는 학기 시작~오늘만 셈), 학년×월 표, 순열 검정(5000번·양쪽·시드 고정), Cohen's d, 해석 문장(10건 미만 경고, p<0.05 라도 '단정할 수 없음' 안내), 멘토링 효과 = 도움 받은 학생 vs **멘토 연결 꺼진 반의 같은 상황(한 날 한 단원 2문제 이상 틀림)** 비교 집단(평균 회귀 덜어 냄, 앞뒤 기록 충분한 첫 날), 반 비교(첫 달→마지막 달 학생별 정답률 변화), SVG 꺾은선(dataviz 팔레트 1~3번, 축 하나, 범례+겹치지 않는 끝점 이름표, 점 tooltip, 정수 눈금, 진행 중인 달 '*').
- **M** `app/dashboards.py`: `/admin/stats`(그래프 4개·표로 보기·효과 분석·학년 선택), `/admin/stats.csv`, 관리자 메뉴 '📊 통계'. **M** `app/store.py`: `mentoring_all()`. **M** `app/demo.py`: `term_start` 도 날짜 이동.
- **U** `tests/test_stats.py` 19개. 전체 **371개 통과**.
- 체험 데이터 결과(Edge 화면 캡처로 확인): 효과 ① 도움 89건 55%→61%(+6.8%p) vs 비교 86건 55%→54%(-1.1%p), 차이 +7.9%p, p=0.032, d=0.33 / ② 반 비교 켜진 반 39명 +15.9%p vs 꺼진 반 20명 +8.8%p, p=0.098(유의하지 않음) — 넣은 효과가 있어도 표본이 적으면 검정이 못 잡는다는 교육 사례.
- 처음 구현에서 찾아 고친 것: 비교 집단이 첫 '틀린 날'의 앞 기록이 모자라면 학생을 통째로 빼서 잘하는 학생만 남던 문제(전 86% → 55%로 맞춰짐), 진행 중인 달·학기 첫 달 목표 달성률이 한 달 전체로 나눠 낮게 나오던 문제, 그래프 글자 작음·이름표 겹침·소수 눈금.

### 12/09 밤 — 실습 압축파일 2단계: 체험 모드 `DEMO=on` (커밋 전)

- **U** `app/demo.py`: `DemoDB`(메모리 안 PostgREST 흉내: eq/neq/in/gt/gte/lt/lte/is, select·order·limit·offset, POST 기본값·on_conflict upsert·중복 409, PATCH/DELETE, rpc 기본값)를 `Store` 의 http 자리에 끼움 → 대시보드·풀이 화면 코드는 운영과 같음. `shift_dates`(마지막 기록이 이번 주가 되게 7일 단위 이동, 요일 유지). 체험 로그인 `/login`(관리자·담임·학생 반별 목록)·`/demo/login?email=`(실제와 같은 서명 쿠키)·`/logout`. `setup()` 이 문항(practice_data/norm)·그림(practice_data/figures) 위치를 잡음. 쓰기는 메모리에만(서버 끄면 사라짐).
- **U** `scripts/make_demo_school.py`: 예시 문항(04→21→22, `--units M17,M22`) + 가상 중1 3개 반(학생 75·담임 3·관리자 1, `.invalid` 이메일), 2026-09-01~11-30 평일(추석·한글날 제외)을 실제 엔진으로 풀이 → `practice_data/demo_school/db.json`(약 3.6 MB, 풀이 13,507줄·멘토링 385번). 1·2반 멘토 연결 켜짐, 3반 꺼짐. 도움 받은 단원 실력 +0.5 '효과'를 생성기가 넣었음을 `_about`·화면에 밝힘. 결정적(같은 seed → 같은 파일).
- **M** `app/server.py`: `DEMO=on` 이면 `demo.setup()`·`demo.routes` 사용, 대시보드에 체험 Store 전달. 꺼져 있으면 이전과 같음.
- **M** `app/main.py`: 로그인 모드의 `STORE` 를 체험 모드면 `demo.store()` 로.
- **M** `app/dashboards.py`: 체험 모드일 때만 화면 위 안내 한 줄(`_demo_banner`), `import os`.
- **U** `tests/test_demo.py` 23개. 전체 **352개 통과**.
- **안전장치(사용자 승인)**: `demo.refuse_on_production()` — `SUPABASE_URL`·`SUPABASE_SERVICE_KEY`·`SUPABASE_PUBLISHABLE_KEY` 중 하나라도 설정된 서버에서는 `DEMO=on` 이어도 중단(`setup()`·`main.py` 에서 먼저 검사). 운영 Space 에 실수로 DEMO 를 넣어도 체험 로그인이 열리지 않음. 실제 실행으로 중단 메시지 확인.
- 실행 확인(로컬 7871 포트): `/login` 체험 안내·계정 목록, 담임 `/teacher`(25명 현황·띠·상담 후속), 관리자 `/admin`(반별 7일 참여 20·23·21), 학생 `/me`(달력·단원 띠), `/app/` 200, 학생의 `/admin` 403.
- 실행법: `python scripts\make_demo_school.py` → `$env:DEMO = "on"; python -m app.server` → http://localhost:7860

### 12/09 밤 — 교사 연수용 실습 압축파일 `math-ai-tutor-2022.zip` 1단계: 예시 데이터 (커밋 전)

- 사용자 승인(12-09): ① 예시 데이터 내장 + 실제 AI Hub 는 `--root` 만 바꿔 선택 ② 체험 모드 `DEMO=on` + '각자 Supabase·구글 설정' 따라 하기 문서도 따로 ③ `/admin/stats` 학년·반·월별 그래프·CSV + 멘토링 전후·반 비교 순열 검정(관찰 자료라 인과 단정 금지 안내) ④ 압축파일·저장소 이름 `math-ai-tutor-2022`.
- **U** `scripts/make_practice_data.py`: AI Hub 와 같은 폴더·파일 이름·JSON 구조의 예시 데이터 생성(원본 글 미사용, 단원 틀에 숫자를 바꿔 만들고 정답은 계산). 단원 8개(E01·E25·M04·M10·M17·M22·U04·U12) × 20 = 160문항, M17·M22 절반은 그림 문항(좌표평면·평행선 그림 PNG). 원천 PNG 아래쪽에 정답·풀이가 찍혀 있음. 연습용 결함을 정해진 자리에 넣음(소문항 번호·정답 번호 빠짐·주관식 정답 앞 번호·소수점 띄어쓰기·HTML/표·오답 상자 빠짐·원본 번호·해설 없음·밀린 숫자). zip 시각 고정이라 매번 같은 바이트. 결과(기본 `practice_data/`, 약 1.8 MB): 04 → A 114·B 20·C 26, 21 → R1 6·R2 12·R6 6, 22 → B 16 남김(해설 없음 4 뺌).
- **M** `scripts/22_aihub_b_figures.py`: `--raw`(원천 '1.데이터' 폴더), `--fig-dir`(그림 폴더) 인자 추가. 기본값은 이전과 같음(변경 뒤 기본 실행 결과가 `aihub_B_sel.jsonl` 과 바이트 단위로 같음을 확인).
- **U** `tests/test_practice_data.py` 9개(폴더·이름·JSON 구조, 원천·라벨 짝, 결정성, 등급·단원·단원별 10개 이상, 생성기 정답과 정규화 정답 일치·자기 채점, 결함 표시, 21 규칙, 22 그림 자르기). 전체 **329개 통과**.
- **M** `.gitignore`: `practice_data/` 제외(생성기로 다시 만들 수 있음, 압축파일에는 생성해서 넣음).
- 다음: ② 체험 모드(가상 학교 3개 반×25명·3개월 기록 생성 포함) → ③ `/admin/stats`·효과 분석 → ④ `scripts/make_practice_zip.py` → ⑤ 책 수정·연수 진행안·Supabase 따라 하기 문서.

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

- 자체 테스트: `python -m unittest` → **482개 통과** (2026-12-11, 작업 트리 기준: 점심 카드·나이스 학사일정·일부 학년 시험 규칙 포함). 테스트는 FakeStore·DemoDB 등 가짜 저장소를 쓰며 운영 DB 검증은 아님.
- HF Space 배포본: `space/main` = `52cf5cb deploy 2026-12-11 10:58` — app·db·tests 가 `eaac015` 와 같음(점심 카드 + 나이스 학사일정 + 일부 학년 시험=시험 배포됨).
- 사용자 완료(12-11): Supabase `011` 실행, Space Variable `NEIS_SCHOOL` 추가, `MEAL_SCHOOL` 삭제.
- 미확인: 운영 화면 나이스 미리보기 건수(키가 있으면 170건 안팎)·저장 여부, 변수 바꾼 뒤 점심 카드 표시.

## 7. 해결되지 않은 문제

1. ~~자연어로 시작하기 입력상자가 입력되지 않음~~ → **해결됨** (실제 수정 851d6bd 12-07, 이후 모양 변경 커밋 c0d931b·53044ed: `intent_query` 에 `interactive=True`, `intent_query.submit(natural_start, …)` 연결, '찾아서 시작'은 입력칸 안 버튼). 12-09 코드로 확인.
2. ~~`d:\math2026113-_pdf\PROJECT_STATUS.md]` 잘못된 파일~~ → **해결됨**(12-11): 12-03 요청 문구 10줄만 든 파일임을 확인, 사용자가 VS Code 탐색기에서 삭제.
3. **운영 DB·배포가 로컬 보정본보다 뒤처짐** (12/08 신고로 드러남): 신고된 정답이 원본 `aihub_A.jsonl` 값이고, 산점도 그림이 화면에 안 나옴. 배포된 `/admin/reports.csv` 에 `source_ref` 열이 없어 앱도 예전 버전으로 보임. 확인 SQL·순서는 `data/review/report_triage_20261208.md`.
4. 운영 확인이 필요한 항목(미확인): Storage `figures/aihub/b/` 그림 950장 업로드 여부, `db/007_mentoring.sql` 실행 여부(12/04 Codex 기록상 RLS 확인됨), A 세트 23차 보정분 `06 --refresh --with-solution` 반영 여부.
5. **책을 쓰며 찾은 앱·스크립트 한계 (12-10, 코드 미변경, 고칠지 사용자 결정 대기)**
   - 멘토 연결 스위치(`class_settings`)는 덮어쓰기라 켜고 끈 이력이 없음 → 통계의 켬/끔 비교는 현재 상태로만 분류.
   - `22` 는 `solution_missing` 등 SKIP_FLAGS 를 손 보정보다 먼저 봐서, 해설 없는 그림 문항은 손 보정으로 살릴 수 없음.
   - `21` 은 `--out` 폴더가 없으면 오류(만들지 않음).
   - `06` 은 한 번 실행 안에서 추가 열 구성이 다른 행을 뺌 → A(추가 열 없음)와 B(`figure_paths`)를 한 파일에 섞거나 `--file` 에 함께 주면 뒤쪽 B 문항이 "추가 열 구성 불일치"로 제외됨. 파일별로 따로 실행하면 정상(책 07-3 에 안내).
   - `22` 기본 `--units` 에 M25·M30 이 없음(기본값으로 돌리면 두 단원 카드 안 열림).
   - 1권 04-1·15-6 의 `04 --root $D`(학교급 없음)는 초등까지 받은 폴더에서 돌리면 초등이 섞임. 1권은 고치지 않는 원칙이라 2권에서 `--school` 을 항상 붙이도록 안내.
   - ~~연수 문서 6단계 A·B 한 번에 적재~~ → **12-10 수정**: 그림 먼저 → A·B 파일별 06(빠졌으면 B 만 다시 실행하면 16개 들어감) + 공개 SQL 보정. 압축파일 다시 만듦(156개, 비밀 검사 통과), 학교 385·풀어서 376 통과, 풀어서 문서 명령 dry-run A 114·B 16 제외 0 확인.
   - ~~공개 SQL~~ → **12-10 수정**(DEPLOY.md·docs/01·02·03 에 `verified = true` + `coalesce(solution_md,'') <> ''`). 1권 03-1 도 12-10 저녁 수정(사용자 승인, 고친 사실을 본문에 적음). 원래 기록: `docs/01_작업절차서_수학AI튜터.md` 12절·`docs/02_…`·`docs/03_…`·1권 03-1 의 `update questions set status='published', rights_status='cleared' …` 는 001 의 게시 조건(`verified` 참·`solution_md` 있음)을 채우지 않아 실패(적재 행은 모두 verified=false). SQLite 로 같은 CHECK 를 재현해 확인(실제 DB 에서는 미실행). 2권 08-5 에 `verified = true` + 해설 있는 문항만 공개하는 SQL 안내. 운영은 `STUDENT_POOL=draft` 로 보여 주고 있는 것으로 보임(미확인).
   - `08_import_roster.py` 는 UTF-8 CSV 만 읽음(엑셀 기본 CP949 면 UnicodeDecodeError). 관리자 화면 업로드(`app/roster.decode_csv`)는 CP949 도 읽음.
   - `allowed_users`·`classes` 의 `grade` 가 1~3 만 허용 → 초등학교(4~6학년) 명단은 넣을 수 없음.
   - **`04_normalize_aihub.py` 의 `load_unit_map` 이 같은 코드의 줄을 덮어씀** (12-10 1권 06-2 집필 중 발견): `standard_unit_map.csv` 에 같은 2022 코드가 두 줄(`9수01-02` high 182 / medium 1, `10공수1-01-02` high 24 / medium 21)이라 사전에서 뒤의 medium 줄이 이김 → 보고서 '신뢰도 낮음' 292개(M02 183·U02 45·U08 30·U06 18·U11 16), 실제 판단 필요는 약 86개. 같은 코드 쌍은 모두 같은 단원이라 **단원 배정은 영향 없음**(검토 표시·보고서 숫자만). 고친다면: 테스트 먼저 → 중복 코드는 신뢰도 높은 줄(또는 problem_count 큰 줄) 사용, 단원이 다르면 오류로 멈춤. 사용자 승인 대기.
   - `engine.next_question` 의 `seen`(예전에 푼 문제 피하기)을 화면(`app/tutor.py` `current`)이 넘기지 않음 → 같은 단원을 다시 고르면 지난번 문제가 다시 나올 수 있음(12-10 1권 08-4 집필 중 확인). 또 `engine.py` 첫 주석의 '문항이 없는 난이도는 thin:<난이도>' 와 달리 `start_session` 은 min_pool(10) 미만인 난이도마다 thin 표시. 고칠지 사용자 결정 대기.
   - `reports.notify` 는 HTTP 상태만 보고 성공 판단 → Apps Script 는 TOKEN 이 틀려도 200 + 'forbidden' 을 돌려주므로 메일이 안 와도 `[알림 실패]` 가 안 찍힘(12-10 1권 09-5 집필 중 확인, 책에 확인 순서 안내). 고칠지 사용자 결정 대기.
   - `08_import_roster.py` 는 관리자 줄(name=admin)이 없으면 멈춤 → 학생 CSV 만 따로 올릴 때도 교사 CSV 를 함께 줘야 함(관리자 화면 업로드는 해당 없음, 12-10 1권 10-3 에 안내).
   - `17_ebsi_build_load.py` 는 해설 `visual_check='stale'` 을 보지 않고 모든 문항에 verified 를 붙임 → stale 이 남아도 적재 파일이 만들어짐(12-14 발견, 9문항은 재대조로 해소). 17 에서 stale 이면 멈추게 할지 사용자 결정 대기.
   - **EBSi 원본 문항 이미지에 다음 쪽 머리글·쪽 번호가 붙음** (12-14 1권 14-5 집필 중 발견): `15_ebsi_figures.segment_bbox` 가 '단답형'·'확인 사항' 줄만 빼고, `is_page_number` 는 아래쪽 12% 숫자만 봄 → 고3 A4 선택과목 첫 쪽의 '제2교시 5지선다형'·'(확률과 통계)'·위쪽 쪽 번호가 둘째 조각으로 붙음. 두 조각 문항 73개(고3 22번 42·23번 30, 고2 2026_06 23번 1)의 둘째 조각은 모두 그 문항 내용이 아님. 그중 **31문항**(고3 22번 24·23번 7)은 그림 없는 B등급이라 학생 화면 '원본 문항'에 그대로 보임. 본문 텍스트는 정상. 고친다면: 머리글·위쪽 쪽 번호 제외 + 그 문항 글자가 없는 조각 버리기 → 이미지 재생성·Storage 재업로드(사용자). 사용자 결정 대기.
   - ~~EBSi `2023_03_hs1_q05` 보기 그림 결함~~ → **12-14 밤 코드로 해결(A안, 배포 전)**, 같은 모양 `2020_03_hs1_q14` 포함. 원래 기록: **EBSi `2023_03_hs1_q05` 보기 그림에 번호 없음·순서 섞임** (12-14 운영 비서 리허설 C 에서 발견, 지휘자가 직접 확인): 보기 ①~⑤ 가 모두 산점도인데 `figure_paths` 가 `q05_fig1.png`(①③⑤ 세 개)·`q05_fig2.png`(②④ 두 개)이고 그림에 번호가 없음, 보기 글자는 '① ' 처럼 빈칸. `app/main.py` 는 figure_paths 가 있으면 원본 문항 이미지(`q05.png`, 번호 있음) 대신 두 그림을 이어 붙여 보여 줌 → 학생 화면에 번호 없는 산점도 5개가 ①③⑤②④ 순서(정답 ② 는 네 번째). 12-08 신고 dfc3628e('보기에 산점도 그림이 없어요')와 관련 추정. 고친다면: 이 문항만 원본 문항 이미지로 보이게(figure_paths 비우기) 또는 번호 넣어 다시 자르기 → EBSi 수정이라 계획·승인(R4)·h1~h3 회귀. 비슷한 '보기가 그림' 문항이 더 있는지 미확인. 사용자 결정 대기.
   - **`app/images.py` 의 `LOCAL_MAP` 에 `ebsi/h1/` 만 있음** (12-14 확인): `FIGURE_BASE_URL` 없이 내 PC 에서 띄우면 고2·고3 EBSi 그림이 `[그림 실패] FileNotFoundError`. 운영(Storage)은 영향 없음. 고칠지 사용자 결정 대기.
   - 15번을 다시 돌리면 고1 문항 전체 조각 15장이 저장본과 다름(위 경계 0.5~4pt 위로, 눈으로 보이는 차이 없음): 고1 그림을 만든 뒤 `segment_bbox` 에 '구간 위 24pt 글자' 규칙이 들어온 것으로 보임. 고2 는 1,321장 모두 같음. 저장본은 바꾸지 않음.
   - **고3 해설 그림 11장 빠짐** (12-14 발견 → 같은 날 Claude 쪽 반영 완료): `13.header_bottom` A4 경계 115→85 뒤 18 미재실행으로 쪽 맨 위 해설 그래프 누락(7회차 9문항). 반영: 7회차 `data/ebsi/figures/<회차>/s*_fig*.png`·`_solution.jsonl` 교체(백업 `data/ebsi/_bak/solfig_hdr85_20261214_180457`, 2021_11·2023_11 제외), regress h1·h2·h3 바뀐 문항 0 → install(백업 `_bak/20261214_181342`) → 17 --grade 3(1260행, 바뀐 곳 = 해설 그림 경로 9 + h3 stale→verified 4). **U** `data/ebsi/load/ebsi_h3.jsonl`, 새 `data/ebsi/load/ebsi_h3_update_20261214.jsonl`(13행, dry-run 13/제외 0), 업로드용 `data/ebsi/_upload_20261214/ebsi/h3/`(15장: 새 11 + 2024_06 번호 밀린 4). **사용자 남은 일**: ① Storage `figures/ebsi/h3/<회차>/` 에 15장 업로드(2024_06_hs3 의 s20_fig3·4, s21_fig3·4 는 기존 파일 교체) ② `06 --file data\ebsi\load\ebsi_h3_update_20261214.jsonl --refresh --batch 50` ③ `19_check_storage.py --grade 3` → 정상 2046 기대 ④ 앱에서 2024_06 고3 20번 해설 그림 6장 확인.
   - **고3 평가원 18회차(540문항) `intent` 비어 있음** (12-14 1권 14-6 집필 중 확인): `17.intent_of` 정규식이 `[출제의도]` 괄호 형식·'…한다.' 끝맺음만 찾음, 평가원 해설은 '출제의도 :'·'…있는가?'. 앱은 intent 열을 아직 쓰지 않아 화면 영향 없음. 고칠지 사용자 결정 대기. 또 `verify_note` 날짜가 코드에 '2026-12-01' 고정.
   - EBSi 집계 표(`coverage_ebsi*.csv`, `coverage_all.csv`)는 초등 단원 추가(12-09) 전 것이라 다시 만들면 E01~E48 0행 48줄이 붙음(숫자 동일, 12-14 재실행 비교 후 원래대로 되돌림). `coverage_ebsi_h3.csv`·`coverage_all.csv` 끝에는 Excel 로 붙인 합계 행이 있음(20 은 unit_id 빈 줄을 건너뛰어 영향 없음). 초등은 `data/aihub_elementary/coverage_after.csv` 로 따로.
   - `19_check_storage.py` 는 `FIGURE_BASE_URL` 에 `.rstrip("/")` 만 하고 `.strip()` 을 안 함(앱 `images._base_url` 은 `.strip().rstrip("/")`). 12-14 1권 15-1 집필 중 확인, 사용자 결정 대기.
   - `06 --refresh` 는 `figure_path` 를 보내지 않음(`CONTENT_COLS` 에 없음) → `SUPABASE_EBSI_COLUMNS` 가 꺼진 DB 에서는 이미 있는 문항의 그림 경로를 고칠 수 없음. 운영은 on 이라 `figure_paths` 로 반영돼 지금 영향 없음. 12-14 1권 15-3 집필 중 확인, 코드 미변경.
   - `07_retire_missing.py` 는 DB 에서 `status in (draft, review)` 만 읽음 → `published` 로 바꾼 AI Hub 문항은 파일에서 빠져도 퇴역 안 됨. 지금은 `STUDENT_POOL=draft` 운영이라 영향 없음. 12-14 1권 15-5 집필 중 확인, 코드 미변경.
   - `18_ebsi_solution_figures.py` 는 실행 때 회차 폴더의 `s*_fig*.png` 를 모두 지움 → 2021_11_hs3·2023_11_hs3 의 손으로 자른 해설 그림(`tools/review/oldfig.py`)이 지워질 수 있음. 18 을 저장소 폴더에 다시 돌리지 말 것(다른 폴더에 만들어 비교).
   - ~~12-08 기록의 운영 M33 카드(하 6·중 4·상 1 = 11)와 지금 로컬 파일(A 2 + B 5 = 7)이 다름~~ → **해결됨(12-14 확인)**: EBSi 고1 M33 4문항(2021_03 12·2022_03 15·2023_03 5·2026_03 10, 중 3·상 1)을 빼고 셌던 것. A 2 + B 5 + EBSi 4 = 하 6·중 4·상 1 = 11 로 운영과 같음. 12-14 사용자가 학생 로그인 화면에서 M33 하 6·중 4·상 1 카드 확인(숨김 0).

## 8. 앞으로 할 일·계획

- **초등 3~6학년 추가** (12-09 시작): 원본 `D:\AIHub_Data\download\…\TS_/TL_/VS_/VL_01~04`. 라벨에 학년·학기·2022 성취기준 코드가 있어 `standard_unit_map.csv` 방식으로 단원 연결. 손볼 곳: `04` 의 `PATTERNS`(zip.part0)·`GRADE_CODE`·단원 id 정규식, `curriculum_units.yaml`, `standard_unit_map.csv`, `gen_seed_units.py` 의 `EXPECTED`, `data_source.DEFAULT_LOCAL`.
- **위키독스 전자책** 「수학 비서 1권」(옛 이름 "선생님이 만드는 수학 AI 튜터"): 저장소 `D:\math20261127_wikidocs` (표지·TOC 14장·뼈대 68쪽 12-09 생성). 페이지마다 핵심 소스코드+설명 필수.
- 자연어 의미 검색(임베딩): `docs/008_자연어_의미검색_설계서.md` (설계만 있음).
- 교과 확장: `docs/006_교과AI튜터_확장_설계와_절차.md`.
- EBSi 확률과 통계 외 과목 확장, AI Hub B 세트 나머지 단원은 필요 시 `22` 의 `--units` 로.

## 9. Hugging Face 배포·실행 설정

- 원격: `origin` = GitHub `seongui2030/math20261127`, `space` = HF Space `lilyjeongwon/math-tutor`. **git push 만으로는 앱이 바뀌지 않음.**
- 배포: 커밋 후 `powershell -ExecutionPolicy Bypass -File scripts\deploy_hf.ps1` (미커밋 변경이 있으면 중단). 빌드는 Space → Logs 에서 `Uvicorn running on http://0.0.0.0:7860` 확인.
- Dockerfile 기본 환경: `HOST=0.0.0.0 PORT=7860 TUTOR_AUTH=on DATA_SOURCE=supabase`, 실행 `python -m app.server`.
- Space 변수 이름(값은 Space 설정에만 있음, 여기 기록하지 않음):
  Secret `SUPABASE_SERVICE_KEY`, `APP_SECRET` / Variable `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `BASE_URL`, `STUDENT_POOL`, `FIGURE_BASE_URL`.
  선택(12-10): `ALLOWED_NETWORKS`(학교 공인 IP, 비우면 와이파이 제한 꺼짐), `TRUSTED_PROXY_HOPS`(기본 1).
  선택(12-11): Variable `NEIS_SCHOOL`(시도교육청코드:학교코드, 점심 카드·학사일정 불러오기 공통. 옛 이름 `MEAL_SCHOOL` 은 NEIS_SCHOOL 이 없을 때만 읽음, 운영에서는 삭제함), Secret `NEIS_KEY`(나이스 인증키; 학사일정은 키가 없으면 5건만 옴).
  그 밖에 코드가 읽는 이름: `SUPABASE_EBSI_COLUMNS`, `CONCURRENCY`, `LOCAL_QUESTIONS`, `TEACHER_PASSWORD`(개발용), `HOST`, `PORT`.
- DB 변경·Storage 업로드·git push 는 **사용자가 직접**(작업 원칙). 로컬 개발 실행: `python -m app.main` (로그인 없는 교사 시험 모드).
- DB 반영 순서 예: `python scripts\06_load_supabase.py --file <적재 파일> --dry-run` 확인 → `--dry-run` 빼고 실행 → Space Restart.

## 10. 다음 작업에서 가장 먼저 할 일

⏰ **2026-12-14(월) 학교에서 와이파이 테스트 (사용자)** — ①은 12-14 완료(학교 와이파이 공인 IP 확인, 경북교육청 대역; 값은 여기 적지 않음). 남은 것: 교무실 PC IP 와 비교 → ③ Secret → ④ → ⑤. 12-11 에서 미룸. 그때까지 `ALLOWED_NETWORKS` 없음 = 제한 꺼짐(어디서나 사용). 확인: Space 변수에 `ALLOWED_NETWORKS` 없음 · Logs 에 `[접속 제한] 켜짐` 없음 · `/admin/network` 꺼짐 안내. 문제 생기면 `ALLOWED_NETWORKS` 삭제 → Restart 로 되돌림. ① 휴대폰 모바일 데이터 끄고 학교 와이파이 → `https://ipinfo.io/json` 의 `ip`·`org` 확인(12-10 에 본 주소는 이동통신 대역이라 학교 IP 아님) ② (아직이면) Supabase 010 실행 → 커밋 → `deploy_hf.ps1` ③ Space **Secret** `ALLOWED_NETWORKS` → Restart ④ 학교 와이파이에서 관리자 `/admin/network` '학교 안' 확인(아니면 `TRUSTED_PROXY_HOPS`) ⑤ LTE 휴대폰 학생 계정이 막히는지 확인.

0. **12/08 신고 처리 마무리 상태** (12-08 저녁 기준)
   - 끝남: 06 적재, 07 미리보기(퇴역 0), 단원 카드 규칙 배포, 숨김 2개(013134·013156) 다시 공개 → M33 카드 하 6·중 4·상 1 복구.
   - 확인 필요: `app/images.py` 2차(주소 공백 제거·실패 이유 로그) 배포 여부와 HF 에서 산점도 그림 표시. 안 보이면 Logs `[그림 실패]` 줄(요청 주소·Storage 응답 포함) 확인. HF 변수 `FIGURE_BASE_URL` 은 `…/storage/v1/object/public/figures` 형태여야 함.
   - 사용자: `/admin/reports` 에서 11건 상태를 수정 완료로(그림 신고는 그림 표시 확인 뒤).
   - 신고 목록 '끝난 신고 숨김'은 사용자가 보류(12-09, 필요할 때 다시 요청).
1. **초등 3~6학년 DB 반영 (사용자)** — Claude 쪽 완료(12-09). ① SQL Editor 에서 `db/002_seed_units.sql` 실행(제약 변경+단원 125) ② Storage figures 버킷 `aihub/b/` 에 `data/aihub_normalized/figures/e3~e6_*.png` 업로드 ③ 06 으로 `data/aihub_elementary/elementary_A_fixed.jsonl`, `elementary_B_sel.jsonl` 적재(--dry-run 먼저) ④ 커밋·deploy_hf.ps1·Space 재시작 ⑤ 학생 계정으로 초등 영역 확인. 이후 07 은 초등 파일도 함께 주거나(정리할 때), A·B 만 줘도 초등은 건드리지 않음.
2. **나이스 학사일정 반영 (사용자)**: (862270e 커밋·배포, 011 실행, NEIS_SCHOOL 추가·MEAL_SCHOOL 삭제 완료 12-11) 규칙 변경 eaac015 커밋·배포 완료. 남은 것: `/admin/calendar` 나이스 미리보기 확인(기말고사(1,2)가 시험인지) → 저장 → 학생 달력·점심 카드 확인. 일부 학년 시험은 시험으로 결정됨(12-11). 1권 15-8·2권 10-9·평가 문서 4종은 완료(12-11), 학교에서 ○○ 빈칸 채워 쓰기. 데이터 부록 1권 15-9·2권 10-10 도 완료(12-11).
3. 위키독스 책 본문 작성(초등 추가 작업 기록을 07장에). 교재 2권(`D:\math20261127_wikidocs_handon`)은 01~10장 완료 → 다음: 1권 남은 '작성 예정' 쪽 채우기(06·08·09·10장 12-10 완료, 11·12·13장 12-11 완료, 14장 7쪽·15 첫 쪽·15-1~15-5 12-14 완료 → 1권 본문 완성) → 압축파일로 1·2권 100% 시험 → (사용자) push·위키독스. 1권·2권 커밋·push 는 두 권이 모두 완성된 뒤 사용자가 함(12-10 사용자).
4. 7-4 의 운영 확인 항목 점검.
5. **학사 일정·와이파이 제한 운영 반영 (사용자)** — 5절 12/10 저녁의 '운영 반영' ①~④. HF 앞 프록시 수는 미확인이라, 학교에서 `/admin/network` 의 프록시 경로를 보고 `TRUSTED_PROXY_HOPS` 를 맞출 것.
