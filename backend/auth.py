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
import ipaddress
import json
import os
import secrets
import threading
import time
import uuid
from pathlib import Path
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
        self._runtime_secret_path: Optional[Path] = None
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

        secret_file = paths_mod.get_config_dir() / _SECRET_FILENAME
        with self._lock:
            if (
                self._runtime_secret is not None
                and self._runtime_secret_path == secret_file
            ):
                return self._runtime_secret

            try:
                if secret_file.is_file():
                    saved = secret_file.read_text(encoding="utf-8").strip()
                    if len(saved) >= 32:
                        self._runtime_secret = saved.encode("utf-8")
                        self._runtime_secret_path = secret_file
                        return self._runtime_secret

                generated = secrets.token_hex(32)
                secret_file.parent.mkdir(parents=True, exist_ok=True)
                tmp_path = secret_file.with_name(
                    f".{_SECRET_FILENAME}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp"
                )
                try:
                    # 建檔即指定 0o600，避免先以預設 umask 落地再 chmod 的權限競爭視窗
                    fd = os.open(
                        str(tmp_path),
                        os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                        0o600,
                    )
                    try:
                        f = os.fdopen(fd, "w", encoding="utf-8")
                    except Exception:
                        os.close(fd)
                        raise
                    with f:
                        f.write(generated)
                        f.flush()
                        try:
                            os.fsync(f.fileno())
                        except OSError:
                            pass
                    try:
                        os.chmod(tmp_path, 0o600)
                    except OSError:
                        pass
                    os.replace(tmp_path, secret_file)
                finally:
                    if tmp_path.exists():
                        try:
                            tmp_path.unlink()
                        except OSError:
                            pass

                self._runtime_secret = generated.encode("utf-8")
                self._runtime_secret_path = secret_file
                return self._runtime_secret
            except OSError as e:
                _safe_print(f"[auth] secret file unavailable, using ephemeral key: {e}")
                self._runtime_secret = secrets.token_bytes(32)
                self._runtime_secret_path = secret_file
                return self._runtime_secret

    def _credentials_fingerprint(self) -> str:
        """產生帳密組合指紋（更換帳號或密碼後舊 Session Cookie 皆自動失效）。"""
        raw = f"{self.get_username()}\0{self.get_password()}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:12]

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
            "v": self._credentials_fingerprint(),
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
            if not isinstance(fp, str) or not hmac.compare_digest(fp, self._credentials_fingerprint()):
                return None

            username = payload.get("u")
            if not isinstance(username, str) or not username:
                return None
            if not hmac.compare_digest(username.encode("utf-8"), self.get_username().encode("utf-8")):
                return None
            return username
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
            return None

    # ------------------------------------------------------------------
    # 反向代理來源 IP 解析（支援 SCVIEWER_TRUSTED_PROXIES）
    # ------------------------------------------------------------------
    @staticmethod
    def _is_trusted_proxy(ip_str: str, trusted_proxies: list[str]) -> bool:
        """判斷指定 IP 是否位於受信任反向代理清單（支援 *、單一 IP 與 CIDR）。"""
        if not ip_str or not trusted_proxies:
            return False
        if "*" in trusted_proxies:
            return True
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            return ip_str in trusted_proxies
        for entry in trusted_proxies:
            if entry == ip_str:
                return True
            try:
                if "/" in entry:
                    if addr in ipaddress.ip_network(entry, strict=False):
                        return True
                elif addr == ipaddress.ip_address(entry):
                    return True
            except ValueError:
                continue
        return False

    @classmethod
    def resolve_client_ip(
        cls,
        remote_host: Optional[str],
        x_forwarded_for: Optional[str],
        trusted_proxies: list[str],
    ) -> str:
        """
        解析用於限流的來源 IP：
        - 未設定受信任代理，或直連端非受信任代理 → 直接使用 remote_host（防止偽造 XFF）
        - 直連端為受信任代理 → 從 X-Forwarded-For 由右至左略過受信任代理，取最右側真實用戶端 IP
        """
        direct = (remote_host or "").strip() or "unknown"
        if not x_forwarded_for or not cls._is_trusted_proxy(direct, trusted_proxies):
            return direct

        hops = [part.strip() for part in x_forwarded_for.split(",") if part.strip()]
        if not hops:
            return direct

        # 由右往左尋找第一個不屬於明確受信任代理的位址（抗偽造前綴）；
        # 若設定為 "*"（僅信任最後一跳反向代理），不跳過中間 hop，直接取最右側真實來源 IP
        explicit_proxies = [p for p in trusted_proxies if p != "*"]
        if not explicit_proxies:
            return hops[-1]

        for hop in reversed(hops):
            if not cls._is_trusted_proxy(hop, explicit_proxies):
                return hop
        return hops[0]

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

    def retry_after_seconds(self, client_ip: str) -> int:
        """計算被限流 IP 距離視窗解除的剩餘秒數（至少 1 秒）。"""
        now = time.time()
        with self._lock:
            recent = self._prune_attempts_locked(client_ip, now)
            if len(recent) < RATE_LIMIT_MAX_ATTEMPTS:
                return 0
            oldest_in_window = min(recent)
            remaining = int(oldest_in_window + RATE_LIMIT_WINDOW_SEC - now) + 1
            return max(1, remaining)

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
