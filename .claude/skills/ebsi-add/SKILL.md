---
name: ebsi-add
description: 새 EBSi 모의고사 회차(고1·고2·고3)의 문제지·해설 PDF 를 학생이 풀 수 있는 문항 적재 파일로 만든다. 10~18 스크립트를 새 회차 파일에만 돌리고, 30문항 정답·해설을 원본과 모두 대조하고, 기존 회차가 바뀌지 않았는지 확인한 뒤 새 회차만 담은 적재 파일과 Storage 업로드 폴더를 만든다. "모의고사 추가", "새 회차 넣기", "/ebsi-add" 요청에 쓴다.
---

# 새 모의고사 회차 추가 (/ebsi-add)

모든 응답은 한국어로 한다. 프로젝트 폴더: `D:\math2026113-_pdf\math20261127`. `AGENTS.md` 규칙을 따른다. 계획서: `tools/ebsi_add_skill_plan.md`.

**시작 전 (운영 비서 규칙 R1·R2)**: `python tools\review\ops_state.py check ebsi-add ebsi:h<N>` 를 돌린다. 종료 코드 1(다른 작업의 잠금, 또는 같은 영역에 DB 미반영 수정)이면 그 내용을 보여 주고 멈춘다. 운영 비서 `/ops` 를 통해 불렸다면 지휘자가 이미 확인했으므로 건너뛴다.

## 입력

- 인자: 회차 이름(예: `2026_03_hs1`) 여러 개 또는 없음.
- 인자가 없으면 1·2·3학년 모두 `python tools\review\ebsi_add_check.py new --grade N` 을 돌려 새 회차 목록을 보여 주고, 어느 회차를 넣을지 사용자에게 확인받는다.
- PDF 는 `data\ebsi\h<N>\<YYYY>_<MM>_hs<N>_problem.pdf` 와 `..._solution.pdf` 짝이어야 한다. 이름이 다르면 바꿔 달라고 안내한다(Claude 가 사용자 파일 이름을 바꾸지 않음).

## 절대 하지 않는 것

- **Supabase 쓰기**(06 실제 적재, 07, SQL), **Storage 업로드**, **`git push`**, **HF 배포** → 사용자가 직접 한다. Claude 는 명령만 안내한다. `06 --dry-run` 은 읽기 전용이라 Claude 가 돌려도 된다.
- **`--dir` 실행 금지.** 10·12·13·15·18 은 언제나 `--pdf` 로 새 회차 파일만 처리한다. 18 은 회차 폴더의 `s*_fig*.png` 를 지우므로 `--dir` 로 돌리면 2021_11_hs3·2023_11_hs3 의 손으로 자른 해설 그림이 사라진다.
- **이미 있는 회차 파일 변경 금지.** `data/ebsi/{latex,solutions,figures}` 의 기존 회차, `ebsi_hN.jsonl` 의 기존 행을 바꾸지 않는다. 변환기(12·13·15) 를 고쳐야 할 것 같으면 멈추고 보고한다(승인 뒤 regress → install 절차).
- **정답·해설을 추측으로 고치지 않는다.** 원본 PDF 그림과 다르다는 근거가 있을 때만, 고친 안을 보여 주고 사용자 승인 뒤 `14 fix`.
- 문제·해설 원본 그림을 책·GitHub 에 올리지 않는다(`data/` 는 GitHub 비공개).
- LaTeX 가 든 글은 bash heredoc 으로 쓰지 않는다(백슬래시가 반으로 줄어듦). Write 도구나 Python 파일로 쓴다.

## 절차

아래 `<E>` 는 회차(예 `2026_03_hs1`), `<N>` 은 학년 숫자, `<S>` 는 세션 스크래치패드 폴더다. 여러 회차면 1~8단계를 회차마다 하고 9단계부터 학년별로 한 번에 한다. 모든 명령은 프로젝트 폴더에서, `$env:PYTHONIOENCODING="utf-8"` 상태로 돌린다.

### 0. 사전 점검과 백업

```powershell
python tools\review\ebsi_add_check.py new --grade <N>
```

- `<E>` 가 "새 회차" 에 있어야 한다. 없으면 이유(이미 적재됨·짝 없음·이름 규칙)를 보고하고 멈춘다.
- 백업: `data/ebsi/_bak/add_<시각>/` 에 `data/ebsi/review/*.jsonl` 과 `data/ebsi/load/ebsi_h<N>.jsonl` 을 복사한다.

