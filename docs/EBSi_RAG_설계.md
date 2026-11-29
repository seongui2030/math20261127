# EBSi 전국연합학력평가 → PostgreSQL 검색 + RAG·Agent 풀이 설계

> 대상 서비스: `https://lilyjeongwon-math-tutor.hf.space`
> 대상 자료: EBSi 전국연합학력평가 수학 문제·해설 PDF (고1·고2·고3, 2020~2026)
> **이 문서의 비용·정확도 수치는 추정하지 않았습니다.** 한 회차 시험(7장)으로 측정한 뒤 정합니다.
> **EBSi·교육청 시험지의 이용 조건은 확인하지 못했습니다.** 선생님이 확인하기 전에는 `draft` 로 두고 학생에게 열지 않습니다.

---

## 0. 확인된 사실 (올려 주신 자료를 열어 본 결과)

| 항목 | 내용 |
|---|---|
| `ebsi.zip` | 고1(`h1`)만 포함. 2020~2026년 28회, 문제 PDF + 해설 PDF = 56개. **고2·고3 은 없음** |
| 파일명 규칙 | `<연도>_<월>_hs1_problem.pdf`, `<연도>_<월>_hs1_solution.pdf` (월: 03, 06, 09, 10/11) |
| 문제 PDF 텍스트 추출 | **수식이 빈칸으로 나오고 2단 편집이 섞임**, 그림은 이미지 |
| 해설 PDF | 객관식 정답표는 텍스트로 읽힘. 주관식 정답(22~30번)·해설은 수식이 빠짐 |
| 구조(샘플 2022년 9월) | 문제 12쪽, 1~21번 객관식(5지선다), 22~30번 주관식 |
| `D:\ebs_named` | 접근 불가(내 PC). 나머지 학년 파일은 별도로 올려야 함 |

결론: **PDF 를 텍스트로 읽지 않고, 페이지를 이미지로 바꿔 비전 모델(VLM)로 읽습니다.**

---

## 1. 전체 구조

```
EBSi PDF
  │ ① 페이지 → 이미지 → VLM (문항별 JSON, 수식은 LaTeX)
  ▼
검증 (회차당 30문항 · 보기 5개 · 정답표 대조)  ── 실패는 C등급 + 이유 코드
  │
  ▼
② PostgreSQL (Supabase)
   questions(source='ebsi') + 메타(연도·월·학년·번호·배점·단원)
   + 임베딩(pgvector) + 키워드(pg_trgm)
  │
  ▼
③ 에이전트 (LangGraph)
   의도 분류 → 검색 도구 → 출제 → 힌트·해설 → 검증 → (교사 승인)
  │
  ▼
④ Gradio "문제 검색" 탭 (/app)
   채점: 기존 engine.grade · 기록: answer_log · 권한: 로그인 역할
```

원칙 (수학 튜터에서 이어 받음)
1. 정오 판정은 **LLM 이 아니라 기존 규칙 엔진과 DB 정답키**가 한다.
2. 정답·해설은 채점 전에 화면으로 내려가지 않는다(`public_view` / `reveal`).
3. 모든 EBSi 문항은 `draft` + `rights_status='unreviewed'` 로 시작한다.
4. 키는 환경변수·허깅페이스 Secrets 에만, GitHub·채팅에는 없다.
5. 비용이 드는 단계는 `--limit`, `--dry-run`, 예산 한도로 먼저 확인한다.

---

## 2. 적재 단계 (오프라인, 내 PC)

