/**
 * SC-Viewer 閱讀器縮放與手勢互動模組
 * =================================
 * 負責閱讀器縮放／平移狀態、單頁／雙頁 transform 套用、長條縮放對接、
 * 滑鼠滾輪翻頁與指向式縮放、拖曳平移、雙擊重設以及視窗 resize rAF 節流。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.ReaderInteraction（符合 G1 / J1 / J2 / J3 / J5）
 */

(function () {
    "use strict";

    // ==================================================================
    // 命名常數（J5）
    // ==================================================================

    /** 預設縮放倍率 */
    var ZOOM_DEFAULT = 1.0;

    /** 判定為「已放大」的最小倍率門檻 */
    var ZOOM_ACTIVE_THRESHOLD = 1.01;

    /** 判定為「與 100% 相同」的容差 */
    var ZOOM_EPSILON = 0.01;

    /** 降級用縮放上下限與步進（ReaderZoom 未載入時使用） */
    var FALLBACK_ZOOM_MIN_PAGE = 1.0;
    var FALLBACK_ZOOM_MIN_SCROLL = 0.3;
    var FALLBACK_ZOOM_MAX = 5.0;
    var FALLBACK_ZOOM_STEP = 0.15;

    // ==================================================================
    // 內部狀態
    // ==================================================================

    var zoom = ZOOM_DEFAULT;
    var panX = 0;
    var panY = 0;
    var dragging = false;
    var dragStartX = 0;
    var dragStartY = 0;
    var panStartX = 0;
    var panStartY = 0;
    var resizeRaf = 0;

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
    // 縮放與平移控制
    // ==================================================================

    function getZoom() {
        return zoom;
    }

    function isZoomed() {
        return zoom > ZOOM_ACTIVE_THRESHOLD;
    }

    /** 重設內部縮放、平移與拖曳旗標 */
    function resetState() {
        zoom = ZOOM_DEFAULT;
        panX = 0;
        panY = 0;
        dragging = false;
    }

    /** 取消待執行的 resize rAF（J3：關閉閱讀器時釋放） */
    function cancelResizeRaf() {
        if (resizeRaf) {
            cancelAnimationFrame(resizeRaf);
            resizeRaf = 0;
        }
    }

    /** 將目前縮放／平移狀態套用到單頁圖片或雙頁舞台 */
    function applyTransform() {
        var d = _dom();
        if (!d) return;
        var zoomed = zoom > ZOOM_ACTIVE_THRESHOLD;

        if (d.readerPrevZone) d.readerPrevZone.style.pointerEvents = zoomed ? "none" : "";
        if (d.readerNextZone) d.readerNextZone.style.pointerEvents = zoomed ? "none" : "";

        if (_mode() === "double" && window.ReaderDouble) {
            window.ReaderDouble.applyTransform(zoom, panX, panY);
            return;
        }

        if (!d.readerImage) return;
        if (zoom <= ZOOM_ACTIVE_THRESHOLD && Math.abs(panX) < 1 && Math.abs(panY) < 1) {
            d.readerImage.style.transform = "";
            d.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        } else {
            d.readerImage.style.transform =
                "scale(" + zoom + ") translate(" + (panX / zoom) + "px, " + (panY / zoom) + "px)";
            d.readerImage.classList.add("zoomed");
        }
    }

    /** 同步頂部縮放控制組與摺疊工具面板摘要 */
    function syncZoomUI() {
        var d = _dom();
        if (d && window.ReaderZoom) {
            window.ReaderZoom.syncControls({
                outBtn: d.readerZoomOut,
                resetBtn: d.readerZoomReset,
                inBtn: d.readerZoomIn,
                mode: _mode(),
                zoom: zoom,
            });
        }
        if (deps && typeof deps.syncToolbar === "function") {
            deps.syncToolbar();
        }
    }

    /**
     * 統一設定閱讀器縮放倍率（支援單頁、雙頁與長條模式）
     * @param {number} targetZoom
     * @param {number} [anchorX] - viewport 內水平錨點（預設中心）
     * @param {number} [anchorY] - viewport 內垂直錨點（預設中心）
     */
    function setZoom(targetZoom, anchorX, anchorY) {
        if (!_isOpen()) return;
        var d = _dom();
        if (!d || !d.readerViewport) return;
        var mode = _mode();

        if (mode === "scroll") {
            if (window.ReaderScroll) {
                zoom = window.ReaderScroll.applyZoom(
                    d.readerViewport,
                    d.readerStrip,
                    zoom,
                    targetZoom,
                    anchorX,
                    anchorY
                );
            } else {
                zoom = targetZoom;
            }
            if (deps && typeof deps.onScrollUpdate === "function") {
                deps.onScrollUpdate();
            }
            syncZoomUI();
            return;
        }

        // 單頁／雙頁模式若正播翻頁動畫，縮放前先即時收尾避免變形錯位
        if (mode === "page" && window.ReaderSingle && window.ReaderSingle.isTransitioning()) {
            window.ReaderSingle.cancelTransition(false);
        }
        if (mode === "double" && window.ReaderDouble && window.ReaderDouble.isFlipping()) {
            window.ReaderDouble.cancelFlip();
        }

        var vpRect = d.readerViewport.getBoundingClientRect();
        var cx = vpRect.width / 2;
        var cy = vpRect.height / 2;
        var ax = typeof anchorX === "number" ? anchorX : cx;
        var ay = typeof anchorY === "number" ? anchorY : cy;
        var oldZoom = zoom;
        var nextZoom = window.ReaderZoom
            ? window.ReaderZoom.clampZoom(targetZoom, mode)
            : Math.max(FALLBACK_ZOOM_MIN_PAGE, Math.min(FALLBACK_ZOOM_MAX, targetZoom));

        zoom = nextZoom;

        if (zoom <= ZOOM_ACTIVE_THRESHOLD) {
            zoom = ZOOM_DEFAULT;
            panX = 0;
            panY = 0;
        } else if (oldZoom > ZOOM_DEFAULT) {
            var scale = zoom / oldZoom;
            var rx = ax - cx;
            var ry = ay - cy;
            panX = rx + (panX - rx) * scale;
            panY = ry + (panY - ry) * scale;
        }

        applyTransform();
        syncZoomUI();
    }

    /** 依按鈕或鍵盤方向步進調整縮放（+1 放大 / -1 縮小） */
    function stepZoom(direction) {
        if (!_isOpen()) return;
        var mode = _mode();
        var nextZoom = window.ReaderZoom
            ? window.ReaderZoom.computeSteppedZoom(zoom, direction, mode)
            : zoom + (direction > 0 ? FALLBACK_ZOOM_STEP : -FALLBACK_ZOOM_STEP);
        setZoom(nextZoom);
    }

    // ==================================================================
    // 滾輪與拖曳互動
    // ==================================================================

    function _handleWheel(e) {
        if (!_isOpen()) return;
        var d = _dom();
        if (!d || !d.readerViewport) return;
        var mode = _mode();

        var vpRect = d.readerViewport.getBoundingClientRect();
        var mx = e.clientX - vpRect.left;
        var my = e.clientY - vpRect.top;

        // 三模式統一：Ctrl / Cmd / Alt + 滾輪（含觸控板捏合）執行指向式縮放
        var isZoom = window.ReaderWheel
            ? window.ReaderWheel.isZoomGesture(e)
            : Boolean(e.ctrlKey || e.metaKey || e.altKey);
        if (isZoom) {
            e.preventDefault();
            var zoomMode = mode === "scroll" ? "scroll" : "page";
            var minFallback = zoomMode === "scroll" ? FALLBACK_ZOOM_MIN_SCROLL : FALLBACK_ZOOM_MIN_PAGE;
            var newZoom = window.ReaderZoom
                ? window.ReaderZoom.computeWheelZoom(zoom, e.deltaY, e.deltaMode, zoomMode, e.ctrlKey)
                : Math.max(
                    minFallback,
                    Math.min(FALLBACK_ZOOM_MAX, zoom + (e.deltaY < 0 ? FALLBACK_ZOOM_STEP : -FALLBACK_ZOOM_STEP))
                );
            setZoom(newZoom, mx, my);
            return;
        }

        // 長條模式（無修飾鍵）：交還瀏覽器自然上下捲動
        if (mode === "scroll") return;

        // 單頁／雙頁模式（無修飾鍵）：滑鼠滾輪翻頁
        e.preventDefault();
        var turn = window.ReaderWheel
            ? window.ReaderWheel.consumeWheel(e)
            : (e.deltaY !== 0 ? { axis: "y", step: e.deltaY > 0 ? 1 : -1 } : null);
        if (!turn || !deps) return;

        if (turn.axis === "x") {
            deps.navigateBySide(turn.step > 0 ? "right" : "left");
        } else {
            deps.navigate(turn.step);
        }
    }

    function _handleDragStart(e) {
        if (e.button !== 0) return;
        var d = _dom();
        if (!d || !d.readerViewport) return;
        var mode = _mode();

        if (mode === "scroll") {
            e.preventDefault();
            dragging = true;
            dragStartX = e.clientX;
            dragStartY = e.clientY;
            panStartX = d.readerViewport.scrollLeft;
            panStartY = d.readerViewport.scrollTop;
            if (d.readerStrip) d.readerStrip.style.cursor = "grabbing";
            return;
        }

        if (zoom <= ZOOM_ACTIVE_THRESHOLD) return;
        e.preventDefault();
        dragging = true;
        dragStartX = e.clientX;
        dragStartY = e.clientY;
        panStartX = panX;
        panStartY = panY;
        if (mode === "double" && window.ReaderDouble) {
            window.ReaderDouble.setDragging(true);
        } else if (d.readerImage) {
            d.readerImage.classList.add("dragging", "no-transition");
        }
    }

    function _handleDragMove(e) {
        if (!dragging) return;
        var d = _dom();
        if (!d || !d.readerViewport) return;

        if (_mode() === "scroll") {
            d.readerViewport.scrollLeft = panStartX - (e.clientX - dragStartX);
            d.readerViewport.scrollTop = panStartY - (e.clientY - dragStartY);
            return;
        }

        e.preventDefault();
        panX = panStartX + (e.clientX - dragStartX);
        panY = panStartY + (e.clientY - dragStartY);
        applyTransform();
    }

    function _handleDragEnd() {
        if (!dragging) return;
        dragging = false;
        var d = _dom();
        if (!d) return;

        if (_mode() === "scroll") {
            var isDefault = window.ReaderZoom
                ? window.ReaderZoom.isDefaultZoom(zoom)
                : Math.abs(zoom - ZOOM_DEFAULT) < ZOOM_EPSILON;
            if (d.readerStrip) d.readerStrip.style.cursor = isDefault ? "" : "grab";
            return;
        }

        if (_mode() === "double" && window.ReaderDouble) {
            window.ReaderDouble.setDragging(false);
        } else if (d.readerImage) {
            d.readerImage.classList.remove("dragging", "no-transition");
        }
    }

    // ==================================================================
    // 視口手勢與視窗縮放事件綁定（冪等）
    // ==================================================================

    function init(dependencies) {
        deps = dependencies || null;
        var d = _dom();
        if (!d || bound) return;
        bound = true;

        // 滾輪翻頁與縮放（整個 #reader 層攔截 Ctrl/Cmd + 滾輪以防 WebView2 誤縮放整頁）
        if (d.readerViewport) {
            d.readerViewport.addEventListener("wheel", _handleWheel, { passive: false });
        }
        if (d.reader) {
            d.reader.addEventListener("wheel", function (e) {
                if (!_isOpen()) return;
                if (e.ctrlKey || e.metaKey) e.preventDefault();
            }, { passive: false });
        }

        // 頂部工具列縮放控制按鈕（點擊後 blur 避免後續空白鍵誤觸）
        if (d.readerZoomOut) {
            d.readerZoomOut.addEventListener("click", function () {
                stepZoom(-1);
                d.readerZoomOut.blur();
            });
        }
        if (d.readerZoomReset) {
            d.readerZoomReset.addEventListener("click", function () {
                setZoom(ZOOM_DEFAULT);
                d.readerZoomReset.blur();
            });
        }
        if (d.readerZoomIn) {
            d.readerZoomIn.addEventListener("click", function () {
                stepZoom(1);
                d.readerZoomIn.blur();
            });
        }

        // 視窗大小變更：同步重算長條縮放寬度，並收尾單頁／雙頁進行中的翻頁動畫（rAF 節流，J3）
        window.addEventListener("resize", function () {
            if (!_isOpen()) return;
            var mode = _mode();
            if (mode === "page" && window.ReaderSingle && window.ReaderSingle.isTransitioning()) {
                window.ReaderSingle.cancelTransition(false);
                return;
            }
            if (mode === "double" && window.ReaderDouble && window.ReaderDouble.isFlipping()) {
                window.ReaderDouble.cancelFlip();
                return;
            }
            if (mode !== "scroll") return;
            if (!window.ReaderZoom || window.ReaderZoom.isDefaultZoom(zoom)) return;
            cancelResizeRaf();
            resizeRaf = requestAnimationFrame(function () {
                resizeRaf = 0;
                if (!_isOpen() || _mode() !== "scroll") return;
                window.ReaderZoom.handleScrollResize(d.readerViewport, d.readerStrip, zoom);
                if (deps && typeof deps.onScrollUpdate === "function") {
                    deps.onScrollUpdate();
                }
            });
        });

        // 拖曳平移與長條捲動進度
        if (d.readerImage) d.readerImage.addEventListener("mousedown", _handleDragStart);
        if (d.readerSpreadStage) d.readerSpreadStage.addEventListener("mousedown", _handleDragStart);
        if (d.readerStrip) d.readerStrip.addEventListener("mousedown", _handleDragStart);
        if (d.readerViewport) {
            d.readerViewport.addEventListener("mousemove", _handleDragMove);
            d.readerViewport.addEventListener("mouseup", _handleDragEnd);
            d.readerViewport.addEventListener("mouseleave", _handleDragEnd);
            d.readerViewport.addEventListener("scroll", function () {
                if (_mode() === "scroll" && deps && typeof deps.onScrollUpdate === "function") {
                    deps.onScrollUpdate();
                }
            });
        }

        // 雙擊重設縮放（單頁／雙頁／長條三模式）
        if (d.readerImage) {
            d.readerImage.addEventListener("dblclick", function () {
                if (_mode() === "page" && zoom > ZOOM_ACTIVE_THRESHOLD) setZoom(ZOOM_DEFAULT);
            });
        }
        if (d.readerSpreadStage) {
            d.readerSpreadStage.addEventListener("dblclick", function () {
                if (_mode() === "double" && zoom > ZOOM_ACTIVE_THRESHOLD) setZoom(ZOOM_DEFAULT);
            });
        }
        if (d.readerStrip) {
            d.readerStrip.addEventListener("dblclick", function (e) {
                var isDefault = window.ReaderZoom
                    ? window.ReaderZoom.isDefaultZoom(zoom)
                    : Math.abs(zoom - ZOOM_DEFAULT) < ZOOM_EPSILON;
                if (_mode() === "scroll" && !isDefault && d.readerViewport) {
                    var vpRect = d.readerViewport.getBoundingClientRect();
                    setZoom(ZOOM_DEFAULT, e.clientX - vpRect.left, e.clientY - vpRect.top);
                }
            });
        }
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.ReaderInteraction = {
        init: init,
        getZoom: getZoom,
        isZoomed: isZoomed,
        resetState: resetState,
        cancelResizeRaf: cancelResizeRaf,
        applyTransform: applyTransform,
        syncZoomUI: syncZoomUI,
        setZoom: setZoom,
        stepZoom: stepZoom,
    };
})();
