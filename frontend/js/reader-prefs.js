/**
 * SC-Viewer 閱讀器偏好設定模組
 * ===========================
 * 集中管理閱讀器 6 項持久化偏好的狀態、驗證、後端同步、
 * 設定對話框表單綁定、雙頁書脊樣式與摺疊工具面板同步：
 * - doubleFirstSingle (reader_double_first_single)：雙頁首頁半邊／雙邊
 * - doubleDirection   (reader_double_direction)   ：雙頁方向 rtl / ltr
 * - pageTurnAnim      (reader_page_turn_anim)     ：雙頁 3D 翻頁動畫開關
 * - singlePageAnim    (reader_single_page_anim)   ：單頁微景深切換動畫開關
 * - spineShadow       (reader_spine_shadow)       ：雙頁中央書脊黑線開關
 * - imageQuality      (reader_image_quality)      ：圖片傳輸畫質檔位
 *
 * 設計原則：純 Vanilla JS、IIFE 封裝、依賴注入（符合 G1 / J1 / J2 / J4 / J5 / J7）。
 */

(function () {
    "use strict";

    // ==================================================================
    // 命名常數（J5）
    // ==================================================================

    /** 允許的閱讀器圖片畫質檔位（與後端 VALID_PAGE_QUALITIES 一致） */
    var VALID_QUALITIES = ["original", "high", "balanced", "saver"];

    /** 閱讀器偏好預設值 */
    var DEFAULTS = {
        doubleFirstSingle: true,
        doubleDirection: "rtl",
        pageTurnAnim: true,
        singlePageAnim: true,
        spineShadow: true,
        imageQuality: "original",
    };

    // ==================================================================
    // 內部狀態與 DOM 快取
    // ==================================================================

    var prefs = {
        doubleFirstSingle: DEFAULTS.doubleFirstSingle,
        doubleDirection: DEFAULTS.doubleDirection,
        pageTurnAnim: DEFAULTS.pageTurnAnim,
        singlePageAnim: DEFAULTS.singlePageAnim,
        spineShadow: DEFAULTS.spineShadow,
        imageQuality: DEFAULTS.imageQuality,
    };

    var deps = null;
    var dom = null;
    var bound = false;

    /** 快取設定對話框與雙頁容器之 DOM 節點（J2） */
    function _ensureDom() {
        if (dom) return dom;
        if (typeof document === "undefined") return null;
        dom = {
            firstPageSelect: document.getElementById("reader-first-page-select"),
            directionSelect: document.getElementById("reader-direction-select"),
            pageTurnAnimToggle: document.getElementById("reader-page-turn-anim-toggle"),
            singlePageAnimToggle: document.getElementById("reader-single-page-anim-toggle"),
            spineShadowToggle: document.getElementById("reader-spine-shadow-toggle"),
            imageQualitySelect: document.getElementById("reader-image-quality-select"),
            readerSpread: document.getElementById("reader-spread"),
        };
        return dom;
    }

    /** 翻譯輔助 */
    function _tt(key, params, fallback) {
        if (deps && typeof deps.tt === "function") {
            return deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    /** 透過注入的 apiCall 非同步寫入單項設定（J4） */
    function _persistSetting(payload) {
        if (!deps || typeof deps.apiCall !== "function") return;
        deps.apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify(payload),
        }).catch(function () {});
    }

    /** 驗證並正規化圖片畫質值 */
    function normalizeQuality(value) {
        return VALID_QUALITIES.indexOf(value) !== -1 ? value : DEFAULTS.imageQuality;
    }

    // ==================================================================
    // 狀態讀取、URL 組裝與設定同步
    // ==================================================================

    /** 取得目前閱讀器偏好快照 */
    function get() {
        return {
            doubleFirstSingle: prefs.doubleFirstSingle,
            doubleDirection: prefs.doubleDirection,
            pageTurnAnim: prefs.pageTurnAnim,
            singlePageAnim: prefs.singlePageAnim,
            spineShadow: prefs.spineShadow,
            imageQuality: prefs.imageQuality,
        };
    }

    /** 產出符合後端 /api/settings 格式的 snake_case 欄位物件 */
    function toSettingsPayload() {
        return {
            reader_double_first_single: prefs.doubleFirstSingle,
            reader_double_direction: prefs.doubleDirection,
            reader_page_turn_anim: prefs.pageTurnAnim,
            reader_single_page_anim: prefs.singlePageAnim,
            reader_spine_shadow: prefs.spineShadow,
            reader_image_quality: prefs.imageQuality,
        };
    }

    /**
     * 統一組裝閱讀器頁面圖片 URL（遵守 G5 DRY；非原圖模式時附加 quality 查詢參數）
     * @param {string} apiBase
     * @param {string} mangaId
     * @param {number} pageIndex
     * @returns {string}
     */
    function buildPageUrl(apiBase, mangaId, pageIndex) {
        var base = apiBase + "/manga/" + encodeURIComponent(mangaId) + "/page/" + pageIndex;
        var q = prefs.imageQuality;
        if (q && q !== "original" && VALID_QUALITIES.indexOf(q) !== -1) {
            return base + "?quality=" + encodeURIComponent(q);
        }
        return base;
    }

    /**
     * 同步摺疊工具面板狀態摘要與內部控制項
     * @param {{ mode?: string, zoom?: number }} [viewSnap]
     */
    function syncToolbar(viewSnap) {
        if (typeof window === "undefined" || !window.ReaderToolbar) return;
        var snap = viewSnap || (deps && typeof deps.getViewSnapshot === "function"
            ? deps.getViewSnapshot()
            : { mode: "page", zoom: 1.0 });
        window.ReaderToolbar.sync({
            mode: snap.mode || "page",
            zoom: typeof snap.zoom === "number" ? snap.zoom : 1.0,
            firstPageSingle: prefs.doubleFirstSingle,
            direction: prefs.doubleDirection,
            pageTurnAnim: prefs.pageTurnAnim,
            singlePageAnim: prefs.singlePageAnim,
            spineShadow: prefs.spineShadow,
            imageQuality: prefs.imageQuality,
        });
    }

    /**
     * 同步設定對話框、雙頁書脊樣式與摺疊工具面板（集中更新，符合 J7）
     * @param {{ mode?: string, zoom?: number }} [viewSnap]
     */
    function syncUI(viewSnap) {
        var d = _ensureDom();
        if (d) {
            if (d.firstPageSelect) {
                d.firstPageSelect.value = prefs.doubleFirstSingle ? "single" : "double";
            }
            if (d.directionSelect) {
                d.directionSelect.value = prefs.doubleDirection;
            }
            if (d.pageTurnAnimToggle) {
                d.pageTurnAnimToggle.checked = Boolean(prefs.pageTurnAnim);
            }
            if (d.singlePageAnimToggle) {
                d.singlePageAnimToggle.checked = Boolean(prefs.singlePageAnim);
            }
            if (d.spineShadowToggle) {
                d.spineShadowToggle.checked = Boolean(prefs.spineShadow);
            }
            if (d.imageQualitySelect) {
                d.imageQualitySelect.value = prefs.imageQuality || DEFAULTS.imageQuality;
            }
            if (d.readerSpread) {
                d.readerSpread.classList.toggle("no-spine-shadow", !prefs.spineShadow);
            }
        }
        syncToolbar(viewSnap);
    }

    /**
     * 從後端 /api/settings 回應套用有效欄位並同步 UI
     * @param {object} settings
     */
    function applyFromSettings(settings) {
        if (!settings || typeof settings !== "object") {
            syncUI();
            return;
        }
        if (typeof settings.reader_double_first_single === "boolean") {
            prefs.doubleFirstSingle = settings.reader_double_first_single;
        }
        if (settings.reader_double_direction === "ltr" || settings.reader_double_direction === "rtl") {
            prefs.doubleDirection = settings.reader_double_direction;
        }
        if (typeof settings.reader_page_turn_anim === "boolean") {
            prefs.pageTurnAnim = settings.reader_page_turn_anim;
        }
        if (typeof settings.reader_single_page_anim === "boolean") {
            prefs.singlePageAnim = settings.reader_single_page_anim;
        }
        if (typeof settings.reader_spine_shadow === "boolean") {
            prefs.spineShadow = settings.reader_spine_shadow;
        }
        if (VALID_QUALITIES.indexOf(settings.reader_image_quality) !== -1) {
            prefs.imageQuality = settings.reader_image_quality;
        }
        syncUI();
    }

    /**
     * 依重置後預設設定還原全部閱讀器偏好並同步 UI
     * @param {object} [defaults]
     */
    function resetFromDefaults(defaults) {
        var src = defaults && typeof defaults === "object" ? defaults : {};
        prefs.doubleFirstSingle = typeof src.reader_double_first_single === "boolean"
            ? src.reader_double_first_single
            : DEFAULTS.doubleFirstSingle;
        prefs.doubleDirection = src.reader_double_direction === "ltr" ? "ltr" : DEFAULTS.doubleDirection;
        prefs.pageTurnAnim = typeof src.reader_page_turn_anim === "boolean"
            ? src.reader_page_turn_anim
            : DEFAULTS.pageTurnAnim;
        prefs.singlePageAnim = typeof src.reader_single_page_anim === "boolean"
            ? src.reader_single_page_anim
            : DEFAULTS.singlePageAnim;
        prefs.spineShadow = typeof src.reader_spine_shadow === "boolean"
            ? src.reader_spine_shadow
            : DEFAULTS.spineShadow;
        prefs.imageQuality = normalizeQuality(src.reader_image_quality);
        syncUI();
    }

    // ==================================================================
    // 單項偏好設定變更（持久化＋即時通知閱讀器）
    // ==================================================================

    function setImageQuality(nextQuality, options) {
        var opts = options || {};
        var persist = opts.persist !== false;
        var norm = normalizeQuality(nextQuality);
        var changed = norm !== prefs.imageQuality;
        prefs.imageQuality = norm;
        syncUI();

        if (persist && changed) {
            _persistSetting({ reader_image_quality: norm });
        }
        if (!changed) return;

        if (typeof window !== "undefined" && window.ReaderPreloader) {
            window.ReaderPreloader.clearAll();
        }
        if (deps && typeof deps.onQualityChanged === "function") {
            deps.onQualityChanged(norm);
        }
    }

    function setSpineShadow(enabled, options) {
        var opts = options || {};
        var persist = opts.persist !== false;
        var nextVal = Boolean(enabled);
        var changed = nextVal !== prefs.spineShadow;
        prefs.spineShadow = nextVal;
        syncUI();

        if (persist && changed) {
            _persistSetting({ reader_spine_shadow: nextVal });
        }
    }

    function setFirstPageSingle(isSingle, options) {
        var opts = options || {};
        var persist = opts.persist !== false;
        var silent = Boolean(opts.silent);
        var nextVal = Boolean(isSingle);
        var changed = nextVal !== prefs.doubleFirstSingle;
        prefs.doubleFirstSingle = nextVal;
        syncUI();

        if (persist && changed) {
            _persistSetting({ reader_double_first_single: nextVal });
        }
        if (changed && deps && typeof deps.onFirstPageChanged === "function") {
            deps.onFirstPageChanged(nextVal);
        }
        if (changed && !silent && deps && typeof deps.showToast === "function") {
            deps.showToast(
                nextVal
                    ? _tt("toast.first_page_single", null, "首頁已切換為半邊（單頁起手）")
                    : _tt("toast.first_page_double", null, "首頁已切換為雙邊（雙頁起手）"),
                "info"
            );
        }
    }

    function setDoubleDirection(direction, options) {
        var opts = options || {};
        var persist = opts.persist !== false;
        var silent = Boolean(opts.silent);
        var nextDir = direction === "ltr" ? "ltr" : "rtl";
        var changed = nextDir !== prefs.doubleDirection;
        prefs.doubleDirection = nextDir;
        syncUI();

        if (persist && changed) {
            _persistSetting({ reader_double_direction: nextDir });
        }
        if (changed && deps && typeof deps.onDirectionChanged === "function") {
            deps.onDirectionChanged(nextDir);
        }
        if (changed && !silent && deps && typeof deps.showToast === "function") {
            deps.showToast(
                nextDir === "ltr"
                    ? _tt("toast.dir_ltr", null, "雙頁方向已切換為左至右")
                    : _tt("toast.dir_rtl", null, "雙頁方向已切換為右至左（日漫）"),
                "info"
            );
        }
    }

    function setPageTurnAnim(enabled, options) {
        var opts = options || {};
        var persist = opts.persist !== false;
        var nextVal = Boolean(enabled);
        var changed = nextVal !== prefs.pageTurnAnim;
        prefs.pageTurnAnim = nextVal;
        syncUI();

        if (!nextVal && typeof window !== "undefined" && window.ReaderDouble) {
            window.ReaderDouble.cancelFlip();
        }
        if (persist && changed) {
            _persistSetting({ reader_page_turn_anim: nextVal });
        }
    }

    function setSinglePageAnim(enabled, options) {
        var opts = options || {};
        var persist = opts.persist !== false;
        var nextVal = Boolean(enabled);
        var changed = nextVal !== prefs.singlePageAnim;
        prefs.singlePageAnim = nextVal;
        syncUI();

        if (!nextVal && typeof window !== "undefined" && window.ReaderSingle) {
            window.ReaderSingle.cancelTransition(false);
        }
        if (persist && changed) {
            _persistSetting({ reader_single_page_anim: nextVal });
        }
    }

    // ==================================================================
    // 初始化與設定頁表單事件綁定（冪等）
    // ==================================================================

    function init(dependencies) {
        deps = dependencies || null;
        var d = _ensureDom();
        if (!d || bound) return;
        bound = true;

        if (d.firstPageSelect) {
            d.firstPageSelect.addEventListener("change", function () {
                setFirstPageSingle(d.firstPageSelect.value === "single", { silent: true });
            });
        }
        if (d.directionSelect) {
            d.directionSelect.addEventListener("change", function () {
                setDoubleDirection(d.directionSelect.value, { silent: true });
            });
        }
        if (d.pageTurnAnimToggle) {
            d.pageTurnAnimToggle.addEventListener("change", function () {
                setPageTurnAnim(d.pageTurnAnimToggle.checked);
            });
        }
        if (d.singlePageAnimToggle) {
            d.singlePageAnimToggle.addEventListener("change", function () {
                setSinglePageAnim(d.singlePageAnimToggle.checked);
            });
        }
        if (d.spineShadowToggle) {
            d.spineShadowToggle.addEventListener("change", function () {
                setSpineShadow(d.spineShadowToggle.checked);
            });
        }
        if (d.imageQualitySelect) {
            d.imageQualitySelect.addEventListener("change", function () {
                setImageQuality(d.imageQualitySelect.value);
            });
        }
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    var api = {
        VALID_QUALITIES: VALID_QUALITIES,
        DEFAULTS: DEFAULTS,
        init: init,
        get: get,
        toSettingsPayload: toSettingsPayload,
        buildPageUrl: buildPageUrl,
        normalizeQuality: normalizeQuality,
        syncToolbar: syncToolbar,
        syncUI: syncUI,
        applyFromSettings: applyFromSettings,
        resetFromDefaults: resetFromDefaults,
        setImageQuality: setImageQuality,
        setSpineShadow: setSpineShadow,
        setFirstPageSingle: setFirstPageSingle,
        setDoubleDirection: setDoubleDirection,
        setPageTurnAnim: setPageTurnAnim,
        setSinglePageAnim: setSinglePageAnim,
    };

    if (typeof window !== "undefined") {
        window.ReaderPrefs = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