### 2-1. 폴더 정리
```
D:\math20261127\data\ebsi\
  h1\2022_09_hs1_problem.pdf  …_solution.pdf
  h2\…   h3\…
  pages\<회차>\p01.png …       ← 페이지 이미지 (생성물)
  extracted\<회차>.jsonl       ← VLM 결과 (생성물)
```
- `data\` 는 `.gitignore` 대상이라 GitHub 에 올라가지 않습니다.

### 2-2. 페이지 이미지 만들기
```powershell
pdftoppm -r 200 -png data\ebsi\h1\2022_09_hs1_problem.pdf data\ebsi\pages\2022_09_problem\p
```
- 해상도는 200dpi 에서 시작해 수식이 안 읽히면 올립니다(비용 증가).
- 2단 편집 페이지는 가운데에서 둘로 잘라 **왼쪽 단 → 오른쪽 단 순서**로 VLM 에 보내는 방법과, 한 쪽 전체를 보내고 "번호 순서대로"라고 지시하는 방법을 한 회차로 비교합니다.

### 2-3. VLM 추출 (문항 단위 JSON)
출력 형식
```jsonc
{
  "exam": "2022_09", "grade": "h1", "number": 5, "points": 3,
  "qtype": "multiple_choice",          // multiple_choice | short_answer
  "stem_md": "좌표평면 위의 두 점 A(…), B(…) 에 대하여 … 의 값은?",   // 수식은 $…$ LaTeX
  "choices": ["…", "…", "…", "…", "…"],
  "has_figure": false,
  "figure_bbox": null
}
```
규칙
- 읽히지 않는 수식은 **추측해서 쓰지 말고** `"unreadable": true` 와 이유를 남긴다.
- 그림이 필요한 문항은 그림을 잘라 `figure_path` 로 저장하고, 없으면 B등급으로 둔다.

### 2-4. 정답·해설 연결
- 객관식 정답: 해설 PDF 의 정답표(텍스트로 읽힘)를 파싱한다. 번호 ↔ ①~⑤.
- 주관식 정답(22~30번)과 해설: VLM 으로 읽는다.
- **교차 검증**: 정답표의 정답과 VLM 이 읽은 해설의 최종 답이 같아야 통과. 다르면 해설은 버리고 정답표 값만 남기며 사람이 확인한다.

### 2-5. 자동 검증과 등급

| 검사 | 통과 기준 | 실패 시 |
|---|---|---|
| 회차당 문항 수 | 30개 | 해당 회차 전체 보류 |
| 객관식 보기 수 | 5개 | C등급 `choices_incomplete` |
| 객관식 정답 | ①~⑤ 중 하나 | C등급 `answer_unparsed` |
| 주관식 정답 | 숫자로 해석 가능 | C등급 `answer_unparsed` |
| 수식 읽힘 | `unreadable` 아님 | C등급 `formula_unreadable` |
| 본문 길이 | 비어 있지 않음 | C등급 `no_stem_text` |
| 그림 필요 | `has_figure` 이고 파일 있음 | 없으면 B등급 |

### 2-6. 단원·난이도 태깅
- 단원: `configs\curriculum_units.yaml` 의 목록을 주고 LLM 이 `unit_id` 를 고르게 한다. **신뢰도(high/mid/low)를 같이 저장**하고 low 는 사람이 검토한다.
- 난이도 초안: 배점(2/3/4점)과 문항 번호 구간으로 하/중/상을 추정하되 `difficulty_source='estimated'` 로 표시한다. 풀이 기록이 쌓이면 정답률로 보정한다.

---

## 3. PostgreSQL 설계 (Supabase)

### 3-1. 확장과 열 (`db/005_ebsi_search.sql` 로 만들 내용)
```sql
create extension if not exists vector;
create extension if not exists pg_trgm;

alter table questions
  add column if not exists exam_year   int,
  add column if not exists exam_month  int,
  add column if not exists exam_number int,
  add column if not exists points      int,
  add column if not exists search_text text,          -- 검색용 평문(본문 + 단원명)
  add column if not exists embedding   vector(1024);  -- 차원은 선택한 임베딩 모델에 맞춰 변경

create index if not exists questions_embedding_idx
  on questions using hnsw (embedding vector_cosine_ops);
create index if not exists questions_search_trgm_idx
  on questions using gin (search_text gin_trgm_ops);
create index if not exists questions_exam_idx
  on questions (source, exam_year, exam_month, grade_code, unit_id);
```
- 임베딩 차원(1024)은 예시입니다. 선택한 모델의 차원과 반드시 같아야 합니다.
- PostgreSQL 기본 전문검색(tsvector)은 한국어 사전이 없어서 **`pg_trgm`(글자 조각 일치) + 벡터 검색**을 함께 씁니다.

### 3-2. 검색 함수 (RPC)
앱은 REST 로 Supabase 를 부르므로 검색을 DB 함수로 만들어 `/rest/v1/rpc/search_items` 로 호출합니다.
```sql
create or replace function search_items(
  q_embedding vector(1024), q_text text,
  p_grade text default null, p_year int default null, p_unit text default null,
  p_diff text default null, p_limit int default 5, p_student boolean default true
) returns table (id uuid, score float) language sql stable as $$
  select id,
         0.7 * (1 - (embedding <=> q_embedding))
       + 0.3 * similarity(search_text, q_text) as score
  from questions
  where (not p_student or (status = 'published' and rights_status = 'cleared'))
    and (p_grade is null or grade_code = p_grade)
    and (p_year  is null or exam_year  = p_year)
    and (p_unit  is null or unit_id    = p_unit)
    and (p_diff  is null or difficulty = p_diff)
  order by score desc
  limit p_limit;
