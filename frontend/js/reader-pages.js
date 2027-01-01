/**
 * SC-Viewer 閱讀器頁面呈現模組
 * ===========================
 * 負責單頁翻頁模式與雙頁跨頁模式的圖片載入、翻頁動畫協調、
 * 底部頁碼與按鈕狀態同步、左右懸浮導覽提示更新、雙頁頁碼膠囊輸入切換
 * 以及下一話推薦橫幅通知。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.ReaderPages（符合 G1 / J1 / J2 / J7）
 */

(function () {
    "use strict";

    /**
     * 載入單頁翻頁模式的指定頁面（支援微景深呼吸切換動畫與離屏解碼預載）
     * @param {object} ctx
     * @param {object} ctx.dom - 閱讀器 DOM 快取
     * @param {object} ctx.manga - 目前漫畫物件
     * @param {Array<object>} ctx.pages - 頁面清單
     * @param {number} ctx.index - 目標頁面索引（0-based）
     * @param {object} ctx.prefs - 閱讀器偏好快照
     * @param {boolean} [ctx.animate=false]
     * @param {number} [ctx.navDelta=0]
     * @param {function(string, number): string} ctx.buildPageUrl
     * @param {function} ctx.tt
     * @param {function} ctx.showToast
     * @param {function(): void} ctx.onBeforeLoad - 重設縮放狀態與同步 UI 之回呼
     */
    function loadPage(ctx) {
        if (!ctx || !ctx.dom || !ctx.dom.readerImage || !ctx.manga) return;
        var pages = ctx.pages || [];
        var total = pages.length;
        var index = ctx.index;
        if (total === 0 || index < 0 || index >= total) return;

        var d = ctx.dom;
        var animate = Boolean(ctx.animate);
        var navDelta = ctx.navDelta || 0;
        var prefs = ctx.prefs || {};
        var tt = ctx.tt;

        // 若前段微景深動畫仍在播放，先立即提交靜態圖再記錄作為本次退場舊圖
        if (window.ReaderSingle && window.ReaderSingle.isTransitioning()) {
            window.ReaderSingle.cancelTransition(false);
        }
        var prevUrl = d.readerImage.style.visibility !== "hidden"
            ? d.readerImage.getAttribute("src")
            : null;

        var page = pages[index];
        var mangaId = ctx.manga.id;
        var buildUrl = function (idx) { return ctx.buildPageUrl(mangaId, idx); };
        var url = buildUrl(index);
        var altText = tt(
            "reader.page_alt",
            { page: index + 1, file: page.filename },
            "第 " + (index + 1) + " 頁 - " + page.filename
        );

        // 重設縮放與平移狀態（transform 延至新圖就緒時套用，避免舊圖先跳回 100%）
        if (typeof ctx.onBeforeLoad === "function") {
            ctx.onBeforeLoad();
        }
        if (window.Loading) window.Loading.showReader();

        if (window.ReaderPreloader) {
            window.ReaderPreloader.loadPage(url, {
                onReady: function (loadedUrl) {
                    if (window.Loading) window.Loading.hideReader();
                    var commitStatic = function () {
                        d.readerImage.classList.remove("zoomed", "dragging", "no-transition");
                        if (window.ReaderInteraction) window.ReaderInteraction.applyTransform();
                        d.readerImage.alt = altText;
                        d.readerImage.src = loadedUrl;
                        d.readerImage.style.visibility = "";
                    };
                    if (animate && prefs.singlePageAnim && navDelta !== 0 && window.ReaderSingle) {
                        window.ReaderSingle.playTransition({
                            prevUrl: prevUrl,
                            nextUrl: loadedUrl,
                            navDelta: navDelta,
                            animEnabled: prefs.singlePageAnim,
                            onCommitStatic: commitStatic,
                        });
                    } else {
                        if (window.ReaderSingle) window.ReaderSingle.cancelTransition(true);
                        commitStatic();
                    }
                    window.ReaderPreloader.preloadAround(buildUrl, index, total);
                },
                onError: function () {
                    if (window.Loading) window.Loading.hideReader();
                    if (typeof ctx.showToast === "function") {
                        ctx.showToast(tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
                    }
                },
            });
            return;
        }

        // 降級路徑（ReaderPreloader 未載入時）
        if (window.ReaderSingle) window.ReaderSingle.cancelTransition(true);
        d.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        if (window.ReaderInteraction) window.ReaderInteraction.applyTransform();
        d.readerImage.onload = function () {
            if (window.Loading) window.Loading.hideReader();
            d.readerImage.style.visibility = "";
        };
        d.readerImage.onerror = function () {
            if (window.Loading) window.Loading.hideReader();
            if (typeof ctx.showToast === "function") {
                ctx.showToast(tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
            }
        };
        d.readerImage.alt = altText;
        d.readerImage.src = url;
    }

    /**
     * 載入雙頁模式的指定跨頁（委派至 ReaderDouble，支援 3D 翻頁動畫與預載）
     * @param {object} ctx
     * @returns {{ spreadIndex: number, pageIndex: number } | null} 實際載入後的索引
     */
    function loadSpread(ctx) {
        if (!ctx || !ctx.manga || !window.ReaderDouble) return null;
        var pages = ctx.pages || [];
        if (pages.length === 0) return null;

        var prefs = ctx.prefs || {};
        var spreads = window.ReaderDouble.buildSpreads(pages.length, prefs.doubleFirstSingle);
        if (spreads.length === 0) return null;

        var safeIdx = Math.max(0, Math.min(ctx.spreadIndex, spreads.length - 1));
        var spread = spreads[safeIdx];
        var nextPageIndex = spread.pages[0];

        if (typeof ctx.onResolved === "function") {
            ctx.onResolved(safeIdx, nextPageIndex);
        }

        var mangaId = ctx.manga.id;
        var tt = ctx.tt;

        window.ReaderDouble.renderSpread({
            pages: pages,
            spreadIndex: safeIdx,
            firstPageSingle: prefs.doubleFirstSingle,
            direction: prefs.doubleDirection,
            animate: Boolean(ctx.animate),
            navDelta: ctx.navDelta || 0,
            animEnabled: prefs.pageTurnAnim,
            buildPageUrl: function (idx) { return ctx.buildPageUrl(mangaId, idx); },
            buildAlt: function (idx, pg) {
                return tt(
                    "reader.page_alt",
                    { page: idx + 1, file: pg ? pg.filename : "" },
                    "第 " + (idx + 1) + " 頁 - " + (pg ? pg.filename : "")
                );
            },
            onBeforeLoad: function () {
                if (window.Loading) window.Loading.showReader();
            },
            onLoaded: function (info) {
                if (window.Loading) window.Loading.hideReader();
                if (info && info.failedUrls && info.failedUrls.length > 0 && typeof ctx.showToast === "function") {
                    ctx.showToast(tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
                }
            },
            onError: function () {
                if (window.Loading) window.Loading.hideReader();
                if (typeof ctx.showToast === "function") {
                    ctx.showToast(tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
                }
            },
        });

        return { spreadIndex: safeIdx, pageIndex: nextPageIndex };
    }

    /**
     * 更新單頁與雙頁模式的 UI 控制項（頁碼、膠囊、按鈕禁用、檔名、左右懸浮提示與下一話）
     * @param {object} ctx
     */
    function updateUI(ctx) {
        if (!ctx || !ctx.dom) return;
        var pages = ctx.pages || [];
        var total = pages.length;
        if (total === 0) return;

        var d = ctx.dom;
        var prefs = ctx.prefs || {};
        var tt = ctx.tt;

        if (ctx.mode === "double" && window.ReaderDouble) {
            var spreads = window.ReaderDouble.buildSpreads(total, prefs.doubleFirstSingle);
            var safeSpreadIdx = Math.max(0, Math.min(ctx.spreadIndex, spreads.length - 1));
            var spread = spreads[safeSpreadIdx];
            var firstIdx = spread.pages[0];
            var lastIdx = spread.pages[spread.pages.length - 1];
            var sep = tt("label.separator", null, " ｜ ");

            // 統一膠囊頁碼顯示（雙頁顯示「2–3」，單頁半邊顯示「1」，點擊後切換輸入框）
            d.readerPageInput.value = firstIdx + 1;
            d.readerPageTotal.textContent = total;
            if (d.readerSpreadBadge) {
                d.readerSpreadBadge.textContent = spread.pages.length >= 2
                    ? (firstIdx + 1) + "–" + (lastIdx + 1)
                    : String(firstIdx + 1);
                if (document.activeElement !== d.readerPageInput) {
                    d.readerSpreadBadge.style.display = "";
                    d.readerPageInput.style.display = "none";
                }
            }

            // 頂欄檔名資訊
            var firstPage = pages[firstIdx];
            var secondPage = spread.pages.length >= 2 ? pages[lastIdx] : null;
            if (firstPage && secondPage) {
                d.readerPageInfo.textContent = firstPage.filename + sep + secondPage.filename;
            } else if (firstPage) {
                d.readerPageInfo.textContent = firstPage.filename;
            }

            var atFirst = safeSpreadIdx <= 0;
            var atLast = safeSpreadIdx >= spreads.length - 1;
            var isRtl = prefs.doubleDirection !== "ltr";

            d.readerPageFirst.disabled = atFirst;
            d.readerPagePrev.disabled = atFirst;
            d.readerPageNext.disabled = atLast;
            d.readerPageLast.disabled = atLast;

            var leftDisabled = isRtl ? atLast : atFirst;
            var rightDisabled = isRtl ? atFirst : atLast;
            d.readerPrevBtn.style.display = leftDisabled ? "none" : "";
            d.readerNextBtn.style.display = rightDisabled ? "none" : "";

            var leftTitle = isRtl
                ? tt("reader.nav_next_left", null, "下一頁 (←)")
                : tt("reader.nav_prev_left", null, "上一頁 (←)");
            var rightTitle = isRtl
                ? tt("reader.nav_prev_right", null, "上一頁 (→)")
                : tt("reader.nav_next_right", null, "下一頁 (→)");
            d.readerPrevBtn.title = leftTitle;
            d.readerPrevZone.title = leftTitle;
            d.readerNextBtn.title = rightTitle;
            d.readerNextZone.title = rightTitle;

            if (window.ReaderInteraction) window.ReaderInteraction.syncZoomUI();
            if (window.NextEpisode) window.NextEpisode.onReaderPageChange(ctx.manga, lastIdx, total);
            return;
        }

        // --- 單頁翻頁模式 ---
        var current = ctx.pageIndex;
        var page = pages[current];

        d.readerPageInput.value = current + 1;
        d.readerPageTotal.textContent = total;
        if (d.readerSpreadBadge) {
            d.readerSpreadBadge.style.display = "none";
        }
        d.readerPageInput.style.display = "";

        if (page) {
            d.readerPageInfo.textContent = page.filename;
        }

        d.readerPageFirst.disabled = current <= 0;
        d.readerPagePrev.disabled = current <= 0;
        d.readerPageNext.disabled = current >= total - 1;
        d.readerPageLast.disabled = current >= total - 1;

        d.readerPrevBtn.style.display = current <= 0 ? "none" : "";
        d.readerNextBtn.style.display = current >= total - 1 ? "none" : "";

        var prevTitle = tt("reader.nav_prev_left", null, "上一頁 (←)");
        var nextTitle = tt("reader.nav_next_right", null, "下一頁 (→)");
        d.readerPrevBtn.title = prevTitle;
        d.readerPrevZone.title = prevTitle;
        d.readerNextBtn.title = nextTitle;
        d.readerNextZone.title = nextTitle;

        if (window.ReaderInteraction) window.ReaderInteraction.syncZoomUI();
        if (window.NextEpisode) window.NextEpisode.onReaderPageChange(ctx.manga, current, total);
    }

    /** 雙頁模式點擊頁碼膠囊：展開輸入框供輸入跳轉頁碼 */
    function enterSpreadJumpEdit(d, mode, pageIndex) {
        if (mode !== "double" || !d || !d.readerSpreadBadge || !d.readerPageInput) return;
        d.readerSpreadBadge.style.display = "none";
        d.readerPageInput.style.display = "";
        d.readerPageInput.value = pageIndex + 1;
        d.readerPageInput.focus();
        d.readerPageInput.select();
    }

    /** 雙頁模式結束頁碼輸入並還原顯示統一跨頁膠囊 */
    function exitSpreadJumpEdit(d, mode, pageIndex) {
        if (mode !== "double" || !d || !d.readerSpreadBadge || !d.readerPageInput) return;
        d.readerPageInput.value = pageIndex + 1;
        d.readerPageInput.style.display = "none";
        d.readerSpreadBadge.style.display = "";
    }

    /**
     * 計算單頁／雙頁邏輯翻頁後的目標頁或跨頁索引（純函式，支援單元測試）
     * @param {{ mode: string, pageIndex: number, spreadIndex: number, totalPages: number, firstPageSingle: boolean }} snap
     * @param {number} direction - -1 或 +1
     * @returns {{ type: "page"|"spread", index: number } | null}
     */
    function resolveNavigation(snap, direction) {
        if (!snap || snap.totalPages <= 0) return null;
        if (snap.mode === "double" && typeof window !== "undefined" && window.ReaderDouble) {
            var spreads = window.ReaderDouble.buildSpreads(snap.totalPages, snap.firstPageSingle);
            var nextSpread = snap.spreadIndex + direction;
            return (nextSpread >= 0 && nextSpread < spreads.length)
                ? { type: "spread", index: nextSpread }
                : null;
        }
        var nextPage = snap.pageIndex + direction;
        return (nextPage >= 0 && nextPage < snap.totalPages)
            ? { type: "page", index: nextPage }
            : null;
    }

    /**
     * 計算跳至首頁／末頁的目標索引
     * @param {{ mode: string, pageIndex: number, spreadIndex: number, totalPages: number, firstPageSingle: boolean }} snap
     * @param {"first"|"last"} target
     * @returns {{ type: "page"|"spread", index: number } | null}
     */
    function resolveEdge(snap, target) {
        if (!snap || snap.totalPages <= 0) return null;
        if (snap.mode === "double" && typeof window !== "undefined" && window.ReaderDouble) {
            var spreads = window.ReaderDouble.buildSpreads(snap.totalPages, snap.firstPageSingle);
            if (spreads.length === 0) return null;
            var idx = target === "last" ? spreads.length - 1 : 0;
            return idx !== snap.spreadIndex ? { type: "spread", index: idx } : null;
        }
        return { type: "page", index: target === "last" ? snap.totalPages - 1 : 0 };
    }

    /**
     * 解析使用者於頁碼輸入框輸入的頁碼並換算目標索引
     * @param {string|number} rawValue
     * @param {{ mode: string, pageIndex: number, spreadIndex: number, totalPages: number, firstPageSingle: boolean }} snap
     * @returns {{ valid: boolean, type?: "page"|"spread", index?: number, changed?: boolean }}
     */
    function resolvePageJump(rawValue, snap) {
        var val = parseInt(rawValue, 10);
        if (Number.isNaN(val) || !snap || snap.totalPages <= 0) {
            return { valid: false };
        }
        var clampedIdx = Math.max(0, Math.min(val - 1, snap.totalPages - 1));
        if (snap.mode === "double" && typeof window !== "undefined" && window.ReaderDouble) {
            var targetSpread = window.ReaderDouble.findSpreadIndexForPage(
                clampedIdx,
                snap.totalPages,
                snap.firstPageSingle
            );
            return {
                valid: true,
                type: "spread",
                index: targetSpread,
                changed: targetSpread !== snap.spreadIndex,
            };
        }
        return {
            valid: true,
            type: "page",
            index: clampedIdx,
            changed: clampedIdx !== snap.pageIndex,
        };
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    var api = {
        loadPage: loadPage,
        loadSpread: loadSpread,
        updateUI: updateUI,
        enterSpreadJumpEdit: enterSpreadJumpEdit,
        exitSpreadJumpEdit: exitSpreadJumpEdit,
        resolveNavigation: resolveNavigation,
        resolveEdge: resolveEdge,
        resolvePageJump: resolvePageJump,
    };

    if (typeof window !== "undefined") {
        window.ReaderPages = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
