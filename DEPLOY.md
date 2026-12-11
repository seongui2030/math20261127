# 배포 안내 (GitHub → Hugging Face) — 월요일 실서비스용

> 모든 명령은 PowerShell, 폴더는 `D:\math20261127` 기준입니다.
> **비밀 키는 이 파일·코드·GitHub 어디에도 적지 않습니다.** 허깅페이스 Secrets 와 내 PC 환경변수에만 둡니다.

## 0. 올리기 전 점검 (2분)
```powershell
cd D:\math20261127
python -m unittest discover -s tests          # Ran 76 tests ... OK
git status --short                             # data\, *.csv 가 목록에 없어야 함
git grep -n -i "sb_secret\|service_role\|eyJ" -- . ":!DEPLOY.md" ":!db"   # 아무것도 안 나와야 함
```
- `data\` 와 학생 CSV(`*.csv`)는 `.gitignore` 로 막혀 있습니다. 목록에 보이면 **멈추고** 알려 주세요.
- 마지막 검사에서 줄이 나오면 키가 코드에 들어간 것입니다. 그 줄을 보내 주세요(키 값은 가리고).

### 버전 고정 (권장)
```powershell
pip freeze | findstr /i "gradio fastapi uvicorn starlette pyyaml"
```
나온 버전을 `requirements.txt` 의 `>=` 줄 대신 `gradio==x.y.z` 형태로 바꾸면, 허깅페이스가 내 PC 와 같은 버전을 설치합니다.

## 1. GitHub 에 올리기
```powershell
git init                                       # 이미 저장소면 이 줄은 건너뜀
git branch -M main
git remote add origin https://github.com/seongui2030/math20261127.git   # 이미 있으면 건너뜀
git add .
git status --short                             # 한 번 더 확인: data\, csv 없음
git commit -m "수학 AI 튜터: 로그인, 풀이 기록, 학생·교사·관리자 대시보드, 배포 설정"
git push -u origin main
```
GitHub 로그인 창이 뜨면 로그인합니다. (저장소가 이미 있고 내용이 달라 거절되면 그 메시지를 보내 주세요. `--force` 는 쓰지 마세요.)

## 2. 허깅페이스 Space 만들기
1. https://huggingface.co/new-space → 이름 입력(예: `math-tutor`) → **SDK: Docker → Blank** → 하드웨어 **CPU basic(무료)**.
2. **공개 범위: Public 을 선택하세요.** Private 이면 학생이 허깅페이스 계정이 없어 열 수 없습니다.
   - 공개되는 것은 프로그램 코드뿐입니다. 학생 명단·풀이 기록·키는 Supabase 와 Secrets 에만 있고, 로그인(명단 허용)해야 사용할 수 있습니다.
3. Space 의 **Settings → Variables and secrets** 에서 아래를 넣습니다.

| 종류 | 이름 | 값 |
|---|---|---|
| Secret | `SUPABASE_SERVICE_KEY` | Supabase 의 secret key (sb_secret_…) |
| Secret | `APP_SECRET` | **새로** 만든 긴 무작위 문자열(24자 이상). 내 PC 것과 달라도 됩니다 |
| Variable | `SUPABASE_URL` | https://〈프로젝트〉.supabase.co |
| Variable | `SUPABASE_PUBLISHABLE_KEY` | Supabase 의 publishable key (sb_publishable_…) |
| Variable | `BASE_URL` | `https://〈허깅페이스아이디〉-〈space이름〉.hf.space` (끝에 / 없이) |
| Variable | `STUDENT_POOL` | (아래 '학생에게 보일 문제' 에서 정함) |
| Variable (선택) | `NEIS_SCHOOL` | 나이스 학교 코드 `시도교육청코드:학교코드` (예: `X00:0000000`). 오늘 점심 카드·학사일정 불러오기에 씀. 비우면 둘 다 꺼짐 |
| Secret (선택) | `NEIS_KEY` | 나이스 교육정보 개방포털 인증키. 학사일정 불러오기에 **필수**(급식 카드는 없어도 됨) |

무작위 문자열 만들기: `python -c "import secrets; print(secrets.token_urlsafe(40))"`

