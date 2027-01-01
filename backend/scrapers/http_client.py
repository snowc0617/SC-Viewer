"""
刮削專用輕量 HTTP 客戶端（Python 標準庫 urllib）
==============================================
支援可選 HTTP/HTTPS 代理伺服器、gzip/deflate 自動解壓、逾時控制、
白名單網域防重導向 SSRF 檢查、限流偵測，以及可即時中斷的請求取消機制。
"""

import gzip
import http.client
import json
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib
from typing import Any, Optional

from . import IMAGE_PROXY_ALLOWED_HOSTS, ScraperNetworkError, ScraperRateLimitError

DEFAULT_TIMEOUT_SEC = 15.0
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class ScraperCancelledError(ScraperNetworkError):
    """請求已被外部中止（例如使用者取消整庫批次刮削）"""


def _force_close_socket(sock: Any) -> None:
    """
    強制關閉底層 socket 以立即喚醒阻塞中的 connect / recv。
    注意：http.client.HTTPResponse 會透過 sock.makefile("rb") 增加 _io_refs，
    單純呼叫 sock.close() 不會立刻釋放 OS handle（Windows select() 會繼續等到逾時），
    因此需同時呼叫 _real_close() 立即關閉底層描述符以在毫秒內喚醒阻塞讀取。
    """
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass
    real_close = getattr(sock, "_real_close", None)
    if callable(real_close):
        try:
            real_close()
        except OSError:
            pass


class _RequestCancelContext:
    """
    單次 HTTP 請求的資源追蹤器（執行緒安全）。
    追蹤該次請求期間建立的 socket、HTTPConnection 與 HTTPResponse，
    供 abort() 於別條執行緒即時關閉底層連線，避免卡在 15~30 秒逾時。
    """

    def __init__(self, cancel_event: Optional[threading.Event] = None) -> None:
        self._lock = threading.Lock()
        self._aborted = False
        self._cancel_event = cancel_event
        self._sockets: list[socket.socket] = []
        self._connections: list[http.client.HTTPConnection] = []
        self._responses: list[Any] = []

    def is_aborted(self) -> bool:
        with self._lock:
            aborted = self._aborted
        return aborted or (self._cancel_event is not None and self._cancel_event.is_set())

    def raise_if_aborted(self) -> None:
        if self.is_aborted():
            raise ScraperCancelledError("刮削請求已取消")

    def add_socket(self, sock: socket.socket) -> None:
        should_close = False
        with self._lock:
            if self._aborted or (self._cancel_event is not None and self._cancel_event.is_set()):
                should_close = True
            else:
                self._sockets.append(sock)
        if should_close:
            _force_close_socket(sock)
            raise ScraperCancelledError("刮削請求已取消")

    def add_connection(self, conn: http.client.HTTPConnection) -> None:
        should_close = False
        with self._lock:
            if self._aborted or (self._cancel_event is not None and self._cancel_event.is_set()):
                should_close = True
            else:
                self._connections.append(conn)
        if should_close:
            try:
                _force_close_socket(getattr(conn, "sock", None))
                conn.close()
            except Exception:
                pass
            raise ScraperCancelledError("刮削請求已取消")

    def add_response(self, resp: Any) -> None:
        should_close = False
        with self._lock:
            if self._aborted or (self._cancel_event is not None and self._cancel_event.is_set()):
                should_close = True
            else:
                self._responses.append(resp)
        if should_close:
            try:
                resp.close()
            except Exception:
                pass
            raise ScraperCancelledError("刮削請求已取消")

    def abort(self) -> None:
        """中止此次請求並關閉所有已追蹤的連線與回應物件（鎖外執行 I/O 關閉）。"""
        with self._lock:
            self._aborted = True
            sockets = list(self._sockets)
            connections = list(self._connections)
            responses = list(self._responses)

        for conn in connections:
            try:
                _force_close_socket(getattr(conn, "sock", None))
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass

        for sock in sockets:
            _force_close_socket(sock)

        for resp in responses:
            try:
                resp.close()
            except Exception:
                pass

    def clear(self) -> None:
        with self._lock:
            self._sockets.clear()
            self._connections.clear()
            self._responses.clear()


