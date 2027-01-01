/**
 * SC-Viewer 閱讀器滑鼠滾輪翻頁控制模組
 * =====================================
 * 統一協調三種閱讀模式下的滑鼠滾輪／觸控板互動手感：
 * - Ctrl / Cmd / Alt + 滾輪（含觸控板捏合）：三模式皆執行滑鼠指向式縮放
 * - 單頁／雙頁模式（無修飾鍵）：滾輪翻頁（向下＝下一頁／下一組，向上＝上一頁／上一組；
 *   亦相容水平傾斜滾輪與觸控板橫滑）
 * - 長條模式（無修飾鍵）：交還瀏覽器原生平滑上下捲動瀏覽
 *
 * 內建觸控板微動累積門檻與冷卻防連跳機制，兼顧一般滑鼠一格即翻與觸控板不連跳的精準手感。
 * 純 Vanilla JS、IIFE 封裝，僅暴露 window.ReaderWheel（符合 G1 / J1 / J3 / J5）。
 */

(function () {
    "use strict";

    // ==================================================================
    // 命名常數（J5）
    // ==================================================================

    /** WheelEvent.deltaMode === 1（行單位）換算為像素的倍率 */
    var LINE_HEIGHT_PX = 40;

    /** WheelEvent.deltaMode === 2（頁單位）換算為像素的倍率 */
    var PAGE_HEIGHT_PX = 800;

    /** 觸發一次滾輪翻頁所需的累積滾動距離門檻（px；一般滑鼠單格為 100~120px，立即觸發） */
    var WHEEL_PAGE_THRESHOLD_PX = 50;

    /** 觸發一次滾輪翻頁後的冷卻時間（毫秒，吸收觸控板慣性餘波與滑鼠微抖動） */
    var WHEEL_PAGE_COOLDOWN_MS = 220;

    /** 兩次滾動間隔超過此時間（毫秒）時自動重置未達門檻的殘餘累積值 */
    var WHEEL_ACCUM_RESET_MS = 180;

    // ==================================================================
    // 內部狀態
    // ==================================================================

    var accumX = 0;
    var accumY = 0;
    var lastEventAt = 0;
    var lastTurnAt = 0;

    // ==================================================================
    // 純函式與狀態機
    // ==================================================================

    /**
     * 將不同 deltaMode 的滾輪增量標準化為像素值
     * @param {number} delta
     * @param {number} deltaMode - 0=px, 1=line, 2=page
     * @returns {number}
     */
    function normalizeDelta(delta, deltaMode) {
        if (typeof delta !== "number" || !isFinite(delta) || delta === 0) return 0;
        if (deltaMode === 1) return delta * LINE_HEIGHT_PX;
        if (deltaMode === 2) return delta * PAGE_HEIGHT_PX;
        return delta;
    }

    /**
     * 判斷該滾輪事件是否屬於縮放手勢（Ctrl / Cmd / Alt 修飾鍵或觸控板雙指捏合）
     * @param {{ ctrlKey?: boolean, metaKey?: boolean, altKey?: boolean }} evt
     * @returns {boolean}
     */
    function isZoomGesture(evt) {
        return Boolean(evt && (evt.ctrlKey || evt.metaKey || evt.altKey));
    }

    /** 重置累積量與冷卻狀態（關閉閱讀器、切換模式或切換漫畫時呼叫） */
    function reset() {
        accumX = 0;
        accumY = 0;
        lastEventAt = 0;
        lastTurnAt = 0;
    }

    /**
     * 消耗一次無修飾鍵的滑鼠滾輪事件，判定是否應觸發單頁／雙頁翻頁
     * @param {{ deltaX?: number, deltaY?: number, deltaMode?: number }} evt
     * @param {number} [nowMs] - 測試可注入時間戳（預設 Date.now()）
     * @returns {{ axis: "x"|"y", step: 1|-1 } | null}
     */
    function consumeWheel(evt, nowMs) {
        if (!evt) return null;
        var now = typeof nowMs === "number" ? nowMs : Date.now();
        var mode = typeof evt.deltaMode === "number" ? evt.deltaMode : 0;
        var dx = normalizeDelta(evt.deltaX || 0, mode);
        var dy = normalizeDelta(evt.deltaY || 0, mode);

        if (dx === 0 && dy === 0) return null;

        // 超過閒置間隔，清空先前的殘留微動累積
        if (lastEventAt > 0 && now - lastEventAt > WHEEL_ACCUM_RESET_MS) {
            accumX = 0;
            accumY = 0;
        }
        lastEventAt = now;

        // 冷卻期內吸收慣性餘波並歸零累積，防止一次滑動連跳多頁
        if (lastTurnAt > 0 && now - lastTurnAt < WHEEL_PAGE_COOLDOWN_MS) {
            accumX = 0;
            accumY = 0;
            return null;
        }

        // 以本次滾動較顯著的主軸作為判定依據（優先垂直滾輪）
        var useHorizontal = Math.abs(dx) > Math.abs(dy) && Math.abs(dx) > 0;
        if (useHorizontal) {
            accumY = 0;
            // 反方向滾動立即重算，避免方向切換遲鈍
            if ((accumX > 0 && dx < 0) || (accumX < 0 && dx > 0)) {
                accumX = 0;
            }
            accumX += dx;
            if (Math.abs(accumX) >= WHEEL_PAGE_THRESHOLD_PX) {
                var stepX = accumX > 0 ? 1 : -1;
                accumX = 0;
                accumY = 0;
                lastTurnAt = now;
                return { axis: "x", step: stepX };
            }
            return null;
        }

        accumX = 0;
        if ((accumY > 0 && dy < 0) || (accumY < 0 && dy > 0)) {
            accumY = 0;
        }
        accumY += dy;
        if (Math.abs(accumY) >= WHEEL_PAGE_THRESHOLD_PX) {
            var stepY = accumY > 0 ? 1 : -1;
            accumX = 0;
            accumY = 0;
            lastTurnAt = now;
            return { axis: "y", step: stepY };
        }
        return null;
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    var api = {
        WHEEL_PAGE_THRESHOLD_PX: WHEEL_PAGE_THRESHOLD_PX,
        WHEEL_PAGE_COOLDOWN_MS: WHEEL_PAGE_COOLDOWN_MS,
        WHEEL_ACCUM_RESET_MS: WHEEL_ACCUM_RESET_MS,
        normalizeDelta: normalizeDelta,
        isZoomGesture: isZoomGesture,
        consumeWheel: consumeWheel,
        reset: reset,
    };

    if (typeof window !== "undefined") {
        window.ReaderWheel = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