$$;
```
- 가중치 0.7 / 0.3 은 시작값입니다. 검색 시험 결과를 보고 조정합니다.
- `p_student=true` 이면 **공개된 문항만** 검색됩니다(권한 필터가 DB 안에 있음).
- RPC 호출 권한은 서버(service_role)만 갖도록 `grant execute` 를 제한합니다.

### 3-3. 임베딩
- 오프라인에서 `search_text` 의 임베딩을 미리 계산해 `embedding` 열에 저장한다.
- 서비스에서는 **질의 한 줄만** 임베딩한다. 방법은 둘 중 선택:
  - (가) 임베딩 API 호출 — 이미지가 가벼움, 호출 비용 발생
  - (나) 소형 다국어 모델을 Space 에 포함 — 비용 없음, 이미지·메모리 증가
- 같은 모델로 문항과 질의를 임베딩해야 합니다(모델을 바꾸면 전체 재계산).

---

## 4. 에이전트 설계 (LangGraph)

### 4-1. 노드
```
[입력] → 의도 분류 ─┬─ 문제 찾기 ──▶ 검색 도구 ─▶ 출제(public_view)
                    ├─ 풀이 질문 ──▶ 힌트·해설 워커 ─▶ 검증 ─▶ 응답
                    ├─ 개념 질문 ──▶ 개념 설명 워커 ─▶ 응답
                    └─ 범위 밖 ───▶ 안내 응답
          (교사 전용) 검수 요청 ──▶ 사람 승인(HITL) ─▶ 상태 변경
```

| 노드 | 역할 | LLM 사용 | 도구·규칙 |
|---|---|---|---|
| 의도 분류 | 요청 유형과 검색 조건을 구조화 출력(JSON)으로 변환 | 예 | 스키마 검증 실패 시 되묻기 |
| 검색 도구 | `search_items` RPC 호출 | 아니오 | 학생은 공개 문항만, 결과 5개 이내 |
| 출제 | 문항을 화면에 표시 | 아니오 | `public_view` (정답·해설 제외) |
| 힌트·해설 워커 | 근거(공식 해설·같은 단원 문항)로 **정답을 직접 말하지 않는 힌트** 생성 | 예 | 호출 한도, 최대 토큰 제한 |
| 검증 | 생성 해설의 최종 답 ↔ DB 정답키 비교 | 아니오 | 불일치 시 폐기하고 공식 해설 사용 |
| 채점 | 학생 답 판정 | **아니오** | 기존 `engine.grade` |
| 사람 승인 | 교사가 문항을 `published` 로 전환 | 아니오 | 확인자·날짜 기록 |

### 4-2. 의도 분류 출력 예
요청: "2023년 고1 이차방정식 어려운 문제 3개 줘"
```json
{"intent": "find_problem", "grade": "h1", "year": 2023, "unit_hint": "이차방정식",
 "difficulty": "high", "count": 3, "query_text": "이차방정식 판별식 근의 개수"}
