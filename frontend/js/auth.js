/**
 * SC-Viewer 登入認證前端模組 (Auth)
 * =================================
 * 僅在後端設定 SCVIEWER_AUTH_PASS 時啟用：
 * - 未啟用時隱藏登出按鈕、直接放行（本機 Windows 桌面零影響）
 * - 啟用且未登入時彈出不可關閉的登入對話框（無法以 ESC / 背景點擊關閉）
 * - API 請求收到 HTTP 401 時可透過 requireLogin() 重新驗證
 *
 * 設計原則（遵守 AGENTS.md J1 / J2 / J6 / J8 / G1）：
 * - 獨立 IIFE 封裝，僅暴露 window.Auth
 * - 使用原生 fetch 呼叫 /api/auth/*，避免與 apiCall() 401 處理形成遞迴
 */
(function () {
    "use strict";

    let _deps = {
        tt: function (key, params, fallback) { return fallback || key; },
        openOverlay: null,
        closeOverlay: null,
        onBeforePrompt: null,
        onAuthenticated: null,
        onLogout: null,
    };

    let _dom = null;
    let _initialized = false;
    let _submitting = false;
    let _authEnabled = false;
    let _initialChecking = false;
    let _pendingPromise = null;
    let _pendingResolve = null;
    let _notifyOnAuthSuccess = false;

    function _t(key, params, fallback) {
        if (typeof _deps.tt === "function") {
            return _deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    function _cacheDom() {
        if (_dom) return _dom;
        const modal = document.getElementById("auth-login-modal");
        if (!modal) return null;

        _dom = {
            modal: modal,
            form: document.getElementById("auth-login-form"),
            username: document.getElementById("auth-username"),
            password: document.getElementById("auth-password"),
            submitBtn: document.getElementById("auth-submit-btn"),
            status: document.getElementById("auth-status"),
            logoutBtn: document.getElementById("btn-logout"),
        };
        return _dom;
    }

    function isOpen() {
        return Boolean(_dom && _dom.modal && _dom.modal.style.display !== "none");
    }

    function _setStatus(msg, type) {
        if (!_dom || !_dom.status) return;
        if (!msg) {
            _dom.status.style.display = "none";
            _dom.status.textContent = "";
            return;
        }
        _dom.status.style.display = "block";
        _dom.status.textContent = msg;
        _dom.status.className = "cover-upload-status " + (type || "error");
    }

    function _setLogoutVisible(visible) {
        if (!_dom || !_dom.logoutBtn) return;
        _dom.logoutBtn.hidden = !visible;
    }

    function _openModal() {
        if (!_dom || !_dom.modal) return;
        _setStatus("", "");
        if (_dom.password) _dom.password.value = "";
        if (_dom.submitBtn) _dom.submitBtn.disabled = false;
        _dom.modal.style.display = "flex";
        if (typeof _deps.openOverlay === "function") {
            _deps.openOverlay(_dom.modal);
        }
        setTimeout(function () {
            if (_dom && _dom.username && !_dom.username.value) {
                _dom.username.focus();
            } else if (_dom && _dom.password) {
                _dom.password.focus();
            }
        }, 50);
    }

    function _closeModal() {
        if (!_dom || !_dom.modal) return;
        const modal = _dom.modal;
        if (typeof _deps.closeOverlay === "function") {
            _deps.closeOverlay(modal, function () {
                modal.style.display = "none";
            });
        } else {
            modal.style.display = "none";
        }
    }

    async function _fetchStatus() {
        const res = await fetch("/api/auth/status", { credentials: "same-origin" });
        if (!res.ok) return { enabled: false, authenticated: true, username: null };
        return await res.json();
    }

    async function _ensurePrompt(notifyOnSuccess) {
        if (notifyOnSuccess && !_initialChecking) {
            _notifyOnAuthSuccess = true;
        }
        if (_pendingPromise) return _pendingPromise;
        _pendingPromise = new Promise(function (resolve) {
            _pendingResolve = resolve;
        });
        if (typeof _deps.onBeforePrompt === "function") {
            try {
                await _deps.onBeforePrompt();
            } catch (err) {
                console.warn("[Auth] onBeforePrompt failed:", err);
            }
        }
        _openModal();
        return _pendingPromise;
    }

    async function checkAndEnsure() {
        _cacheDom();
        _initialChecking = true;
        try {
            const status = await _fetchStatus();
            _authEnabled = Boolean(status && status.enabled);
            if (!_authEnabled) {
                _setLogoutVisible(false);
                return true;
            }
            if (status.authenticated) {
                _setLogoutVisible(true);
                return true;
            }
            _setLogoutVisible(false);
            return await _ensurePrompt(false);
        } catch (err) {
            console.warn("[Auth] 無法取得認證狀態：", err);
            return true;
        } finally {
            _initialChecking = false;
        }
    }

    function requireLogin() {
        _cacheDom();
        _authEnabled = true;
        _setLogoutVisible(false);
        return _ensurePrompt(true);
    }

    async function _handleSubmit(event) {
        event.preventDefault();
        if (_submitting || !_dom) return;

        const username = (_dom.username && _dom.username.value ? _dom.username.value : "").trim();
        const password = _dom.password && _dom.password.value ? _dom.password.value : "";
        if (!username || !password) {
            _setStatus(_t("auth.invalid", null, "帳號或密碼錯誤"), "error");
            return;
        }

        _submitting = true;
        if (_dom.submitBtn) _dom.submitBtn.disabled = true;
        _setStatus(_t("auth.logging_in", null, "驗證中…"), "loading");

        try {
            const res = await fetch("/api/auth/login", {
                method: "POST",
                credentials: "same-origin",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ username: username, password: password }),
            });
            if (res.ok) {
                _setLogoutVisible(true);
                _setStatus("", "");
                if (_dom.password) _dom.password.value = "";
                _closeModal();
                const shouldNotify = _notifyOnAuthSuccess;
                const resolve = _pendingResolve;
                _notifyOnAuthSuccess = false;
                _pendingPromise = null;
                _pendingResolve = null;
                if (typeof resolve === "function") resolve(true);
                if (shouldNotify && typeof _deps.onAuthenticated === "function") {
                    try {
                        await _deps.onAuthenticated();
                    } catch (err) {
                        console.warn("[Auth] onAuthenticated failed:", err);
                    }
                }
                return;
            }
            if (res.status === 429) {
                _setStatus(_t("auth.rate_limited", null, "登入失敗次數過多，請稍後再試"), "error");
            } else {
                _setStatus(_t("auth.invalid", null, "帳號或密碼錯誤"), "error");
            }
        } catch (err) {
            _setStatus(_t("toast.api_error", null, "無法連線到伺服器"), "error");
        } finally {
            _submitting = false;
            if (_dom && _dom.submitBtn) _dom.submitBtn.disabled = false;
        }
    }

    async function logout() {
        try {
            await fetch("/api/auth/logout", {
                method: "POST",
                credentials: "same-origin",
            });
        } catch (err) {
            console.warn("[Auth] 登出請求失敗：", err);
        }
        _setLogoutVisible(false);
        if (typeof _deps.onLogout === "function") {
            _deps.onLogout();
        }
        if (_authEnabled) {
            _ensurePrompt(true);
        }
    }

    function init(deps) {
        if (_initialized) return;
        if (deps && typeof deps === "object") {
            _deps = Object.assign({}, _deps, deps);
        }
        const dom = _cacheDom();
        if (!dom) return;

        if (dom.form) dom.form.addEventListener("submit", _handleSubmit);
        if (dom.logoutBtn) dom.logoutBtn.addEventListener("click", logout);

        _initialized = true;
    }

    window.Auth = {
        init: init,
        checkAndEnsure: checkAndEnsure,
        requireLogin: requireLogin,
        logout: logout,
        isOpen: isOpen,
        isEnabled: function () { return _authEnabled; },
    };
})();
