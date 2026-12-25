/**
 * 自繪標題列模組（v0.7.7 / v0.7.29 Windows 原生拖曳與貼齊列支援）
 * ==============================================================
 * 桌面模式下原生標題列已隱藏，改由 index.html 的 #app-header 與 #custom-titlebar 提供：
 * - Windows 平台（has_native_drag() === true）：
 *   在頂欄非互動區域按下並拖曳達門檻時呼叫 `window.pywebview.api.start_drag()`，
 *   交由 Win32 原生 WM_NCLBUTTONDOWN(HTCAPTION) 處理，完整支援 Windows 11 貼齊列、
 *   Aero Snap、拖曳取消最大化與 Win+方向鍵；非最大化時頂緣 5px 亦支援原生縮放。
 * - 非 Windows 平台：沿用 `.pywebview-drag-region` 與工作區模擬最大化。
 * - 瀏覽器模式（直接開 8765 測試）：沒有 window.pywebview，視窗三鍵維持隱藏。
 */
(function () {
    "use strict";

    const HEADER_ID = "app-header";
    const TITLEBAR_ID = "custom-titlebar";
    const MIN_BUTTON_ID = "titlebar-min";
    const MAX_BUTTON_ID = "titlebar-max";
    const CLOSE_BUTTON_ID = "titlebar-close";
    const MAXIMIZED_CLASS = "is-maximized";
    const BODY_HAS_TITLEBAR_CLASS = "has-titlebar";
    const INTERACTIVE_SELECTOR = [
        "button",
        "input",
        "select",
        "textarea",
        "a",
        ".search-box",
        ".popover-menu",
        ".custom-titlebar",
        "[role='button']",
        "[role='menuitem']",
    ].join(", ");

    // screen.avail* 缺席時的保守值（非 Chromium 內核才會走到）
    const FALLBACK_WORK_AREA = { left: 0, top: 0, width: 1024, height: 768 };
    // 補償後重新量測的間隔（等 WebView 完成版面重排）
    const CALIBRATE_DELAY_MS = 120;
    // 原生拖曳門檻（避免一般點擊與雙擊最大化被誤判為拖曳）
    const DRAG_THRESHOLD_PX = 3;
    // 非最大化時的頂緣縮放熱區厚度與上角寬度
    const TOP_RESIZE_EDGE_PX = 5;
    const CORNER_RESIZE_EDGE_PX = 10;
    // 視窗尺寸變動後同步原生最大化狀態的防抖時間
    const RESIZE_SYNC_DEBOUNCE_MS = 80;

    let headerEl = null;
    let titlebar = null;
    let initialized = false;
    let isMaximized = false;
    let nativeDragEnabled = false;
    let resizeSyncTimer = null;
    let activeDragCleanup = null;

    /** 目前是否在 pywebview 桌面模式 */
    function isDesktop() {
        return Boolean(window.pywebview);
    }

    /** 取得 Python 端 API；尚未就緒或瀏覽器模式時回傳 null */
    function getApi() {
        return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
    }

    /** 呼叫 Python 端方法；失敗時僅記錄，不讓 UI 卡住 */
    function callApi(method, ...args) {
        const api = getApi();
        if (!api || typeof api[method] !== "function") {
            return Promise.resolve(null);
        }
        return api[method](...args).catch(function (error) {
            console.error("[TitleBar]", method, "failed:", error);
            return null;
        });
    }

    /** 目前螢幕的工作區（CSS 像素＝pywebview 的邏輯像素） */
    function getWorkArea() {
        const screenSize = window.screen || {};
        return {
            left: typeof screenSize.availLeft === "number"
                ? screenSize.availLeft
                : FALLBACK_WORK_AREA.left,
            top: typeof screenSize.availTop === "number"
                ? screenSize.availTop
                : FALLBACK_WORK_AREA.top,
            width: screenSize.availWidth || FALLBACK_WORK_AREA.width,
            height: screenSize.availHeight || FALLBACK_WORK_AREA.height,
        };
    }

    /** 翻譯（i18n 未載入時退回中文） */
    function t(key, fallback) {
        if (window.I18n && typeof window.I18n.t === "function") {
            const value = window.I18n.t(key);
            if (value !== null) return value;
        }
        return fallback;
    }

    function setButtonLabel(buttonId, key, fallback) {
        const button = document.getElementById(buttonId);
        if (!button) return;
        const label = t(key, fallback);
        button.title = label;
        button.setAttribute("aria-label", label);
    }

    /** 依目前狀態切換最大化／還原圖示與提示文字 */
    function renderState() {
        if (!titlebar) return;
        titlebar.classList.toggle(MAXIMIZED_CLASS, isMaximized);
        setButtonLabel(
            MAX_BUTTON_ID,
            isMaximized ? "titlebar.restore" : "titlebar.maximize",
            isMaximized ? "還原" : "最大化"
        );
        if (isMaximized && headerEl) {
            headerEl.style.cursor = "";
        }
    }

    /** 向 Python 端查詢目前狀態並重繪 */
    function syncState() {
        return callApi("is_maximized").then(function (maximized) {
            if (maximized === null) return;
            isMaximized = Boolean(maximized);
            renderState();
        });
    }

    /** 偵測後端是否支援 Windows 原生拖曳／貼齊列 */
    function detectNativeDrag() {
        return callApi("has_native_drag").then(function (enabled) {
            if (enabled === null) return false;
            nativeDragEnabled = Boolean(enabled);
            return nativeDragEnabled;
        });
    }

    /** 視窗大小變更後同步原生最大化／還原圖示（支援貼齊列、Aero Snap、Win+方向鍵） */
    function scheduleSyncState() {
        if (resizeSyncTimer !== null) {
            clearTimeout(resizeSyncTimer);
        }
        resizeSyncTimer = setTimeout(function () {
            resizeSyncTimer = null;
            syncState();
        }, RESIZE_SYNC_DEBOUNCE_MS);
    }

    /**
     * 校正「貼齊工作區」：非原生模式（如其他無邊框平台）內容區可能略小於要求尺寸，
     * Python 端用量到的差距補償；Windows 原生模式回傳 false 直接略過。
     */
    function calibrate(attempts) {
        if (nativeDragEnabled) return;
        let remaining = typeof attempts === "number" ? attempts : 2;
        function step() {
            if (remaining <= 0 || nativeDragEnabled) return;
            remaining -= 1;
            callApi("viewport_ready", window.innerWidth, window.innerHeight).then(
                function (refitted) {
                    if (refitted) setTimeout(step, CALIBRATE_DELAY_MS);
                }
            );
        }
        step();
    }

    /** 切換最大化／還原 */
    function toggleMaximize() {
        const area = getWorkArea();
        return callApi(
            "toggle_maximize",
            area.left,
            area.top,
            area.width,
            area.height
        ).then(function (maximized) {
            if (maximized === null) return;
            isMaximized = Boolean(maximized);
            renderState();
            if (isMaximized && !nativeDragEnabled) calibrate();
        });
    }

    /** 判斷目標元素是否屬於頂欄可拖曳／雙擊的非互動區域 */
    function isDraggableTarget(target) {
        if (!headerEl || !(target instanceof Element)) return false;
        if (!headerEl.contains(target)) return false;
        return !target.closest(INTERACTIVE_SELECTOR);
    }

    /** 判斷指標是否位於非最大化視窗的頂緣縮放熱區 */
    function getTopResizeEdge(event) {
        if (!nativeDragEnabled || isMaximized) return null;
        if (event.clientY > TOP_RESIZE_EDGE_PX) return null;
        if (event.clientX <= CORNER_RESIZE_EDGE_PX) return "top-left";
        if (event.clientX >= window.innerWidth - CORNER_RESIZE_EDGE_PX) return "top-right";
        return "top";
    }

    function edgeToCursor(edge) {
        if (edge === "top-left") return "nwse-resize";
        if (edge === "top-right") return "nesw-resize";
        if (edge === "top") return "ns-resize";
        return "";
    }

    /** 清除進行中的拖曳門檻監聽器（AGENTS.md J3） */
    function clearPendingDrag() {
        if (typeof activeDragCleanup === "function") {
            activeDragCleanup();
            activeDragCleanup = null;
        }
    }

    function handleHeaderMouseMove(event) {
        if (!headerEl || !nativeDragEnabled) return;
        const edge = getTopResizeEdge(event);
        headerEl.style.cursor = edge ? edgeToCursor(edge) : "";
    }

    function handleHeaderMouseLeave() {
        if (headerEl) headerEl.style.cursor = "";
    }

    function handleHeaderMouseDown(event) {
        if (!nativeDragEnabled || event.button !== 0) return;

        // 1. 非最大化時頂緣 5px：原生縮放（優先於拖曳）
        const resizeEdge = getTopResizeEdge(event);
        if (resizeEdge) {
            event.preventDefault();
            clearPendingDrag();
            callApi("start_resize", resizeEdge);
            return;
        }

        // 2. 頂欄空白／品牌區：拖曳達門檻即觸發 Win32 原生拖曳（保留雙擊最大化與失焦）
        if (!isDraggableTarget(event.target)) return;
        if (event.detail >= 2) return;

        clearPendingDrag();
        const startX = event.screenX;
        const startY = event.screenY;

        function onMove(moveEvent) {
            if ((moveEvent.buttons & 1) === 0) {
                clearPendingDrag();
                return;
            }
            const dx = Math.abs(moveEvent.screenX - startX);
            const dy = Math.abs(moveEvent.screenY - startY);
            if (dx >= DRAG_THRESHOLD_PX || dy >= DRAG_THRESHOLD_PX) {
                clearPendingDrag();
                callApi("start_drag");
            }
        }

        function onEnd() {
            clearPendingDrag();
        }

        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onEnd);
        window.addEventListener("blur", onEnd);
        activeDragCleanup = function () {
            window.removeEventListener("mousemove", onMove);
            window.removeEventListener("mouseup", onEnd);
            window.removeEventListener("blur", onEnd);
        };
    }

    function handleHeaderDblClick(event) {
        if (!isDraggableTarget(event.target)) return;
        event.preventDefault();
        clearPendingDrag();
        toggleMaximize();
    }

    function bindButton(buttonId, handler) {
        const button = document.getElementById(buttonId);
        if (!button) return;
        button.addEventListener("click", function (event) {
            event.preventDefault();
            event.stopPropagation();
            handler();
        });
    }

    function init() {
        if (initialized) return;
        titlebar = document.getElementById(TITLEBAR_ID);
        if (!titlebar || !isDesktop()) return;

        initialized = true;
        headerEl = document.getElementById(HEADER_ID);
        titlebar.hidden = false;
        document.body.classList.add(BODY_HAS_TITLEBAR_CLASS);

        bindButton(MIN_BUTTON_ID, function () { callApi("minimize"); });
        bindButton(MAX_BUTTON_ID, toggleMaximize);
        bindButton(CLOSE_BUTTON_ID, function () { callApi("close_window"); });

        if (headerEl) {
            headerEl.addEventListener("mousedown", handleHeaderMouseDown);
            headerEl.addEventListener("mousemove", handleHeaderMouseMove);
            headerEl.addEventListener("mouseleave", handleHeaderMouseLeave);
            headerEl.addEventListener("dblclick", handleHeaderDblClick);
        }

        window.addEventListener("resize", scheduleSyncState);

        setButtonLabel(MIN_BUTTON_ID, "titlebar.minimize", "最小化");
        setButtonLabel(CLOSE_BUTTON_ID, "titlebar.close", "關閉");

        detectNativeDrag().then(function () {
            syncState();
            calibrate();
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init, { once: true });
    } else {
        init();
    }

    // pywebview 的 API 就緒後再同步一次（涵蓋「先有 pywebview 物件、後有 api」的情況）
    window.addEventListener("pywebviewready", function () {
        init();
        if (initialized) {
            detectNativeDrag().then(function () {
                syncState();
                calibrate();
            });
        }
    }, { once: true });

    window.TitleBar = { refresh: renderState };
})();
