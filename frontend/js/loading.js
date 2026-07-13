/**
 * SC-Viewer Loading 模組（v1.5.2）
 * =================================
 * 提供區域性載入覆蓋層的控制介面，避免全頁遮擋。
 * 使用靜態 DOM 元素（在 index.html 中預先定義），僅透過 display 切換。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.Loading 命名空間
 * - 不建立任何全域變數
 */

(function () {
    "use strict";

    /**
     * 顯示載入覆蓋層
     * @param {string|HTMLElement} elOrId - 元素或元素 ID
     */
    function _show(elOrId) {
        var el = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
        if (el) el.style.display = "flex";
    }

    /**
     * 隱藏載入覆蓋層
     * @param {string|HTMLElement} elOrId - 元素或元素 ID
     */
    function _hide(elOrId) {
        var el = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
        if (el) el.style.display = "none";
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.Loading = {
        /** @param {string|HTMLElement} el */
        show: _show,
        /** @param {string|HTMLElement} el */
        hide: _hide,

        /** 網格（封面牆）載入覆蓋層 */
        showGrid: function () { _show("grid-loading-overlay"); },
        hideGrid: function () { _hide("grid-loading-overlay"); },

        /** 閱讀器翻頁載入覆蓋層 */
        showReader: function () { _show("reader-loading-overlay"); },
        hideReader: function () { _hide("reader-loading-overlay"); },

        /** 燈箱封面圖片載入覆蓋層 */
        showLightbox: function () { _show("lightbox-loading-overlay"); },
        hideLightbox: function () { _hide("lightbox-loading-overlay"); },

        /** 預覽頁縮圖區載入覆蓋層 */
        showPreview: function () { _show("preview-pages-loading"); },
        hidePreview: function () { _hide("preview-pages-loading"); },

        /** 啟動恢復中提示（背景非同步掃描） */
        showRestore: function () { _show("restore-indicator"); },
        hideRestore: function () { _hide("restore-indicator"); },
    };

})();
