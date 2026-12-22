/**
 * SC-Viewer Loading 模組（v1.5.2；v0.7.25 新增延遲顯示防閃爍）
 * ============================================================
 * 提供區域性載入覆蓋層的控制介面，避免全頁遮擋。
 * 使用靜態 DOM 元素（在 index.html 中預先定義），僅透過 display 切換。
 *
 * 延遲顯示門檻（DEFAULT_DELAY_MS）：
 * - 本機圖片／快取命中通常在數十毫秒內完成，立即顯示覆蓋層再播 120ms 淡出
 *   會造成每次翻頁都閃過「載入中／載入圖片…」。
 * - 改為延遲門檻後，於門檻內完成的載入會直接取消計時器，完全不閃爍；
 *   真正耗時的載入（NAS、大圖、PDF 渲染）才會平滑顯示覆蓋層。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.Loading 命名空間
 * - 不建立任何全域變數
 */

(function () {
    "use strict";

    /** 預設延遲門檻（毫秒）：快於此時間完成的載入不顯示覆蓋層 */
    var DEFAULT_DELAY_MS = 180;

    /** 尚未觸發的延遲顯示計時器（el → timeoutId），WeakMap 避免拖住 DOM */
    var pendingTimers = new WeakMap();

    /**
     * 解析元素或元素 ID
     * @param {string|HTMLElement} elOrId
     * @returns {HTMLElement|null}
     */
    function _resolve(elOrId) {
        if (!elOrId) return null;
        return typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
    }

    /**
     * 取消元素的待顯示計時器
     * @param {HTMLElement} el
     */
    function _cancelPending(el) {
        var timer = pendingTimers.get(el);
        if (timer !== undefined) {
            clearTimeout(timer);
            pendingTimers.delete(el);
        }
    }

    /**
     * 元素目前是否已顯示且未進入退場動畫
     * @param {HTMLElement} el
     * @returns {boolean}
     */
    function _isActivelyShown(el) {
        if (!el || !el.isConnected) return false;
        if (window.Motion && Motion.isClosing(el)) return false;
        return window.getComputedStyle(el).display !== "none";
    }

    /**
     * 立即顯示載入覆蓋層
     * @param {HTMLElement} el
     */
    function _revealNow(el) {
        // 取消殘留的退場狀態，避免「剛淡出又要顯示」時卡在透明（v0.7.13）
        if (window.Motion) Motion.abort(el);
        el.style.display = "flex";
    }

    /**
     * 顯示載入覆蓋層
     * @param {string|HTMLElement} elOrId - 元素或元素 ID
     * @param {number} [delayMs=0] - 延遲顯示毫秒數（0 = 立即顯示）
     */
    function _show(elOrId, delayMs) {
        var el = _resolve(elOrId);
        if (!el) return;

        _cancelPending(el);
        var delay = typeof delayMs === "number" && delayMs > 0 ? delayMs : 0;

        if (delay <= 0) {
            _revealNow(el);
            return;
        }

        // 若覆蓋層目前已完整顯示中（例如連續慢速翻頁），維持顯示避免閃一下消失又出現
        if (_isActivelyShown(el)) {
            return;
        }

        var timer = setTimeout(function () {
            pendingTimers.delete(el);
            _revealNow(el);
        }, delay);
        pendingTimers.set(el, timer);
    }

    /**
     * 隱藏載入覆蓋層（v0.7.13：先淡出再收合；若尚未超過延遲門檻則直接取消，零閃爍）
     * @param {string|HTMLElement} elOrId - 元素或元素 ID
     * @param {boolean} [instant=false] - true 時立即收合不播退場動畫（例如切換模式或關閉閱讀器）
     */
    function _hide(elOrId, instant) {
        var el = _resolve(elOrId);
        if (!el) return;

        _cancelPending(el);

        var cleanup = function () {
            el.style.display = "none";
        };

        if (instant || !window.Motion) {
            if (window.Motion) Motion.abort(el);
            cleanup();
            return;
        }

        Motion.exit(el, cleanup, Motion.EXIT_OVERLAY_MS);
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.Loading = {
        /** 預設延遲顯示門檻（毫秒） */
        DEFAULT_DELAY_MS: DEFAULT_DELAY_MS,

        /** @param {string|HTMLElement} el @param {number} [delayMs] */
        show: _show,
        /** @param {string|HTMLElement} el @param {boolean} [instant] */
        hide: _hide,

        /** 網格（封面牆）載入覆蓋層（延遲顯示，快速翻頁／篩選不閃爍） */
        showGrid: function () { _show("grid-loading-overlay", DEFAULT_DELAY_MS); },
        hideGrid: function (instant) { _hide("grid-loading-overlay", instant); },

        /** 閱讀器翻頁載入覆蓋層（延遲顯示，快速翻頁不閃爍） */
        showReader: function () { _show("reader-loading-overlay", DEFAULT_DELAY_MS); },
        hideReader: function (instant) { _hide("reader-loading-overlay", instant); },

        /** 燈箱封面圖片載入覆蓋層 */
        showLightbox: function () { _show("lightbox-loading-overlay", DEFAULT_DELAY_MS); },
        hideLightbox: function (instant) { _hide("lightbox-loading-overlay", instant); },

        /** 預覽頁縮圖區載入覆蓋層 */
        showPreview: function () { _show("preview-pages-loading", DEFAULT_DELAY_MS); },
        hidePreview: function (instant) { _hide("preview-pages-loading", instant); },

        /** 啟動恢復中提示（背景非同步掃描，立即顯示避免空畫面） */
        showRestore: function () { _show("restore-indicator", 0); },
        hideRestore: function (instant) { _hide("restore-indicator", instant); },
    };

})();
