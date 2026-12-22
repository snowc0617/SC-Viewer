/**
 * SC-Viewer 動效模組（v0.7.13）
 * =============================
 * 讓「關閉」也有動效：提供統一的 overlay 進場／退場生命週期。
 *
 * 為什麼需要這個模組（而不是只寫 CSS）：
 * - 進場動效是打在 overlay 根元素的 CSS `animation`（`display: none → flex`
 *   時瀏覽器會自動重播），但 `display: none` 會讓元素立刻移出版面，
 *   而 `display` 無法被 `transition` 補間，所以退場不可能只靠 CSS 完成。
 * - 因此退場必須是「加上 .is-closing 播退場動畫 → 等固定時長 → 才真正收合」
 *   的兩段式流程；收合（display:none）與清理（清空 src／innerHTML／state）
 *   一律延後到 cleanup 回呼內，否則使用者會看到「內容先消失、空殼才淡出」。
 *
 * 設計原則：
 * - IIFE 封裝，僅暴露 window.Motion（G1：不汙染全域命名空間）
 * - 退場時長集中定義，並與 style.css 的 --motion-exit-* 變數同值（單一來源）
 * - 尊重 prefers-reduced-motion：時長歸零，直接收合
 * - 退場中途若重新開啟，enter()／abort() 會先取消待執行的收合（可被中斷）
 * - 以固定 setTimeout 而非 animationend 收尾：背景分頁或視窗失焦時
 *   animationend 可能不觸發，會讓元素卡在 .is-closing 而無法關閉
 *
 * 與既有延遲鏈的關係（見 app.js 的 150ms 切換延遲）：
 * - 「燈箱 → 預覽／改名／更換封面」鏈在 closeLightbox() 後延遲 150ms 才開下一個，
 *   那 150ms 就是退場時間；EXIT_MODAL_MS = 160ms 刻意略長，讓兩者重疊 10ms，
 *   避免中間閃一格網格。調整時長時請一併確認該延遲鏈。
 */

(function () {
    "use strict";

    /** 模態框／燈箱／預覽頁退場時長（進場 fadeIn 200ms + scaleIn 250ms 的 ~0.65 倍） */
    const EXIT_MODAL_MS = 160;
    /** 閱讀器退場時長（與進場 fadeIn 150ms 一致） */
    const EXIT_READER_MS = 150;
    /** 浮層（右鍵選單／標籤 popup／下拉選單）退場時長（與進場 100ms 一致） */
    const EXIT_POPUP_MS = 100;
    /** 載入覆蓋層淡出時長（與進場 120ms 一致） */
    const EXIT_OVERLAY_MS = 120;
    /** 閱讀器「下一話」橫幅退場時長 */
    const EXIT_BANNER_MS = 120;

    /** 標記「退場中」的 class，對應 style.css 的退場規則 */
    const CLOSING_CLASS = "is-closing";

    /** 所有會鎖住背景捲動的 overlay 根元素（與 index.html 的結構對應） */
    const OVERLAY_SELECTOR =
        ".lightbox, .manga-preview, .cover-upload-modal, .settings-modal, .reader";

    /** 進行中的退場計時器（root → timeoutId），WeakMap 避免拖住 DOM */
    const timers = new WeakMap();

    /**
     * 使用者是否偏好減少動效
     * @returns {boolean}
     */
    function prefersReducedMotion() {
        return !!(
            window.matchMedia &&
            window.matchMedia("(prefers-reduced-motion: reduce)").matches
        );
    }

    /**
     * 元素目前是否真的顯示中（computed display 非 none）
     * @param {HTMLElement} el
     * @returns {boolean}
     */
    function isVisible(el) {
        if (!el || !el.isConnected) return false;
        return window.getComputedStyle(el).display !== "none";
    }

    /**
     * 依目前可見的 overlay 重新計算背景捲動鎖
     * 用「重新計算」而非計數器遞增／遞減，避免延遲解鎖把後開的模態框解鎖
     * （例如燈箱關閉動畫結束時，預覽頁已經打開）
     */
    function syncScrollLock() {
        const nodes = document.querySelectorAll(OVERLAY_SELECTOR);
        let locked = false;
        for (let i = 0; i < nodes.length; i += 1) {
            if (isVisible(nodes[i])) {
                locked = true;
                break;
            }
        }
        document.body.style.overflow = locked ? "hidden" : "";
    }

    /**
     * 取消尚未執行的退場（重新開啟前呼叫）
     * @param {HTMLElement} root - overlay 根元素
     */
    function abort(root) {
        if (!root) return;
        const timer = timers.get(root);
        if (timer !== undefined) {
            clearTimeout(timer);
            timers.delete(root);
        }
        root.classList.remove(CLOSING_CLASS);
    }

    /**
     * 元素是否正在退場中
     * 供 toggle 類介面判斷「看起來已關閉」，避免退場的 100~160ms 內點擊被忽略
     * @param {HTMLElement} el
     * @returns {boolean}
     */
    function isClosing(el) {
        return !!(el && el.classList && el.classList.contains(CLOSING_CLASS));
    }

    /**
     * 執行退場：先播 .is-closing 動畫，結束後才呼叫 cleanup 真正收合
     * @param {HTMLElement} root - overlay 根元素
     * @param {function} cleanup - 收合邏輯（設 display:none、清 DOM、重設 state）
     * @param {number} [duration] - 毫秒，預設 EXIT_MODAL_MS
     */
    function exit(root, cleanup, duration) {
        const done = typeof cleanup === "function" ? cleanup : function () {};

        // 已在退場中（例如連按兩次 ESC 或連點背景）→ 忽略，
        // 否則動畫會從頭重播，使用者會看到「淡一半又亮回來」的閃爍
        if (root && root.classList.contains(CLOSING_CLASS)) return;

        // 已經不可見或使用者要求減少動效 → 不留動畫，直接收合
        if (!isVisible(root) || prefersReducedMotion()) {
            abort(root);
            done();
            syncScrollLock();
            return;
        }

        abort(root);
        const ms = typeof duration === "number" ? duration : EXIT_MODAL_MS;
        root.classList.add(CLOSING_CLASS);
        const timer = setTimeout(function () {
            timers.delete(root);
            root.classList.remove(CLOSING_CLASS);
            done();
            syncScrollLock();
        }, ms);
        timers.set(root, timer);
    }

    /**
     * 開啟 overlay：取消殘留的退場狀態並同步背景捲動鎖
     * 必須在 root.style.display 設好之後呼叫（syncScrollLock 會讀 computed display）
     * @param {HTMLElement} root - overlay 根元素
     */
    function enter(root) {
        if (!root) return;
        abort(root);
        syncScrollLock();
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.Motion = {
        /** 模態框／燈箱／預覽頁退場時長（毫秒） */
        EXIT_MODAL_MS: EXIT_MODAL_MS,
        /** 閱讀器退場時長（毫秒） */
        EXIT_READER_MS: EXIT_READER_MS,
        /** 浮層退場時長（毫秒） */
        EXIT_POPUP_MS: EXIT_POPUP_MS,
        /** 載入覆蓋層退場時長（毫秒） */
        EXIT_OVERLAY_MS: EXIT_OVERLAY_MS,
        /** 下一話橫幅退場時長（毫秒） */
        EXIT_BANNER_MS: EXIT_BANNER_MS,
        exit: exit,
        enter: enter,
        abort: abort,
        isClosing: isClosing,
        syncScrollLock: syncScrollLock,
    };
})();