### 1~4. 변환

```powershell
python scripts\10_ebsi_chunk.py --pdf data\ebsi\h<N>\<E>_problem.pdf
python scripts\11_ebsi_eqmap.py --chunks data\ebsi\chunks
python scripts\12_ebsi_latex.py --pdf data\ebsi\h<N>\<E>_problem.pdf
python scripts\13_ebsi_solution.py --pdf data\ebsi\h<N>\<E>_solution.pdf
python tools\review\ebsi_add_check.py items <E>
```

- 10: 문항 30개가 아니면 멈춘다(2단 편집이 달라진 회차일 수 있음 → 보고).
- 11: "변환표에 없는 코드" 가 있으면 멈추고, `configs/ebsi_eq_map.json` 에 넣을 안(코드 → LaTeX, 근거가 된 원본 문항 그림)을 보여 준다. 승인 뒤 추가하고 12·13 을 다시 돌린다.
- 13: 정답표가 30/30 이 아니면 멈춘다(정답표 격자가 달라진 회차일 수 있음).
- `items` 의 "막는 문제" 중 번호·정답 빈칸이 있으면 멈추고 보고한다. 이 시점의 "원본 대조 안 끝남"·"단원 태그 없음" 은 정상(5·8단계에서 채움).

### 5. 원본 대조 (30문항 전부, 가장 중요)

```powershell
python scripts\14_ebsi_review.py show <E> 1 2 3 4 5 --img-dir <S>\review_<E>
```

- 5문항씩 이미지를 만들고 Read 도구로 원본 그림을 본다. 현재 텍스트의 **정답·해설 결론·수식·숫자**를 한 줄씩 비교한다.
- `items` 참고에 나온 `needs_review`(본문 경고)·`mismatch`(정답표와 해설 마지막 값 다름) 문항은 특히 꼼꼼히 본다. mismatch 는 해설 끝 [보충 설명]·경우 나누기 때문에 생기기도 하므로, 정답표 값이 해설의 결론과 같은지를 본다.
- 문제지 본문(stem)도 같은 번호의 문제지 원본과 비교한다(12 의 결과). 다르면 보고.
- 같으면: `python scripts\14_ebsi_review.py ok <E> <번호들> --note "ebsi-add 대조"`
- 다르면: 원본 그림·현재 텍스트·고친 안을 나란히 보여 주고 **사용자 승인을 기다린다.** 승인 뒤 고친 해설 전체를 Write 도구로 `<S>\fix_<E>_<번호>.txt` 에 쓰고 `python scripts\14_ebsi_review.py fix <E> <번호> --text-file <S>\fix_<E>_<번호>.txt --note "<무엇을 고쳤는지>"`.
- 30문항 대조 뒤 13 을 다시 돌려 `visual_check` 를 반영한다: `python scripts\13_ebsi_solution.py --pdf data\ebsi\h<N>\<E>_solution.pdf`

### 6~7. 그림

```powershell
python scripts\15_ebsi_figures.py --pdf data\ebsi\h<N>\<E>_problem.pdf
python scripts\18_ebsi_solution_figures.py --pdf data\ebsi\h<N>\<E>_solution.pdf
python tools\review\ebsi_add_check.py items <E>
```

- `items` 참고의 "두 조각 문항 이미지" 는 `data/ebsi/figures/<E>/qNN.png` 를 Read 로 열어 둘째 조각이 그 문항 내용인지 본다. 머리글('제2교시', '(확률과 통계)')·쪽 번호뿐이면 보고한다(알려진 15 의 문제. 고칠지는 사용자 결정, 이 스킬에서는 고치지 않음).
- 해설 그림이 있어야 할 문항(해설 원본에 그래프·도형이 있는 문항)에 `s<번호>_fig*.png` 가 없으면 보고한다.

### 8. 단원·난이도 태깅

```powershell
python scripts\16_ebsi_units.py show <E> 1 2 3 4 5
python scripts\16_ebsi_units.py tag <E> 1=U01 2=U15 3=U14/mid --note "<근거>"
```

