/**
 * SC-Viewer 閱讀器縮放控制模組（v0.7.26）
 * =================================================
 * 專責管理閱讀器的縮放計算、長條模式寬度佈局與頂部縮放控制列同步：
 *
 * 1. 長條模式（Scroll Mode）：
 *    - 透過 CSS 變數 `--scroll-zoom-width` 與 `.is-zoomed-in` / `.is-zoomed` 控制所有頁面寬度
 *      （O(1) DOM 更新，延遲載入的新頁自動繼承當前倍率，無須遍歷 DOM 或於 onload 補寫）
 *    - 精準計算水平／垂直縮放錨點，正確處理 <=100%（置中）與 >100%（靠左）之間的偏移轉換
 *    - 重設回 100% 時按比例保留目前垂直閱讀位置，不再跳回第 1 頁頂端
 *    - 支援視窗大小變更（resize）時同步重算縮放寬度並維持目前頁位
 *
 * 2. 多入口操作支援：
 *    - 自動區分滑鼠滾輪步進（±15%）與觸控板雙指捏合（連續平滑縮放）
 *    - 同步頂部工具列縮放膠囊（縮小 / 百分比重設 / 放大）的顯示文字、高亮與邊界禁用狀態
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.ReaderZoom（符合 AGENTS.md G1 / J1 / J5 規範）
 */

