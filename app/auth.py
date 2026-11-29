"""로그인 핵심 로직 (웹 프레임워크와 무관한 순수 함수들 — 그래서 시험하기 쉽습니다).

흐름 (구글 로그인을 Supabase 가 대신 처리하는 PKCE 방식)
  1) 서버가 일회용 비밀값(code_verifier)을 만들고, 그 해시(code_challenge)와 함께 학생을 Supabase 로 보냄
  2) Supabase -> 구글 로그인 -> 다시 우리 서버 /auth/callback?code=... 로 돌아옴
  3) 서버가 code + code_verifier 를 Supabase 에 내밀어 사용자 정보(uid, 이메일)를 받음
  4) 서버가 DB(profiles, allowed_users)에서 역할을 확인하고, 서명된 쿠키(mt_session)를 발급
브라우저에는 구글/Supabase 토큰을 남기지 않고, 이름·역할만 담은 서명 쿠키만 둡니다.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

SESSION_COOKIE = "mt_session"
PKCE_COOKIE = "mt_pkce"
SESSION_TTL = 12 * 3600      # 로그인 유지 12시간
PKCE_TTL = 600               # 로그인 시작~복귀 10분


class AuthError(Exception):
    """로그인 실패. reason 은 화면에 보일 짧은 한국어 문장."""

    def __init__(self, reason: str, code: str = "denied"):
        super().__init__(reason)
        self.reason, self.code = reason, code


@dataclass(frozen=True)
class Config:
    supabase_url: str
    auth_key: str        # Supabase 인증 API 를 부를 때 쓰는 키 (publishable 권장, 없으면 service 키)
    service_key: str     # DB 조회용 서버 비밀 키 (브라우저로 절대 내보내지 않음)
    secret: str          # 쿠키 서명용 비밀값
    base_url: str        # 이 앱의 주소. 예: http://localhost:7860

    @classmethod
    def from_env(cls) -> "Config":
        svc = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
        return cls(
            supabase_url=os.environ.get("SUPABASE_URL", "").strip().rstrip("/"),
            auth_key=os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip() or svc,
            service_key=svc,
            secret=os.environ.get("APP_SECRET", "").strip(),
            base_url=os.environ.get("BASE_URL", "http://localhost:7860").strip().rstrip("/"),
        )

    def problems(self) -> list[str]:
        out = []
        if not self.supabase_url:
            out.append("SUPABASE_URL")
        if not self.service_key:
            out.append("SUPABASE_SERVICE_KEY")
        if len(self.secret) < 24:
            out.append("APP_SECRET (24자 이상의 임의 문자열)")
        return out

    @property
    def secure_cookie(self) -> bool:
        return self.base_url.startswith("https://")


# ---------------------------------------------------------------- 서명 쿠키
def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(payload: dict, secret: str, ttl: int) -> str:
    body = dict(payload, exp=int(time.time()) + ttl)
    raw = _b64e(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    sig = _b64e(hmac.new(secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).digest())
    return raw + "." + sig


def verify(token: str | None, secret: str) -> dict | None:
    """서명과 만료를 확인하고 내용을 돌려준다. 이상하면 None."""
    if not token or not secret or token.count(".") != 1:
        return None
    raw, sig = token.split(".")
    want = _b64e(hmac.new(secret.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, want):
        return None
    try:
        body = json.loads(_b64d(raw).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(body, dict) or int(body.get("exp", 0)) < time.time():
        return None
    return body


def user_from_cookies(cookies: dict | None, secret: str) -> dict | None:
    body = verify((cookies or {}).get(SESSION_COOKIE), secret)
    if not body or not body.get("uid") or body.get("role") not in ("student", "teacher", "admin"):
        return None
    return {k: body.get(k) for k in ("uid", "email", "name", "role", "label")}


# ---------------------------------------------------------------- PKCE
def make_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = _b64e(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def authorize_url(cfg: Config, challenge: str) -> str:
    q = urllib.parse.urlencode({
        "provider": "google",
        "redirect_to": cfg.base_url + "/auth/callback",
        "code_challenge": challenge,
        "code_challenge_method": "s256",
        "prompt": "select_account",      # 학교 공용 태블릿에서 계정을 직접 고르게 함
    })
    return f"{cfg.supabase_url}/auth/v1/authorize?{q}"


# ---------------------------------------------------------------- Supabase 호출
def http_json(method: str, url: str, headers: dict, body: dict | None = None, timeout: int = 30):
    """(상태코드, 파싱된 JSON) 을 돌려준다. 네트워크 오류는 (0, {})."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            txt = resp.read().decode("utf-8") or "null"
            return resp.status, json.loads(txt)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, {}


def _key_headers(key: str) -> dict:
    h = {"apikey": key, "Content-Type": "application/json"}
    if key.count(".") == 2:                       # 예전 JWT 방식 키만 Authorization 도 필요
        h["Authorization"] = "Bearer " + key
    return h


def exchange_code(cfg: Config, code: str, verifier: str, http=http_json) -> dict:
    status, data = http("POST", f"{cfg.supabase_url}/auth/v1/token?grant_type=pkce",
                        _key_headers(cfg.auth_key), {"auth_code": code, "code_verifier": verifier})
    user = (data or {}).get("user") if status == 200 else None
    if not user or not user.get("id") or not user.get("email"):
        raise AuthError("로그인 정보를 확인하지 못했어요. 처음부터 다시 시도해 주세요.", "exchange_failed")
    return user


def _rest_get(cfg: Config, path: str, http) -> list:
    status, data = http("GET", f"{cfg.supabase_url}/rest/v1/{path}", _key_headers(cfg.service_key))
    if status != 200 or not isinstance(data, list):
        raise AuthError("서버에서 명단을 확인하지 못했어요. 잠시 뒤 다시 시도해 주세요.", "db_error")
    return data


def class_label(row: dict, role: str) -> str:
    """화면에 이름 앞에 붙일 학급 표시. 학생: '1학년 10반 25번', 교사: '1학년 10반 담임'. 학급 정보가 없으면 빈 글자."""
    g, c, n = row.get("grade"), row.get("class_no"), row.get("student_no")
    if not g or not c:
        return ""
    if role == "student":
        return f"{g}학년 {c}반" + (f" {n}번" if n else "")
    if role == "teacher":
        return f"{g}학년 {c}반 담임"
    return ""


def login_user(cfg: Config, code: str, verifier: str, http=http_json) -> dict:
    """code 를 사용자로 바꾸고, 허용 명단·역할을 확인해 세션에 담을 정보를 돌려준다."""
    user = exchange_code(cfg, code, verifier, http)
    email = str(user["email"]).strip().lower()
    quoted = urllib.parse.quote(email, safe="")
    allowed = _rest_get(cfg, f"allowed_users?email=eq.{quoted}&active=eq.true&select=email,role,grade,class_no,student_no", http)
    if not allowed:
        raise AuthError("허용 명단에 없는 계정이에요. 선생님께 등록을 요청해 주세요.", "not_allowed")
    prof = _rest_get(cfg, f"profiles?id=eq.{urllib.parse.quote(str(user['id']), safe='')}&select=id,name,role", http)
    if not prof:
        raise AuthError("계정 정보를 찾지 못했어요. 선생님께 알려 주세요.", "no_profile")
    p = prof[0]
    role = p.get("role") or allowed[0]["role"]
    return {"uid": str(user["id"]), "email": email, "name": p.get("name") or email.split("@")[0], "role": role,
            "label": class_label(allowed[0], role)}
