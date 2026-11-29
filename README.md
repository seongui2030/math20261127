$readme = @'
---
title: Math AI Tutor
emoji: 🧮
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# 수학 AI 튜터

학교 점심시간(15분)에 쓰는 수학 문제 풀이 도우미입니다.
구글 로그인 → 단원 → 난이도(하/중/상) → 채점·해설, 틀린 문제 다시 풀기, 학생 달력, 교사·관리자 대시보드.

- 학습 엔진(문제 선택·난이도 이동·채점)은 LLM 과 분리된 규칙 기반입니다.
- 학생 개인정보(명단·풀이 기록)는 이 저장소에 없습니다. Supabase(PostgreSQL, RLS)에만 저장됩니다.
- 설치·배포 방법은 DEPLOY.md 를 보세요.
'@
[System.IO.File]::WriteAllText("$PWD\README.md", $readme, (New-Object System.Text.UTF8Encoding $false))
Get-Content README.md -TotalCount 4
git add README.md
git commit -m "README: Hugging Face Space 설정"
git push origin main

# 준비물_설치: git bash, VSCode, Claude 설치하기, AI HUB api-key, git repo, Claude key

# 준비물_데이터: Ebsi_년간4회 모의고사

# [git repo](https://github.com/seongui2030/math20261127.git)

먼저, PowerShell에서 D:\ 드라이브 이동한 후 깃저장소 복사하기

```bash
git clone https://github.com/seongui2030/math20261127.git
```

# aihubshell이 다운로드 폴더에 있을 때 사용하는 방법 (Windows Git Bash)

AI Hub 데이터를 `aihubshell`로 받기 위한 안내입니다.
`aihubshell`은 윈도우 프로그램이 아니라 bash 스크립트이므로 Git Bash(또는 WSL)에서 실행합니다.

## 1. 파일 위치 확인

Git Bash에서 `C:\Users\user\Downloads`는 `/c/Users/user/Downloads` (또는 `~/Downloads`)입니다.

```bash
ls ~/Downloads | grep -i aihub
```

브라우저로 받았다면 파일명이 `aihubshell`이 아니라 `aihubshell.do`, `aihubshell.sh`처럼 확장자가 붙어 있을 수 있습니다.
출력된 **실제 파일명**을 이후 명령에 그대로 사용합니다.

## 2. 방법 A. 데이터 폴더로 복사해서 실행 (추천)

데이터를 `/d/수학`에 받는 경우, 스크립트를 그 폴더로 복사하면 경로가 단순해집니다.

```bash
cp ~/Downloads/aihubshell /d/수학/
cd /d/수학
chmod +x aihubshell
./aihubshell -help
```

파일명이 다르면 복사하면서 이름을 `aihubshell`로 바꿉니다.

```bash
cp ~/Downloads/aihubshell.do /d/수학/aihubshell
```

## 3. 방법 B. Downloads에 둔 채 전체 경로로 실행

```bash
cd /d/수학
chmod +x ~/Downloads/aihubshell
~/Downloads/aihubshell -mode l | grep 수학
```

이 경우에도 다운로드 데이터는 명령을 실행한 위치(`/d/수학`)에 저장됩니다.

## 4. 오류가 날 때

### `bad interpreter` 또는 `\r` 관련 오류

브라우저로 저장하면서 줄바꿈이 윈도우 형식(CRLF)으로 바뀐 경우입니다. 아래 명령으로 변환합니다.

```bash
sed -i 's/\r$//' aihubshell
```

### 가장 간단한 해결: 다시 받기

데이터를 저장할 폴더에서 `curl`로 직접 받으면 줄바꿈 문제가 없습니다.

```bash
cd /d/수학
curl -o aihubshell https://api.aihub.or.kr/api/aihubshell.do
chmod +x aihubshell
```

### `sudo`가 동작하지 않을 때

`sudo cp aihubshell /usr/bin/`은 Git Bash에서 필요하지 않습니다. 위의 `./aihubshell` 방식으로 실행하면 됩니다.

## 5. 데이터셋 조회 및 다운로드