## 3. 코드를 Space 로 보내기
허깅페이스 → Settings → **Access Tokens** 에서 **Write** 권한 토큰을 만듭니다(채팅에 붙여 넣지 마세요).
```powershell
git remote add space https://huggingface.co/spaces/〈아이디〉/〈space이름〉
git push space main
```
사용자 이름은 허깅페이스 아이디, 비밀번호 칸에는 **토큰**을 붙여 넣습니다. 올라가면 Space 가 자동으로 빌드합니다(2~5분). **Logs** 탭에서 `Uvicorn running on http://0.0.0.0:7860` 을 확인하세요.
(이후 고칠 때마다 `git push origin main` 과 `git push space main` 을 둘 다 합니다.)

## 4. Supabase 에 새 주소 허용 (필수)
Supabase → Authentication → **URL Configuration**
- **Site URL**: `https://〈아이디〉-〈space이름〉.hf.space`
- **Redirect URLs** 에 추가: `https://〈아이디〉-〈space이름〉.hf.space/**` (기존 localhost 줄은 그대로 둠)

구글 클라우드 설정은 바꿀 것이 없습니다(구글은 Supabase 주소로만 돌려보냅니다).

## 5. 접속 확인
- **허깅페이스 화면 안이 아니라 `https://〈아이디〉-〈space이름〉.hf.space` 를 직접** 엽니다. (허깅페이스 안의 액자 화면에서는 브라우저가 로그인 쿠키를 막습니다.)
- `https://….hf.space/healthz` → `ok`
- 시크릿 창에서 교사 → 관리자 → 테스트 학생 순서로 로그인해 봅니다. 학생에게는 이 주소를 알려 주세요(태블릿 홈 화면에 추가 권장).

## 6. 학생에게 보일 문제 (월요일 전에 꼭 정해야 함)
지금 문제은행은 모두 **검수 전(draft)** 이라 학생 계정에는 문제가 하나도 나오지 않습니다. 둘 중 하나를 고르세요.

- **A. 빠른 방법**: Space Variable `STUDENT_POOL` = `draft`. 학생에게도 검수 전 문제가 모두 나옵니다. 정답·해설이 검수 전이고(해설이 없는 문제는 "준비 중"으로 나옴), AI Hub 이용 조건도 확인 전이라는 점을 감수하는 선택입니다.
- **B. 권장 방법**: AI Hub 이용 조건을 확인한 뒤, 학생에게 열 문항만 공개로 바꿉니다. Supabase SQL Editor 에서 (범위를 좁혀서 실행하세요):
  ```sql
  update questions set verified = true, status = 'published', rights_status = 'cleared'
  where source = 'aihub' and status = 'draft' and unit_id in ('U01','U02')   -- ← 열 단원만
    and coalesce(solution_md, '') <> '';  -- verified·해설 조건: questions 의 게시 CHECK(001) 때문에 status 만 바꾸면 실패함
  ```
  이 경우 `STUDENT_POOL` 은 비워 둡니다. 서버를 다시 시작해야(Space → Settings → Restart) 반영됩니다.

이 선택은 선생님이 하셔야 합니다. 이용 허락 확인은 제가 대신할 수 없습니다.

## 7. 월요일 아침 체크리스트
- [ ] `…hf.space/healthz` 가 `ok`
- [ ] 학생 계정 하나로 로그인 → 문제 3개 풀기 → `/me` 달력 ✅
- [ ] 담임 계정 `/teacher` 에서 그 학생이 보임
- [ ] Supabase 무료 플랜: 7일간 접속이 없으면 프로젝트가 일시 중지될 수 있음 → 월요일 아침에 한 번 열어서 깨우기
- [ ] 허깅페이스 무료 Space 는 오래 안 쓰면 잠듦 → 첫 접속은 1분쯤 걸릴 수 있으니 수업 전에 한 번 열어 두기
- [ ] 문제가 생기면: Space → **Logs** 의 `[로그인 거절]`, `[조회 실패]`, `[기록 실패]` 줄을 확인

## 알려진 한계
- Space 의 파일(`data\sessions`)은 다시 시작하면 사라집니다. 진짜 기록은 Supabase `answer_log` 에 있습니다.
- 무료 CPU 한 대로 학생 100여 명이 동시에 쓰는 것은 처음입니다. 느리면 Space Settings 에서 하드웨어를 올릴 수 있습니다.
