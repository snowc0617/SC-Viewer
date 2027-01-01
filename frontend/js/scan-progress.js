/**
 * SC-Viewer 掃描進度條模組（v0.7.10）
 * ===================================
 * 掃描期間輪詢 `/api/status` 的 `scan_progress`，更新載入指示器內的進度條，
 * 讓使用者知道目前掃描到哪一部漫畫與整體進度。
 *
 * 設計原則：
 * - IIFE 封裝，僅暴露 window.ScanProgress（G1：不汙染全域命名空間）
 * - 依賴注入 apiCall / tt（由 app.js 在 bindEvents 傳入，J4：統一 API 錯誤處理）
 * - 輪詢計時器在 stop() 時釋放（J3）
 * - 單次輪詢失敗不中斷，下個週期重試
 */

(function () {
    "use strict";

    /** 書架抽出掃描載入動畫範本 ID */
    const BOOK_LOADER_TEMPLATE_ID = "book-loader-template";
    /** 預設掃描進度輪詢間隔（毫秒） */
    const POLL_INTERVAL_MS = 600;
    /** 最小允許的輪詢間隔（毫秒，避免誤傳過小值造成緊密空轉） */
    const MIN_POLL_INTERVAL_MS = 100;
    /** 進度百分比上限 */
    const MAX_PERCENT = 100;
    /** 未指定指示器時的預設容器 */
    const DEFAULT_INDICATOR_ID = "loading-indicator";
    /** 需要顯示進度條的掃描狀態 */
    const ACTIVE_STATES = { scanning: true, restoring: true };

    let deps = { apiCall: null, tt: null };
    let timer = null;
    let running = false;
    let targetId = DEFAULT_INDICATOR_ID;
    let stopOnIdle = false;
    let onIdleCallback = null;
    let currentPollIntervalMs = POLL_INTERVAL_MS;
    /** 避免前一次請求尚未完成時堆疊新的輪詢請求 */
    let inFlight = false;
    /** 請求序號：stop()/start() 後使舊請求的回應失效 */
    let requestSeq = 0;
    /** 快取的進度條節點（J2：避免每次輪詢都重新查詢 DOM） */
    const targets = {};

    /**
     * 查詢並快取指定指示器內的進度條節點
     * @param {string} indicatorId
     * @returns {object|null}
     */
    function cacheTarget(indicatorId) {
        var indicator = document.getElementById(indicatorId);
        if (!indicator) return null;

        var root = indicator.querySelector("[data-scan-progress]");
        if (!root) return null;

        var target = {
            root: root,
            track: root.querySelector(".scan-progress-track"),
            fill: root.querySelector(".scan-progress-fill"),
            count: root.querySelector(".scan-progress-count"),
            name: root.querySelector(".scan-progress-name"),
        };
        targets[indicatorId] = target;
        return target;
    }

    /**
     * 取得目前目標指示器內的進度條元素
     * @returns {object|null}
     */
    function getTarget() {
        return targets[targetId] || cacheTarget(targetId);
    }

    /**
     * 翻譯輔助函式：優先使用注入的 tt，其次使用 window.I18n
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

    /** 隱藏進度條並重設寬度 */
    function hideBar() {
        var el = getTarget();
        if (!el) return;
        el.root.hidden = true;
        el.root.classList.remove("is-indeterminate");
        if (el.fill) el.fill.style.width = "0%";
    }

    /**
     * 依 scan_progress 更新進度條；total 為 0 時顯示不確定動畫
     * @param {object} status - `/api/status` 回應
     */
    function updateBar(status) {
        var el = getTarget();
        if (!el) return;

        var progress = status && status.scan_progress ? status.scan_progress : {};
        var total = Number(progress.total) || 0;
        var current = Number(progress.current) || 0;

        el.root.hidden = false;

        if (total > 0) {
            var percent = Math.max(
                0,
                Math.min(MAX_PERCENT, Math.round(Number(progress.percent) || 0))
            );
            el.root.classList.remove("is-indeterminate");
            if (el.fill) el.fill.style.width = percent + "%";
            if (el.track) el.track.setAttribute("aria-valuenow", String(percent));
            if (el.count) {
                el.count.textContent = t(
                    "loading.scan_progress",
                    { current: current, total: total, percent: percent },
                    "進度 " + current + " / " + total + "（" + percent + "%）"
                );
            }
            var name = progress.name ? String(progress.name) : "";
            if (el.name) {
                el.name.textContent = name
                    ? t("loading.scan_current", { name: name }, "目前：" + name)
                    : "";
                el.name.hidden = !name;
            }
            return;
        }

        // 尚未取得總數（例如正在列舉頂層項目）→ 不確定進度動畫
        el.root.classList.add("is-indeterminate");
        if (el.fill) el.fill.style.width = "";
        if (el.track) el.track.removeAttribute("aria-valuenow");
        if (el.count) {
            el.count.textContent = t("loading.scan_preparing", null, "正在準備掃描…");
        }
        if (el.name) {
            el.name.textContent = "";
            el.name.hidden = true;
        }
    }

    /**
     * 套用一次狀態回應
     * @param {object} status
     */
    function applyStatus(status) {
        if (!running) return;

        var state = status && status.scan_state;
        if (!ACTIVE_STATES[state]) {
            hideBar();
            var idleCb = onIdleCallback;
            if (stopOnIdle) stop();
            if (typeof idleCb === "function") idleCb(status);
            return;
        }
        updateBar(status);
    }

    /** 預約下一次輪詢（串列 setTimeout，確保前一次回應後才計時，絕不重疊） */
    function scheduleNext(seq) {
        if (!running || seq !== requestSeq) return;
        if (timer) {
            clearTimeout(timer);
            timer = null;
        }
        timer = setTimeout(poll, currentPollIntervalMs);
    }

    /** 輪詢一次掃描狀態（錯誤時靜默等待下個週期） */
    async function poll() {
        if (!running || inFlight || typeof deps.apiCall !== "function") return;

        var seq = ++requestSeq;
        inFlight = true;
        var status = null;
        var ok = true;
        try {
            status = await deps.apiCall("/status");
        } catch (err) {
            if (err && err.authRequired) {
                inFlight = false;
                stop();
                return;
            }
            // 掃描期間後端可能忙碌，忽略單次失敗，下個週期重試
            ok = false;
        } finally {
            inFlight = false;
        }

        // stop()/start() 已切換到新的輪詢週期 → 丟棄這次回應
        if (seq !== requestSeq || !running) return;
        if (ok) {
            applyStatus(status);
        }
        scheduleNext(seq);
    }

    /**
     * 開始顯示掃描進度
     * @param {string} [indicatorId] - 進度條所在的載入指示器 ID
     * @param {object} [options] - {
     *   stopOnIdle: 掃描狀態回到 idle 時自動停止,
     *   pollIntervalMs: 自訂輪詢間隔（毫秒）,
     *   onIdle: 狀態回到 idle 時觸發一次的回呼
     * }
     */
    function start(indicatorId, options) {
        stop();
        targetId = indicatorId || DEFAULT_INDICATOR_ID;
        stopOnIdle = Boolean(options && options.stopOnIdle);
        onIdleCallback = options && typeof options.onIdle === "function" ? options.onIdle : null;
        var customInterval = options && Number(options.pollIntervalMs);
        currentPollIntervalMs =
            Number.isFinite(customInterval) && customInterval >= MIN_POLL_INTERVAL_MS
                ? customInterval
                : POLL_INTERVAL_MS;
        running = true;
        hideBar();
        poll();
    }

    /** 停止輪詢並隱藏進度條 */
    function stop() {
        running = false;
        stopOnIdle = false;
        onIdleCallback = null;
        currentPollIntervalMs = POLL_INTERVAL_MS;
        requestSeq += 1;
        if (timer) {
            clearTimeout(timer);
            timer = null;
        }
        hideBar();
    }

    /**
     * 將共用書架抽出 SVG 範本掛載到各掃描載入指示器插槽（冪等，避免重複 SVG 標記）
     */
    function mountBookLoaders() {
        var tpl = document.getElementById(BOOK_LOADER_TEMPLATE_ID);
        if (!tpl || !tpl.content) return;
        var slots = document.querySelectorAll("[data-book-loader]");
        for (var i = 0; i < slots.length; i += 1) {
            if (slots[i].childElementCount === 0) {
                slots[i].appendChild(tpl.content.cloneNode(true));
            }
        }
    }

    /**
     * 初始化依賴注入
     * @param {object} options - { apiCall, tt }
     */
    function init(options) {
        mountBookLoaders();
        deps.apiCall = options && options.apiCall ? options.apiCall : null;
        deps.tt = options && options.tt ? options.tt : null;
        // 容錯：若呼叫端未注入，沿用 app.js 的全域 apiCall（仍符合 J4）
        if (!deps.apiCall && typeof window.apiCall === "function") {
            deps.apiCall = window.apiCall;
        }
    }

    // 腳本載入於 <body> 尾端時立即掛載，確保恢復掃描畫面開啟前 SVG 已就緒
    mountBookLoaders();

    window.ScanProgress = {
        init: init,
        start: start,
        stop: stop,
    };
})();
