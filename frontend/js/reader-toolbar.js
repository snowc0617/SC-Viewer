/**
 * SC-Viewer 閱讀器摺疊工具面板模組
 * =================================
 * 將閱讀器頂欄的功能區（閱讀模式、縮放、雙頁首頁半邊／雙邊、閱讀方向、
 * 3D 翻頁動畫、中央書脊黑線與目前檔名）收納進可摺疊浮動面板，
 * 讓頂欄保持極簡清爽、展開不擠壓漫畫畫面，且收合時以 `inert` 避免鍵盤誤焦。
 *
 * 設計原則：純 Vanilla JS、IIFE 封裝、依賴注入（符合 G1 / J1 / J2 / J3）。
 */

(function () {
    "use strict";

    var dom = null;
    var deps = null;
    var expanded = false;
    var bound = false;

    /** 快取摺疊面板 DOM 節點（J2） */
    function _ensureDom() {
        if (dom) return dom;
        if (typeof document === "undefined") return null;
        var toggleBtn = document.getElementById("reader-tools-toggle");
        var panel = document.getElementById("reader-tools-panel");
        if (!toggleBtn || !panel) return null;
        dom = {
            toggleBtn: toggleBtn,
            statusChip: document.getElementById("reader-tools-status"),
            panel: panel,
            modeGroup: document.getElementById("reader-mode-group"),
            qualityGroup: document.getElementById("reader-panel-quality"),
            singleSection: document.getElementById("reader-single-controls"),
            singleAnimToggle: document.getElementById("reader-panel-single-anim-toggle"),
            doubleSection: document.getElementById("reader-double-controls"),
            firstPageGroup: document.getElementById("reader-panel-first-page"),
            directionGroup: document.getElementById("reader-panel-direction"),
            animToggle: document.getElementById("reader-panel-anim-toggle"),
            spineToggle: document.getElementById("reader-panel-spine-toggle"),
        };
        return dom;
    }

    /** 套用展開／收合狀態與無障礙屬性 */
    function _applyOpenState(nextOpen) {
        var d = _ensureDom();
        if (!d) return;
        expanded = Boolean(nextOpen);
        d.panel.classList.toggle("is-open", expanded);
        d.panel.setAttribute("aria-hidden", expanded ? "false" : "true");
        if ("inert" in d.panel) {
            d.panel.inert = !expanded;
        }
        d.toggleBtn.classList.toggle("is-open", expanded);
        d.toggleBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
    }

    function isOpen() {
        return expanded;
    }

    function open() {
        _applyOpenState(true);
    }

    function close() {
        if (!expanded) return;
        _applyOpenState(false);
    }

    function toggle() {
        _applyOpenState(!expanded);
    }

    /**
     * 同步摺疊面板內所有控制項與頂欄精簡狀態摘要（如「雙頁 · 100%」）
     * @param {object} snap
     * @param {string} snap.mode - "page" | "double" | "scroll"
     * @param {number} snap.zoom
     * @param {boolean} snap.firstPageSingle
     * @param {string} snap.direction - "rtl" | "ltr"
     * @param {boolean} snap.pageTurnAnim
     * @param {boolean} snap.singlePageAnim
     * @param {boolean} snap.spineShadow
     */
    function sync(snap) {
        if (!snap) return;
        var d = _ensureDom();
        if (!d) return;
        var tt = deps && deps.tt ? deps.tt : function (_k, _p, fb) { return fb || ""; };

        // 模式分段按鈕高亮
        if (d.modeGroup) {
            var modeBtns = d.modeGroup.querySelectorAll("[data-reader-mode]");
            modeBtns.forEach(function (btn) {
                var active = btn.getAttribute("data-reader-mode") === snap.mode;
                btn.classList.toggle("active", active);
                btn.setAttribute("aria-pressed", active ? "true" : "false");
            });
        }

        // 圖片畫質分段按鈕高亮
        if (d.qualityGroup) {
            var targetQ = snap.imageQuality || "original";
            d.qualityGroup.querySelectorAll("[data-reader-quality]").forEach(function (btn) {
                var active = btn.getAttribute("data-reader-quality") === targetQ;
                btn.classList.toggle("active", active);
                btn.setAttribute("aria-pressed", active ? "true" : "false");
            });
        }

        // 單頁專屬區段僅於單頁模式顯示
        if (d.singleSection) {
            d.singleSection.style.display = snap.mode === "page" ? "" : "none";
        }
        if (d.singleAnimToggle) {
            d.singleAnimToggle.checked = Boolean(snap.singlePageAnim);
        }

        // 雙頁專屬區段僅於雙頁模式顯示
        if (d.doubleSection) {
            d.doubleSection.style.display = snap.mode === "double" ? "" : "none";
        }

        // 首頁半邊／雙邊分段按鈕
        if (d.firstPageGroup) {
            var targetFp = snap.firstPageSingle ? "single" : "double";
            d.firstPageGroup.querySelectorAll("[data-first-page]").forEach(function (btn) {
                var active = btn.getAttribute("data-first-page") === targetFp;
                btn.classList.toggle("active", active);
                btn.setAttribute("aria-pressed", active ? "true" : "false");
            });
        }

        // 閱讀方向分段按鈕
        if (d.directionGroup) {
            var targetDir = snap.direction === "ltr" ? "ltr" : "rtl";
            d.directionGroup.querySelectorAll("[data-double-dir]").forEach(function (btn) {
                var active = btn.getAttribute("data-double-dir") === targetDir;
                btn.classList.toggle("active", active);
                btn.setAttribute("aria-pressed", active ? "true" : "false");
            });
        }

        // 翻頁動畫與書脊黑線開關
        if (d.animToggle) d.animToggle.checked = Boolean(snap.pageTurnAnim);
        if (d.spineToggle) d.spineToggle.checked = Boolean(snap.spineShadow);

        // 頂欄精簡狀態標籤（例：「雙頁 · 100%」）
        if (d.statusChip) {
            var modeLabel = snap.mode === "scroll"
                ? tt("reader.scroll", null, "長條")
                : snap.mode === "double"
                    ? tt("reader.double", null, "雙頁")
                    : tt("reader.single", null, "單頁");
            var pct = Math.round((typeof snap.zoom === "number" ? snap.zoom : 1) * 100);
            d.statusChip.textContent = modeLabel + " · " + pct + "%";
        }
    }

    /** 綁定摺疊按鈕、外部點擊自動收合與面板內部操作回呼（冪等） */
    function init(callbacks) {
        deps = callbacks || {};
        var d = _ensureDom();
        if (!d || bound) return;
        bound = true;

        _applyOpenState(false);

        d.toggleBtn.addEventListener("click", function (e) {
            e.stopPropagation();
            toggle();
            d.toggleBtn.blur();
        });

        // 點擊面板內部不冒泡至外部收合監聽
        d.panel.addEventListener("mousedown", function (e) {
            e.stopPropagation();
        });
        d.panel.addEventListener("click", function (e) {
            e.stopPropagation();
        });

        // 點擊面板與觸發鈕以外的區域自動收合
        document.addEventListener("mousedown", function (e) {
            if (!expanded) return;
            if (d.panel.contains(e.target) || d.toggleBtn.contains(e.target)) return;
            close();
        });

        if (d.modeGroup) {
            d.modeGroup.addEventListener("click", function (e) {
                var btn = e.target.closest("[data-reader-mode]");
                if (!btn) return;
                if (deps.onModeChange) deps.onModeChange(btn.getAttribute("data-reader-mode"));
                btn.blur();
            });
        }

        if (d.qualityGroup) {
            d.qualityGroup.addEventListener("click", function (e) {
                var btn = e.target.closest("[data-reader-quality]");
                if (!btn) return;
                if (deps.onImageQualityChange) {
                    deps.onImageQualityChange(btn.getAttribute("data-reader-quality"));
                }
                btn.blur();
            });
        }

        if (d.firstPageGroup) {
            d.firstPageGroup.addEventListener("click", function (e) {
                var btn = e.target.closest("[data-first-page]");
                if (!btn) return;
                if (deps.onFirstPageChange) {
                    deps.onFirstPageChange(btn.getAttribute("data-first-page") === "single");
                }
                btn.blur();
            });
        }

        if (d.directionGroup) {
            d.directionGroup.addEventListener("click", function (e) {
                var btn = e.target.closest("[data-double-dir]");
                if (!btn) return;
                if (deps.onDirectionChange) {
                    deps.onDirectionChange(btn.getAttribute("data-double-dir"));
                }
                btn.blur();
            });
        }

        if (d.singleAnimToggle) {
            d.singleAnimToggle.addEventListener("change", function () {
                if (deps.onSingleAnimChange) deps.onSingleAnimChange(d.singleAnimToggle.checked);
            });
        }

        if (d.animToggle) {
            d.animToggle.addEventListener("change", function () {
                if (deps.onAnimChange) deps.onAnimChange(d.animToggle.checked);
            });
        }

        if (d.spineToggle) {
            d.spineToggle.addEventListener("change", function () {
                if (deps.onSpineShadowChange) deps.onSpineShadowChange(d.spineToggle.checked);
            });
        }
    }

    window.ReaderToolbar = {
        init: init,
        open: open,
        close: close,
        toggle: toggle,
        isOpen: isOpen,
        sync: sync,
    };
})();
