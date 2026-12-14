# 운영 비서(/ops) 오케스트레이션 계획서

작성: 2026-12-14 (KST). 상태: **계획, 승인 대기**. 승인 전에는 스킬·에이전트·코드·테스트를 만들지 않는다(AGENTS.md 3).
함께 볼 것: `tools/ebsi_add_skill_plan.md`, `.claude/skills/ebsi-add/SKILL.md`, `.claude/skills/report-triage/SKILL.md`.

## 1. 목표

관리자가 `/ops` 하나로 운영 요청을 말하면, 운영 비서(지휘자)가 요청을 분류해 알맞은 작업자에게 맡긴다. 지휘자는 다음 일을 맡는다.

- 두 작업자가 **같은 파일을 동시에 고치지 않게** 순서를 정한다.
- **DB 에 아직 반영되지 않은 수정**을 기억한다. 그 수정과 겹치는 새 작업은 먼저 알리고 막는다.
- 승인이 필요한 곳에서 멈추고 사용자에게 묻는다.
- 마지막에 사용자가 실행할 명령과 남은 일을 한 번에 보고한다.

| 범위 안 | 범위 밖 |
|---|---|
| 새 모의고사 회차 추가(`/ebsi-add` 절차) | 앱 기능 개발(AGENTS.md 의 기능 추가 절차를 따로 밟음) |
| 문항 오류 신고 처리(`/report-triage` 절차) | Supabase 쓰기, Storage 업로드, git push, HF 배포 (지금처럼 사용자) |
| 미반영 DB 작업 목록, 작업 잠금, 상태 보고 | 메일·예약으로 저절로 시작하기(3단계 자동화, 다음에 따로 검토) |

## 2. 구성

```text
관리자 ──"/ops …"──► 운영 비서 (.claude/skills/ops/SKILL.md, 메인 대화에서 실행)
                       │  ① 분류   ② ops_state 확인(잠금·미반영)   ③ 순서   ④ 승인 묻기   ⑤ 기록·보고
          ┌────────────┴─────────────┐
          ▼                          ▼
  ebsi-adder 서브에이전트        report-fixer 서브에이전트
  (.claude/agents/ebsi-adder.md)  (.claude/agents/report-fixer.md)
  /ebsi-add 절차를 따름            /report-triage 절차를 따름
          │                          │
          └──── 공동 관문: ebsi_add_check.py · regress.py · unittest ────┘
                       │
             tools/review/ops_state.py  →  data/review/ops_state.json (GitHub 비공개)
```

| 부품 | 무엇 | 왜 이렇게 |
|---|---|---|
| 운영 비서 | 스킬. 메인 대화에서 돈다 | 사용자에게 물을 수 있는 것은 메인 대화뿐이다. 승인 관문을 지휘자에게 모은다 |
| 작업자 2명 | 서브에이전트. 각자 자기 지시서와 쓸 수 있는 도구가 정해져 있다 | 각자 깨끗한 대화에서 일해 섞이지 않는다. 결과 보고만 지휘자에게 돌아온다 |
| 작업 지시 | 작업자는 기존 SKILL.md 를 읽고 그대로 따른다 | 절차를 한 곳(기존 스킬)에만 두어, 고칠 때 두 군데를 맞출 일이 없다 |
| 상태 기록 | `ops_state.py` 가 JSON 파일 하나를 읽고 쓴다 | 대화가 끝나도 "무엇이 아직 DB 에 안 갔는지" 가 남는다 |

### 서브에이전트의 한계와 대응

- **서브에이전트는 사용자에게 직접 묻지 못한다.** 그래서 작업자는 승인 관문에 닿으면 멈추고 "승인 대기 보고"를 돌려준다. 지휘자가 사용자에게 묻는다. 승인이 나면 같은 작업자를 이어서 실행한다(이어 갈 수 없으면 ops_state 에 남긴 단계부터 새 작업자로 다시 시작).
- 서브에이전트는 시작할 때마다 문맥을 새로 읽는다(비용·시간이 든다). 그래서 상태 보기, 명령 완료 기록처럼 **작은 일은 지휘자가 직접** 하고, 작업자는 실제 처리에만 쓴다.

