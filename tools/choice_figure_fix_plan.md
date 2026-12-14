# 보기가 그림인 문항의 번호 없는 그림 결함 수정 계획서

작성: 2026-12-14 (KST). 상태: **계획, 승인 대기**. 승인 전에는 코드·테스트를 만들지 않는다(AGENTS.md 3).
발견: 운영 비서 리허설 C(1권 16-5 5-4절), PROJECT_STATUS 7절.

## 1. 무엇이 문제인가

보기 ①~⑤ 가 글이 아니라 **그림**인 객관식 문항이 문제 풀기 화면에서 번호 없이, 순서가 섞여 보인다.

| 문항 | 단원·난이도 | 보기 | 앱에 보이는 것 | 원본 문항 이미지 |
|---|---|---|---|---|
| `2023_03_hs1_q05` | M33 상관관계 · 중 | 산점도 5개 | `q05_fig1.png`(①③⑤) + `q05_fig2.png`(②④), 번호 없음 → 위에서부터 ①③⑤②④ | `q05.png` 에 문제 글 + ①~⑤ 번호와 그림이 원래 배치대로 |
| `2020_03_hs1_q14` | M21 · 상 | 이차함수 그래프 5개 | `q14_fig1.png`(문제의 직선 그림) + `q14_fig2.png`(①③⑤) + `q14_fig3.png`(②④), 번호 없음 | `q14.png` 에 모두 번호대로 |

- 두 문항 모두 보기 글자가 `'① '`, `'② '` … 처럼 **번호 뒤가 빈칸**이다. 학생은 ①~⑤ 버튼을 보지만 어느 그림이 몇 번인지 알 수 없다.
- 정답은 저장값이 맞다(원본으로 직접 풀어 확인): q05 ②(음의 상관관계), q14 ①(a>0, b<0, c<0 → 아래로 볼록, 꼭짓점 x>0, y절편 음수).
- 12-08 신고 `dfc3628e`("지문 보기에 산점도 그림이 없어요", M33·중)가 q05 와 관련된 것으로 추정된다(qid 확정은 SQL 필요).

### 범위 (12-14 전수 확인)

보기 글자가 모두 비어 있는 문항을 적재 파일 전체에서 찾았다.

| 파일 | 행 수 | 보기가 모두 빈칸 | 보기 일부만 빈칸 |
|---|---|---|---|
| `data/ebsi/load/ebsi_h1.jsonl` | 840 | **2** (위 두 문항) | 0 |
| `ebsi_h2.jsonl` | 840 | 0 | 0 |
| `ebsi_h3.jsonl` | 1260 | 0 | 0 |
| `data/aihub_normalized/aihub_A_fixed.jsonl` | 5555 | 0 | 0 |
| `data/aihub_normalized/aihub_B_sel.jsonl` | 912 | 0 | 0 |

### 원인

그림 고르기 규칙이 화면마다 다르다.

| 화면 | 코드 | 규칙 | 두 문항 |
|---|---|---|---|
| 문제 풀기 (`/app`) | `app/main.py` `render_question` 342~344행 | `figure_paths` 가 있으면 그림, **없을 때만** 원본 문항 이미지 | 잘못 보임 |
| 반복 오답 (`/me/stuck`) | `app/dashboards.py` `question_figure` 356~361행 | `show_item_image` 면 원본 문항 이미지를 우선 | 바르게 보임 |

`15_ebsi_figures.py` 는 문항 안의 삽입 이미지를 그림으로 자른다. 보기 ①~⑤ 번호는 글자라서 그림 조각에 들어가지 않고, 나란히 놓인 보기 그림은 단(왼쪽 ①③⑤, 오른쪽 ②④)별로 묶인다. 그래서 그림 조각만으로는 번호를 알 수 없다. 원본 문항 이미지(`qNN.png`)에는 번호가 다 있다.

## 2. 고치는 방법 비교

