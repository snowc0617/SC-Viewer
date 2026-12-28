"""
SC-Viewer 輕量認證與 Session 管理模組
=====================================
純 Python 標準庫實作（零額外依賴），適用於 Linux NAS / Docker 部署：
- 未設定 SCVIEWER_AUTH_PASS 時完全停用（本機 Windows 桌面零影響）
- 啟用後以 HMAC-SHA256 簽署 HttpOnly Cookie，支援過期時間、改密碼自動失效
- 內建 IP 滑動視窗限流，防範暴力破解嘗試
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Optional

from . import paths as paths_mod
from .utils import safe_print as _safe_print

SESSION_COOKIE_NAME = "scviewer_session"
DEFAULT_AUTH_USER = "admin"
DEFAULT_SESSION_TTL_SEC = 7 * 24 * 3600
RATE_LIMIT_WINDOW_SEC = 60
RATE_LIMIT_MAX_ATTEMPTS = 10
RATE_LIMIT_MAX_TRACKED_IPS = 1024

PUBLIC_API_PATHS = frozenset({
    "/api/auth/status",
    "/api/auth/login",
    "/api/auth/logout",
})

_SECRET_FILENAME = ".auth_secret"
_TRUE_VALUES = {"1", "true", "yes", "on"}


class AuthManager:
    """封裝認證設定、Session 簽發驗證與登入限流狀態（遵守 G1）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runtime_secret: Optional[bytes] = None
        self._failed_attempts: dict[str, list[float]] = {}

    @staticmethod
    def is_enabled() -> bool:
        """是否已啟用登入認證（動態讀取 SCVIEWER_AUTH_PASS）。"""
        return bool(os.environ.get("SCVIEWER_AUTH_PASS", "").strip())

    @staticmethod
    def get_username() -> str:
        """取得設定的登入帳號（預設 admin）。"""
        raw = os.environ.get("SCVIEWER_AUTH_USER", "").strip()
        return raw if raw else DEFAULT_AUTH_USER

    @staticmethod
    def get_password() -> str:
        """取得設定的登入密碼。"""
        return os.environ.get("SCVIEWER_AUTH_PASS", "")

    @staticmethod
    def cookie_secure() -> bool:
        """Cookie 是否啟用 Secure 屬性（HTTPS 反向代理可設 SCVIEWER_COOKIE_SECURE=1）。"""
        return os.environ.get("SCVIEWER_COOKIE_SECURE", "").strip().lower() in _TRUE_VALUES

    @staticmethod
    def get_session_ttl_sec() -> int:
        """取得 Session 有效秒數（預設 7 天）。"""
        raw = os.environ.get("SCVIEWER_SESSION_TTL_SEC", "").strip()
        if not raw:
            return DEFAULT_SESSION_TTL_SEC
        try:
            return max(60, int(raw))
        except ValueError:
            return DEFAULT_SESSION_TTL_SEC

    @staticmethod
    def is_public_request(path: str, method: str) -> bool:
        """
        判斷請求是否不需登入即可放行：
        - OPTIONS 預檢請求
        - 非 /api/ 開頭之靜態頁面與資源（使瀏覽器能載入登入畫面）
        - 認證端點白名單（status / login / logout）
        """
        if method.upper() == "OPTIONS":
            return True
        if not path.startswith("/api/"):
            return True
        return path in PUBLIC_API_PATHS

    def _get_signing_key(self) -> bytes:
        """取得 HMAC 簽章金鑰：環境變數 > 設定目錄持久化金鑰檔 > 執行期記憶體金鑰。"""
        env_secret = os.environ.get("SCVIEWER_AUTH_SECRET", "").strip()
        if env_secret:
            return env_secret.encode("utf-8")

        with self._lock:
            if self._runtime_secret is not None:
                return self._runtime_secret

            secret_file = paths_mod.get_config_dir() / _SECRET_FILENAME
            try:
                if secret_file.is_file():
                    saved = secret_file.read_text(encoding="utf-8").strip()
                    if len(saved) >= 32:
                        self._runtime_secret = saved.encode("utf-8")
                        return self._runtime_secret

                generated = secrets.token_hex(32)
                secret_file.parent.mkdir(parents=True, exist_ok=True)
                secret_file.write_text(generated, encoding="utf-8")
                try:
                    os.chmod(secret_file, 0o600)
                except OSError:
                    pass
                self._runtime_secret = generated.encode("utf-8")
                return self._runtime_secret
            except OSError as e:
                _safe_print(f"[auth] secret file unavailable, using ephemeral key: {e}")
                self._runtime_secret = secrets.token_bytes(32)
                return self._runtime_secret

    def _password_fingerprint(self) -> str:
        """產生密碼指紋（更換密碼後舊 Session Cookie 自動失效）。"""
        return hashlib.sha256(self.get_password().encode("utf-8")).hexdigest()[:12]

    def verify_credentials(self, username: str, password: str) -> bool:
        """使用常數時間比對驗證帳號與密碼。"""
        if not self.is_enabled():
            return True
        expected_user = self.get_username().encode("utf-8")
        expected_pass = self.get_password().encode("utf-8")
        actual_user = (username or "").encode("utf-8")
        actual_pass = (password or "").encode("utf-8")
        user_ok = hmac.compare_digest(actual_user, expected_user)
        pass_ok = hmac.compare_digest(actual_pass, expected_pass)
        return user_ok and pass_ok

    def create_session_token(self, username: str) -> str:
        """簽發 HMAC-SHA256 Session token。"""
        payload = {
            "u": username,
            "exp": int(time.time()) + self.get_session_ttl_sec(),
            "v": self._password_fingerprint(),
        }
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        encoded = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self._get_signing_key(), encoded.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{encoded}.{sig}"

    def verify_session_token(self, token: Optional[str]) -> Optional[str]:
        """驗證 Session token；有效回傳 username，否則回傳 None。"""
        if not token or "." not in token:
            return None
        try:
            encoded, sig = token.split(".", 1)
            expected_sig = hmac.new(
                self._get_signing_key(),
                encoded.encode("ascii"),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                return None

            padded = encoded + "=" * (-len(encoded) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            if not isinstance(payload, dict):
                return None

            exp = payload.get("exp")
            if not isinstance(exp, (int, float)) or time.time() >= exp:
                return None

            fp = payload.get("v")
            if not isinstance(fp, str) or not hmac.compare_digest(fp, self._password_fingerprint()):
                return None

            username = payload.get("u")
            if not isinstance(username, str) or not username:
                return None
            return username
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return None

    # ------------------------------------------------------------------
    # IP 滑動視窗登入限流
    # ------------------------------------------------------------------
    def _prune_attempts_locked(self, client_ip: str, now: float) -> list[float]:
        cutoff = now - RATE_LIMIT_WINDOW_SEC
        recent = [ts for ts in self._failed_attempts.get(client_ip, []) if ts >= cutoff]
        if recent:
            self._failed_attempts[client_ip] = recent
        else:
            self._failed_attempts.pop(client_ip, None)
        return recent

    def is_rate_limited(self, client_ip: str) -> bool:
        """檢查來源 IP 是否在限流視窗內已達失敗上限。"""
        now = time.time()
        with self._lock:
            recent = self._prune_attempts_locked(client_ip, now)
            return len(recent) >= RATE_LIMIT_MAX_ATTEMPTS

    def record_failure(self, client_ip: str) -> None:
        """記錄一次登入失敗嘗試（超額時先清除過期紀錄再淘汰最舊 IP 防記憶體膨脹）。"""
        now = time.time()
        with self._lock:
            if (
                client_ip not in self._failed_attempts
                and len(self._failed_attempts) >= RATE_LIMIT_MAX_TRACKED_IPS
            ):
                cutoff = now - RATE_LIMIT_WINDOW_SEC
                stale = [
                    ip for ip, attempts in self._failed_attempts.items()
                    if not attempts or max(attempts) < cutoff
                ]
                for ip in stale:
                    self._failed_attempts.pop(ip, None)
                if len(self._failed_attempts) >= RATE_LIMIT_MAX_TRACKED_IPS:
                    oldest_ip = min(
                        self._failed_attempts,
                        key=lambda ip: max(self._failed_attempts[ip]) if self._failed_attempts[ip] else 0.0,
                    )
                    self._failed_attempts.pop(oldest_ip, None)

            recent = self._prune_attempts_locked(client_ip, now)
            recent.append(now)
            self._failed_attempts[client_ip] = recent

    def clear_failures(self, client_ip: str) -> None:
        """登入成功後清除該 IP 的失敗計數。"""
        with self._lock:
            self._failed_attempts.pop(client_ip, None)