def _cancellable_create_connection(
    ctx: _RequestCancelContext,
    address: tuple[str, int],
    timeout: Any = socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address: Optional[tuple[str, int]] = None,
) -> socket.socket:
    """可即時中斷的 socket.create_connection 封裝（在 connect 前即註冊 socket）。"""
    host, port = address
    err: Optional[OSError] = None
    for res in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
        ctx.raise_if_aborted()
        af, socktype, proto, _canonname, sa = res
        sock: Optional[socket.socket] = None
        try:
            sock = socket.socket(af, socktype, proto)
            ctx.add_socket(sock)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sa)
            err = None
            return sock
        except OSError as exc:
            err = exc
            if sock is not None:
                _force_close_socket(sock)
            ctx.raise_if_aborted()
    if err is not None:
        raise err
    raise OSError("getaddrinfo returns an empty list")


class _CancelableHTTPHandler(urllib.request.HTTPHandler):
    """將請求取消追蹤器注入 HTTPConnection 的自訂 HTTPHandler。"""

    def __init__(self, cancel_ctx: _RequestCancelContext) -> None:
        super().__init__()
        self._cancel_ctx = cancel_ctx

    def http_open(self, req: urllib.request.Request):
        ctx = self._cancel_ctx

        class _TrackedHTTPConnection(http.client.HTTPConnection):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self._create_connection = (
                    lambda addr, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None:
                    _cancellable_create_connection(ctx, addr, timeout, source_address)
                )

            def connect(self) -> None:
                ctx.add_connection(self)
                super().connect()

        return self.do_open(_TrackedHTTPConnection, req)


class _CancelableHTTPSHandler(urllib.request.HTTPSHandler):
    """將請求取消追蹤器注入 HTTPSConnection 的自訂 HTTPSHandler。"""

    def __init__(self, cancel_ctx: _RequestCancelContext) -> None:
        super().__init__()
        self._cancel_ctx = cancel_ctx

    def https_open(self, req: urllib.request.Request):
        ctx = self._cancel_ctx

        class _TrackedHTTPSConnection(http.client.HTTPSConnection):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self._create_connection = (
                    lambda addr, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None:
                    _cancellable_create_connection(ctx, addr, timeout, source_address)
                )

            def connect(self) -> None:
                ctx.add_connection(self)
                super().connect()

        return self.do_open(_TrackedHTTPSConnection, req, context=self._context)


def validate_proxy_url(proxy: str) -> str:
    """
    驗證並清理代理伺服器 URL。
    空字串代表直連；非空時僅允許 http:// 或 https:// 且必須包含合法主機名。
    """
    cleaned = (proxy or "").strip()
    if not cleaned:
        return ""
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("代理伺服器格式須為 http://host:port 或 https://host:port")
    return cleaned


def is_allowed_image_host(url: str) -> bool:
    """驗證圖片 URL 是否位於允許的 HTTPS 白名單網域內（防 SSRF）。"""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in IMAGE_PROXY_ALLOWED_HOSTS:
        return True
    return any(host.endswith("." + allowed) for allowed in IMAGE_PROXY_ALLOWED_HOSTS)


