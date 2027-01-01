/**
 * SC-Viewer 閱讀器操作控制與快捷鍵模組
 * ===================================
 * 負責閱讀器導覽按鈕、左右點擊區、頁碼輸入框跳轉、Alt 焦點恢復，
 * 以及閱讀器開啟時的全域鍵盤快捷鍵與右鍵關閉分發。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.ReaderControls（符合 G1 / J1 / J2 / J5）
 */

(function () {
    "use strict";

    // ==================================================================
    // 命名常數（J5）
    // ==================================================================

    /** 長條模式方向鍵單次捲動距離（px） */
    var SCROLL_KEY_STEP_PX = 300;

    /** 重設縮放倍率 */
    var ZOOM_DEFAULT = 1.0;

    // ==================================================================
    // 內部狀態
    // ==================================================================

    var deps = null;
    var bound = false;

    function _dom() {
        return deps && deps.dom ? deps.dom : null;
    }

    function _isOpen() {
        return Boolean(deps && typeof deps.isOpen === "function" && deps.isOpen());
    }

    function _mode() {
        return deps && typeof deps.getMode === "function" ? deps.getMode() : "page";
    }

    // ==================================================================
    // 全域右鍵與鍵盤快捷鍵分發（供 app.js 優先呼叫）
    // ==================================================================

    /**
     * 處理閱讀器開啟時的右鍵操作（等同 ESC：先關工具面板，否則關閉閱讀器）
     * @param {MouseEvent} e
     * @returns {boolean} 是否已由閱讀器消費
     */
    function handleContextMenu(e) {
        if (!_isOpen()) return false;
        e.preventDefault();
        if (window.ReaderToolbar && window.ReaderToolbar.isOpen()) {
            window.ReaderToolbar.close();
        } else if (deps && typeof deps.close === "function") {
            deps.close();
        }
        return true;
    }

    /**
     * 處理閱讀器開啟時的鍵盤快捷鍵
     * @param {KeyboardEvent} e
     * @param {boolean} isInput - 焦點是否在表單輸入元件內
     * @returns {boolean} 是否已由閱讀器消費
     */
    function handleKeydown(e, isInput) {
        if (!_isOpen()) return false;
        var d = _dom();
        var mode = _mode();

        switch (e.key) {
            case "Escape":
                e.preventDefault();
                if (d && document.activeElement === d.readerPageInput && mode === "double") {
                    if (deps && typeof deps.getPageIndex === "function") {
                        d.readerPageInput.value = deps.getPageIndex() + 1;
                    }
                    d.readerPageInput.blur();
                    if (deps && typeof deps.exitSpreadJumpEdit === "function") {
                        deps.exitSpreadJumpEdit();
                    }
                } else if (window.ReaderToolbar && window.ReaderToolbar.isOpen()) {
                    window.ReaderToolbar.close();
                } else if (deps && typeof deps.close === "function") {
                    deps.close();
                }
                return true;

            case "ArrowLeft":
                if (isInput) return false;
                e.preventDefault();
                if (mode === "scroll") {
                    if (d && d.readerViewport) {
                        d.readerViewport.scrollBy({ top: -SCROLL_KEY_STEP_PX, behavior: "smooth" });
                    }
                } else if (deps) {
                    deps.navigateBySide("left");
                }
                return true;

            case "ArrowRight":
                if (isInput) return false;
                e.preventDefault();
                if (mode === "scroll") {
                    if (d && d.readerViewport) {
                        d.readerViewport.scrollBy({ top: SCROLL_KEY_STEP_PX, behavior: "smooth" });
                    }
                } else if (deps) {
                    deps.navigateBySide("right");
                }
                return true;

            case "Home":
                if (isInput) return false;
                e.preventDefault();
                if (mode === "scroll") {
                    if (d && d.readerViewport) {
                        d.readerViewport.scrollTo({ top: 0, behavior: "smooth" });
                    }
                } else if (deps) {
                    deps.goToEdge("first");
                }
                return true;

            case "End":
                if (isInput) return false;
                e.preventDefault();
                if (mode === "scroll") {
                    if (d && d.readerViewport) {
                        d.readerViewport.scrollTo({
                            top: d.readerViewport.scrollHeight,
                            behavior: "smooth",
                        });
                    }
                } else if (deps) {
                    deps.goToEdge("last");
                }
                return true;

            case "+":
            case "=":
                if (isInput) return false;
                e.preventDefault();
                if (window.ReaderInteraction) window.ReaderInteraction.stepZoom(1);
                return true;

            case "-":
            case "_":
                if (isInput) return false;
                e.preventDefault();
                if (window.ReaderInteraction) window.ReaderInteraction.stepZoom(-1);
                return true;

            case "0":
                if (isInput) return false;
                e.preventDefault();
                if (window.ReaderInteraction) window.ReaderInteraction.setZoom(ZOOM_DEFAULT);
                return true;

            case "Alt":
                // 防止 Windows 選單列搶走焦點導致滾輪失效
                e.preventDefault();
                return true;

            default:
                return false;
        }
    }

    // ==================================================================
    // 導覽按鈕、頁碼跳轉與 Alt 焦點恢復綁定（冪等）
    // ==================================================================

    function init(dependencies) {
        deps = dependencies || null;
        var d = _dom();
        if (!d || bound) return;
        bound = true;

        if (d.readerClose) {
            d.readerClose.addEventListener("click", function () { deps.close(); });
        }
        if (d.readerPrevBtn) {
            d.readerPrevBtn.addEventListener("click", function () { deps.navigateBySide("left"); });
        }
        if (d.readerNextBtn) {
            d.readerNextBtn.addEventListener("click", function () { deps.navigateBySide("right"); });
        }
        if (d.readerPrevZone) {
            d.readerPrevZone.addEventListener("click", function () {
                if (!window.ReaderInteraction || !window.ReaderInteraction.isZoomed()) {
                    deps.navigateBySide("left");
                }
            });
        }
        if (d.readerNextZone) {
            d.readerNextZone.addEventListener("click", function () {
                if (!window.ReaderInteraction || !window.ReaderInteraction.isZoomed()) {
                    deps.navigateBySide("right");
                }
            });
        }
        if (d.readerPageFirst) {
            d.readerPageFirst.addEventListener("click", function () { deps.goToEdge("first"); });
        }
        if (d.readerPagePrev) {
            d.readerPagePrev.addEventListener("click", function () { deps.navigate(-1); });
        }
        if (d.readerPageNext) {
            d.readerPageNext.addEventListener("click", function () { deps.navigate(1); });
        }
        if (d.readerPageLast) {
            d.readerPageLast.addEventListener("click", function () { deps.goToEdge("last"); });
        }

        // 頁碼輸入跳轉（雙頁膠囊點擊開啟輸入；Enter 提交並失焦；失焦還原膠囊）
        if (d.readerSpreadBadge) {
            d.readerSpreadBadge.addEventListener("click", function () {
                deps.enterSpreadJumpEdit();
            });
        }
        if (d.readerPageInput) {
            d.readerPageInput.addEventListener("keydown", function (e) {
                if (e.key === "Enter") {
                    e.preventDefault();
                    d.readerPageInput.blur();
                }
            });
            d.readerPageInput.addEventListener("change", function () {
                deps.commitPageInput();
            });
            d.readerPageInput.addEventListener("blur", function () {
                if (_mode() === "double") deps.exitSpreadJumpEdit();
            });
        }

        // Alt 鍵釋放時恢復閱讀器焦點，防止 Windows 選單列搶走焦點導致滾輪失效
        document.addEventListener("keyup", function (e) {
            if (e.key === "Alt" && _isOpen() && d.readerViewport) {
                d.readerViewport.focus({ preventScroll: true });
            }
        });

        // 可摺疊閱讀工具面板接線（獨立模組 reader-toolbar.js）
        if (window.ReaderToolbar) {
            window.ReaderToolbar.init({
                tt: deps && deps.tt ? deps.tt : function (_k, _p, fb) { return fb || ""; },
                onModeChange: function (mode) { if (deps && deps.setMode) deps.setMode(mode); },
                onImageQualityChange: function (q) { if (window.ReaderPrefs) window.ReaderPrefs.setImageQuality(q); },
                onFirstPageChange: function (v) { if (window.ReaderPrefs) window.ReaderPrefs.setFirstPageSingle(v); },
                onDirectionChange: function (dir) { if (window.ReaderPrefs) window.ReaderPrefs.setDoubleDirection(dir); },
                onAnimChange: function (v) { if (window.ReaderPrefs) window.ReaderPrefs.setPageTurnAnim(v); },
                onSingleAnimChange: function (v) { if (window.ReaderPrefs) window.ReaderPrefs.setSinglePageAnim(v); },
                onSpineShadowChange: function (v) { if (window.ReaderPrefs) window.ReaderPrefs.setSpineShadow(v); },
            });
        }
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.ReaderControls = {
        init: init,
        handleKeydown: handleKeydown,
        handleContextMenu: handleContextMenu,
    };
})();