| 안 | 내용 | 바뀌는 곳 | DB·Storage | 앞으로 들어올 회차 | 위험 |
|---|---|---|---|---|---|
| **A (추천)** | 문제 풀기 화면 규칙에 한 줄: **보기 글자가 모두 비어 있고 원본 문항 이미지가 있으면 원본 문항 이미지를 보여 준다** | `app/main.py` + 작은 함수 하나 | 바꾸지 않음 | 자동으로 적용 | 작음. 조건에 맞는 문항이 지금 2개뿐이고, 나머지 문항은 지금과 똑같이 보임 |
| B | 두 문항의 `figure_paths` 를 비워 원본 문항 이미지가 나오게 | `17_ebsi_build_load.py` 에 예외 목록 → h1 재생성 → 갱신 파일 | `06 --refresh` (사용자) | 새 회차마다 예외 목록에 손으로 추가 | 17 수정, h1 미반영 4행과 같은 파일이라 순서 관리 필요(운영 비서 R2) |
| C | 보기 그림을 번호까지 포함해 다시 자르기 | `15_ebsi_figures.py` | Storage 재업로드 (사용자) | 자동 | 큼. 15 수정은 2,940문항 그림 전체에 영향, h1~h3 회귀와 재업로드 필요 |

**A 를 추천한다.** 데이터·DB·Storage 를 건드리지 않고, 앞으로 `/ebsi-add` 로 들어올 회차에도 저절로 적용되며, 바뀌는 범위가 테스트로 정확히 묶인다.

## 3. 안 A 의 구현

### 3-1. 판단 함수 (새 함수)

`app/images.py` 에 화면 코드와 떨어진 순수 함수를 둔다(테스트하기 쉽게).

```python
CIRCLED_ONLY = re.compile(r"^\s*[①②③④⑤⑥⑦⑧⑨⑩]?\s*$")

def choices_are_pictures(choices) -> bool:
    """보기가 있고, 모든 보기가 번호뿐(글자 없음)이면 True — 보기 자체가 그림인 문항."""
    return bool(choices) and all(CIRCLED_ONLY.match(str(c or "")) for c in choices)

def question_picture_paths(view: dict, choices) -> tuple[list, str]:
    """문제 풀기 화면에 보여 줄 (그림 경로 목록, 이름표)."""
    item = view.get("item_image_path") if view.get("show_item_image") else None
    if item and choices_are_pictures(choices):
        return [item], "원본 문항"                     # 새 규칙: 보기 번호가 원본 이미지에만 있음
    if view.get("figure_paths"):
        return list(view["figure_paths"]), "그림"       # 지금과 같음
    if item:
        return [item], "원본 문항"                     # 지금과 같음
    return [], ""
```

### 3-2. 문제 풀기 화면 (`app/main.py` `render_question`)

지금:

```python
    pic, pic_label = load_stack(v.get("figure_paths")), "그림"
    if pic is None and v.get("show_item_image") and v.get("item_image_path"):
        pic, pic_label = load_stack([v["item_image_path"]]), "원본 문항"
```

바꾼 뒤(동작은 새 규칙 한 줄만 다름. 그림을 못 불러오면 원본 문항 이미지로 한 번 더 시도하는 지금 동작도 유지):

```python
    paths, pic_label = question_picture_paths(v, info["choices"])
    pic = load_stack(paths)
    if pic is None and pic_label == "그림" and v.get("show_item_image") and v.get("item_image_path"):
        pic, pic_label = load_stack([v["item_image_path"]]), "원본 문항"
```

### 3-3. 바꾸지 않는 것

- 반복 오답 화면(`dashboards.question_figure`): 이미 원본 문항 이미지를 우선하므로 두 문항이 바르게 보인다. 두 화면의 규칙을 하나로 합치는 일은 B등급 그림 문항 전체의 보이는 모양이 바뀌므로 이번 범위에서 뺀다(따로 결정).
- 데이터(`data/ebsi`), 적재 파일, DB, Storage, `scripts/`.

### 3-4. 함께 하는 작은 일 (선택, 승인 범위에 포함할지 결정)

- `tools/review/ebsi_add_check.py` 의 `items` 참고에 "보기가 그림인 문항: [번호]" 한 줄 추가 + 테스트 1개. 새 회차에서 이런 문항이 나오면 원본 대조(5단계) 때 원본 문항 이미지가 바르게 잘렸는지 함께 보게 한다.

## 4. 자체 테스트와 통과 기준 (승인 뒤 먼저 작성)

새 파일 `tests/test_question_picture.py`:

