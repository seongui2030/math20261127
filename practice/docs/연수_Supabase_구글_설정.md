# 각자 Supabase·구글 로그인 설정하고 배포하기 (따라 하기)

체험 모드는 계정 없이 화면을 보는 방법입니다. 이 문서는 **내 학교에서 실제로 쓰는 앱**을 만드는 방법입니다.
연수생마다 자기 Supabase 프로젝트와 구글 로그인을 연결하고, Hugging Face Space 에 배포합니다. 처음이면 1~2시간 걸립니다.

> **키는 어디에도 적지 않습니다.** 이 문서·코드·GitHub·채팅·스크린숏에 키 값을 넣지 마세요.
> 내 PC 에서는 PowerShell 창의 `$env:이름 = "값"` 으로만 쓰고(창을 닫으면 사라짐), Space 에서는 Secrets 에 넣습니다.

| 단계 | 하는 일 | 확인 |
|---|---|---|
| 1 | Supabase 프로젝트 만들기, 키 3개 확인 | 비밀번호 관리자에 저장 |
| 2 | SQL 001~010 실행 | 표 목록에 `questions`, `allowed_users`, `answer_log` 등 |
| 3 | 허용 명단(학생·교사) 올리기 | `allowed_users` 에 행이 생김 |
| 4 | 구글 로그인 연결 | Supabase Google Provider 켜짐 |
| 5 | 내 PC 에서 로그인 시험 | 내 계정으로 `/app` 들어감 |
| 6 | 문항·그림 올리기 | 학생 계정에 카드가 보임 |
| 7 | Hugging Face Space 배포 | `https://〈아이디〉-〈space이름〉.hf.space/healthz` → ok |

---

## 1. Supabase 프로젝트

1. supabase.com 가입 → **New project**. 지역은 서울(Northeast Asia, Seoul).
2. **Project Settings → API Keys** 에서 확인해 비밀번호 관리자에 저장:
   - 프로젝트 주소 `https://〈프로젝트〉.supabase.co`
   - publishable 키 (`sb_publishable_…`) : 공개되어도 되는 키
   - secret 키 (`sb_secret_…`) : **절대 공개 금지**. DB 전체를 읽고 쓸 수 있음

## 2. SQL 001~010 실행