```
- `unit_hint` 는 단원 목록과 대조해 `unit_id` 로 바꾼다(없으면 필터 없이 벡터 검색).
- 학생 입력은 **데이터로만** 다루고, 입력 안의 지시문은 따르지 않는다.

### 4-3. 힌트 생성 규칙
- 1단계 힌트: 어떤 개념을 쓰는지만 → 2단계: 첫 식 세우기 → 3단계: 중간 계산 → 마지막에만 공식 해설 공개
- 학생이 답을 제출하기 전에는 정답·최종 값을 말하지 않는다.
- 근거 밖의 사실은 만들지 않는다(근거 문서에 없으면 "해설에 없는 내용"이라고 말한다).

---

## 5. 가드레일 (교육과정 안내서의 5가지 문제와 대응)

| 문제 | 이 서비스에서의 대응 |
|---|---|
| 권한 없는 데이터 조회 | 학생 검색은 DB 함수 안에서 `published`·`cleared` 만 반환. 교사·관리자만 draft 검색 가능 |
| 개인정보 노출 | LLM 에는 문제 텍스트와 학생 질문만 전달. 이름·이메일·학급은 보내지 않음 |
| 지어낸 답변 | 정답키 대조, 공식 해설 우선, 근거 없으면 모른다고 답함 |
| 통제되지 않는 비용 | 학생당 일일 호출 한도 + 서비스 전체 일일 예산 한도, 한도 초과 시 "오늘은 힌트를 다 썼어요"로 전환 |
| 프롬프트 인젝션 | 문항·학생 입력은 데이터 영역에만 넣고, 도구는 허용 목록(검색·힌트·개념)만 호출 |

추가
- 모든 LLM 호출은 `llm_log`(시각, 역할, 토큰 수, 비용 추정)에 남긴다. 질문 원문은 저장하지 않거나 짧게만 저장한다.
- 교사 화면에 일일 호출 수와 비용 합계를 보여 준다.

---

## 6. 화면과 배포

- `/app` 에 **"문제 검색"** 탭 추가: 검색창(자연어) → 결과 카드(회차·번호·단원) → 풀이 화면(기존 풀이 UI 재사용) → 힌트 버튼
- 풀이 제출은 기존 `STORE.log_answer` 로 `answer_log` 에 남기고 통계·달력에 반영된다.
- 허깅페이스 Secrets 추가: `LLM_API_KEY`
- 허깅페이스 Variables 추가: `LLM_MODEL`, `EMBED_MODEL`, `LLM_DAILY_BUDGET`(일일 예산), `LLM_PER_STUDENT_LIMIT`(학생당 일일 호출 수)
- 위 변수 이름은 **새로 정하는 이름**이며 아직 코드에 없습니다.

---

## 7. 수행 순서 (사람 승인 게이트 포함)

| 단계 | 할 일 | 끝나면 보고할 것 | 승인 |
|---|---|---|---|
| 0 | 결정 3가지(8장) | — | **필요** |
| 1 | 한 회차(예: 2022년 9월)만 이미지화 → VLM → 30문항 검증 | 문항 수, 등급 분포, 실패 이유, **페이지당 비용** | **필요** |
| 2 | 전체 회차 적재(`--limit` 후 전체) | 회차별 통과율, C 이유 코드 상위 5개 | 표본 20문항 대조 |
| 3 | 단원·난이도 태깅 + 임베딩 계산 | low 신뢰도 목록 | 검토 |
| 4 | `005_ebsi_search.sql` 실행, 검색 함수 시험 | 시험 질의 20개의 검색 결과 | 확인 |
| 5 | 에이전트(의도 분류·검색·힌트·검증) 구현, 교사 계정으로만 시험 | 정답키 불일치율, 호출당 비용 | 확인 |
| 6 | 이용 조건 확인 → 공개 범위 결정 → 공개 SQL | 확인자·날짜·근거 | **필수** |
| 7 | 학생 공개, 일일 점검 | 호출 수, 비용, 오류 | — |

---

## 8. 시작 전에 정할 것

| 결정 | 설명 |
|---|---|
| LLM 제공자와 월 비용 한도 | 비전 읽기는 페이지 수가 많아 비용이 큼. 1단계 결과로 전체 비용을 추정한 뒤 최종 승인 |
| 임베딩 방식 | API 호출 vs 소형 모델 포함(3-3) |
| 이용 허락 | EBSi·교육청 시험지 이용 조건을 선생님이 확인. 확인 전에는 draft 유지 |
| 파일 범위 | 고1 28회분은 확보됨. 고2·고3 PDF 추가 업로드 필요 |

---

## 9. 한 회차 시험용 스크립트 (다음 작업)

만들 파일
| 파일 | 역할 |
|---|---|
| `scripts/10_ebsi_pdf_to_pages.py` | PDF → 페이지 이미지 |
| `scripts/11_ebsi_extract_vlm.py` | 페이지 이미지 → 문항 JSON (`--limit`, `--dry-run`, 비용 한도) |
| `scripts/12_ebsi_attach_answers.py` | 정답표·해설 연결과 교차 검증 |
| `scripts/13_ebsi_validate.py` | 자동 검증과 등급, 보고서 |
| `db/005_ebsi_search.sql` | 확장·열·인덱스·검색 함수 |

스크립트 공통 규칙
- 키는 환경변수로만 받고 출력·로그에 남기지 않는다.
- `--dry-run` 은 네트워크를 쓰지 않고 페이지 수와 예상 호출 수만 보여 준다.
- 이미 처리한 페이지는 건너뛴다(같은 명령을 다시 실행해도 안전).
- 원본 PDF 는 수정하지 않는다.