1. 보기가 모두 `'① '`…`'⑤ '` + 그림 2장 + 원본 이미지 → **원본 이미지 1장, "원본 문항"** (q05 모양)
2. 위와 같고 문제 그림까지 3장 → 원본 이미지 (q14 모양)
3. 보기가 모두 빈칸인데 원본 이미지가 없음(`show_item_image` 거짓 또는 경로 없음) → 그림 (예전대로)
4. 보기에 글자가 있음 + 그림 → **그림** (지금 동작 그대로, 대부분의 그림 문항)
5. 보기 일부만 빈칸 → 그림 (지금 동작 그대로)
6. 그림 없음 + 원본 이미지 → 원본 이미지 (지금 동작 그대로)
7. 주관식(보기 없음) + 그림 → 그림 (빈 목록을 "모두 빈칸"으로 오해하지 않음)
8. `'①'`(공백 없음), `''`, `None` 보기도 빈칸으로 판단
9. `render_question` 연결 확인: q05 모양 문항으로 문제 화면을 만들면 `load_stack` 이 원본 이미지 경로 하나로 불리고 이름표가 "원본 문항"(`mock` 으로 `load_stack` 가로채기)

통과 기준: 새 테스트 모두 통과 + 기존 전체 523개 통과.

추가 확인(테스트 밖, 읽기만): 적재 파일 5개 전체 문항에 `question_picture_paths` 를 돌려, 지금 규칙과 결과가 **다른 문항이 정확히 `2023_03_hs1_q05`, `2020_03_hs1_q14` 두 개**인지 확인한다. 그 밖에 하나라도 바뀌면 멈추고 보고한다.

## 5. 바뀔 파일

| 표시 | 파일 | 역할 |
|---|---|---|
| M | `app/images.py` | `choices_are_pictures`, `question_picture_paths` 추가 |
| M | `app/main.py` | `render_question` 의 그림 고르기 3줄 교체 |
| U | `tests/test_question_picture.py` | 4절 테스트 |
| M | `tools/review/ebsi_add_check.py`, `tests/test_ebsi_add_check.py` | (3-4 를 승인하면) 참고 한 줄 + 테스트 1개 |
| M | `PROJECT_STATUS.md` | 기록, 7절 항목 해결 표시 |

## 6. 배포 전 수동 확인 (PowerShell)

두 문항만 담은 연습 파일로 내 PC 에서 띄운다(로그인 없는 교사 시험 모드, 고1 그림은 `data/ebsi/figures` 에서 읽음).

```powershell
cd D:\math2026113-_pdf\math20261127
$env:PYTHONIOENCODING = "utf-8"
python -m unittest tests.test_question_picture -v
python -m unittest
python -c "import json; rows=[l for l in open('data/ebsi/load/ebsi_h1.jsonl',encoding='utf-8') if json.loads(l)['source_ref'] in ('2023_03_hs1_q05','2020_03_hs1_q14')]; open(r'$env:TEMP\two.jsonl','w',encoding='utf-8').writelines(rows)"
$env:LOCAL_QUESTIONS = "$env:TEMP\two.jsonl"
python app\main.py
```

1. 브라우저에서 화면이 열리면 M33(중)을 골라 q05 를 낸다 → 문제 아래 그림이 **번호 ①~⑤ 가 있는 원본 문항 이미지 한 장**, 이름표 "원본 문항".
2. M21(상)을 골라 q14 → 직선 그림과 ①~⑤ 그래프가 번호대로 있는 원본 문항 이미지.
3. 창을 닫고 `Remove-Item Env:LOCAL_QUESTIONS` 로 연습 설정을 지운다.

배포는 사용자: `git add` → `git commit` → `powershell -ExecutionPolicy Bypass -File scripts\deploy_hf.ps1` → Space Logs 확인 → 학생 계정으로 고1 M33(중) 문항에서 q05 확인. DB·Storage 는 바꾸지 않으므로 06·업로드는 없다.

배포 뒤 할 일: 12-08 신고 중 `dfc3628e`(그리고 같은 단원 그림 신고)의 qid 가 q05 로 확인되면 `/admin/reports` 에서 '수정 완료 + 다시 공개'.

## 7. 사용자가 정할 것

1. 안 A 로 진행할지(추천), B·C 중 다른 안을 원하는지.
2. 3-4(새 회차 점검에 '보기가 그림인 문항' 참고 추가)를 함께 할지.
3. 1권에 이 수정 과정을 기록할지(예: 16-5 5-4절 뒤에 "수정" 한 단락, 또는 15장 부록 사례). 이번 계획에는 넣지 않았다.