(function () {
    "use strict";

    // ==================================================================
    // 命名常數（J5）
    // ==================================================================

    /** 長條模式最小縮放倍率（30%） */
    var SCROLL_ZOOM_MIN = 0.3;

    /** 翻頁模式最小縮放倍率（100%，適應視窗） */
    var PAGE_ZOOM_MIN = 1.0;

    /** 最大縮放倍率（500%） */
    var ZOOM_MAX = 5.0;

    /** 滑鼠滾輪／按鈕／鍵盤的單次縮放步進（15%） */
    var ZOOM_STEP = 0.15;

    /** 判定為 100% 預設倍率的誤差容忍值 */
    var ZOOM_EPSILON = 0.01;

    /** 觸控板捏合（pinch-to-zoom）deltaY 門檻（px，deltaMode === 0 時低於此值視為細微捏合） */
    var PINCH_DELTA_THRESHOLD = 40;

    /** 觸控板捏合靈敏度（每 1px deltaY 對應的縮放增量） */
    var PINCH_ZOOM_SENSITIVITY = 0.006;

    /** 長條模式最小圖片寬度保護（px），避免極窄視窗下圖片縮到不可見 */
    var MIN_STRIP_WIDTH_PX = 160;

    /** `.reader-strip` 預設上方內距（px，計算失敗時降級用） */
    var DEFAULT_STRIP_PAD_TOP = 4;

    // ==================================================================
    // 縮放數值純函式
    // ==================================================================

    /**
     * 取得指定閱讀模式的最小縮放倍率
     * @param {string} mode - "scroll" | "page"
     * @returns {number}
     */
    function getMinZoom(mode) {
        return mode === "scroll" ? SCROLL_ZOOM_MIN : PAGE_ZOOM_MIN;
    }

    /**
     * 夾取縮放倍率至合法範圍，並在接近 1.0 時磁吸回 1.0
     * @param {number} zoom
     * @param {string} mode - "scroll" | "page"
     * @returns {number}
     */
    function clampZoom(zoom, mode) {
        var minZoom = getMinZoom(mode);
        if (typeof zoom !== "number" || !isFinite(zoom)) {
            return 1.0;
        }
        var clamped = Math.max(minZoom, Math.min(ZOOM_MAX, zoom));
        if (Math.abs(clamped - 1.0) < ZOOM_EPSILON) {
            return 1.0;
        }
        // 保留三位小數避免浮點累加誤差（如 1.1500000000000001）
        return Math.round(clamped * 1000) / 1000;
    }

    /**
     * 判斷目前是否為預設 100% 倍率
     * @param {number} zoom
     * @returns {boolean}
     */
    function isDefaultZoom(zoom) {
        return Math.abs(zoom - 1.0) < ZOOM_EPSILON;
    }

    /**
     * 依按鈕／鍵盤方向計算下一步縮放倍率
     * @param {number} currentZoom
     * @param {number} direction - +1 放大 / -1 縮小
     * @param {string} mode - "scroll" | "page"
     * @returns {number}
     */
    function computeSteppedZoom(currentZoom, direction, mode) {
        var step = direction > 0 ? ZOOM_STEP : -ZOOM_STEP;
        return clampZoom(currentZoom + step, mode);
    }

    /**
     * 依滑鼠滾輪或觸控板捏合事件計算新縮放倍率
     * @param {number} currentZoom
     * @param {number} deltaY
     * @param {number} deltaMode - WheelEvent.deltaMode（0 = px）
     * @param {string} mode - "scroll" | "page"
     * @param {boolean} [isPinchCandidate=false] - 是否為 Ctrl 觸發（觸控板捏合必帶 ctrlKey）
     * @returns {number}
     */
    function computeWheelZoom(currentZoom, deltaY, deltaMode, mode, isPinchCandidate) {
        if (!deltaY) return clampZoom(currentZoom, mode);

        var isPinch = Boolean(isPinchCandidate) && deltaMode === 0 && Math.abs(deltaY) < PINCH_DELTA_THRESHOLD;
        var deltaZoom;
        if (isPinch) {
            deltaZoom = -deltaY * PINCH_ZOOM_SENSITIVITY;
        } else {
            deltaZoom = deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP;
        }

        var nextZoom = currentZoom + deltaZoom;
        // 觸控板連續微調跨過 1.0 時不要過度卡住，只對離散步進或極近值磁吸
        var minZoom = getMinZoom(mode);
        nextZoom = Math.max(minZoom, Math.min(ZOOM_MAX, nextZoom));
        if (!isPinch && Math.abs(nextZoom - 1.0) < ZOOM_EPSILON) {
            return 1.0;
        }
        if (isPinch && Math.abs(nextZoom - 1.0) < 0.004) {
            return 1.0;
        }
        return Math.round(nextZoom * 1000) / 1000;
    }

    /**
     * 計算長條模式縮放後的新捲動位置（純函式，便於驗證與測試）
     * 正確處理：
     * - <= 100% 置中對齊與 > 100% 靠左對齊的水平偏移轉換
     * - 任意倍率（包含重設回 100%）皆保持錨點處的垂直閱讀位置不動
     *
     * @param {object} params
     * @param {number} params.oldZoom
     * @param {number} params.newZoom
     * @param {number} params.vpWidth
     * @param {number} params.oldScrollLeft
     * @param {number} params.oldScrollTop
     * @param {number} params.anchorX
     * @param {number} params.anchorY
     * @param {number} [params.stripPadTop=4]
     * @returns {{ scrollLeft: number, scrollTop: number }}
     */
    function computeScrollAnchors(params) {
        var oldZoom = params.oldZoom;
        var newZoom = params.newZoom;
        var vpWidth = params.vpWidth;
        var oldScrollLeft = params.oldScrollLeft;
        var oldScrollTop = params.oldScrollTop;
        var anchorX = params.anchorX;
        var anchorY = params.anchorY;
        var stripPadTop = typeof params.stripPadTop === "number" ? params.stripPadTop : DEFAULT_STRIP_PAD_TOP;

        if (!(oldZoom > 0) || !(newZoom > 0) || !(vpWidth > 0)) {
            return { scrollLeft: 0, scrollTop: Math.max(0, oldScrollTop || 0) };
        }

        var ratio = newZoom / oldZoom;

        // 垂直方向：所有頁面（含 aspect-ratio 佔位與自然寬高比圖片）高度均正比於寬度
        var newScrollTop = (oldScrollTop + anchorY - stripPadTop) * ratio + stripPadTop - anchorY;
        if (newScrollTop < 0) newScrollTop = 0;

        // 水平方向：<= 100% 時置中對齊無橫向捲軸；> 100% 時靠左對齊並依圖片內相對位置補償
        var newScrollLeft = 0;
        if (newZoom > 1.0 + ZOOM_EPSILON / 2) {
            var oldContentW = vpWidth * oldZoom;
            var oldPadLeft = oldZoom <= 1.0 + ZOOM_EPSILON / 2 ? (vpWidth - oldContentW) / 2 : 0;
            var imgRelX = oldScrollLeft + anchorX - oldPadLeft;
            newScrollLeft = imgRelX * ratio - anchorX;
            if (newScrollLeft < 0) newScrollLeft = 0;
        }

        return {
            scrollLeft: newScrollLeft,
            scrollTop: newScrollTop,
        };
    }

    // ==================================================================
    // 長條模式 DOM 縮放與重算
    // ==================================================================

    /**
     * 讀取 `.reader-strip` 上方 padding（px）
     * @param {HTMLElement|null} stripEl
     * @returns {number}
     */
    function _getStripPadTop(stripEl) {
        if (!stripEl || typeof window === "undefined" || !window.getComputedStyle) {
            return DEFAULT_STRIP_PAD_TOP;
        }
        var parsed = parseFloat(window.getComputedStyle(stripEl).paddingTop);
        return isFinite(parsed) ? parsed : DEFAULT_STRIP_PAD_TOP;
    }

    /**
     * 計算目標縮放倍率對應的實際像素寬度（px）
     * @param {number} vpWidth
     * @param {number} zoom
     * @returns {number}
     */
    function computeStripWidthPx(vpWidth, zoom) {
        if (!(vpWidth > 0)) return 0;
        var target = Math.round(vpWidth * zoom);
        var minBound = Math.min(MIN_STRIP_WIDTH_PX, vpWidth);
        return Math.max(minBound, target);
    }

    /**
     * 清除長條容器上的縮放 CSS 變數、狀態類別與拖曳游標
     * @param {HTMLElement|null} stripEl
     */
    function resetScrollStyles(stripEl) {
        if (!stripEl) return;
        stripEl.style.removeProperty("--scroll-zoom-width");
        stripEl.style.alignItems = "";
        stripEl.style.cursor = "";
        stripEl.classList.remove("is-zoomed", "is-zoomed-in");
        delete stripEl.dataset.zoomBaseWidth;
    }

    /**
     * 將長條模式縮放套用到 DOM（O(1) CSS 變數更新 + 精準捲動錨點補償）
     *
     * @param {HTMLElement|null} viewportEl
     * @param {HTMLElement|null} stripEl
     * @param {number} oldZoom - 套用前的倍率
     * @param {number} newZoom - 目標倍率
     * @param {number} [anchorX] - viewport 內水平錨點（預設中心）
     * @param {number} [anchorY] - viewport 內垂直錨點（預設中心）
     * @returns {number} 實際套用後的夾取倍率
     */
    function applyScrollZoom(viewportEl, stripEl, oldZoom, newZoom, anchorX, anchorY) {
        var clampedZoom = clampZoom(newZoom, "scroll");
        if (!viewportEl || !stripEl) return clampedZoom;

        var vpWidth = viewportEl.clientWidth;
        var vpHeight = viewportEl.clientHeight;
        var oldScrollLeft = viewportEl.scrollLeft;
        var oldScrollTop = viewportEl.scrollTop;

        var ax = typeof anchorX === "number" && isFinite(anchorX) ? anchorX : vpWidth / 2;
        var ay = typeof anchorY === "number" && isFinite(anchorY) ? anchorY : vpHeight / 2;
        var padTop = _getStripPadTop(stripEl);

        var zoomed = !isDefaultZoom(clampedZoom);

        if (zoomed) {
            var scaledW = computeStripWidthPx(vpWidth, clampedZoom);
            stripEl.style.setProperty("--scroll-zoom-width", scaledW + "px");
            stripEl.dataset.zoomBaseWidth = String(vpWidth);
            stripEl.classList.add("is-zoomed");
            if (clampedZoom > 1.0) {
                stripEl.classList.add("is-zoomed-in");
            } else {
                stripEl.classList.remove("is-zoomed-in");
            }
            stripEl.style.cursor = "grab";
        } else {
            resetScrollStyles(stripEl);
        }

        // 強制瀏覽器重新計算佈局，確保 scrollWidth / scrollHeight 立即反映新寬度
        void viewportEl.offsetWidth;

        // 任何倍率變更（包含重設回 100%）都按比例保持錨點處的閱讀位置
        if (oldZoom > 0 && Math.abs(clampedZoom - oldZoom) > 0.001) {
            var nextPos = computeScrollAnchors({
                oldZoom: oldZoom,
                newZoom: clampedZoom,
                vpWidth: vpWidth,
                oldScrollLeft: oldScrollLeft,
                oldScrollTop: oldScrollTop,
                anchorX: ax,
                anchorY: ay,
                stripPadTop: padTop,
            });
            viewportEl.scrollLeft = nextPos.scrollLeft;
            viewportEl.scrollTop = nextPos.scrollTop;
        } else if (!zoomed) {
            viewportEl.scrollLeft = 0;
        }

        return clampedZoom;
    }

    /**
     * 視窗大小改變時，依新的 viewport 寬度重算長條縮放寬度並維持垂直閱讀位置
     * @param {HTMLElement|null} viewportEl
     * @param {HTMLElement|null} stripEl
     * @param {number} currentZoom
     */
    function handleScrollResize(viewportEl, stripEl, currentZoom) {
        if (!viewportEl || !stripEl || isDefaultZoom(currentZoom)) return;

        var newVpWidth = viewportEl.clientWidth;
        if (!(newVpWidth > 0)) return;

        var prevBaseWidth = parseFloat(stripEl.dataset.zoomBaseWidth || "0");
        var scaledW = computeStripWidthPx(newVpWidth, currentZoom);
        stripEl.style.setProperty("--scroll-zoom-width", scaledW + "px");
        stripEl.dataset.zoomBaseWidth = String(newVpWidth);

        if (prevBaseWidth > 0 && Math.abs(newVpWidth - prevBaseWidth) >= 1) {
            var oldScrollTop = viewportEl.scrollTop;
            var oldScrollLeft = viewportEl.scrollLeft;
            var vpHalfH = viewportEl.clientHeight / 2;
            var padTop = _getStripPadTop(stripEl);
            var widthRatio = newVpWidth / prevBaseWidth;
            void viewportEl.offsetWidth;
            var nextTop = (oldScrollTop + vpHalfH - padTop) * widthRatio + padTop - vpHalfH;
            viewportEl.scrollTop = Math.max(0, nextTop);
            if (currentZoom > 1.0 + ZOOM_EPSILON / 2) {
                var nextLeft = (oldScrollLeft + prevBaseWidth / 2) * widthRatio - newVpWidth / 2;
                viewportEl.scrollLeft = Math.max(0, nextLeft);
            }
        }
    }

    // ==================================================================
    // 頂部工具列縮放控制同步
    // ==================================================================

    /**
     * 同步閱讀器頂部縮放控制組的顯示文字、高亮與邊界按鈕狀態
     * @param {object} opts
     * @param {HTMLButtonElement|null} opts.outBtn
     * @param {HTMLButtonElement|null} opts.resetBtn
     * @param {HTMLButtonElement|null} opts.inBtn
     * @param {string} opts.mode - "scroll" | "page"
     * @param {number} opts.zoom
     */
    function syncControls(opts) {
        if (!opts) return;
        var mode = opts.mode || "page";
        var zoom = clampZoom(opts.zoom, mode);
        var minZoom = getMinZoom(mode);
        var pct = Math.round(zoom * 100);
        var zoomed = !isDefaultZoom(zoom);

        if (opts.resetBtn) {
            opts.resetBtn.textContent = pct + "%";
            opts.resetBtn.classList.toggle("is-zoomed", zoomed);
        }
        if (opts.outBtn) {
            opts.outBtn.disabled = zoom <= minZoom + 0.001;
        }
        if (opts.inBtn) {
            opts.inBtn.disabled = zoom >= ZOOM_MAX - 0.001;
        }
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    var api = {
        SCROLL_ZOOM_MIN: SCROLL_ZOOM_MIN,
        PAGE_ZOOM_MIN: PAGE_ZOOM_MIN,
        ZOOM_MAX: ZOOM_MAX,
        ZOOM_STEP: ZOOM_STEP,
        ZOOM_EPSILON: ZOOM_EPSILON,
        getMinZoom: getMinZoom,
        clampZoom: clampZoom,
        isDefaultZoom: isDefaultZoom,
        computeSteppedZoom: computeSteppedZoom,
        computeWheelZoom: computeWheelZoom,
        computeScrollAnchors: computeScrollAnchors,
        computeStripWidthPx: computeStripWidthPx,
        resetScrollStyles: resetScrollStyles,
        applyScrollZoom: applyScrollZoom,
        handleScrollResize: handleScrollResize,
        syncControls: syncControls,
    };

    if (typeof window !== "undefined") {
        window.ReaderZoom = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
