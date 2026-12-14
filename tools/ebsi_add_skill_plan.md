# /ebsi-add 스킬 계획서

작성: 2026-12-14 (KST). 상태: **계획, 승인 대기**. 승인 전에는 스킬 파일·코드·테스트를 만들지 않는다(AGENTS.md 3).

## 1. 목표

모의고사가 끝난 뒤 관리자가 새 회차의 문제지·해설 PDF 를 폴더에 넣고 `/ebsi-add` 를 실행하면, Claude Code 가 기존 10~19 스크립트를 순서대로 돌려 **새 회차 30문항만 담은 적재 파일**과 **Storage 업로드 폴더**를 만든다. 이 과정에서 정답·해설은 원본 PDF 와 하나씩 대조해 100% 맞춘다. DB 적재와 Storage 업로드는 관리자가 안내받은 명령으로 직접 한다.

| 범위 안 | 범위 밖 |
|---|---|
| 새 회차 추가(고1·고2·고3, 한 번에 여러 회차 가능) | 이미 있는 회차 다시 만들기·고치기(→ 기존 regress·install 절차) |
| 기존 스크립트 실행·결과 점검·대조 기록 | 앱 화면에 PDF 업로드 버튼 만들기 |
| 새 회차만 담은 적재 파일과 업로드 폴더 만들기 | Supabase 쓰기, Storage 업로드, git push, HF 배포 |

## 2. 관리자 입장의 흐름

1. EBSi 에서 내려받은 PDF 를 이름 규칙대로 학년 폴더에 넣는다.
   - `data\ebsi\h1\2026_03_hs1_problem.pdf`, `data\ebsi\h1\2026_03_hs1_solution.pdf` (고2는 `h2\…_hs2_…`, 고3은 `h3\…_hs3_…`)
2. VS Code 의 Claude Code 에서 `/ebsi-add` 를 입력한다(인자 없이 쓰면 DB 적재 파일에 없는 새 회차를 찾아 목록을 보여 주고 확인받음).
3. Claude 가 변환·대조를 하고, **확인이 필요한 문항만** 원본 그림과 함께 보여 준다. 관리자는 "맞음/이렇게 고침"만 답한다.
4. 끝나면 Claude 가 업로드 폴더와 명령 3~4줄을 준다. 관리자가 Storage 업로드 → 06 적재 → 19 확인을 한다.
5. 학생 화면에서 새 회차 문항이 단원 연습에 나오는지 확인한다.

## 3. 단계별 절차 (스킬 본문이 될 내용)

모든 스크립트는 **`--pdf` 로 새 회차 파일만** 처리한다. `--dir` 은 쓰지 않는다(특히 18 은 회차 폴더의 `s*_fig*.png` 를 지우므로 손으로 자른 그림이 있는 2021_11_hs3·2023_11_hs3 를 건드리면 안 됨).

