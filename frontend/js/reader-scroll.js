/**
 * SC-Viewer 閱讀器長條模式模組
 * ===========================
 * 負責長條式閱讀（Scroll Mode）的內容建置、IntersectionObserver 延遲載入、
 * 精準頁碼追蹤、捲動進度更新、底部下一話通知與縮放對接。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.ReaderScroll（符合 G1 / J1 / J3 / J5）
 * - stripObserver 封裝於模組內部，重建與關閉閱讀器時統一釋放（符合 J3）
 */

(function () {
    "use strict";

    // ==================================================================
    // 命名常數（J5）
    // ==================================================================

    /** 長條模式捲到底部的容差（px，供末頁頁碼判定與下一話推薦橫幅觸發使用） */
    var SCROLL_END_TOLERANCE_PX = 30;

    /** 開篇立即載入的預設頁數（ReaderPreloader 未載入時的降級常數） */
    var DEFAULT_EAGER_COUNT = 6;

    /** IntersectionObserver 預設垂直預載邊界 */
    var DEFAULT_ROOT_MARGIN = "2800px 0px";

    /** 捲動壓線判定容差（px） */
    var SCROLL_LINE_TOLERANCE_PX = 1;

    // ==================================================================
    // 內部資源（J3：重建前與關閉時必須釋放）
    // ==================================================================

    var stripObserver = null;

    /** 斷開並釋放長條模式 IntersectionObserver */
    function disconnectObserver() {
        if (stripObserver) {
            stripObserver.disconnect();
            stripObserver = null;
        }
    }

    /**
     * 清理長條模式的所有 DOM、Observer、佔位計時器與縮放樣式
     * @param {HTMLElement|null} viewport
     * @param {HTMLElement|null} strip
     */
    function cleanup(viewport, strip) {
        disconnectObserver();
        if (typeof window !== "undefined" && window.ReaderPreloader) {
            window.ReaderPreloader.clearStripTimers();
        }
        if (strip) {
            if (typeof window !== "undefined" && window.ReaderZoom) {
                window.ReaderZoom.resetScrollStyles(strip);
            }
            strip.innerHTML = "";
            strip.style.display = "none";
        }
        if (viewport) {
            viewport.classList.remove("scroll-mode");
        }
    }

    /**
     * 建構長條模式的圖片清單並啟動延遲載入
     * @param {object} opts
     * @param {HTMLElement} opts.viewport
     * @param {HTMLElement} opts.strip
     * @param {string} opts.mangaId
     * @param {Array<{index: number, filename: string}>} opts.pages
     * @param {function(string, number): string} opts.buildPageUrl
     * @param {function(): void} [opts.onBuilt] - 建構完成回呼（通常用於初始化進度文字）
     */
    function buildStrip(opts) {
        if (!opts || !opts.strip || !opts.viewport) return;
        var strip = opts.strip;
        var viewport = opts.viewport;
        var pages = Array.isArray(opts.pages) ? opts.pages : [];

        // 重建前先斷開舊 Observer 並清除佔位計時器（J3）
        disconnectObserver();
        if (window.ReaderPreloader) {
            window.ReaderPreloader.clearStripTimers();
        }

        strip.innerHTML = "";
        if (window.ReaderZoom) {
            window.ReaderZoom.resetScrollStyles(strip);
        } else {
            strip.style.alignItems = "center";
        }

        if (pages.length === 0) return;

        var total = pages.length;
        var pageWrappers = [];

        // 建立每頁容器（wrapper 提供預設 aspect-ratio 佔位高度，確保 Observer 可偵測）
        pages.forEach(function (page, i) {
            var wrapper = document.createElement("div");
            wrapper.className = "reader-strip-wrapper";
            wrapper.setAttribute("data-page-index", i);

            // 佔位圖示（預設透明，載入超過門檻才平滑淡入，避免快速載入閃爍）
            var placeholder = document.createElement("div");
            placeholder.className = "reader-strip-placeholder";
            placeholder.innerHTML = '<img src="/icon/book-open.svg" class="icon-hero" alt="">';

            // 實際圖片元素 — 初始隱藏，載入就緒後再顯示
            var img = document.createElement("img");
            img.className = "reader-strip-img";
            img.alt = (i + 1) + " / " + total + " — " + page.filename;
            img.setAttribute("data-src", opts.buildPageUrl(opts.mangaId, i));
            img.style.display = "none";

            img.onload = function () {
                if (window.ReaderPreloader) window.ReaderPreloader.finishStripWrapper(wrapper);
                placeholder.style.display = "none";
                img.style.display = "block";
                // 圖片載入後切換為自然高度；寬度由 #reader-strip 的 --scroll-zoom-width 控制
                wrapper.classList.add("loaded");
            };
            img.onerror = function () {
                if (window.ReaderPreloader) window.ReaderPreloader.finishStripWrapper(wrapper);
                wrapper.classList.add("is-error");
                placeholder.innerHTML = '<img src="/icon/circle-x.svg" class="icon-hero" alt="">';
            };

            wrapper.appendChild(placeholder);
            wrapper.appendChild(img);
            strip.appendChild(wrapper);
            pageWrappers.push(wrapper);
        });

        var triggerLoad = function (wrapper) {
            if (window.ReaderPreloader) {
                window.ReaderPreloader.triggerStripWrapper(wrapper);
                return;
            }
            var img = wrapper.querySelector("img[data-src]");
            if (!img) return;
            var src = img.getAttribute("data-src");
            if (!src) return;
            img.src = src;
            img.removeAttribute("data-src");
        };

        // 前 N 頁立即載入，確保開篇捲動零等待
        var eagerLimit = window.ReaderPreloader
            ? window.ReaderPreloader.STRIP_EAGER_COUNT
            : DEFAULT_EAGER_COUNT;
        var eagerCount = Math.min(eagerLimit, pageWrappers.length);
        for (var i = 0; i < eagerCount; i += 1) {
            triggerLoad(pageWrappers[i]);
        }

        // IntersectionObserver 延遲載入剩餘頁面（大邊界提前數頁預載）
        var rootMargin = window.ReaderPreloader
            ? window.ReaderPreloader.computeStripRootMargin(viewport)
            : DEFAULT_ROOT_MARGIN;
        var observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;
                var wrapper = entry.target;
                triggerLoad(wrapper);
                observer.unobserve(wrapper);
            });
        }, {
            root: viewport,
            rootMargin: rootMargin,
            threshold: 0.01,
        });
        stripObserver = observer;

        for (var j = eagerCount; j < pageWrappers.length; j += 1) {
            observer.observe(pageWrappers[j]);
        }

        if (typeof opts.onBuilt === "function") {
            opts.onBuilt();
        }
    }

    /**
     * 計算長條模式目前展示的頁碼索引（0-based，依 wrapper 實際位置精準計算）
     * @param {HTMLElement|null} viewport
     * @returns {number}
     */
    function getCurrentPageIndex(viewport) {
        if (!viewport) return 0;
        var wrappers = viewport.querySelectorAll(".reader-strip-wrapper[data-page-index]");
        if (wrappers.length === 0) return 0;

        // 捲到底部容差內時直接視為最後一頁（避免末頁矮於視窗時頁碼停在倒數第二頁）
        var maxScrollTop = viewport.scrollHeight - viewport.clientHeight;
        if (maxScrollTop > 0 && viewport.scrollTop >= maxScrollTop - SCROLL_END_TOLERANCE_PX) {
            return wrappers.length - 1;
        }

        var scrollTop = viewport.scrollTop + SCROLL_LINE_TOLERANCE_PX;
        var idx = 0;
        for (var i = 0; i < wrappers.length; i += 1) {
            if (wrappers[i].offsetTop <= scrollTop) {
                idx = i;
            } else {
                break;
            }
        }
        return idx;
    }

    /**
     * 通知下一話推薦橫幅：長條模式捲到底部時視為最後一頁，否則隱藏
     * @param {object|null} manga
     * @param {number} totalPages
     * @param {boolean} atEnd
     */
    function notifyReachedEnd(manga, totalPages, atEnd) {
        if (typeof window === "undefined" || !window.NextEpisode || !manga) return;
        window.NextEpisode.onReaderPageChange(
            manga,
            atEnd ? totalPages - 1 : 0,
            totalPages
        );
    }

    /**
     * 更新長條模式的捲動進度指示器、檔名與前瞻預載
     * @param {object} opts
     * @param {HTMLElement} opts.viewport
     * @param {HTMLElement} opts.strip
     * @param {HTMLElement} opts.indicatorEl
     * @param {HTMLElement} opts.pageInfoEl
     * @param {object|null} opts.manga
     * @param {Array<{filename: string}>} opts.pages
     * @param {function} opts.tt
     */
    function updateIndicator(opts) {
        if (!opts || !opts.viewport) return;
        var vp = opts.viewport;
        var pages = Array.isArray(opts.pages) ? opts.pages : [];
        var tt = typeof opts.tt === "function"
            ? opts.tt
            : function (_k, _p, fb) { return fb || ""; };

        var scrollTop = vp.scrollTop;
        var scrollHeight = vp.scrollHeight - vp.clientHeight;

        if (scrollHeight <= 0) {
            if (opts.indicatorEl) {
                opts.indicatorEl.textContent = tt(
                    "reader.page_counter_simple",
                    { current: 1, total: 1 },
                    "1 / 1"
                );
            }
            var firstPage = pages[0];
            if (firstPage && opts.pageInfoEl) {
                opts.pageInfoEl.textContent = firstPage.filename;
            }
            notifyReachedEnd(opts.manga, pages.length, true);
            return;
        }

        var total = pages.length;
        var currentIdx = getCurrentPageIndex(vp);
        var currentPage = currentIdx + 1;

        // 主動前瞻預載目前頁碼前後數頁（不受單頁極高或快捲影響）
        if (typeof window !== "undefined" && window.ReaderPreloader && opts.strip) {
            window.ReaderPreloader.preloadStripAround(opts.strip.children, currentIdx);
        }

        if (opts.indicatorEl) {
            opts.indicatorEl.textContent = tt(
                "reader.page_counter",
                { current: currentPage, total: total },
                currentPage + " / " + total + " 頁"
            );
        }

        var page = pages[currentIdx];
        if (page && opts.pageInfoEl) {
            opts.pageInfoEl.textContent = page.filename;
        }

        notifyReachedEnd(opts.manga, total, scrollTop >= scrollHeight - SCROLL_END_TOLERANCE_PX);
    }

    /**
     * 在長條模式套用縮放（委派至 ReaderZoom 的 CSS 變數寬度與錨點補償）
     * @param {HTMLElement} viewport
     * @param {HTMLElement} strip
     * @param {number} currentZoom
     * @param {number} newZoom
     * @param {number} [anchorX]
     * @param {number} [anchorY]
     * @returns {number} 實際套用後的縮放倍率
     */
    function applyZoom(viewport, strip, currentZoom, newZoom, anchorX, anchorY) {
        if (typeof window !== "undefined" && window.ReaderZoom) {
            return window.ReaderZoom.applyScrollZoom(
                viewport,
                strip,
                currentZoom,
                newZoom,
                anchorX,
                anchorY
            );
        }
        return newZoom;
    }

    /**
     * 畫質切換後重建長條並保留目前頁碼與縮放狀態
     * @param {object} opts
     */
    function reloadWithState(opts) {
        if (!opts || !opts.viewport || !opts.strip) return;
        var currentIdx = getCurrentPageIndex(opts.viewport);
        var prevZoom = typeof opts.prevZoom === "number" ? opts.prevZoom : 1.0;
        buildStrip(opts);
        if (typeof opts.onRestoreZoom === "function") {
            opts.onRestoreZoom(prevZoom);
        }
        var targetWrapper = opts.strip.querySelector('[data-page-index="' + currentIdx + '"]');
        if (targetWrapper) {
            targetWrapper.scrollIntoView({ behavior: "instant", block: "start" });
        }
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    var api = {
        SCROLL_END_TOLERANCE_PX: SCROLL_END_TOLERANCE_PX,
        buildStrip: buildStrip,
        reloadWithState: reloadWithState,
        cleanup: cleanup,
        disconnectObserver: disconnectObserver,
        getCurrentPageIndex: getCurrentPageIndex,
        updateIndicator: updateIndicator,
        notifyReachedEnd: notifyReachedEnd,
        applyZoom: applyZoom,
    };

    if (typeof window !== "undefined") {
        window.ReaderScroll = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