## 3. 사용자 흐름

| 사용자가 말하면 | 운영 비서가 하는 일 |
|---|---|
| `/ops` 또는 `/ops 상태` | ops_state 의 잠금과 미반영 목록을 보여 준다. 새 PDF 가 있는지(`ebsi_add_check.py new --grade 1·2·3`), `data\review\` 에 처리하지 않은 신고 CSV 가 있는지 알려 준다 |
| `/ops 3월 모의고사 넣었어` | 새 회차를 찾는다 → 겹침 검사 → ebsi-adder 에게 맡긴다 |
| `/ops 신고 처리 data\review\question_reports.csv` | 겹침 검사 → report-fixer 에게 맡긴다 |
| `/ops 둘 다` (CSV 와 새 PDF 가 함께) | **신고 먼저**, 그 결과가 DB 에 반영된 뒤 새 회차(4절 규칙 R3) |
| `/ops 06 실행 완료` / `업로드 끝` | 해당 미반영 항목을 '사용자 실행 완료' 로 바꾸고, 확인 명령(19, dry-run 비교 등)을 안내한다 |
| `/ops 승인` / `진행해줘` | 멈춰 있던 작업자를 이어서 실행한다 |

## 4. 순서·충돌 규칙

작업 영역(area)은 `ebsi:h1`, `ebsi:h2`, `ebsi:h3`, `aihub`, `elementary` 로 나눈다.

| 규칙 | 내용 | 근거 |
|---|---|---|
| R1 한 번에 하나 | `data/` 를 고치는 작업자는 한 명만. 잠금이 있으면 새 작업을 시작하지 않는다 | 두 작업자가 `data/ebsi/review/*.jsonl` 을 함께 고칠 수 있음 |
| R2 미반영과 겹치면 멈춤 | 같은 area 에 '대기' 미반영 항목이 있으면 시작 전에 보여 주고 묻는다: 먼저 반영 / 알고 진행 | 12-14 리허설: h1 미반영 4행 때문에 `split` 이 멈춤 |
| R3 신고 먼저 | 같은 area 에 신고 수정과 새 회차가 함께 있으면 신고 수정 → 사용자 DB 반영 → 새 회차 순서 | 새 회차의 `split` 은 기존 행 그대로를 요구하므로 |
| R4 EBSi 신고는 계획 먼저 | report-fixer 가 EBSi 변환기·`data/ebsi/review` 수정이 필요하다고 하면, 계획 보고에서 멈춘다(기존 스킬 규칙). 승인 뒤 regress h1·h2·h3 바뀐 문항 0 | `/report-triage` 5절 |
| R5 끝은 숫자로 | 작업자 보고의 "완료" 는 테스트·점검 도구 종료 코드가 0 일 때만 인정. 지휘자가 `python -m unittest` 를 다시 돌려 확인 | 말이 아니라 결과로 판단 |
| R6 잠금 해제 | 작업자가 끝나거나 멈추면(승인 대기 포함) 잠금을 풀지 않고 '대기 중' 으로 둔다. 사용자가 취소하면 풀고 기록 | 승인 대기 중 다른 작업이 끼어들지 않게 |

## 5. 승인 관문 (모두 지휘자가 묻는다)

| 관문 | 어디서 | 무엇을 보여 주나 |
|---|---|---|
| G1 | 시작 전 R2 겹침 | 겹치는 미반영 항목과 고를 수 있는 길 |
| G2 | report-fixer 판정표 | `report_triage_YYYYMMDD.md` 요약 표 (기존 4단계) |
| G3 | ebsi-adder 원본 대조에서 다른 곳 발견 | 원본 그림·현재 글·고친 안 |
| G4 | ebsi-adder `split` 멈춤, 수식표에 새 코드 | 바뀐 열·값, 추가할 코드 |
| G5 | 끝 | 사용자 실행 명령(06·07·업로드·19·Restart), 남은 '사람 확인 필요' |

## 6. ops_state 설계

파일: `data/review/ops_state.json` (`data/` 는 GitHub 에 올라가지 않음)

```json
{
  "lock": {"task": "ebsi-add", "area": "ebsi:h1", "since": "2026-12-15T09:10", "step": "5 원본 대조", "waiting": "G3"},
  "pending": [
    {"id": "P-20261214-1", "area": "ebsi:h3", "what": "해설 그림 11장 반영",
     "files": ["data/ebsi/load/ebsi_h3_update_20261214.jsonl"],
     "user_steps": ["Storage 15장 업로드", "06 --refresh", "19 --grade 3 → 2046"],
     "status": "대기", "created": "2026-12-14"}
  ],
  "log": [{"time": "…", "event": "…"}]
}
```

`tools/review/ops_state.py` 의 함수와 명령:

| 함수 / 명령 | 하는 일 |
|---|---|
| `load(path)` / `save(path, state)` | 없으면 빈 상태. 쓸 때 임시 파일 → 바꿔 넣기(쓰다 끊겨도 파일이 깨지지 않게) |
| `can_start(state, task, area)` | (가능 여부, 이유 목록). 잠금(R1)과 같은 area 미반영(R2)을 본다 |
| `acquire` / `release` / `set_step` | 잠금 잡기·풀기·현재 단계와 대기 관문 기록 |
| `add_pending` / `mark_done` | 미반영 항목 추가, 사용자 실행 완료 표시 |
| `order(tasks)` | 같은 area 에 신고와 새 회차가 함께 있으면 신고를 앞으로(R3) |
| `python tools\review\ops_state.py status` | 사람이 읽는 상태 출력 |
| `… pending add/done …`, `… lock show/clear …` | 지휘자가 쓰는 명령(사용자도 직접 쓸 수 있음) |

### 처음 넣을 미반영 항목 (사용자 확인 뒤 등록)

PROJECT_STATUS·메모 기준이다. 실제로 DB 에 반영됐는지는 사용자만 안다. 그래서 **처음 실행 때 하나씩 물어서** 등록한다.

| 후보 | area | 사용자 할 일 |
|---|---|---|
| 고3 해설 그림 11장 + 2024_06 번호 밀림 4장 | ebsi:h3 | Storage 15장 → `06 --file data\ebsi\load\ebsi_h3_update_20261214.jsonl --refresh --batch 50` → `19 --grade 3`(2046) |
| h1 stale 4행(2021_11 q30, 2022_09 q30, 2023_11 q15·q30) | ebsi:h1 | 갱신 파일 만들기 승인 → `06 --refresh` |
| h2 stale 1행(2020_11_hs2 20) | ebsi:h2 | 위와 같음 |
| 이미지 머리글(15)·LOCAL_MAP·intent·17 stale | ebsi:h1~h3 | 미반영이 아니라 '결정 대기'. 목록에만 보이고 막지 않음 |

## 7. 만들 파일

| 표시 | 파일 | 역할 |
|---|---|---|
| U | `.claude/skills/ops/SKILL.md` | 지휘자 지시서: 분류, 4절 규칙, 5절 관문, ops_state 사용법, 보고 형식 |
| U | `.claude/agents/ebsi-adder.md` | 작업자: `.claude/skills/ebsi-add/SKILL.md` 를 읽고 따름. 관문에서 멈추고 정해진 형식으로 보고 |
| U | `.claude/agents/report-fixer.md` | 작업자: `.claude/skills/report-triage/SKILL.md` 를 읽고 따름. 같은 보고 형식 |
| U | `tools/review/ops_state.py` | 6절 상태 기록 도구 |
| U | `tests/test_ops_state.py` | 자체 테스트 |
| M | `.claude/skills/ebsi-add/SKILL.md`, `.claude/skills/report-triage/SKILL.md` | 맨 앞에 한 줄: "시작 전 `ops_state.py status` 확인, 잠금·같은 area 미반영이 있으면 멈추고 보고" (스킬을 `/ops` 없이 바로 써도 규칙이 지켜지게) |
| M | `PROJECT_STATUS.md` | 기록 |

앱 코드(`app/`)와 기존 스크립트(`scripts/`)는 바꾸지 않는다.

작업자 공통 보고 형식(지휘자가 읽기 쉽게 고정):

```text
[상태] 완료 | 승인 대기(G2~G4) | 멈춤(이유)
[단계] 마지막으로 끝낸 단계 번호
[바뀐 파일] U/M 목록
[관문] 묻고 싶은 것 (승인 대기일 때)
[사용자 명령] 06·07·업로드·19 등 (완료일 때)
[미반영 등록] area, what, files, user_steps
```

작업자 도구 제한: Read, Write, Edit, Bash, Glob, Grep 만. 웹·외부 연결(MCP)·다른 에이전트 부르기는 없다. Bash 로 할 수 있는 외부 쓰기(06 실제 적재, 07 `--apply`, git push, deploy)는 지시서로 금지한다. 덧붙여 `.claude/settings.json` 의 거부 규칙으로 `git push`·`deploy_hf.ps1` 를 막을 수 있는지 구현 때 확인한다(적용 범위를 확인한 뒤 결과를 보고).

## 8. 자체 테스트와 통과 기준 (승인 뒤 먼저 작성)

`tests/test_ops_state.py` (임시 폴더, 실제 data/ 안 건드림)

1. 파일이 없으면 빈 상태로 시작하고, 저장 → 다시 읽기가 같다(한글 포함).
2. 잠금이 있으면 `can_start` 가 거절하고 이유에 잡고 있는 작업 이름이 들어 있다(R1).
3. 같은 area 미반영 '대기' 가 있으면 거절, 다른 area 면 허용, '완료' 면 허용(R2).
4. `order` 가 같은 area 의 신고를 새 회차 앞으로 보낸다. 다른 area 끼리는 순서를 바꾸지 않는다(R3).
5. `release` 뒤에는 시작 가능. 없는 잠금 풀기는 오류 없이 "잠금 없음".
6. `mark_done` 이 없는 id 면 오류 메시지. 같은 id 두 번 추가는 막는다.
7. 저장 중 오류가 나도 원래 파일이 그대로 남는다(임시 파일 방식).

기준: 모두 통과 + 기존 전체 테스트(505) 통과.

리허설 (실제 대화로, 저장소 data/ 쓰기 없음)

- A. `/ops 상태` → 미반영 후보를 묻고 등록, 상태 출력이 6절 표와 같다.
- B. `/ops 고1 새 회차` (새 PDF 없음) → "새 회차 없음" 과 h1 미반영 경고(G1)가 나온다. 작업자는 부르지 않는다.
- C. `/ops 신고 처리 data\review\question_reports.csv`(12-08 처리 끝난 CSV) → report-fixer 가 판정표까지 만들고 G2 에서 멈춘다. 판정이 `data\review\report_triage_20261208.md` 와 같은지 비교. 결과 파일은 스크래치패드에 쓰게 해서 원본을 덮지 않는다.
- D. 일부러 잠금을 남긴 상태에서 다른 요청 → 거절 메시지.

## 9. 관리자 수동 확인 순서 (완성 뒤)

```powershell
cd D:\math2026113-_pdf\math20261127
$env:PYTHONIOENCODING = "utf-8"
python -m unittest tests.test_ops_state -v
python -m unittest
python tools\review\ops_state.py status
```

1. Claude Code 를 다시 시작하고 `/ops`, `/ebsi-add`, `/report-triage` 가 목록에 보이는지 확인.
2. `/ops 상태` → 미반영 목록 확인. 이미 반영한 것은 "완료" 라고 답한다.
3. 다음 오류 신고 CSV 가 오면 `/ops 신고 처리 <CSV>` 로 실제 처리 → 판정표 승인 → 안내 명령 실행 → `/ops 06 실행 완료`.
4. 다음 모의고사 뒤 `/ops 모의고사 넣었어` → 끝까지 → 안내 명령 실행 → 학생 화면 확인.

## 10. 다음 단계(이번 범위 밖)

- 3단계 자동 시작: 신고 메일(Apps Script)이 오면 CSV 를 `data\review\` 에 저장하고 알림만. 처리는 여전히 `/ops`.
- 앱 '문의하기'(💬)가 생기면 세 번째 작업자(문의 정리)를 같은 틀로 추가.
