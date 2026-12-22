/**
 * SC-Viewer 本地資料重置模組 (AppReset)
 * =====================================
 * 提供「清除所有本地暫存與個人化資料」的二次確認與 API 呼叫流程，
 * 讓應用程式回到初始化狀態，同時保證不刪除使用者的漫畫檔案。
 *
 * 設計原則（遵守 AGENTS.md J1 / J2 / J4 / J6 / J8 / G1）：
 * - 獨立 IIFE 封裝，僅暴露 window.AppReset
 * - 依賴注入 apiCall / tt / openOverlay / closeOverlay / onResetSuccess
 * - DOM 參考只在 init() 快取一次
 * - 模態框開關統一走 openOverlay / closeOverlay（含退場動效與捲動鎖）
 */
(function () {
    "use strict";

    let _deps = {
        apiCall: null,
        tt: function (key, params, fallback) { return fallback || key; },
        openOverlay: null,
        closeOverlay: null,
        onResetSuccess: null,
    };

    let _dom = null;
    let _initialized = false;
    let _resetting = false;

    /**
     * 翻譯輔助函式
     * @param {string} key
     * @param {object|null} params
     * @param {string} fallback
     * @returns {string}
     */
    function _t(key, params, fallback) {
        if (typeof _deps.tt === "function") {
            return _deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    /**
     * 快取對話框與觸發按鈕的 DOM 參考（只查詢一次）
     * @returns {object|null}
     */
    function _cacheDom() {
        if (_dom) return _dom;
        const modal = document.getElementById("app-reset-modal");
        if (!modal) return null;

        _dom = {
            triggerBtn: document.getElementById("btn-reset-app"),
            modal: modal,
            backdrop: document.getElementById("app-reset-backdrop"),
            closeBtn: document.getElementById("app-reset-close"),
            confirmBtn: document.getElementById("app-reset-confirm-btn"),
            cancelBtn: document.getElementById("app-reset-cancel-btn"),
            status: document.getElementById("app-reset-status"),
        };
        return _dom;
    }

    /**
     * 判斷重置確認對話框是否開啟
     * @returns {boolean}
     */
    function isOpen() {
        return Boolean(_dom && _dom.modal && _dom.modal.style.display !== "none");
    }

    /**
     * 開啟重置確認對話框
     */
    function open() {
        if (!_dom || !_dom.modal) return;
        _resetting = false;
        if (_dom.status) {
            _dom.status.style.display = "none";
            _dom.status.textContent = "";
        }
        if (_dom.confirmBtn) _dom.confirmBtn.disabled = false;
        if (_dom.cancelBtn) _dom.cancelBtn.disabled = false;

        _dom.modal.style.display = "flex";
        if (typeof _deps.openOverlay === "function") {
            _deps.openOverlay(_dom.modal);
        }
    }

    /**
     * 關閉重置確認對話框（重置進行中不可強制關閉）
     */
    function close() {
        if (!_dom || !_dom.modal || _resetting) return;
        const modal = _dom.modal;
        if (typeof _deps.closeOverlay === "function") {
            _deps.closeOverlay(modal, function () {
                modal.style.display = "none";
            });
        } else {
            modal.style.display = "none";
        }
    }

    /**
     * 確認執行重置：呼叫 POST /api/app/reset 並通知主程式重置前端狀態
     */
    async function _handleConfirm() {
        if (_resetting || !_dom || typeof _deps.apiCall !== "function") return;
        _resetting = true;

        if (_dom.confirmBtn) _dom.confirmBtn.disabled = true;
        if (_dom.cancelBtn) _dom.cancelBtn.disabled = true;
        if (_dom.status) {
            _dom.status.style.display = "block";
            _dom.status.textContent = _t("modal.reset_app_running", null, "⏳ 正在清理本地資料並重置…");
            _dom.status.className = "cover-upload-status loading";
        }

        try {
            const result = await _deps.apiCall("/app/reset", { method: "POST" });
            if (result && result.success) {
                _resetting = false;
                close();
                if (typeof _deps.onResetSuccess === "function") {
                    await _deps.onResetSuccess(result);
                }
                return;
            }
            throw new Error("reset_failed");
        } catch (err) {
            _resetting = false;
            const detail = err && err.message ? err.message : "";
            const fallbackMsg = _t("toast.reset_app_failed", null, "❌ 重置本地資料失敗");
            if (_dom.status) {
                _dom.status.textContent = detail && detail !== "reset_failed"
                    ? `${fallbackMsg}：${detail}`
                    : fallbackMsg;
                _dom.status.className = "cover-upload-status error";
            }
            if (_dom.confirmBtn) _dom.confirmBtn.disabled = false;
            if (_dom.cancelBtn) _dom.cancelBtn.disabled = false;
        }
    }

    /**
     * 初始化模組並綁定事件
     * @param {object} deps - 依賴注入物件
     */
    function init(deps) {
        if (_initialized) return;
        if (deps && typeof deps === "object") {
            _deps = Object.assign({}, _deps, deps);
        }
        const dom = _cacheDom();
        if (!dom) return;

        if (dom.triggerBtn) dom.triggerBtn.addEventListener("click", open);
        if (dom.closeBtn) dom.closeBtn.addEventListener("click", close);
        if (dom.backdrop) dom.backdrop.addEventListener("click", close);
        if (dom.cancelBtn) dom.cancelBtn.addEventListener("click", close);
        if (dom.confirmBtn) dom.confirmBtn.addEventListener("click", _handleConfirm);

        _initialized = true;
    }

    window.AppReset = {
        init: init,
        open: open,
        close: close,
        isOpen: isOpen,
    };
})();
