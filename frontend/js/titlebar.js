/**
 * 自繪標題列模組（v0.7.7）
 * =======================
 * 桌面模式以 pywebview 的 frameless 視窗執行（原生標題列已隱藏），
 * 改由 index.html 的 #custom-titlebar 提供：
 * - 左側 `.titlebar-drag` 帶 `.pywebview-drag-region`，拖曳由 pywebview 內建處理
 * - 右側按鈕經 `window.pywebview.api` 呼叫 run.py 的 WindowControls
 *   （minimize / toggle_maximize / close_window / is_maximized）
 *
 * 最大化不是 WinForms 的 WindowState.Maximized（無邊框表單會蓋住工作列），
 * 而是把「目前螢幕工作區」的矩形交給 Python 端做 move + resize，
 * 因此每次切換都重新讀取 screen.avail*（可正確處理多螢幕）。
 *
 * 瀏覽器模式（直接開 8765 測試）沒有 window.pywebview，標題列維持隱藏，
 * 由瀏覽器自己的視窗外框負責拖曳與按鈕。
 */
(function () {
    "use strict";

    const TITLEBAR_ID = "custom-titlebar";
    const DRAG_SELECTOR = ".titlebar-drag";
    const MIN_BUTTON_ID = "titlebar-min";
    const MAX_BUTTON_ID = "titlebar-max";
    const CLOSE_BUTTON_ID = "titlebar-close";
    const MAXIMIZED_CLASS = "is-maximized";
    const BODY_HAS_TITLEBAR_CLASS = "has-titlebar";
    // screen.avail* 缺席時的保守值（非 Chromium 內核才會走到）
    const FALLBACK_WORK_AREA = { left: 0, top: 0, width: 1024, height: 768 };
    // 補償後重新量測的間隔（等 WebView 完成版面重排）
    const CALIBRATE_DELAY_MS = 120;

    let titlebar = null;
    let initialized = false;
    let isMaximized = false;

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
    }

    /** 向 Python 端查詢目前狀態並重繪 */
    function syncState() {
        return callApi("is_maximized").then(function (maximized) {
            if (maximized === null) return;
            isMaximized = Boolean(maximized);
            renderState();
        });
    }

    /**
     * 校正「貼齊工作區」：Windows 的無邊框視窗內容區會比要求尺寸略小，
     * Python 端用量到的差距補償；補償後再量一次收斂（最多兩輪）。
     */
    function calibrate(attempts) {
        let remaining = typeof attempts === "number" ? attempts : 2;
        function step() {
            if (remaining <= 0) return;
            remaining -= 1;
            callApi("viewport_ready", window.innerWidth, window.innerHeight).then(
                function (refitted) {
                    if (refitted) setTimeout(step, CALIBRATE_DELAY_MS);
                }
            );
        }
        step();
    }

    /** 切換最大化：把目前螢幕工作區的矩形交給 Python 端 move + resize */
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
            if (isMaximized) calibrate();
        });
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
        titlebar.hidden = false;
        document.body.classList.add(BODY_HAS_TITLEBAR_CLASS);

        bindButton(MIN_BUTTON_ID, function () { callApi("minimize"); });
        bindButton(MAX_BUTTON_ID, toggleMaximize);
        bindButton(CLOSE_BUTTON_ID, function () { callApi("close_window"); });

        const dragArea = document.querySelector(DRAG_SELECTOR);
        if (dragArea) {
            // 雙擊拖曳區＝切換最大化（與原生標題列一致）
            dragArea.addEventListener("dblclick", function (event) {
                event.preventDefault();
                toggleMaximize();
            });
        }

        setButtonLabel(MIN_BUTTON_ID, "titlebar.minimize", "最小化");
        setButtonLabel(CLOSE_BUTTON_ID, "titlebar.close", "關閉");
        syncState();
        calibrate();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", init, { once: true });
    } else {
        init();
    }

    // pywebview 的 API 就緒後再校正一次（涵蓋「先有 pywebview 物件、後有 api」的情況）
    window.addEventListener("pywebviewready", function () {
        init();
        if (initialized) syncState();
    }, { once: true });

    window.TitleBar = { refresh: renderState };
})();