```bash
# 도움말
./aihubshell -help

# 데이터셋 목록 검색
./aihubshell -mode l | grep 수학

# 데이터셋 파일 구조와 filekey 확인 (예: 수학 교과 문제 풀이과정 데이터 = 71859)
./aihubshell -mode l -datasetkey 71859

# 전체 다운로드
./aihubshell -mode d -datasetkey 71859 -aihubapikey '발급받은API키'

# 일부 파일만 다운로드 (filekey는 콤마로 구분)
./aihubshell -mode d -datasetkey 71859 -filekey 562016,562017 -aihubapikey '발급받은API키'
```

## 6. 참고

- 목록 형식은 `데이터셋키, 데이터명`이며 데이터명은 한글이므로 `grep`도 한글로 검색합니다.
- API key에 특수문자가 있으면 반드시 홑따옴표(`'`)로 감쌉니다.
- 해당 데이터셋의 다운로드 승인(AI Hub 홈페이지)이 되어 있어야 합니다.
- 다운로드가 끝나면 압축 해제와 zip 삭제가 자동으로 진행되므로 데이터 크기의 2~3배 여유 공간을 확보합니다.
- 다운로드 데이터는 명령을 실행한 폴더에 저장됩니다.
---
# AI Hub 수학 교과 문제 풀이과정 데이터: 초등학교 제외 다운로드 (중1~고1)

데이터셋 키 `71859` 중 초등학교(3~6학년, 01~04번)를 제외하고 **중학교 1학년~고등학교 1학년(05~08번)** 파일만 받는 방법입니다.
Windows Git Bash에서 `aihubshell`을 `/d/수학` 폴더에 두고 실행하는 것을 기준으로 합니다.

## 1. 받을 파일 (filekey)

| 구분 | 포함할 파일 | filekey |
|---|---|---|
| Training 원천데이터 | TS_05 ~ TS_08 | 562016 ~ 562023 |
| Training 라벨링데이터 | TL_05 ~ TL_08 | 562032 ~ 562039 |
| Validation 원천데이터 | VS_05 ~ VS_08 | 562048 ~ 562055 |
| Validation 라벨링데이터 | VL_05 ~ VL_08 | 562064 ~ 562071 |

- 총 32개 파일, 용량은 합쳐서 약 480MB입니다.
- 객관식(`_01`)과 주관식(`_02`)이 모두 포함됩니다.

## 2. 사전 준비

- AI Hub 로그인 후 **API key** 발급 (메일로 전달됨)
- 데이터셋(71859)의 **다운로드 신청 승인**
- 데이터를 저장할 폴더로 이동

```bash
cd /d/수학
```

## 3. Training만 받기 (원천 + 라벨링)

```bash
./aihubshell -mode d -datasetkey 71859 -filekey 562016,562017,562018,562019,562020,562021,562022,562023,562032,562033,562034,562035,562036,562037,562038,562039
```

---
# VSCode 확장 프로그램을 다른 컴퓨터로 옮기는 방법

기존 컴퓨터의 VSCode에 설치된 확장 프로그램을 다른 컴퓨터의 VSCode에 그대로 설치하는 방법입니다.

## 방법 1. 설정 동기화 (가장 간편, 추천)

GitHub 또는 Microsoft 계정으로 확장 프로그램, 설정, 단축키를 자동 동기화합니다.

1. 기존 컴퓨터 VSCode 왼쪽 아래 **계정 아이콘 → 설정 동기화 켜기** 클릭
2. 동기화할 항목에서 **확장(Extensions)** 이 체크되어 있는지 확인 후 로그인
3. 다른 컴퓨터 VSCode에서 같은 계정으로 로그인하고 **설정 동기화 켜기**
4. 충돌 안내가 나오면 **원격 항목 병합** 또는 **원격으로 바꾸기** 선택

## 방법 2. 확장 목록을 내보내서 설치

다른 컴퓨터에서 인터넷 연결이 되는 경우에 사용합니다.

### 2-1. 기존 컴퓨터에서 목록 저장

```bash
code --list-extensions --show-versions > extensions.txt
```

버전 없이 이름만 저장하려면 아래처럼 실행합니다.

```bash
code --list-extensions > extensions.txt
```

### 2-2. extensions.txt 저장 위치

`extensions.txt`는 **명령어를 실행한 터미널의 현재 폴더** 에 저장됩니다.

| 터미널 | 현재 위치 확인 |
|---|---|
| Git Bash | `pwd` |
| PowerShell | `pwd` |
| CMD | `cd` |

