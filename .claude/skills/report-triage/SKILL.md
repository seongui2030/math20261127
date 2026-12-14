---
name: report-triage
description: 학생·교사가 보낸 문항 오류 신고(🚩)를 처리한다. 관리자 화면에서 내려받은 신고 CSV를 받아 로컬 원본 문항을 찾고, 직접 풀어 검증하고, 판정표를 보고한 뒤 승인받으면 보정 파일을 만든다. "신고 처리", "오류 신고 확인", "/report-triage 파일.csv" 요청에 쓴다.
---

# 문항 오류 신고 처리 (/report-triage)

모든 응답은 한국어로 한다. 프로젝트 폴더: `D:\math2026113-_pdf\math20261127`. `AGENTS.md` 규칙을 따른다.

**시작 전 (운영 비서 규칙 R1·R2)**: `python tools\review\ops_state.py check report-triage <영역: aihub, elementary, ebsi:h<N>>` 를 돌린다. 종료 코드 1(다른 작업의 잠금, 또는 같은 영역에 DB 미반영 수정)이면 그 내용을 보여 주고 멈춘다. 운영 비서 `/ops` 를 통해 불렸다면 지휘자가 이미 확인했으므로 건너뛴다.

## 입력

- 인자: 신고 CSV 경로 (예: `data\review\question_reports.csv`)
  - 관리자 화면 `/admin/reports` → **CSV 내려받기** 파일 (qid, source, source_ref, …, kinds, notes)
  - 또는 Supabase SQL 결과(신고 한 줄씩: kind, note, screen …)