| 단계 | 실행 | 통과 조건 (못 넘으면 멈추고 보고) |
|---|---|---|
| 0. 사전 점검 | 파일 이름·짝 확인, `data/ebsi/load/ebsi_hN.jsonl` 에 같은 회차가 없는지, 결과 폴더 백업(`data/ebsi/_bak/add_<시각>/`) | 문제지·해설 짝이 맞음, 새 회차임 |
| 1. 문항 나누기 | `10_ebsi_chunk.py --pdf …_problem.pdf` | 문항 30개, 번호 1~30 빠짐 없음 |
| 2. 수식 코드 | `11_ebsi_eqmap.py --chunks data\ebsi\chunks` | 변환표에 없는 코드 0 (있으면 `configs/ebsi_eq_map.json` 추가안을 보여 주고 승인 뒤 반영) |
| 3. 본문 LaTeX | `12_ebsi_latex.py --pdf …_problem.pdf` | `needs_review` 문항 목록 작성 → 4단계 대조 대상 |
| 4. 정답·해설 | `13_ebsi_solution.py --pdf …_solution.pdf` | 정답표 30/30, `answer_check=mismatch` 0 (있으면 원본 대조) |
| 5. 원본 대조 | `14_ebsi_review.py show <회차> 1 … 30 --img-dir <스크래치>` → Claude 가 30문항 모두 원본 그림과 텍스트를 한 줄씩 비교 | 같으면 `ok` 기록, 다르면 고친 안을 관리자에게 보이고 승인 뒤 `fix` → 13 다시 실행 → `visual_check` stale 0 |
| 6. 문제 그림 | `15_ebsi_figures.py --pdf …_problem.pdf` | 두 조각 이상 문항은 둘째 조각에 그 문항 글자가 있는지 확인(머리글·쪽 번호 조각이면 보고) |
| 7. 해설 그림 | `18_ebsi_solution_figures.py --pdf …_solution.pdf` | 해설 그림 수를 해설 PDF 의 삽입 이미지 수와 비교 |
| 8. 단원·난이도 | `16_ebsi_units.py show` → Claude 가 지문을 읽고 `tag` | 30문항 모두 태깅, 확신도 low 목록은 관리자 확인 |
| 9. 적재 파일 | `17_ebsi_build_load.py --grade N` | ① 기존 회차 행이 이전 파일과 **완전히 같음**(바뀌면 멈춤) ② 새 회차 30행 ③ 새 회차만 뽑아 `data/ebsi/load/ebsi_hN_add_<회차>.jsonl` ④ `06 --dry-run` 제외·오류 0 |
| 10. 업로드 폴더 | 새 회차 그림을 `data/ebsi/_upload_<날짜>/ebsi/hN/<회차>/` 로 복사 | 적재 파일의 `figure_path` 가 모두 폴더 안에 있음 |
| 11. 안내·기록 | 관리자 명령 출력, `PROJECT_STATUS.md` 에 기록 | — |

5단계 설명: 지금 적재된 2,940문항은 "해설 원본 화면 대조 100%" 를 거쳐 `verified=true` 가 붙었다. 새 회차도 같은 기준을 지키려면 30문항 모두 대조해야 한다. 앞 답변에서 "의심 문항만 보면 된다"고 한 것은 관리자 몫을 말한 것이고, 전체 대조는 Claude 가 한다. 관리자는 Claude 가 다르다고 표시했거나 고친 문항만 본다.

관리자에게 줄 명령(11단계):

```powershell
cd D:\math2026113-_pdf\math20261127
# ① Supabase Storage > figures 에 data\ebsi\_upload_<날짜>\ebsi 폴더 안의 내용을 그대로 올림 (웹 화면)
python scripts\06_load_supabase.py --file data\ebsi\load\ebsi_hN_add_<회차>.jsonl --dry-run --batch 50
python scripts\06_load_supabase.py --file data\ebsi\load\ebsi_hN_add_<회차>.jsonl --batch 50
python scripts\19_check_storage.py --grade N
```

학생에게 보이는 조건: 17 은 `status='draft'` 로 만든다. 운영이 `STUDENT_POOL=draft` 이면 적재 즉시 학생에게 보이고, 아니면 `published`·`cleared` 로 바꾸는 SQL(2권 08-5)이 따로 필요하다. 운영 Space 의 `STUDENT_POOL` 값은 아직 확인하지 않았다 → 첫 실행 전에 관리자가 확인.

## 4. 절대 하지 않는 것

- Supabase 쓰기(06 실제 적재, 07, SQL), Storage 업로드, `git push`, `deploy_hf.ps1` → 관리자가 한다.
- 이미 있는 회차의 `data/ebsi/{latex,solutions,figures}` 파일을 바꾸는 것. 변환기(12·13·15) 를 고쳐야 하면 멈추고 보고한다 → 승인 뒤 기존 절차(regress → install, 기존 회차 바뀐 문항 0 확인).
- 정답·해설을 추측으로 고치는 것. 원본 PDF 그림과 다르다는 근거가 있을 때만, 관리자 승인 뒤 `14 fix`.
- 문제·해설 원본 그림을 책·GitHub 에 올리는 것(`data/` 는 GitHub 비공개 유지).
- LaTeX 가 든 글을 bash heredoc 으로 쓰는 것(백슬래시가 반으로 줄어듦) → Write 도구나 Python 파일.

## 5. 먼저 정해야 할 것 (승인과 함께 답 필요)

