# 수학 AI 튜터 실습 저장소 (math-ai-tutor-2022)

AI Hub '수학 교과 문제 풀이과정 데이터'로 우리 반 수학 AI 튜터를 만들고 배포하는 과정을 **직접 따라 해 보는** 연수용 저장소입니다.
이 폴더 하나에 앱 코드, AI Hub 와 구조가 같은 **예시 데이터**, 3개월 기록이 들어 있는 **가상 학교**가 모두 들어 있습니다.

- 학생: 카드형 풀이, 하·중·상 학습 사다리, 틀린 문제 재도전, 태권도 띠
- 반별 협동학습: 검은띠 학생이 멘토로 나서고, 친구는 "이 친구에게 배웠어요"로 도움을 기록
- 담임: 학급 현황, 미접속·반복 오답 학생, 상담 메모, 멘토 연결 켜기/끄기
- 관리자: 학년·반·월별 통계 그래프와 CSV, 멘토링 효과 검정

> 예시 데이터와 가상 학교의 학생·교사·기록은 모두 **가상으로 만든 것**입니다. 실제 AI Hub 원문은 들어 있지 않습니다(재배포 금지).
> 가상 기록 속 멘토링 '효과'는 통계 연습을 위해 생성기가 일부러 넣은 값이며, 실제 효과의 근거가 아닙니다.

---

## 1. 처음 시작하기 (10분)

### 준비물
Python 3.11 또는 3.12, Git, VS Code (설치할 때 **PATH 에 추가** 체크)

### 압축 풀고 저장소 만들기
1. PowerShell 에서 **`Expand-Archive`** 로 풉니다. (zip 파일이 `내려받기` 폴더에 있고 `D:\연수` 에 풀 때)

