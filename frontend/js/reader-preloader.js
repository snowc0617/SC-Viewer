/**
 * SC-Viewer 閱讀器預載與無閃爍切換模組（v0.7.25）
 * =================================================
 * 解決閱讀器在翻頁式與長條式閱讀中，每次翻動都短暫閃出載入中／佔位畫面的問題：
 *
 * 1. 翻頁模式（Page Mode）：
 *    - 離屏 Image + decode() 預先解碼，完成後再原子切換 DOM <img>，避免切換空窗與閃黑
 *    - 以請求序號（pageLoadSeq）隔離快速連續翻頁，舊請求不會覆寫新頁面
 *    - 當前頁載入完成後自動預載相鄰頁面（+1、+2、-1、+3）並以有界 LRU 緩存參考
 *
 * 2. 長條模式（Scroll Mode）：
 *    - 提供動態預載視窗距離（至少 2800px 或 3 倍視窗高度）與捲動位置前瞻預載（前 6 頁／後 1 頁）
 *    - 單頁佔位圖示延遲顯示（220ms 門檻），快速載入的頁面直接平滑呈現不閃佔位圖
 *    - 集中追蹤並於重建／關閉閱讀器時統一釋放所有計時器（符合 J3 生命週期規範）
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - IIFE 封裝，僅暴露 window.ReaderPreloader（符合 G1 / J1 規範）
 */