- 키워드 추천은 참고만 하고, 지문·보기·그림을 읽고 단원을 정한다. 확신이 낮으면 `/low` 를 붙인다.
- 단원 범위(`docs/005_EBSi_처리_설계와_인수인계.md`): 고1 3월은 중학교 M01~M35, 나머지 고1 은 공통수학 U01~U20 / 고2 는 수학Ⅰ·Ⅱ 중심 / 고3 은 공통 U21~U36·확률과 통계 U37~U42(일부 경우의 수 U20).
- 난이도는 16 이 배점(2·3·4점)으로 정하므로 따로 정하지 않는다.

### 9. 관문과 적재 파일

```powershell
python tools\review\ebsi_add_check.py ready <E>
python scripts\17_ebsi_build_load.py --grade <N> --out data\ebsi\load\_new_ebsi_h<N>.jsonl
python tools\review\ebsi_add_check.py split --old data\ebsi\load\ebsi_h<N>.jsonl --new data\ebsi\load\_new_ebsi_h<N>.jsonl --exams <E> --out data\ebsi\load\ebsi_h<N>_add_<E>.jsonl
python scripts\06_load_supabase.py --file data\ebsi\load\ebsi_h<N>_add_<E>.jsonl --dry-run --batch 50
```

- `ready` 가 종료 코드 1 이면 17 을 돌리지 않는다.
- 17 은 **반드시 `--out` 으로** 새 파일에 쓴다(기존 `ebsi_h<N>.jsonl` 을 덮지 않게). 새 회차 30문항 임베딩을 계산하느라 bge-m3 모델을 불러온다(처음이면 약 2.2GB 내려받음).
- `split` 이 "기존 행이 바뀜" 으로 멈추면 바뀐 열과 값을 보여 주고 멈춘다. 예: 12-14 기준 `ebsi_h1.jsonl` 의 4행(2021_11_hs1 q30, 2022_09_hs1 q30, 2023_11_hs1 q15·q30)은 `visual_check` 가 stale→verified 로 바뀌어 나온다. 이것은 이 스킬 밖의 미해결 갱신(사용자 승인 대기)이므로, 사용자에게 "먼저 그 갱신을 처리할지, 이번에는 새 회차만 따로 뽑을지" 를 묻는다. 새 회차만 뽑기로 하면 그 4행만 예외로 둔 사실을 기록한다.
- 통과하면 `ebsi_h<N>.jsonl` 을 `_bak/add_<시각>/` 에 둔 백업과 비교해 기존 행이 같음을 다시 확인하고, `_new_ebsi_h<N>.jsonl` 로 바꿔 넣는다(다음 `new` 가 이 회차를 적재된 것으로 알게).
- `--dry-run` 에서 제외·오류가 0 이 아니면 멈추고 보고한다.

### 10. 업로드 폴더

```powershell
python tools\review\ebsi_add_check.py upload --add data\ebsi\load\ebsi_h<N>_add_<E>.jsonl --out data\ebsi\_upload_<YYYYMMDD>
```

- 종료 코드 1(원본 그림 없음·폴더에 없음)이면 멈추고 보고한다.

### 11. 사용자에게 넘기기와 기록

다음 형식으로 보고한다.

```text
[새 회차] <E> 30문항 (A 등급 n, B 등급 n) — 정답표 30/30, 원본 대조 30/30 (고친 문항: …)
[확인해 주세요] 단원 확신도 low: … / 두 조각 이미지: … / 기타
[사용자 할 일]
1) Supabase Storage > figures 버킷에 data\ebsi\_upload_<YYYYMMDD>\ebsi 폴더 안의 내용을 같은 경로로 올리기
2) python scripts\06_load_supabase.py --file data\ebsi\load\ebsi_h<N>_add_<E>.jsonl --batch 50
3) python scripts\19_check_storage.py --grade <N>   (정상 수가 새 그림 수만큼 늘었는지)
4) 학생 화면에서 새 문항 확인. 적재 상태는 status='draft' — 운영 Space 의 STUDENT_POOL 이 draft 가 아니면 공개 SQL(2권 08-5)이 따로 필요
```

- `PROJECT_STATUS.md` 의 해당 날짜 절에 회차·문항 수·고친 문항·남은 일을 기록한다(사용자가 요청한 문서 갱신 범위).
- `git commit` 은 사용자가 한다. `data/` 는 GitHub 에 올라가지 않는다.
