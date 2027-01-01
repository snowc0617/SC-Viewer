/**
 * SC-Viewer 漫畫閱讀器主協調模組
 * =============================
 * 作為閱讀器系統的唯一對外門面（window.Reader），負責閱讀器生命週期
 * （開啟／關閉／返回預覽頁）、三種閱讀模式切換（單頁 ⇄ 雙頁 ⇄ 長條）、
 * 邏輯翻頁與頁碼跳轉，並協調全部閱讀器子模組。
 *
 * 依賴注入（由 app.js 呼叫 init）：
 *   Reader.init({ apiBase, apiCall, openOverlay, closeOverlay, showToast, tt, openMangaPreview })
 *
 * 設計原則：純 Vanilla JS、IIFE 封裝，僅暴露 window.Reader（符合 G1 / J1–J8）。
 */

(function () {
    "use strict";

    var DEFAULT_MODE = "page";
    var ZOOM_DIFF_EPSILON = 0.01;

    /** 閱讀器 DOM 鍵名與元素 ID 對應（J2：集中快取） */
    var DOM_IDS = {
        reader: "reader", readerClose: "reader-close", readerTitle: "reader-title",
        readerPageInfo: "reader-page-info", readerImage: "reader-image", readerViewport: "reader-viewport",
        readerPrevBtn: "reader-prev-btn", readerNextBtn: "reader-next-btn",
        readerPrevZone: "reader-prev-zone", readerNextZone: "reader-next-zone",
        readerPageFirst: "reader-page-first", readerPagePrev: "reader-page-prev",
        readerPageNext: "reader-page-next", readerPageLast: "reader-page-last",
        readerPageCounter: "reader-page-counter", readerSpreadBadge: "reader-spread-badge",
        readerPageInput: "reader-page-input", readerPageTotal: "reader-page-total",
        readerZoomControls: "reader-zoom-controls", readerZoomOut: "reader-zoom-out",
        readerZoomReset: "reader-zoom-reset", readerZoomIn: "reader-zoom-in",
        readerSpread: "reader-spread", readerSpreadStage: "reader-spread-stage",
        readerStrip: "reader-strip", readerPageNav: "reader-page-nav",
        readerScrollIndicator: "reader-scroll-indicator",
    };

    var deps = null;
    var dom = null;
    var currentManga = null;
    var sourceManga = null;
    var pages = [];
    var pageIndex = 0;
    var spreadIndex = 0;
    var mode = DEFAULT_MODE;
    var openSeq = 0;

    function _ensureDom() {
        if (dom) return dom;
        if (typeof document === "undefined") return null;
        dom = {};
        Object.keys(DOM_IDS).forEach(function (k) { dom[k] = document.getElementById(DOM_IDS[k]); });
        return dom;
    }

    function _tt(key, params, fallback) {
        return deps && typeof deps.tt === "function" ? deps.tt(key, params, fallback) : (fallback || key);
    }

    function _toast(message, type) {
        if (deps && typeof deps.showToast === "function") deps.showToast(message, type);
    }

    function _prefs() {
        return window.ReaderPrefs ? window.ReaderPrefs.get() : {
            doubleFirstSingle: true, doubleDirection: "rtl", pageTurnAnim: true,
            singlePageAnim: true, spineShadow: true, imageQuality: "original",
        };
    }

    function _buildPageUrl(mangaId, idx) {
        var apiBase = deps && deps.apiBase ? deps.apiBase : "/api";
        return window.ReaderPrefs
            ? window.ReaderPrefs.buildPageUrl(apiBase, mangaId, idx)
            : apiBase + "/manga/" + encodeURIComponent(mangaId) + "/page/" + idx;
    }

    function _viewSnap() {
        return { mode: mode, zoom: window.ReaderInteraction ? window.ReaderInteraction.getZoom() : 1.0 };
    }

    function _navSnap() {
        return {
            mode: mode, pageIndex: pageIndex, spreadIndex: spreadIndex,
            totalPages: pages.length, firstPageSingle: _prefs().doubleFirstSingle,
        };
    }

    function _syncToolbar() {
        if (window.ReaderPrefs) window.ReaderPrefs.syncToolbar(_viewSnap());
    }

    function _syncSettingsUI() {
        if (window.ReaderPrefs) window.ReaderPrefs.syncUI(_viewSnap());
    }

    function _resetViewSubmodules(clearPreloader) {
        if (clearPreloader && window.ReaderPreloader) window.ReaderPreloader.clearAll();
        if (window.ReaderSingle) window.ReaderSingle.reset();
        if (window.ReaderDouble) window.ReaderDouble.reset();
        if (window.ReaderWheel) window.ReaderWheel.reset();
    }

    function _setNavControlsDisplay(d, val) {
        d.readerPrevZone.style.display = val;
        d.readerNextZone.style.display = val;
        d.readerPrevBtn.style.display = val;
        d.readerNextBtn.style.display = val;
        d.readerPageNav.style.display = val;
    }

    function _updateUI() {
        if (!window.ReaderPages) return;
        window.ReaderPages.updateUI({
            dom: _ensureDom(), manga: currentManga, pages: pages, mode: mode,
            pageIndex: pageIndex, spreadIndex: spreadIndex, prefs: _prefs(), tt: _tt,
        });
    }

    function _loadPage(index, options) {
        if (!currentManga || pages.length === 0 || !window.ReaderPages) return;
        if (index < 0 || index >= pages.length) return;
        var opts = options || {};
        pageIndex = index;
        window.ReaderPages.loadPage({
            dom: _ensureDom(), manga: currentManga, pages: pages, index: index, prefs: _prefs(),
            animate: Boolean(opts.animate), navDelta: opts.navDelta || 0,
            buildPageUrl: _buildPageUrl, tt: _tt, showToast: _toast,
            onBeforeLoad: function () {
                if (window.ReaderInteraction) window.ReaderInteraction.resetState();
                _updateUI();
            },
        });
    }

    function _loadSpread(targetSpreadIndex, options) {
        if (!currentManga || pages.length === 0 || !window.ReaderPages) return;
        var opts = options || {};
        window.ReaderPages.loadSpread({
            manga: currentManga, pages: pages, spreadIndex: targetSpreadIndex, prefs: _prefs(),
            animate: Boolean(opts.animate), navDelta: opts.navDelta || 0,
            buildPageUrl: _buildPageUrl, tt: _tt, showToast: _toast,
            onResolved: function (resolvedSpreadIdx, resolvedPageIdx) {
                spreadIndex = resolvedSpreadIdx;
                pageIndex = resolvedPageIdx;
                if (window.ReaderInteraction) {
                    window.ReaderInteraction.resetState();
                    window.ReaderInteraction.applyTransform();
                }
                _updateUI();
            },
        });
    }

    function _updateScrollIndicator() {
        var d = _ensureDom();
        if (!d || mode !== "scroll" || !window.ReaderScroll) return;
        window.ReaderScroll.updateIndicator({
            viewport: d.readerViewport, strip: d.readerStrip,
            indicatorEl: d.readerScrollIndicator, pageInfoEl: d.readerPageInfo,
            manga: currentManga, pages: pages, tt: _tt,
        });
    }

    function _buildScrollStrip() {
        var d = _ensureDom();
        if (!d || !currentManga || !window.ReaderScroll) return;
        window.ReaderScroll.buildStrip({
            viewport: d.readerViewport, strip: d.readerStrip,
            mangaId: currentManga.id, pages: pages,
            buildPageUrl: _buildPageUrl, onBuilt: _updateScrollIndicator,
        });
    }

    // ==================================================================
    // 生命週期：狀態查詢、開啟與關閉（J6）
    // ==================================================================

    function isOpen() {
        var d = _ensureDom();
        return Boolean(d && d.reader && d.reader.style.display !== "none");
    }

    async function open(manga, options) {
        if (!manga || !manga.id || !deps || typeof deps.apiCall !== "function") return;
        var opts = options || {};
        var reqMode = opts.mode || DEFAULT_MODE;
        var reqPageIndex = typeof opts.pageIndex === "number" ? opts.pageIndex : 0;
        var d = _ensureDom();
        if (!d || !d.reader) return;

        var seq = ++openSeq;
        // 若前一次關閉仍在 150ms 退場動畫中，立即中止其清理回呼，避免清掉新漫畫狀態
        if (window.Motion) window.Motion.abort(d.reader);
        sourceManga = manga;

        try {
            var pagesData = await deps.apiCall("/manga/" + encodeURIComponent(manga.id) + "/pages");
            if (seq !== openSeq) return;
            if (!pagesData || pagesData.total_pages === 0) {
                _toast(_tt("toast.no_images", null, "❌ 此漫畫資料夾內沒有圖片"), "error");
                return;
            }

            _resetViewSubmodules(true);
            if (window.ReaderToolbar) window.ReaderToolbar.close();
            d.readerImage.removeAttribute("src");
            d.readerImage.style.visibility = "hidden";

            currentManga = manga;
            pages = pagesData.pages;
            mode = (reqMode === "scroll" || reqMode === "double") ? reqMode : DEFAULT_MODE;
            pageIndex = Math.max(0, Math.min(reqPageIndex, pagesData.total_pages - 1));
            spreadIndex = window.ReaderDouble
                ? window.ReaderDouble.findSpreadIndexForPage(pageIndex, pagesData.total_pages, _prefs().doubleFirstSingle)
                : 0;

            d.readerTitle.textContent = manga.name;
            d.reader.style.display = "flex";
            deps.openOverlay(d.reader);
            applyMode();
        } catch (_err) {
            if (seq !== openSeq) return;
            _toast(_tt("toast.cannot_load_pages", null, "❌ 無法載入漫畫頁面"), "error");
        }
    }

    /** 關閉或重開時先停掉所有進行中的動畫、手勢、工具列與載入覆蓋層 */
    function _haltActiveEffects() {
        if (window.NextEpisode) window.NextEpisode.hideReaderBanner();
        if (window.ReaderPreloader) window.ReaderPreloader.cancelPageLoad();
        if (window.ReaderSingle) window.ReaderSingle.cancelTransition(false);
        if (window.ReaderDouble) window.ReaderDouble.cancelFlip();
        if (window.ReaderWheel) window.ReaderWheel.reset();
        if (window.ReaderToolbar) window.ReaderToolbar.close();
        if (window.ReaderInteraction) window.ReaderInteraction.cancelResizeRaf();
        if (window.Loading) window.Loading.hideReader(true);
    }

    function close(options) {
        var d = _ensureDom();
        if (!d || !d.reader || !deps) return;

        var skipReturnPreview = Boolean(options && options.skipReturnPreview);
        var seq = ++openSeq;
        var returnManga = skipReturnPreview ? null : sourceManga;
        _haltActiveEffects();

        var exitMs = window.Motion ? window.Motion.EXIT_READER_MS : 0;
        deps.closeOverlay(d.reader, function () {
            // 若在退場期間已重新開啟新漫畫，略過舊關閉清理，避免覆寫新狀態
            if (seq !== openSeq) return;
            d.reader.style.display = "none";
            if (window.ReaderScroll) window.ReaderScroll.cleanup(d.readerViewport, d.readerStrip);
            _resetViewSubmodules(true);

            if (d.readerSpread) d.readerSpread.style.display = "none";
            if (d.readerSpreadBadge) d.readerSpreadBadge.style.display = "none";
            if (d.readerPageInput) d.readerPageInput.style.display = "";

            // 移除 src 屬性而非設空字串，避免觸發瀏覽器破圖請求
            d.readerImage.onload = null;
            d.readerImage.onerror = null;
            d.readerImage.removeAttribute("src");
            d.readerImage.style.visibility = "";
            d.readerImage.style.display = "";
            d.readerImage.classList.remove("zoomed", "dragging", "no-transition");
            if (window.Loading) window.Loading.hideReader(true);
            if (d.readerPrevZone) d.readerPrevZone.style.pointerEvents = "";
            if (d.readerNextZone) d.readerNextZone.style.pointerEvents = "";

            currentManga = null;
            sourceManga = null;
            pages = [];
            pageIndex = 0;
            spreadIndex = 0;
            if (window.ReaderInteraction) {
                window.ReaderInteraction.resetState();
                window.ReaderInteraction.syncZoomUI();
            }
            if (d.readerScrollIndicator) d.readerScrollIndicator.style.display = "none";

            if (returnManga && typeof deps.openMangaPreview === "function") deps.openMangaPreview(returnManga);
        }, exitMs);
    }

    function navigate(direction) {
        if (!window.ReaderPages) return;
        var res = window.ReaderPages.resolveNavigation(_navSnap(), direction);
        if (!res) return;
        if (res.type === "spread") _loadSpread(res.index, { animate: true, navDelta: direction });
        else _loadPage(res.index, { animate: true, navDelta: direction });
    }

    function navigateBySide(side) {
        if (mode === "double" && window.ReaderDouble) {
            navigate(window.ReaderDouble.getDirectionalStep(side, _prefs().doubleDirection));
            return;
        }
        navigate(side === "left" ? -1 : 1);
    }

    function goToEdge(target) {
        if (!window.ReaderPages) return;
        var res = window.ReaderPages.resolveEdge(_navSnap(), target);
        if (!res) return;
        if (res.type === "spread") _loadSpread(res.index, { animate: false });
        else _loadPage(res.index);
    }

    function commitPageInput() {
        var d = _ensureDom();
        if (!d || !d.readerPageInput || !window.ReaderPages) return;
        var res = window.ReaderPages.resolvePageJump(d.readerPageInput.value, _navSnap());
        if (!res.valid) {
            d.readerPageInput.value = pageIndex + 1;
            window.ReaderPages.exitSpreadJumpEdit(d, mode, pageIndex);
            return;
        }
        if (res.type === "spread") {
            window.ReaderPages.exitSpreadJumpEdit(d, mode, pageIndex);
            if (res.changed) _loadSpread(res.index, { animate: false });
            return;
        }
        if (res.changed) _loadPage(res.index);
        else d.readerPageInput.value = pageIndex + 1;
    }

    function applyMode() {
        var d = _ensureDom();
        if (!d) return;

        _syncSettingsUI();
        if (window.ReaderWheel) window.ReaderWheel.reset();

        if (mode === "scroll") {
            if (window.ReaderPreloader) window.ReaderPreloader.cancelPageLoad();
            _resetViewSubmodules(false);
            if (window.Loading) window.Loading.hideReader(true);

            d.readerViewport.classList.add("scroll-mode");
            d.readerImage.style.display = "none";
            d.readerImage.classList.remove("zoomed", "dragging", "no-transition");
            if (d.readerSpread) d.readerSpread.style.display = "none";
            if (d.readerSpreadBadge) d.readerSpreadBadge.style.display = "none";
            d.readerStrip.style.display = "";
            _setNavControlsDisplay(d, "none");
            d.readerScrollIndicator.style.display = "";

            if (window.ReaderInteraction) window.ReaderInteraction.resetState();
            if (window.ReaderZoom) window.ReaderZoom.resetScrollStyles(d.readerStrip);
            if (window.ReaderInteraction) window.ReaderInteraction.syncZoomUI();

            _buildScrollStrip();
            d.readerViewport.scrollTop = 0;
            return;
        }

        // 切離長條模式前釋放 Observer 與佔位計時器（J3）
        if (window.ReaderScroll) window.ReaderScroll.cleanup(d.readerViewport, d.readerStrip);
        _setNavControlsDisplay(d, "");
        d.readerScrollIndicator.style.display = "none";

        if (window.ReaderInteraction) window.ReaderInteraction.resetState();
        d.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        d.readerImage.style.transform = "";

        if (mode === "double") {
            if (window.ReaderSingle) window.ReaderSingle.reset();
            d.readerImage.style.display = "none";
            if (d.readerSpread) d.readerSpread.style.display = "";
            if (window.ReaderDouble) {
                window.ReaderDouble.reset();
                spreadIndex = window.ReaderDouble.findSpreadIndexForPage(pageIndex, pages.length, _prefs().doubleFirstSingle);
            }
            if (window.ReaderInteraction) window.ReaderInteraction.syncZoomUI();
            _loadSpread(spreadIndex, { animate: false });
            return;
        }

        if (window.ReaderDouble) window.ReaderDouble.reset();
        if (d.readerSpread) d.readerSpread.style.display = "none";
        if (d.readerSpreadBadge) d.readerSpreadBadge.style.display = "none";
        d.readerPageInput.style.display = "";
        d.readerImage.style.display = "";
        if (!d.readerImage.getAttribute("src")) d.readerImage.style.visibility = "hidden";
        if (window.ReaderInteraction) window.ReaderInteraction.syncZoomUI();
        _loadPage(pageIndex);
    }

    function setMode(nextMode) {
        if (!currentManga) return;
        if (nextMode !== "page" && nextMode !== "double" && nextMode !== "scroll") return;
        if (nextMode === mode) return;

        var d = _ensureDom();
        if (mode === "scroll" && window.ReaderScroll && d) {
            pageIndex = window.ReaderScroll.getCurrentPageIndex(d.readerViewport);
        }

        mode = nextMode;
        applyMode();

        var modeName = nextMode === "scroll"
            ? _tt("reader.scroll_mode", null, "長條式")
            : nextMode === "double"
                ? _tt("reader.double_mode", null, "雙頁")
                : _tt("reader.page_mode", null, "單頁");
        _toast("\u{1F4D6} " + _tt("toast.mode_changed", { mode: modeName }, "已切換為" + modeName + "閱讀"), "info");
    }

    function _reloadForQualityChange() {
        if (!isOpen() || !currentManga || pages.length === 0) return;
        var d = _ensureDom();
        if (!d) return;

        if (mode === "scroll" && window.ReaderScroll) {
            window.ReaderScroll.reloadWithState({
                viewport: d.readerViewport, strip: d.readerStrip,
                mangaId: currentManga.id, pages: pages,
                buildPageUrl: _buildPageUrl, onBuilt: _updateScrollIndicator,
                prevZoom: window.ReaderInteraction ? window.ReaderInteraction.getZoom() : 1.0,
                onRestoreZoom: function (prevZoom) {
                    if (!window.ReaderInteraction) return;
                    if (Math.abs(prevZoom - 1.0) > ZOOM_DIFF_EPSILON) window.ReaderInteraction.setZoom(prevZoom);
                    else window.ReaderInteraction.syncZoomUI();
                },
            });
        } else if (mode === "double") {
            _loadSpread(spreadIndex, { animate: false });
        } else {
            _loadPage(pageIndex);
        }
    }

    // ==================================================================
    // 初始化與對外門面
    // ==================================================================

    function init(dependencies) {
        deps = dependencies || null;
        var d = _ensureDom();

        if (window.ReaderPrefs) {
            window.ReaderPrefs.init({
                apiCall: deps ? deps.apiCall : null,
                showToast: deps ? deps.showToast : null,
                tt: _tt,
                getViewSnapshot: _viewSnap,
                onQualityChanged: _reloadForQualityChange,
                onFirstPageChanged: function (isSingle) {
                    if (isOpen() && mode === "double" && window.ReaderDouble) {
                        _loadSpread(
                            window.ReaderDouble.findSpreadIndexForPage(pageIndex, pages.length, isSingle),
                            { animate: false }
                        );
                    }
                },
                onDirectionChanged: function () {
                    if (isOpen() && mode === "double") _loadSpread(spreadIndex, { animate: false });
                },
            });
        }

        if (window.ReaderInteraction) {
            window.ReaderInteraction.init({
                dom: d, isOpen: isOpen, getMode: function () { return mode; },
                navigate: navigate, navigateBySide: navigateBySide,
                onScrollUpdate: _updateScrollIndicator, syncToolbar: _syncToolbar,
            });
        }

        if (window.ReaderControls) {
            window.ReaderControls.init({
                dom: d, isOpen: isOpen, getMode: function () { return mode; },
                getPageIndex: function () { return pageIndex; },
                navigate: navigate, navigateBySide: navigateBySide,
                goToEdge: goToEdge, close: close, setMode: setMode, tt: _tt,
                enterSpreadJumpEdit: function () {
                    if (window.ReaderPages) window.ReaderPages.enterSpreadJumpEdit(d, mode, pageIndex);
                },
                exitSpreadJumpEdit: function () {
                    if (window.ReaderPages) window.ReaderPages.exitSpreadJumpEdit(d, mode, pageIndex);
                },
                commitPageInput: commitPageInput,
            });
        }
    }

    function refreshLocale() {
        _syncSettingsUI();
        if (!isOpen()) return;
        if (mode === "scroll") _updateScrollIndicator();
        else _updateUI();
    }

    window.Reader = {
        init: init, isOpen: isOpen, open: open, close: close, setMode: setMode,
        syncSettingsUI: _syncSettingsUI, refreshLocale: refreshLocale,
        applySettings: function (s) { if (window.ReaderPrefs) window.ReaderPrefs.applyFromSettings(s); },
        resetSettings: function (d) { if (window.ReaderPrefs) window.ReaderPrefs.resetFromDefaults(d); },
        getSettingsPayload: function () { return window.ReaderPrefs ? window.ReaderPrefs.toSettingsPayload() : {}; },
        handleKeydown: function (e, isInput) { return window.ReaderControls ? window.ReaderControls.handleKeydown(e, isInput) : false; },
        handleContextMenu: function (e) { return window.ReaderControls ? window.ReaderControls.handleContextMenu(e) : false; },
    };
})();
