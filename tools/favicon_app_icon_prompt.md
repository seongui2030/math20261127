# 파비콘 만들기와 앱 아이콘 추가 프롬프트

이 파일은 Claude Code(또는 다른 코딩 AI)에게 그대로 붙여 넣는 작업 지시문입니다. 아래 "붙여 넣을 프롬프트" 상자 안의 글을 복사해 쓰세요. 원본 그림만 바꾸면 다른 학교 앱에서도 같은 순서로 쓸 수 있습니다.

## 미리 알아 둘 사실

| 항목 | 내용 |
|---|---|
| 원본 그림 | `assets/favicon.ico` — 이름은 .ico 지만 실제로는 WEBP 1024×1024 (약 484KB) |
| 배포 제약 | `scripts/deploy_hf.ps1` 이 배포 때 `*.png *.jpg *.jpeg *.gif *.ico *.zip` 을 뺌 → 그림 파일로 두면 Space 에 안 올라감 |
| 해결 방향 | 작은 PNG 로 바꿔 파이썬 파일 안에 base64 글자로 담고, 앱 주소로 내보냄 |
| 필요한 크기 | 32px(브라우저 탭) · 180px(아이폰 홈 화면) · 192·512px(안드로이드 홈 화면) |
| 예상 용량 | PNG 32=약 1KB, 180=약 22KB, 192=약 25KB, 512=약 147KB (512 는 색 줄이기로 더 작게 가능) |
| 아이콘을 넣을 화면 | `app/server.py` 의 `PAGE`(로그인 첫 화면), `app/dashboards.py` 의 `layout()`(내 기록·교사·관리자 화면 전부), `app/demo.py`(체험 모드), `app/network.py` 의 `DENY`(접속 차단 화면), Gradio 문제 풀기 화면(`/app`) |
| Gradio 버전 | 6.32.0 — `gr.mount_gradio_app(..., head=..., favicon_path=...)` 를 받음. 이 저장소는 `inspect.signature` 로 받는 인자만 넘기는 방식(`ui.LAUNCH_CSS`)을 씀 |
| 로그인 검사 | `server.Guard` 는 `/app /me /teacher /admin` 아래만 막음 → 새 아이콘 주소는 그 밖에 두면 로그인 없이 열림 |

## 붙여 넣을 프롬프트