| 번호 | 문제 (12-14 발견, 미해결) | 새 회차에 미치는 영향 | 제안 |
|---|---|---|---|
| ① | 15 의 문항 이미지에 다음 쪽 머리글·쪽 번호 조각이 붙음 | 고3 A4 선택과목 첫 쪽, 고2 23번에서 다시 생김 | 스킬은 6단계에서 찾아내 보고만. 15 수정은 따로 승인 |
| ② | 17 이 `visual_check='stale'` 이어도 적재 파일을 만듦 | 대조 안 된 해설이 verified 로 나갈 수 있음 | 스킬이 9단계 전에 stale 0 을 직접 검사해 막음(17 코드는 그대로) |
| ③ | `app/images.py` `LOCAL_MAP` 에 `ebsi/h1/` 만 있음 | 내 PC 에서 고2·고3 새 그림 확인 불가(운영은 영향 없음) | 로컬 확인은 그림 파일을 직접 열어 대신함 |
| ④ | 18 이 회차 폴더 해설 그림을 지움 | `--dir` 로 돌리면 손 자른 그림 삭제 | 스킬은 `--pdf` 만 씀(규칙으로 고정) |

## 6. 만들 파일

| 표시 | 파일 | 역할 |
|---|---|---|
| U | `.claude/skills/ebsi-add/SKILL.md` | 3·4절 절차와 금지 사항 (Claude 가 따르는 지시문) |
| U | `tools/review/ebsi_add_check.py` | 기계 점검 모음: 파일 짝·새 회차 여부, 문항 30개, stale 0, 기존 행 동일 비교, 새 회차 행 뽑기, figure_path ↔ 업로드 폴더 대조, 두 조각 이미지 목록 |
| U | `tests/test_ebsi_add_check.py` | 위 점검 도구의 자체 테스트 |
| M | `PROJECT_STATUS.md` | 스킬 추가 기록 |

앱 코드(`app/`)와 기존 스크립트(`scripts/`)는 바꾸지 않는다.

## 7. 자체 테스트와 통과 기준 (승인 뒤 먼저 작성)

1. `tests/test_ebsi_add_check.py` (가짜 jsonl 로)
   - 문제지만 있고 해설이 없으면 실패를 알린다.
   - 이미 적재 파일에 있는 회차는 "새 회차 아님"으로 막는다.
   - 29문항·번호 중복이면 막는다.
   - `visual_check='stale'` 이 하나라도 있으면 막는다.
   - 기존 회차 행의 글자 하나만 바뀌어도 "기존 행 바뀜"으로 막는다.
   - 새 회차 행만 정확히 30줄 뽑는다.
   - 업로드 폴더에 없는 `figure_path` 를 찾아낸다.
   - 기준: 모두 통과 + 기존 전체 테스트 통과.
2. 리허설 (실제 데이터, 저장소 파일은 안 바꿈)
   - 이미 있는 회차 하나(예: 고1 `2025_10_hs1`)를 "새 회차인 척" 스크래치 폴더로 1~10단계를 돌린다.
   - 기준: 만들어진 30행이 지금 `ebsi_h1.jsonl` 의 같은 회차 30행과 정답·해설·본문·그림 경로가 모두 같음(임베딩 제외).
   - 고3 회차 하나도 같은 방법으로(선택과목 구간 확인).

## 8. 관리자 수동 확인 순서 (스킬 완성 뒤)

```powershell
cd D:\math2026113-_pdf\math20261127
python -m unittest tests.test_ebsi_add_check -v
python -m unittest
```

1. VS Code Claude Code 에서 `/ebsi-add` 가 목록에 보이는지 확인.
2. 실제 새 회차가 나오면 PDF 를 넣고 `/ebsi-add` 실행 → 3절 단계표대로 멈춤·보고가 나오는지 확인.
3. 안내받은 업로드·06·19 실행 → 19 결과 "정상" 수가 이전보다 새 그림 수만큼 늘었는지 확인.
4. 학생 계정으로 새 회차 문항이 단원 연습에 나오고, 정답 제출·해설·그림이 보이는지 확인.

## 9. 예상 시간 (회차 하나)

- Claude 처리: 변환·그림·태깅은 수 분, 30문항 원본 대조는 대화로 진행하므로 가장 오래 걸림.
- 관리자: PDF 넣기, 표시된 문항 확인, 업로드·명령 3줄.
- 임베딩: 처음 한 번 bge-m3 모델(약 2.2GB) 이 없으면 내려받음. 이미 있으면 30문항은 금방 끝남.