- Git Bash를 막 열고 실행했다면 홈 폴더(`C:\Users\사용자명`)에 저장됩니다.
- VSCode 내장 터미널에서 실행했다면 열어 둔 프로젝트 폴더에 저장됩니다.

파일 확인과 폴더 열기:

```bash
ls extensions.txt
cat extensions.txt
explorer .
```

저장 위치를 직접 지정하려면 경로를 앞에 붙입니다.

```bash
# 바탕화면에 저장 (Git Bash)
code --list-extensions --show-versions > ~/Desktop/extensions.txt
```

```powershell
# 바탕화면에 저장 (PowerShell)
code --list-extensions --show-versions > "$env:USERPROFILE\Desktop\extensions.txt"
```

### 2-3. 다른 컴퓨터로 파일 옮기기

`extensions.txt`를 USB 또는 클라우드로 다른 컴퓨터에 복사합니다.

### 2-4. 다른 컴퓨터에서 일괄 설치

Git Bash:

```bash
cat extensions.txt | xargs -L 1 code --install-extension
```

PowerShell:

```powershell
Get-Content extensions.txt | ForEach-Object { code --install-extension $_ }
```

CMD:

```
for /f %i in (extensions.txt) do code --install-extension %i
```

`--show-versions`로 저장했다면 `확장명@버전` 형식이라 그대로 설치됩니다.

## 방법 3. 프로필 내보내기/가져오기

확장뿐 아니라 설정, 단축키, 스니펫까지 묶어서 옮길 수 있습니다.

1. 왼쪽 아래 **톱니바퀴 → 프로필 → 프로필 내보내기**
2. `.code-profile` 파일로 저장하거나 GitHub Gist로 공유
3. 다른 컴퓨터에서 **톱니바퀴 → 프로필 → 프로필 가져오기** 로 파일 또는 링크 선택

## 방법 4. 확장 폴더 직접 복사 (오프라인 환경용)

다른 컴퓨터에 인터넷이 없을 때만 사용합니다.

- 윈도우 기본 확장 폴더: `C:\Users\사용자명\.vscode\extensions`
- 이 폴더를 새 컴퓨터의 같은 경로에 덮어씌운 뒤 VSCode를 재시작합니다.
- OS나 VSCode 버전이 다르면 일부 확장이 동작하지 않을 수 있어 권장하지 않습니다.

## 참고

- `code` 명령이 인식되지 않으면 VSCode에서 `Ctrl+Shift+P → Shell Command: Install 'code' command in PATH`를 실행합니다. 윈도우는 보통 설치 시 자동 등록됩니다.
- 설정까지 옮기려면 `%APPDATA%\Code\User\settings.json`도 함께 복사합니다.
- 방법 1~3은 각 컴퓨터에서 인터넷 연결이 필요하며, 보통은 **방법 1**이 가장 안정적입니다.

---
# git push 403 오류 해결 (계정 불일치)

## 오류 메시지

```
remote: Permission to seongui2030/math20261127.git denied to daeunbi4798.
fatal: unable to access 'https://github.com/seongui2030/math20261127.git/': The requested URL returned error: 403
```

## 원인

`push`를 시도한 컴퓨터에 저장된 GitHub 로그인 계정이 `daeunbi4798`인데, 저장소 `seongui2030/math20261127`에는 이 계정의 쓰기 권한이 없어서 거부(403)된 것입니다.
저장소 주소(`seongui2030`)와 로그인 계정(`daeunbi4798`)이 서로 다릅니다.

윈도우에서는 한 번 로그인한 GitHub 계정 정보가 **자격 증명 관리자**에 저장되어, 이후 모든 `git push`에 자동으로 쓰이기 때문에 자주 생기는 문제입니다.

## 먼저 확인할 것

```bash
git remote -v
```

주소의 계정명이 `seongui2030`인지 확인합니다. 어느 계정으로 푸시하려는지에 따라 해결 방법이 달라집니다.

## 해결 방법 A. `seongui2030` 계정으로 푸시하려는 경우

저장된 `daeunbi4798` 로그인 정보를 지워서 다시 로그인하게 만듭니다.

1. 윈도우 검색에서 **자격 증명 관리자** 실행
2. **Windows 자격 증명** 탭 선택
3. `git:https://github.com` 항목을 찾아 **제거**
4. 다시 `git push` 실행 후, 로그인 창이 뜨면 `seongui2030` 계정으로 로그인

---