Supabase → **SQL Editor** → **New query** 에 `db\` 폴더의 파일 내용을 붙여 넣고 **Run**. **번호 순서대로** 10개 모두 실행합니다.

| 파일 | 만드는 것 |
|---|---|
| `001_schema.sql` | 문항·단원 표 |
| `002_seed_units.sql` | 단원 125개 (001 다음에) |
| `003_roster.sql` | 허용 명단, 로그인 때 역할·학급 자동 배정 |
| `004_records.sql` | 풀이 기록 |
| `005_ebsi_search.sql` | 그림 여러 장 열(`figure_paths`) 등 — **예시 그림 문항 적재에 필요** |
| `006_ebsi_embedding.sql` | 벡터 검색 준비(pgvector) |
| `007_mentoring.sql` | 멘토 신청·학급 멘토 연결·배웠어요 기록 |
| `008_question_reports.sql` | 문항 오류 신고·임시 숨김 |
| `009_year_rollover.sql` | 학교 설정·학년도 전환 |
| `010_calendar_network.sql` | 학사 일정 구분(시험·방학·휴일·행사)·교사 외부 접속 허락 |

- 여러 번 실행해도 안전하게 만들어져 있습니다. 오류가 나면 메시지를 그대로 복사해 두고, 앞 번호를 실행했는지 확인합니다.
- 실행 뒤 **Table Editor** 에서 표가 생겼는지 봅니다.

## 3. 허용 명단 올리기

명단에 있는 구글 계정만 로그인할 수 있습니다. **첫 로그인 전에** 올립니다.

CSV 두 개를 만듭니다(엑셀에서 "CSV UTF-8" 로 저장). 실제 학생 이메일이 들어가므로 `data\roster\` 처럼 `.gitignore` 로 막힌 폴더에 둡니다.

```text
학생: name,grade,class,number,email      (학생 이메일은 gmail.com)
교사: name,grade,class,subject,email     (name 이 admin 인 행 = 관리자)
```

처음에는 **나 자신만** 넣어 시험합니다(교사 CSV 에 `admin,,,,〈내 gmail〉` 한 줄, 학생 CSV 에 시험용 계정 한 줄).

```powershell
$env:SUPABASE_URL = "https://〈프로젝트〉.supabase.co"
$env:SUPABASE_SERVICE_KEY = "〈secret 키〉"
python scripts\08_import_roster.py --students data\roster\students.csv --teachers data\roster\teachers.csv --dry-run
python scripts\08_import_roster.py --students data\roster\students.csv --teachers data\roster\teachers.csv
```

## 4. 구글 로그인 연결

로그인은 **구글 → Supabase → 우리 앱** 두 단계로 돌아옵니다. 구글에는 Supabase 주소를, Supabase 에는 우리 앱 주소를 등록합니다.

1. Google Cloud Console → 프로젝트 만들기 → 동의 화면(앱 이름·지원 이메일) 설정.
2. **Clients → Create client → Web application**. **Authorized redirect URIs** 에:
   ```
   https://〈프로젝트〉.supabase.co/auth/v1/callback
   ```
   (우리 앱 주소가 아님에 주의)
3. 만들어진 Client ID·Client secret 을 Supabase → **Authentication → Sign In / Providers → Google** 에 넣고 켭니다.
4. Supabase → **Authentication → URL Configuration → Redirect URLs** 에 우리 앱 주소를 추가:
   ```
   http://localhost:7860/auth/callback
   ```
   (7단계에서 Space 주소도 추가)

## 5. 내 PC 에서 로그인 시험

**새 PowerShell 창**에서 (체험 모드 창과 나눠 씁니다):

```powershell
cd 〈math-ai-tutor-2022 폴더〉
$env:SUPABASE_URL = "https://〈프로젝트〉.supabase.co"
$env:SUPABASE_PUBLISHABLE_KEY = "〈publishable 키〉"
$env:SUPABASE_SERVICE_KEY = "〈secret 키〉"
$env:APP_SECRET = "〈24자 이상 무작위〉"       # python -c "import secrets; print(secrets.token_urlsafe(40))"
$env:BASE_URL = "http://localhost:7860"
$env:DATA_SOURCE = "local"
$env:LOCAL_QUESTIONS = "practice_data\norm\aihub_A_fixed.jsonl,practice_data\norm\aihub_B_sel.jsonl"
$env:STUDENT_POOL = "draft"
python -m app.server
```

http://localhost:7860 → 구글 로그인 → 관리자 계정이면 `/app` 과 `🛠️ 관리자`·`📊 통계` 가 보입니다.

- `[중단] 환경변수가 필요합니다: …` → 빠진 이름을 넣습니다.
- `허용 명단에 없는 계정` → 3단계 명단에 그 gmail 이 있는지 확인합니다.
- 주소를 `127.0.0.1` 이 아니라 `localhost` 로 엽니다(`BASE_URL` 과 같아야 쿠키가 맞음).

## 6. 문항과 그림 올리기

내 PC 에서 시험한 문항을 DB 에 넣습니다(5단계 창에서 서버를 끄고 이어서).

```powershell
python scripts\06_load_supabase.py --file practice_data\norm\aihub_A_fixed.jsonl practice_data\norm\aihub_B_sel.jsonl --dry-run
python scripts\06_load_supabase.py --file practice_data\norm\aihub_A_fixed.jsonl practice_data\norm\aihub_B_sel.jsonl
```

그림 (그림 문항 16개의 PNG):
1. Supabase → **Storage → New bucket** → 이름 `figures`, **Public bucket** 켜기.
2. `figures` 안에 폴더 `aihub` → 그 안에 `b` 를 만들고, `practice_data\figures\*.png` 를 모두 올립니다. (경로가 `figures/aihub/b/m1_000034_1.png` 모양이 되어야 함)
3. 그림 주소: `https://〈프로젝트〉.supabase.co/storage/v1/object/public/figures` → 7단계의 `FIGURE_BASE_URL`.

