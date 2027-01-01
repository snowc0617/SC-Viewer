/**
 * SC-Viewer 日誌檢視模組（v0.7.11）
 * =================================
 * 開啟日誌對話框時輪詢 `GET /api/logs`，顯示最近的應用程式日誌；
 * 支援重新整理與清除。終端機介面移除後，仍可在此查看掃描與 API 的執行紀錄。
 *
 * 設計原則：
 * - IIFE 封裝，僅暴露 window.Logs（G1）
 * - 依賴注入 apiCall / tt（J4）
 * - 自動更新計時器在 close() 釋放（J3）
 * - DOM 參考只在 init() 快取一次（J2）
 */

(function () {
    "use strict";

    /** 每次讀取的日誌行數 */
    const LOG_LINES = 300;
    /** 對話框開啟時的自動更新間隔（毫秒） */
    const REFRESH_INTERVAL_MS = 2000;
    /** 對話框元素 */
    const MODAL_ID = "logs-modal";
    const CONTENT_ID = "logs-content";
    const STATUS_ID = "logs-status";

    let deps = { apiCall: null, tt: null };
    let dom = null;
    let refreshTimer = null;
    let loading = false;
    let visible = false;
    /** 請求序號：清除或關閉後讓較早的回應失效 */
    let loadSeq = 0;

    /**
     * 翻譯輔助函式
     * @param {string} key
     * @param {object} [params]
     * @param {string} fallback
     * @returns {string}
     */
    function t(key, params, fallback) {
        if (typeof deps.tt === "function") {
            return deps.tt(key, params, fallback);
        }
        if (window.I18n && typeof window.I18n.t === "function") {
            var value = window.I18n.t(key, params);
            if (value !== null) return value;
        }
        return fallback || key;
    }

    /**
     * 快取對話框內的 DOM 參考（只在第一次呼叫時查詢）
     * @returns {object|null}
     */
    function ensureDom() {
        if (dom) return dom;
        var modal = document.getElementById(MODAL_ID);
        if (!modal) return null;

        dom = {
            modal: modal,
            backdrop: document.getElementById("logs-backdrop"),
            close: document.getElementById("logs-close"),
            refresh: document.getElementById("logs-refresh"),
            clear: document.getElementById("logs-clear"),
            content: document.getElementById(CONTENT_ID),
            status: document.getElementById(STATUS_ID),
        };
        return dom;
    }

    /**
     * 顯示狀態訊息
     * @param {string} message
     * @param {string} [type="info"] - info / success / error
     */
    function showStatus(message, type) {
        var el = ensureDom();
        if (!el || !el.status) return;
        el.status.textContent = message;
        el.status.className = "cover-upload-status " + (type || "info");
        el.status.style.display = "block";
    }

    /** 隱藏狀態訊息 */
    function clearStatus() {
        var el = ensureDom();
        if (!el || !el.status) return;
        el.status.textContent = "";
        el.status.style.display = "none";
    }

    /**
     * 載入日誌並更新內容；失敗時只顯示錯誤訊息，不清空既有內容
     */
    async function load() {
        if (loading || typeof deps.apiCall !== "function") return;
        var el = ensureDom();
        if (!el || !el.content) return;

        loading = true;
        var seq = ++loadSeq;
        // 僅在尚未捲離底部時自動貼底，避免每 2 秒輪詢強制拉回干擾回溯閱讀
        var wasNearBottom = el.content.scrollHeight - el.content.scrollTop - el.content.clientHeight <= 40
            || el.content.classList.contains("is-empty");
        try {
            var data = await deps.apiCall("/logs?lines=" + LOG_LINES);
            // 對話框在請求途中被關閉或日誌被清除 → 丟棄結果
            if (!visible || seq !== loadSeq) return;

            var lines = data && Array.isArray(data.lines) ? data.lines : [];

            if (lines.length === 0) {
                el.content.textContent = t("logs.empty", null, "目前沒有日誌。");
                el.content.classList.add("is-empty");
            } else {
                el.content.textContent = lines.join("\n");
                el.content.classList.remove("is-empty");
            }

            if (data && data.log_file) {
                el.content.title = data.log_file;
            }
            if (wasNearBottom) {
                el.content.scrollTop = el.content.scrollHeight;
            }
            clearStatus();
        } catch (err) {
            if (err && err.authRequired) {
                stopAutoRefresh();
                return;
            }
            // apiCall 已顯示 Toast；這裡在面板內保留具體錯誤
            if (visible && seq === loadSeq) {
                showStatus(t("logs.load_failed", null, "讀取日誌失敗。"), "error");
            }
        } finally {
            loading = false;
        }
    }

    /** 清除日誌檔內容 */
    async function clearLogs() {
        if (typeof deps.apiCall !== "function") return;
        var el = ensureDom();
        if (!el) return;

        try {
            await deps.apiCall("/logs", { method: "DELETE" });
            loadSeq += 1;
            if (!visible) return;
            if (el.content) {
                el.content.textContent = t("logs.empty", null, "目前沒有日誌。");
                el.content.classList.add("is-empty");
            }
            showStatus(t("logs.cleared", null, "日誌已清除。"), "success");
        } catch {
            if (visible) {
                showStatus(t("logs.clear_failed", null, "清除日誌失敗。"), "error");
            }
        }
    }

    /** 啟動自動更新（先清除舊計時器） */
    function startAutoRefresh() {
        stopAutoRefresh();
        refreshTimer = setInterval(load, REFRESH_INTERVAL_MS);
    }

    /** 停止自動更新 */
    function stopAutoRefresh() {
        if (refreshTimer) {
            clearInterval(refreshTimer);
            refreshTimer = null;
        }
    }

    /** 開啟日誌對話框 */
    function open() {
        var el = ensureDom();
        if (!el || !el.modal) return;

        visible = true;
        el.modal.style.display = "flex";
        if (window.Motion) {
            Motion.enter(el.modal);
        }
        clearStatus();
        load();
        startAutoRefresh();
    }

    /**
     * 關閉日誌對話框並釋放計時器／內容
     * 退場動效期間保留日誌內容（避免文字先消失才淡出），
     * visible 與輪詢計時器則立即停止，防止關閉後的請求寫回畫面。
     */
    function close() {
        var el = ensureDom();
        if (!el || !el.modal) return;

        visible = false;
        loadSeq += 1;
        stopAutoRefresh();

        var cleanup = function () {
            el.modal.style.display = "none";
            clearStatus();
            if (el.content) {
                el.content.textContent = "";
                el.content.removeAttribute("title");
                el.content.classList.add("is-empty");
            }
        };

        if (window.Motion) {
            Motion.exit(el.modal, cleanup);
        } else {
            cleanup();
        }
    }

    /**
     * 初始化依賴與事件
     * @param {object} options - { apiCall, tt }
     */
    function init(options) {
        deps.apiCall = options && options.apiCall ? options.apiCall : null;
        deps.tt = options && options.tt ? options.tt : null;

        var el = ensureDom();
        if (!el || el.modal.dataset.logsBound === "1") return;
        el.modal.dataset.logsBound = "1";

        if (el.backdrop) el.backdrop.addEventListener("click", close);
        if (el.close) el.close.addEventListener("click", close);
        if (el.refresh) el.refresh.addEventListener("click", load);
        if (el.clear) el.clear.addEventListener("click", clearLogs);
    }

    window.Logs = {
        init: init,
        open: open,
        close: close,
        stopAutoRefresh: stopAutoRefresh,
    };
})();