- 인자가 없으면 `data\review\`에서 가장 최근 CSV를 찾아 사용자에게 확인받는다.
- CSV가 프로젝트의 `data\` 밖에 있으면, `data\review\`로 옮겨 달라고 안내한다(GitHub 비공개 폴더).

## 절대 하지 않는 것

- **Supabase 쓰기**(06 적재, 07 퇴역, SQL 실행), **`git push`**, **HF 배포**(`deploy_hf.ps1`), `/admin/reports` 상태 변경 → 모두 사용자가 직접 한다. Claude는 명령만 안내한다.
- **승인 없이** 보정 파일을 만들거나 고치지 않는다. 판정표를 먼저 보여 주고 사용자의 "진행해줘"를 기다린다.
- 신고자 정보(reporter_id)는 다루지 않는다. 결과 파일은 `data\review\`에만 쓴다(정답·해설 포함).
- LaTeX가 든 문자열은 bash heredoc으로 쓰지 않는다(백슬래시가 반으로 줄어듦). **Write 도구나 Python 파일**로 쓴다.

## 절차

### 1. 조회

```powershell
python tools\review\report_lookup.py <CSV 경로>
```
- 결과: `data\review\report_bundle_YYYYMMDD.md` / `.json`. `.json`을 읽어 문항마다 지문·보기·정답·허용 답·해설·그림 존재 여부·고치는 방법(route)을 확인한다.
- "로컬에 없음" 문항은 **사람 확인 필요**로 분류한다(초안·EBSi 미적재·번호 확인).

### 2. 검증 (판정 기준표)

| 신고 유형 | 확인 방법 |
|---|---|
| ✅ 정답·보기 불일치 (`answer`) | 문제를 **두 번 독립적으로** 풀어(서로 다른 방법이면 더 좋음) 정답을 구한다. 저장된 정답·보기 번호·허용 답(주관식은 규칙 채점이라 `accepted_answers`의 동치 표현까지)·해설의 결론과 대조. 두 풀이가 다르면 **사람 확인 필요** |
| 📝 지문 오류 (`stem`) | 문장 누락·깨진 표·HTML·잘못된 숫자. 원본(AI Hub 이미지 zip, EBSi PDF)이 필요하면 **사람 확인 필요** |
| 🖼 그림 없음·깨짐 (`figure`) | 묶음의 그림 존재 여부(❌ 없음), 경로, 그림 없이 풀 수 있는지. 그림을 새로 잘라야 하면 **사람 확인 필요** |
| 🔣 수식 깨짐 (`math`) | `$` 짝, `\frac`·`\sqrt` 등 명령어, 원문자, 변환 규칙(12_ebsi_latex.py, 21_aihub_fix.py 규칙) |
| 💬 기타 (`other`) | 메모 내용 기준. 판단이 어려우면 **사람 확인 필요** |

- 해설은 **100% 정확**해야 한다. 고친 해설도 처음부터 다시 풀어 검증한다.
- 집합 단원(U09)만 대괄호를 중괄호로 바꾼다. 다른 단원과 `[그림 1]` 같은 이름표는 그대로 둔다(사용자 결정).

### 3. 판정

| 판정 | 뜻 | 이후 조치 |
|---|---|---|
| **수정** | 고칠 내용이 확실함 | 보정 파일에 `stem_subs`·`choice_set`·`answer`·`accepted_answers`·`solution_md` |
| **제외** | 고칠 수 없음(원본 훼손·소문항 묶음·풀 수 없음) | 보정 파일에 `exclude: "사유"` → 07 퇴역 |
| **문제 없음** | 신고가 잘못됨 | 수정 없음. 사용자가 `/admin/reports`에서 '문제 없음' + 다시 공개 |
| **사람 확인 필요** | 근거 부족·원본 필요·두 풀이 불일치·EBSi 변환기 수정 | 확인할 점을 구체적으로 적어 사용자에게 넘김 |

### 4. 보고 (승인 전)

`data\review\report_triage_YYYYMMDD.md`를 쓰고 같은 내용을 대화에 표로 보여 준다.

| # | source_ref (qid) | 신고 | 판정 | 근거 (풀이 요약) | 고칠 내용 |
|---|---|---|---|---|---|

그리고 "진행해줘라고 하시면 보정 파일을 만들겠습니다"로 끝낸다. **여기서 멈추고 승인을 기다린다.**

### 5. 수정 (승인 후)

**AI Hub A** (`aihub_A_fixed.jsonl`)
1. `tools\review\`에서 가장 큰 `aihub_ov_batchNN.py` 번호를 찾아 **다음 번호**로 새 파일을 만든다(기존 배치 형식과 같게: `ROWS` 목록, note, 덧붙이기). 같은 문항·같은 키를 앞 배치가 이미 바꿨으면, 뒤 배치가 키 전체를 덮어쓰므로 `stem_subs`는 **합쳐서** 적는다.
2. 실행: `python tools\review\aihub_ov_all.py` → `python scripts\21_aihub_fix.py`
3. 회귀 확인: 전체 행 수(제외만큼만 줄었는지), 고친 문항만 바뀌었는지(이전 파일과 비교), `python -m unittest discover -s tests`

**AI Hub B** (`aihub_B_sel.jsonl`): `tools\review\aihub_b_ov*.py` 보정 → `python scripts\22_aihub_b_figures.py` → 같은 방식으로 회귀 확인

**EBSi**: 변환기·`data\ebsi\review` 수정이 필요하므로 계획을 먼저 보여 주고 따로 승인받는다(h1·h2·h3 회귀 0 확인 필수).

### 6. 사용자에게 안내할 명령 (Claude는 실행하지 않음)

```powershell
Set-Location D:\math2026113-_pdf\math20261127
# AI Hub A 수정·제외가 있을 때 (먼저 --dry-run 으로 확인)
python scripts\06_load_supabase.py --file data\aihub_normalized\aihub_A_fixed.jsonl --refresh --with-solution --dry-run
python scripts\06_load_supabase.py --file data\aihub_normalized\aihub_A_fixed.jsonl --refresh --with-solution
# 제외(퇴역)가 있을 때: 07 은 A·B 두 파일을 쉼표로 함께 (하나라도 빠지면 그 세트 전부 퇴역). 먼저 미리보기
python scripts\07_retire_missing.py --file data\aihub_normalized\aihub_A_fixed.jsonl,data\aihub_normalized\aihub_B_sel.jsonl
python scripts\07_retire_missing.py --file data\aihub_normalized\aihub_A_fixed.jsonl,data\aihub_normalized\aihub_B_sel.jsonl --apply
```
- 그다음: HF **Settings → Restart Space**(문항은 앱 시작 때 읽음)
- 마지막: `/admin/reports`에서 문항별 상태 — 수정 → **수정 완료** + **다시 공개** / 제외 → **퇴역 예정** / 문제 없음 → **문제 없음** + **다시 공개**
- 실제 06·07 사용법은 각 스크립트 맨 위 설명을 읽고, 그와 다르면 스크립트 설명을 따른다.

## 끝맺음

처리한 문항 수(판정별), 만든·바꾼 파일(U/M), 사용자가 실행할 명령, 사람 확인이 남은 문항을 짧게 정리한다.