class _StrictHostRedirectHandler(urllib.request.HTTPRedirectHandler):
    """重導向時驗證目標仍落在白名單網域內，避免開放重導向繞過 SSRF 檢查。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved = urllib.parse.urljoin(req.full_url, newurl)
        if not is_allowed_image_host(resolved):
            raise urllib.error.HTTPError(
                resolved, 403, "Redirect target host not allowed", headers, fp
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# 圖片代理允許的點陣圖 Content-Type 白名單（明文禁止 image/svg+xml 等可攜腳本格式）
ALLOWED_IMAGE_CONTENT_TYPES = frozenset({
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/avif",
})


def _decompress_with_limit(raw: bytes, wbits: int, max_bytes: int) -> bytes:
    """以 zlib.decompressobj 受限解壓，防止高壓縮比 Gzip/Deflate Bomb 耗盡記憶體。"""
    decompressor = zlib.decompressobj(wbits)
    out = decompressor.decompress(raw, max_bytes + 1)
    if len(out) > max_bytes or decompressor.unconsumed_tail:
        raise ScraperNetworkError("回應解壓後超出大小上限")
    tail = decompressor.flush(max_bytes + 1 - len(out))
    if len(out) + len(tail) > max_bytes or decompressor.unconsumed_tail:
        raise ScraperNetworkError("回應解壓後超出大小上限")
    return out + tail


def _decompress_body(
    raw: bytes, content_encoding: str, max_bytes: int = 12 * 1024 * 1024
) -> bytes:
    """依 Content-Encoding 解壓 gzip / deflate 回應主體，並強制限制解壓後位元組上限。"""
    enc = (content_encoding or "").lower()
    if "gzip" in enc:
        try:
            return _decompress_with_limit(raw, 16 + zlib.MAX_WBITS, max_bytes)
        except zlib.error:
            return raw
    if "deflate" in enc:
        try:
            return _decompress_with_limit(raw, zlib.MAX_WBITS, max_bytes)
        except zlib.error:
            try:
                return _decompress_with_limit(raw, -zlib.MAX_WBITS, max_bytes)
            except zlib.error:
                return raw
    return raw


class ScraperHttpClient:
    """封裝 urllib.request 的刮削 HTTP 客戶端（支援可選 HTTP Proxy 與即時取消）"""

    def __init__(
        self,
        proxy: str = "",
        timeout: float = DEFAULT_TIMEOUT_SEC,
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        self.proxy = validate_proxy_url(proxy) if proxy else ""
        self.timeout = max(3.0, float(timeout))
        self._state_lock = threading.Lock()
        self._cancel_event: Optional[threading.Event] = cancel_event
        self._aborted = False
        self._active_contexts: set[_RequestCancelContext] = set()

    def set_cancel_event(self, cancel_event: Optional[threading.Event]) -> None:
        """綁定外部取消事件（供批次刮削等背景任務共享取消訊號）。"""
        with self._state_lock:
            self._cancel_event = cancel_event

    def is_cancelled(self) -> bool:
        """目前客戶端是否已被中止或外部取消事件已觸發。"""
        with self._state_lock:
            aborted = self._aborted
            ev = self._cancel_event
        return aborted or (ev is not None and ev.is_set())

    def abort(self) -> None:
        """立即中止此客戶端所有進行中的請求（鎖外關閉 socket／回應，不阻塞呼叫端）。"""
        with self._state_lock:
            self._aborted = True
            ev = self._cancel_event
            contexts = list(self._active_contexts)
        if ev is not None:
            ev.set()
        for ctx in contexts:
            ctx.abort()

    def _register_context(self, ctx: _RequestCancelContext) -> None:
        with self._state_lock:
            ev = self._cancel_event
            if self._aborted or (ev is not None and ev.is_set()):
                raise ScraperCancelledError("刮削請求已取消")
            self._active_contexts.add(ctx)

    def _unregister_context(self, ctx: _RequestCancelContext) -> None:
        with self._state_lock:
            self._active_contexts.discard(ctx)
        ctx.clear()

    def _build_opener(
        self,
        *,
        strict_image_hosts: bool = False,
        cancel_ctx: Optional[_RequestCancelContext] = None,
    ) -> urllib.request.OpenerDirector:
        handlers: list[urllib.request.BaseHandler] = []
        if self.proxy:
            handlers.append(
                urllib.request.ProxyHandler({"http": self.proxy, "https": self.proxy})
            )
        if cancel_ctx is not None:
            handlers.append(_CancelableHTTPHandler(cancel_ctx))
            handlers.append(_CancelableHTTPSHandler(cancel_ctx))
        if strict_image_hosts:
            handlers.append(_StrictHostRedirectHandler())
        return urllib.request.build_opener(*handlers)

    def _request_raw(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Optional[dict[str, str]] = None,
        data: Optional[bytes] = None,
        max_bytes: int = 12 * 1024 * 1024,
        strict_image_hosts: bool = False,
    ) -> tuple[bytes, dict[str, str]]:
        with self._state_lock:
            cancel_ev = self._cancel_event
        ctx = _RequestCancelContext(cancel_event=cancel_ev)
        self._register_context(ctx)

        req_headers = {
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept-Encoding": "gzip, deflate",
            "Accept": "*/*",
        }
        if headers:
            req_headers.update(headers)

        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        opener = self._build_opener(
            strict_image_hosts=strict_image_hosts,
            cancel_ctx=ctx,
        )

        try:
            ctx.raise_if_aborted()
            with opener.open(req, timeout=self.timeout) as resp:
                ctx.add_response(resp)
                chunks: list[bytes] = []
                total = 0
                while True:
                    ctx.raise_if_aborted()
                    chunk = resp.read(65536)
                    ctx.raise_if_aborted()
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ScraperNetworkError("回應內容超出大小上限")
                    chunks.append(chunk)
                ctx.raise_if_aborted()
                raw = b"".join(chunks)
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                body = _decompress_body(
                    raw, resp_headers.get("content-encoding", ""), max_bytes=max_bytes
                )
                return body, resp_headers
        except ScraperCancelledError:
            raise
        except urllib.error.HTTPError as e:
            if self.is_cancelled():
                raise ScraperCancelledError("刮削請求已取消") from e
            if e.code in (429, 503):
                raise ScraperRateLimitError(f"來源站點限流（HTTP {e.code}）") from e
            raise ScraperNetworkError(f"HTTP 請求失敗（{e.code}）：{e.reason}") from e
        except urllib.error.URLError as e:
            if self.is_cancelled():
                raise ScraperCancelledError("刮削請求已取消") from e
            raise ScraperNetworkError(f"網路連線失敗：{e.reason}") from e
        except TimeoutError as e:
            if self.is_cancelled():
                raise ScraperCancelledError("刮削請求已取消") from e
            raise ScraperNetworkError("網路連線逾時") from e
        except (OSError, http.client.HTTPException) as e:
            if self.is_cancelled():
                raise ScraperCancelledError("刮削請求已取消") from e
            raise ScraperNetworkError(f"網路讀取錯誤：{e}") from e
        finally:
            self._unregister_context(ctx)

    def get_text(
        self,
        url: str,
        *,
        headers: Optional[dict[str, str]] = None,
        encoding: str = "utf-8",
    ) -> str:
        """發送 GET 請求並回傳文字內容"""
        body, _ = self._request_raw(url, headers=headers)
        return body.decode(encoding, errors="replace")

    def get_json(
        self,
        url: str,
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> Any:
        """發送 GET 請求並解析 JSON 回應"""
        merged = {"Accept": "application/json, text/plain, */*"}
        if headers:
            merged.update(headers)
        text = self.get_text(url, headers=merged)
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise ScraperNetworkError(f"JSON 解析失敗：{e}") from e

    def post_json(
        self,
        url: str,
        payload: Any,
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> Any:
        """發送 JSON POST 請求並解析 JSON 回應"""
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        merged = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        }
        if headers:
            merged.update(headers)
        body, _ = self._request_raw(url, method="POST", headers=merged, data=encoded)
        try:
            return json.loads(body.decode("utf-8", errors="replace"))
        except json.JSONDecodeError as e:
            raise ScraperNetworkError(f"JSON 回應解析失敗：{e}") from e

    def get_image_bytes(
        self,
        url: str,
        *,
        referer: Optional[str] = None,
        max_bytes: int = 5 * 1024 * 1024,
    ) -> tuple[bytes, str]:
        """受白名單保護的縮圖代理抓取，回傳 (bytes, content_type)。"""
        if not is_allowed_image_host(url):
            raise ScraperNetworkError("圖片來源不在允許的白名單網域內")
        headers = {"Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"}
        if referer:
            headers["Referer"] = referer
        body, resp_headers = self._request_raw(
            url,
            headers=headers,
            max_bytes=max_bytes,
            strict_image_hosts=True,
        )
        content_type = (
            resp_headers.get("content-type", "image/jpeg").split(";", 1)[0].strip().lower()
        )
        if content_type == "image/jpg":
            content_type = "image/jpeg"
        if content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
            raise ScraperNetworkError("遠端回應並非允許的點陣圖圖片格式")
        return body, content_type