```text
프로젝트 폴더 D:\math2026113-_pdf\math20261127 에서 작업한다. 모든 응답은 한국어로 한다.
AGENTS.md 의 순서를 따른다: 먼저 계획을 설명하고, 내가 승인하면 테스트를 먼저 쓰고, 그다음 구현한다.

목표: assets/favicon.ico 그림을 앱의 파비콘과 휴대폰 홈 화면 아이콘으로 쓴다.

1. 그림 확인
   - assets/favicon.ico 의 실제 형식과 크기를 Pillow 로 확인한다(확장자를 믿지 말 것).

2. 변환 스크립트 scripts/make_app_icon.py (새 파일)
   - 원본을 RGBA 로 열어 32, 180, 192, 512 정사각 PNG 로 줄인다(LANCZOS, optimize=True).
   - 결과를 app/app_icon_data.py 에 base64 문자열 상수로 쓴다(사람이 고치지 않는 생성 파일이라고 첫 줄에 적기).
   - 원본 경로를 인자로 받을 수 있게 하고, 실행할 때마다 같은 결과가 나오게 한다.
   - 이유: scripts/deploy_hf.ps1 이 *.png *.ico 를 배포에서 빼기 때문에 그림 파일로는 Space 에 안 올라간다.
     deploy_hf.ps1 은 고치지 않는다.

3. app/app_icon.py (새 파일)
   - HEAD_LINKS: <link rel="icon" sizes="32x32" href="/favicon.ico">, apple-touch-icon(/apple-touch-icon.png),
     <link rel="manifest" href="/manifest.webmanifest">, <meta name="theme-color" ...> 를 담은 문자열.
   - routes(): (경로, 함수, methods) 목록. /favicon.ico(32px PNG, image/png), /apple-touch-icon.png(180),
     /icon-192.png, /icon-512.png, /manifest.webmanifest(application/manifest+json;
     name·short_name "수학 AI 튜터", start_url "/", display "standalone", icons 192·512).
   - 응답에 Cache-Control: public, max-age=86400 을 붙인다.

4. 연결
   - app/server.py create_app(): 아이콘 routes 를 체험 모드·정식 모드 모두에 add_route 한다.
     mount_gradio_app 에 head=HEAD_LINKS 를 넘긴다(기존 LAUNCH_CSS 처럼 signature 에 있을 때만).
   - app/server.py PAGE, app/dashboards.py layout(), app/demo.py 페이지 머리, app/network.py DENY 의 <head> 에
     HEAD_LINKS 를 넣는다. PAGE 는 str.format 을 쓰므로 중괄호가 생기지 않게 주의한다.
   - 새 주소는 Guard·NetworkGuard 가 막는 경로(/app /me /teacher /admin) 밖에 둔다.

5. 테스트 tests/test_app_icon.py (구현보다 먼저)
   - 각 주소가 200, 올바른 Content-Type, PNG 서명(\x89PNG) 을 돌려준다.
   - PNG 를 Pillow 로 열었을 때 크기가 32·180·192·512 와 같다.
   - manifest 가 JSON 으로 읽히고 icons 에 192·512 가 있다.
   - 로그인 쿠키 없이 요청해도 /login 으로 돌아가지 않는다(Guard 를 씌운 앱으로 확인).
   - server.page(), dashboards.layout(), demo 페이지, network DENY 의 HTML 에 rel="icon" 과 rel="manifest" 가 있다.
   - 기존 전체 테스트(python -m unittest)도 모두 통과해야 한다.

6. 끝나면
   - 파일별 변경 내용을 새 파일 U, 수정 파일 M 으로 표시해 알려 준다.
   - 체험 모드 수동 확인 명령을 준다: powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
     → 브라우저 탭 아이콘, http://127.0.0.1:7860/favicon.ico, /manifest.webmanifest 확인.
   - git commit·push·deploy_hf.ps1 은 내가 직접 한다. 명령만 알려 준다.

하지 말 것: 비밀 값 출력, deploy_hf.ps1 수정, 원본 assets/favicon.ico 삭제·덮어쓰기, 승인 전 코드 작성.
```

## 직접 확인하는 순서 (구현이 끝난 뒤)

```powershell
cd D:\math2026113-_pdf\math20261127
python -m unittest tests.test_app_icon -v
python -m unittest
powershell -ExecutionPolicy Bypass -File scripts\demo.ps1
```

- 브라우저에서 `http://127.0.0.1:7860` 을 열어 탭에 아이콘이 보이는지 봅니다(안 바뀌면 Ctrl+F5).
- `http://127.0.0.1:7860/favicon.ico`, `http://127.0.0.1:7860/manifest.webmanifest` 를 직접 열어 봅니다.
- 배포 뒤 휴대폰에서 Space 주소를 열고 '홈 화면에 추가'를 눌러 아이콘과 이름 '수학 AI 튜터'가 붙는지 봅니다.

## 막힐 때

| 증상 | 원인 | 고치는 법 |
|---|---|---|
| 탭 아이콘이 예전 그대로 | 브라우저가 옛 파비콘을 기억 | Ctrl+F5, 또는 새 시크릿 창 |
| `/favicon.ico` 가 로그인 화면으로 감 | 아이콘 주소가 Guard 보호 경로 아래에 있음 | 주소를 `/app` 밖으로 |
| Space 에서만 아이콘 404 | 그림 파일로 두어 배포에서 빠짐 | base64 를 담은 .py 로 |
| `KeyError` 또는 `ValueError: Single '}'` | `PAGE.format()` 안에 중괄호가 섞임 | 링크 문자열을 format 인자로 넘기거나 중괄호 두 번 |
| 아이폰 홈 화면에 아이콘 대신 화면 캡처 | apple-touch-icon 링크 빠짐 | 모든 화면 머리에 HEAD_LINKS 넣기 |