(function () {
    "use strict";

    // ==================================================================
    // 常數定義（J5）
    // ==================================================================

    /** 翻頁模式相鄰預載偏移順序（優先向後預載，再兼顧回翻） */
    var PAGE_PRELOAD_OFFSETS = [1, 2, -1, 3];

    /** 翻頁／雙頁模式 LRU 圖片參考上限（避免瀏覽器過早回收剛解碼的相鄰頁，同時控管記憶體） */
    var PRELOAD_CACHE_MAX = 16;

    /** 長條模式初始立即載入頁數 */
    var STRIP_EAGER_COUNT = 6;

    /** 長條模式捲動前瞻預載頁數（往下預載） */
    var STRIP_LOOKAHEAD_AHEAD = 6;

    /** 長條模式捲動回看預載頁數（往上預載） */
    var STRIP_LOOKAHEAD_BEHIND = 1;

    /** 長條模式 IntersectionObserver 預載最小邊界（px） */
    var STRIP_PRELOAD_MARGIN_MIN_PX = 2800;

    /** 長條模式 IntersectionObserver 預載視窗倍數 */
    var STRIP_PRELOAD_VIEWPORT_MULT = 3;

    /** 長條模式單頁佔位圖示延遲顯示門檻（毫秒） */
    var STRIP_PLACEHOLDER_DELAY_MS = 220;

    // ==================================================================
    // 內部狀態
    // ==================================================================

    /** 翻頁模式載入序號（防快速連續翻頁競態） */
    var pageLoadSeq = 0;

    /** 翻頁模式 LRU 圖片快取（url → { img: HTMLImageElement, status: "loading"|"ready" }） */
    var preloadCache = new Map();

    /** 長條模式尚未觸發的佔位延遲計時器集合（便於重建／關閉時全數清理） */
    var stripPlaceholderTimers = new Set();

    // ==================================================================
    // 翻頁模式輔助（Page Mode）
    // ==================================================================

    /**
     * 寫入或刷新 LRU 快取，超過上限時淘汰最舊項目
     * @param {string} url
     * @param {{ img: HTMLImageElement, status: string }} entry
     */
    function _cacheSet(url, entry) {
        if (preloadCache.has(url)) {
            preloadCache.delete(url);
        }
        preloadCache.set(url, entry);
        while (preloadCache.size > PRELOAD_CACHE_MAX) {
            var oldestKey = preloadCache.keys().next().value;
            preloadCache.delete(oldestKey);
        }
    }

    /**
     * 確保快取條目的圖片已完成點陣圖解碼（共用同一 Promise，避免重複呼叫 decode）
     * @param {string} url
     * @param {{ img: HTMLImageElement, status: string, decoded: boolean, decodePromise: Promise<void>|null }} entry
     * @returns {Promise<void>}
     */
    function _decodeEntry(url, entry) {
        if (!entry || entry.decoded) {
            return Promise.resolve();
        }
        if (entry.decodePromise) {
            return entry.decodePromise;
        }
        var finish = function () {
            entry.decoded = true;
            entry.decodePromise = null;
            if (preloadCache.get(url) === entry) {
                entry.status = "ready";
            }
        };
        if (typeof entry.img.decode === "function") {
            entry.decodePromise = entry.img.decode().then(finish, finish);
            return entry.decodePromise;
        }
        finish();
        return Promise.resolve();
    }

    /**
     * 啟動單張 URL 的背景預載與背景解碼（若已在快取中則刷新 LRU 順序）
     * @param {string} url
     * @returns {{ img: HTMLImageElement, status: string, decoded: boolean, decodePromise: Promise<void>|null }}
     */
    function _ensurePreloadEntry(url) {
        var existing = preloadCache.get(url);
        if (existing) {
            // 若圖片已完整且有效，刷新 LRU 並補齊背景解碼；若曾失敗則丟棄重抓
            if (existing.img.complete) {
                if (existing.img.naturalWidth > 0) {
                    existing.status = "ready";
                    _cacheSet(url, existing);
                    if (!existing.decoded) _decodeEntry(url, existing);
                    return existing;
                }
                preloadCache.delete(url);
            } else {
                _cacheSet(url, existing);
                return existing;
            }
        }

        var img = new Image();
        img.decoding = "async";
        var entry = { img: img, status: "loading", decoded: false, decodePromise: null };
        _cacheSet(url, entry);

        img.addEventListener("load", function () {
            if (preloadCache.get(url) === entry) {
                _decodeEntry(url, entry);
            }
        }, { once: true });

        img.addEventListener("error", function () {
            if (preloadCache.get(url) === entry) {
                preloadCache.delete(url);
            }
        }, { once: true });

        img.src = url;
        return entry;
    }

    /**
     * 等待一組 DOM <img> 皆完成解碼（供雙頁 3D 翻頁動畫於開播前確保紋理就緒）
     * @param {HTMLImageElement[]} imgs
     * @param {function(): void} done
     */
    function decodeImages(imgs, done) {
        var cb = typeof done === "function" ? done : function () {};
        if (!Array.isArray(imgs) || imgs.length === 0) {
            cb();
            return;
        }
        var remaining = imgs.length;
        function settle() {
            remaining -= 1;
            if (remaining === 0) cb();
        }
        for (var i = 0; i < imgs.length; i += 1) {
            var el = imgs[i];
            if (!el) {
                settle();
            } else if (typeof el.decode === "function") {
                el.decode().then(settle, settle);
            } else if (el.complete) {
                settle();
            } else {
                el.addEventListener("load", settle, { once: true });
                el.addEventListener("error", settle, { once: true });
            }
        }
    }

    /**
     * 載入翻頁模式指定頁面的圖片（離屏解碼，帶序號防競態）
     * @param {string} url - 頁面圖片 URL
     * @param {object} callbacks
     * @param {function(string, boolean): void} callbacks.onReady - (url, wasInstant)
     * @param {function(): void} [callbacks.onError]
     * @returns {number} 本次載入序號
     */
    function loadPage(url, callbacks) {
        if (!url || typeof url !== "string") {
            return pageLoadSeq;
        }

        var seq = ++pageLoadSeq;
        var onReady = callbacks && typeof callbacks.onReady === "function" ? callbacks.onReady : function () {};
        var onError = callbacks && typeof callbacks.onError === "function" ? callbacks.onError : function () {};

        var entry = _ensurePreloadEntry(url);
        var img = entry.img;

        // 已在記憶體中載入且完成解碼：立即回調，完全不觸發載入覆蓋層
        if (img.complete && img.naturalWidth > 0) {
            if (entry.decoded) {
                entry.status = "ready";
                onReady(url, true);
                return seq;
            }
            _decodeEntry(url, entry).then(function () {
                if (seq !== pageLoadSeq) return;
                onReady(url, false);
            });
            return seq;
        }

        var handleSuccess = function () {
            if (seq !== pageLoadSeq) return;
            _decodeEntry(url, entry).then(function () {
                if (seq !== pageLoadSeq) return;
                onReady(url, false);
            });
        };

        var handleError = function () {
            if (preloadCache.get(url) === entry) {
                preloadCache.delete(url);
            }
            if (seq !== pageLoadSeq) return;
            onError();
        };

        img.addEventListener("load", handleSuccess, { once: true });
        img.addEventListener("error", handleError, { once: true });
        return seq;
    }

    /**
     * 並行載入多張頁面圖片（供雙頁模式使用，離屏解碼，與單頁共用序號與 LRU 快取）
     * @param {string[]} urls - 頁面圖片 URL 陣列（最多 2 張）
     * @param {object} callbacks
     * @param {function(Object<string, HTMLImageElement>, boolean, string[]): void} callbacks.onReady - (imageMap, wasInstant, failedUrls)
     * @param {function(): void} [callbacks.onError] - 所有圖片皆失敗時呼叫
     * @returns {number} 本次載入序號
     */
    function loadPages(urls, callbacks) {
        var validUrls = [];
        if (Array.isArray(urls)) {
            for (var i = 0; i < urls.length; i += 1) {
                if (urls[i] && typeof urls[i] === "string" && validUrls.indexOf(urls[i]) === -1) {
                    validUrls.push(urls[i]);
                }
            }
        }
        if (validUrls.length === 0) {
            return pageLoadSeq;
        }

        var seq = ++pageLoadSeq;
        var onReady = callbacks && typeof callbacks.onReady === "function" ? callbacks.onReady : function () {};
        var onError = callbacks && typeof callbacks.onError === "function" ? callbacks.onError : function () {};

        var entries = [];
        var allInstant = true;
        for (var j = 0; j < validUrls.length; j += 1) {
            var entry = _ensurePreloadEntry(validUrls[j]);
            entries.push({ url: validUrls[j], entry: entry });
            if (!(entry.img.complete && entry.img.naturalWidth > 0 && entry.decoded)) {
                allInstant = false;
            }
        }

        if (allInstant) {
            var instantMap = {};
            for (var k = 0; k < entries.length; k += 1) {
                entries[k].entry.status = "ready";
                instantMap[entries[k].url] = entries[k].entry.img;
            }
            onReady(instantMap, true, []);
            return seq;
        }

        var remaining = entries.length;
        var imageMap = {};
        var failedUrls = [];

        function settleOne() {
            remaining -= 1;
            if (remaining > 0 || seq !== pageLoadSeq) return;
            if (Object.keys(imageMap).length === 0) {
                onError();
            } else {
                onReady(imageMap, false, failedUrls);
            }
        }

        entries.forEach(function (item) {
            var img = item.entry.img;
            if (img.complete && img.naturalWidth > 0) {
                if (item.entry.decoded) {
                    item.entry.status = "ready";
                    imageMap[item.url] = img;
                    settleOne();
                    return;
                }
                _decodeEntry(item.url, item.entry).then(function () {
                    if (seq !== pageLoadSeq) return;
                    imageMap[item.url] = img;
                    settleOne();
                });
                return;
            }

            img.addEventListener("load", function () {
                if (seq !== pageLoadSeq) return;
                _decodeEntry(item.url, item.entry).then(function () {
                    if (seq !== pageLoadSeq) return;
                    imageMap[item.url] = img;
                    settleOne();
                });
            }, { once: true });

            img.addEventListener("error", function () {
                if (preloadCache.get(item.url) === item.entry) {
                    preloadCache.delete(item.url);
                }
                if (seq !== pageLoadSeq) return;
                failedUrls.push(item.url);
                settleOne();
            }, { once: true });
        });

        return seq;
    }

    /**
     * 批次背景預載指定 URL 清單（供雙頁模式預載相鄰跨頁）
     * @param {string[]} urls
     */
    function preloadUrls(urls) {
        if (!Array.isArray(urls)) return;
        for (var i = 0; i < urls.length; i += 1) {
            if (urls[i] && typeof urls[i] === "string") {
                _ensurePreloadEntry(urls[i]);
            }
        }
    }

    /**
     * 預載目前頁面的相鄰頁面（+1, +2, -1, +3）
     * @param {function(number): string} buildUrl - 依頁碼索引產生 URL 的函式
     * @param {number} currentIndex - 目前頁面索引（0-based）
     * @param {number} totalPages - 總頁數
     */
    function preloadAround(buildUrl, currentIndex, totalPages) {
        if (typeof buildUrl !== "function" || totalPages <= 1) return;
        for (var i = 0; i < PAGE_PRELOAD_OFFSETS.length; i += 1) {
            var targetIdx = currentIndex + PAGE_PRELOAD_OFFSETS[i];
            if (targetIdx >= 0 && targetIdx < totalPages) {
                _ensurePreloadEntry(buildUrl(targetIdx));
            }
        }
    }

    /** 取消進行中的翻頁載入回呼（保留已快取圖片供回翻使用） */
    function cancelPageLoad() {
        pageLoadSeq += 1;
    }

    /** 清空翻頁快取並取消所有進行中回呼（關閉閱讀器或換本時呼叫） */
    function clearPageCache() {
        pageLoadSeq += 1;
        preloadCache.clear();
    }

    // ==================================================================
    // 長條模式輔助（Scroll Mode）
    // ==================================================================

    /**
     * 依目前 viewport 高度計算足夠寬裕的垂直預載邊界
     * @param {HTMLElement|null} viewportEl
     * @returns {string} 例如 "2800px 0px"
     */
    function computeStripRootMargin(viewportEl) {
        var vh = viewportEl && viewportEl.clientHeight ? viewportEl.clientHeight : 900;
        var px = Math.max(STRIP_PRELOAD_MARGIN_MIN_PX, Math.round(vh * STRIP_PRELOAD_VIEWPORT_MULT));
        return px + "px 0px";
    }

    /**
     * 觸發單一長條頁面 wrapper 的圖片載入（冪等），並啟動延遲佔位提示計時器
     * @param {HTMLElement|null} wrapper
     * @returns {boolean} 本次是否實際啟動了載入
     */
    function triggerStripWrapper(wrapper) {
        if (!wrapper) return false;
        var img = wrapper.querySelector("img[data-src]");
        if (!img) return false;

        var src = img.getAttribute("data-src");
        if (!src) return false;

        img.removeAttribute("data-src");
        img.decoding = "async";

        // 僅在載入超過延遲門檻時才顯示佔位圖示，避免本機快圖閃一下佔位盒
        var timer = setTimeout(function () {
            stripPlaceholderTimers.delete(timer);
            wrapper._placeholderTimer = null;
            if (!wrapper.classList.contains("loaded") && !wrapper.classList.contains("is-error")) {
                wrapper.classList.add("is-loading-slow");
            }
        }, STRIP_PLACEHOLDER_DELAY_MS);
        stripPlaceholderTimers.add(timer);
        wrapper._placeholderTimer = timer;

        img.src = src;
        return true;
    }

    /**
     * 清理單一長條頁面 wrapper 的佔位計時器與載入中樣式（於 onload / onerror 呼叫）
     * @param {HTMLElement|null} wrapper
     */
    function finishStripWrapper(wrapper) {
        if (!wrapper) return;
        if (wrapper._placeholderTimer) {
            clearTimeout(wrapper._placeholderTimer);
            stripPlaceholderTimers.delete(wrapper._placeholderTimer);
            wrapper._placeholderTimer = null;
        }
        wrapper.classList.remove("is-loading-slow");
    }

    /**
     * 依長條模式目前展示頁碼，主動觸發周圍頁面的載入（不受單頁高度影響）
     * @param {ArrayLike<HTMLElement>} wrappers
     * @param {number} currentIndex
     */
    function preloadStripAround(wrappers, currentIndex) {
        if (!wrappers || wrappers.length === 0) return;
        var start = Math.max(0, currentIndex - STRIP_LOOKAHEAD_BEHIND);
        var end = Math.min(wrappers.length - 1, currentIndex + STRIP_LOOKAHEAD_AHEAD);
        for (var i = start; i <= end; i += 1) {
            triggerStripWrapper(wrappers[i]);
        }
    }

    /** 清理長條模式所有待觸發的佔位計時器（J3） */
    function clearStripTimers() {
        stripPlaceholderTimers.forEach(function (timer) {
            clearTimeout(timer);
        });
        stripPlaceholderTimers.clear();
    }

    /** 清理所有閱讀器預載狀態（關閉閱讀器時呼叫） */
    function clearAll() {
        clearPageCache();
        clearStripTimers();
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.ReaderPreloader = {
        STRIP_EAGER_COUNT: STRIP_EAGER_COUNT,
        loadPage: loadPage,
        loadPages: loadPages,
        decodeImages: decodeImages,
        preloadAround: preloadAround,
        preloadUrls: preloadUrls,
        cancelPageLoad: cancelPageLoad,
        clearPageCache: clearPageCache,
        computeStripRootMargin: computeStripRootMargin,
        triggerStripWrapper: triggerStripWrapper,
        finishStripWrapper: finishStripWrapper,
        preloadStripAround: preloadStripAround,
        clearStripTimers: clearStripTimers,
        clearAll: clearAll,
    };
})();