- 실제 AI Hub 데이터로 바꿀 때도 같은 명령에 파일 이름만 바꿉니다. **그림을 먼저 올리고 문항을 넣어야** 학생 화면에 빈 그림이 나오지 않습니다.
- 학생에게 보일 문항: 처음에는 `STUDENT_POOL=draft`(검수 전 문항도 보임)로 시작하고, 검수·이용 조건 확인이 끝난 단원부터 SQL 로 `published`·`cleared` 로 바꿉니다.

## 7. Hugging Face Space 배포

1. huggingface.co → **New Space** → SDK **Docker → Blank**, 하드웨어 CPU basic(무료), 공개 범위 **Public**(학생은 허깅페이스 계정이 없음. 공개되는 것은 코드뿐이고 명단·기록·키는 Supabase 와 Secrets 에만 있음).
2. Space → **Settings → Variables and secrets**:

| 종류 | 이름 | 값 |
|---|---|---|
| Secret | `SUPABASE_SERVICE_KEY` | secret 키 |
| Secret | `APP_SECRET` | 새로 만든 24자 이상 무작위 |
| Variable | `SUPABASE_URL` | 프로젝트 주소 |
| Variable | `SUPABASE_PUBLISHABLE_KEY` | publishable 키 |
| Variable | `BASE_URL` | `https://〈아이디〉-〈space이름〉.hf.space` (끝에 / 없이) |
| Variable | `STUDENT_POOL` | `draft` (처음) |
| Variable | `FIGURE_BASE_URL` | 6단계 그림 주소 |
| Variable | `SUPABASE_EBSI_COLUMNS` | `on` |

   `DEMO` 는 넣지 않습니다(넣어도 운영 키가 있으면 안전장치가 막음).
3. Supabase → URL Configuration: **Site URL** 을 Space 주소로, **Redirect URLs** 에 `https://〈아이디〉-〈space이름〉.hf.space/auth/callback` 추가.
4. 코드 보내기 (Hugging Face → Settings → Access Tokens 에서 **Write** 토큰 발급, 비밀번호 칸에 토큰):

```powershell
git remote add space https://huggingface.co/spaces/〈아이디〉/〈space이름〉
git add . ; git commit -m "배포"
powershell -ExecutionPolicy Bypass -File scripts\deploy_hf.ps1
```

   `deploy_hf.ps1` 은 커밋된 main 을 그림 파일 없이 Space 로 보냅니다(GitHub 는 건드리지 않음). Space → **Logs** 에서 `Uvicorn running on http://0.0.0.0:7860` 을 확인합니다.
5. **허깅페이스 화면 안이 아니라** `https://〈아이디〉-〈space이름〉.hf.space` 를 직접 열어 로그인합니다(액자 화면에서는 로그인 쿠키가 막힘). `…/healthz` 가 `ok` 면 서버가 살아 있는 것입니다.

## 운영을 시작한 뒤

- 문항을 고치면: 06 `--refresh --with-solution` → Space **Settings → Restart** (문항은 앱 시작 때 읽음).
- 명단은 관리자 화면 **📦 학년도 전환**에서도 올릴 수 있습니다.
- 학생 오류 신고는 관리자 **🚩 오류 신고**에서 처리합니다.
- 효과를 보려면 **📊 통계**. 기록은 관찰 자료이므로 원인을 단정하지 말고, 필요하면 반별로 멘토 연결을 몇 주씩 번갈아 켜 보세요.