```powershell
Expand-Archive "$env:USERPROFILE\Downloads\math-ai-tutor-2022.zip" -DestinationPath D:\연수
cd D:\연수\math-ai-tutor-2022
```

   → `D:\연수\math-ai-tutor-2022\` 폴더 **하나**가 생깁니다.
   - 탐색기의 "압축 풀기"를 쓰면 `math-ai-tutor-2022\math-ai-tutor-2022\` 처럼 폴더가 두 번 겹칩니다. 그때는 **안쪽** 폴더를 엽니다.
   - 다른 git 저장소 폴더 **안**에 풀지 않습니다. 그 안에서는 `git` 명령이 바깥 저장소에 대해 동작합니다.
2. VS Code → **파일 → 폴더 열기** → `D:\연수\math-ai-tutor-2022` 폴더.
3. VS Code 터미널(`` Ctrl+` ``)에서 (가상환경을 쓰면 PC 의 다른 파이썬 프로그램에 영향이 없습니다):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1                 # 오류가 나면: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pillow pdfplumber
python -m unittest discover -s tests          # 마지막 줄이 OK 면 준비 끝
```

4. 내 GitHub 저장소로 만들기 (GitHub 에서 **같은 이름** `math-ai-tutor-2022` 의 빈 저장소를 먼저 만든 뒤):

```powershell
git init
git add .
git commit -m "실습 시작"
git branch -M main
git remote add origin https://github.com/〈내 아이디〉/math-ai-tutor-2022.git
git push -u origin main
```

`practice_data/` 는 `.gitignore` 로 GitHub 에 올라가지 않습니다(언제든 다시 만들 수 있음).

---

## 2. 체험 모드: 학생·담임·관리자 화면 둘러보기 (Supabase·구글 계정 없이)

압축 풀기부터 체험 모드까지 한 번에 (PowerShell, zip 이 `내려받기` 폴더에 있을 때):

```powershell
Expand-Archive "$env:USERPROFILE\Downloads\math-ai-tutor-2022.zip" -DestinationPath D:\연수
cd D:\연수\math-ai-tutor-2022
python -m venv .venv                                       # 이 실습 전용 패키지 상자 (01-3)
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m unittest discover -s tests                       # 마지막 줄: Ran 473 tests ... OK
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
```

- 이미 풀었다면 `cd D:\연수\math-ai-tutor-2022` 다음 마지막 줄만 실행합니다.
- 같은 곳에 다시 풀면 "이미 있음" 오류가 납니다. 새로 시작하려면 `Remove-Item -Recurse -Force D:\연수\math-ai-tutor-2022` 로 지운 뒤 풀거나, `Expand-Archive … -Force` 로 덮어씁니다.
- 테스트 중간의 `[조회 실패]`·`[로그인 거절]` 줄은 실패 상황을 일부러 시험하는 정상 출력입니다.

브라우저에서 http://localhost:7860 → 계정을 골라 들어갑니다. 로그아웃하고 다른 역할로 바꿔 볼 수 있습니다. 끝내려면 PowerShell 에서 `Ctrl+C`.

| 역할 | 둘러볼 곳 |
|---|---|
| 학생 (1반 1번 등) | 문제 풀기 → 결과의 멘토 안내, `내 기록` 달력·단원 띠, `반복 오답` |
| 담임 (1~3반) | `교사` 학급 현황, 학생 상세·상담 메모, 단원별 멘토 표, 멘토 연결 켜기/끄기 |
| 관리자 | `관리자` 학급별 참여, `📊 통계` 그래프·CSV·멘토링 효과 |

- 가상 학교: 중학교 1학년 3개 반 75명, 담임 3명, 관리자 1명, 3개월 풀이 기록. 1·2반은 멘토 연결 켜짐, 3반은 꺼짐.
- 체험 중에 푼 문제·바꾼 설정은 메모리에만 남고, 서버를 끄면 처음 상태로 돌아갑니다.
- 직접 실행하려면: `python scripts\make_demo_school.py` 다음 `$env:DEMO = "on"; python -m app.server`

---

## 3. 데이터 실습: AI Hub 구조의 예시 데이터로 문항 만들기

예시 데이터는 `practice_data\aihub_sample\3.개방데이터\1.데이터\` 에 AI Hub 와 **같은 폴더·파일 이름·JSON 구조**로 들어 있습니다(160문항, 단원 8개, 그림 문항 포함, 연습용 결함 포함).

```powershell
python scripts\make_practice_data.py                                          # 예시 데이터 다시 만들기
python scripts\04_normalize_aihub.py --root practice_data\aihub_sample --out practice_data\norm
python scripts\21_aihub_fix.py --src practice_data\norm\aihub_A.jsonl --out practice_data\norm\aihub_A_fixed.jsonl --ov practice_data\none.jsonl
python scripts\22_aihub_b_figures.py --src practice_data\norm\aihub_B.jsonl --out practice_data\norm\aihub_B_sel.jsonl --ov practice_data\none.jsonl --units M17,M22 --raw "practice_data\aihub_sample\3.개방데이터\1.데이터" --fig-dir practice_data\figures
python scripts\sim_session.py --file practice_data\norm\aihub_A_fixed.jsonl --unit M04
```

예상 결과: 04 → `A 114 | B 20 | C 26`, 21 → `R2_answer_label 12 · R1_sub_label 6 · R6_stem_number 6`, 22 → `남김 16 / 뺌 4`.

### 실제 AI Hub 데이터로 하려면
AI Hub(aihub.or.kr)에서 '수학 교과 문제 풀이과정 데이터' 이용 신청·승인 후 내려받고, 위 명령의 `--root` 만 내려받은 `1.데이터` 폴더로 바꿉니다.
실제 데이터 결과물(`*.jsonl`, 그림)은 이용 조건상 공개 저장소에 올리지 않습니다(`.gitignore` 로 막혀 있음).

---

## 4. 내 학교에 배포하기 (각자 Supabase·구글 설정)

`docs\연수_Supabase_구글_설정.md` 를 순서대로 따라 합니다. Supabase 프로젝트 → SQL 001~010 → 명단 → 구글 로그인 → 내 PC 에서 로그인 시험 → 문항 적재 → Hugging Face Space 배포.

---

## 폴더 지도

```
app/            앱 (server 로그인·보호, main 풀이 화면, engine 채점·사다리, dashboards 학생·담임·관리자, stats 통계, demo 체험 모드)
scripts/        데이터 처리(04·21·22·06·07…), 예시 데이터·가상 학교 생성, demo.ps1, deploy_hf.ps1
db/             Supabase SQL 001~010 (번호 순서로 실행)
configs/        단원 체계(curriculum_units.yaml), 성취기준→단원 대응표
tests/          자체 테스트 (python -m unittest discover -s tests)
practice_data/  예시 데이터·정규화 결과·그림·가상 학교 (GitHub 제외, 다시 만들 수 있음)
docs/           연수용 따라 하기 문서
AGENTS.md       기능을 고칠 때의 작업 규칙 (계획 설명 → 승인 → 테스트 먼저)
PROJECT_STATUS.md  내 작업 기록 (작업할 때마다 갱신)
```

## 지켜 주세요
- 키(`SUPABASE_SERVICE_KEY` 등)와 학생 명단은 **코드·GitHub·채팅에 적지 않습니다.** PowerShell 창의 환경 변수와 Hugging Face Secrets 에만 둡니다(`.env.example` 참고).
- 운영 키가 설정된 창에서는 체험 모드가 켜지지 않습니다(안전장치). 체험은 새 창에서 `scripts\demo.ps1` 로 하세요.
