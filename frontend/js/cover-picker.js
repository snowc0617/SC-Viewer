/**
 * SC-Viewer 內頁封面挑選模組 (CoverPicker) — v0.7.20
 * ==================================================
 * 在「設定／更換封面」對話框內直接顯示該漫畫的內頁縮圖網格，
 * 讓使用者不需離開 UI 或開啟檔案總管即可挑選任一頁設為封面
 * （同時支援資料夾、ZIP/CBZ/RAR/CBR 壓縮檔與 PDF）。
 *
 * 設計原則（遵循 AGENTS.md J1 / J2 / J4 / J5 / J8 / G1）：
 * - 獨立 IIFE 模組，僅暴露 window.CoverPicker
 * - 透過 init(deps) 注入 apiCall / tt / onSelectChange / onApplySuccess
 * - 請求序號（_loadSeq）防範快速切換或關閉後的過期回應回寫
 */
(function () {
    "use strict";

    const THUMBS_PER_PAGE = 15; // 5×3 網格
    const API_BASE = "/api";

    let _deps = {
        apiCall: null,
        tt: function (key, params, fallback) { return fallback || key; },
        onSelectChange: null,
        onApplySuccess: null,
        onStatus: null,
    };

    let _dom = {};
    let _initialized = false;
    let _manga = null;
    let _pages = [];
    let _thumbPage = 0;
    let _selectedIndex = null;
    let _applying = false;
    let _loadSeq = 0;

    function _t(key, params, fallback) {
        if (typeof _deps.tt === "function") {
            return _deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    function _cacheDom() {
        _dom = {
            section: document.getElementById("cover-picker-section"),
            loading: document.getElementById("cover-picker-loading"),
            empty: document.getElementById("cover-picker-empty"),
            grid: document.getElementById("cover-picker-grid"),
            pagination: document.getElementById("cover-picker-pagination"),
            btnPrev: document.getElementById("cover-picker-prev"),
            btnNext: document.getElementById("cover-picker-next"),
            counter: document.getElementById("cover-picker-counter"),
            selectedLabel: document.getElementById("cover-picker-selected"),
        };
    }

    function _emitSelection() {
        if (_dom.selectedLabel) {
            if (_selectedIndex !== null) {
                _dom.selectedLabel.textContent = _t(
                    "cover_picker.selected_page",
                    { page: _selectedIndex + 1 },
                    "已選擇第 " + (_selectedIndex + 1) + " 頁"
                );
                _dom.selectedLabel.style.display = "";
            } else {
                _dom.selectedLabel.textContent = "";
                _dom.selectedLabel.style.display = "none";
            }
        }
        if (typeof _deps.onSelectChange === "function") {
            _deps.onSelectChange(_selectedIndex);
        }
    }

    function _renderPage() {
        if (!_dom.grid || !_manga) return;

        const total = _pages.length;
        if (total === 0) {
            _dom.grid.innerHTML = "";
            _dom.grid.style.display = "none";
            if (_dom.pagination) _dom.pagination.style.display = "none";
            if (_dom.empty) _dom.empty.style.display = "block";
            return;
        }

        if (_dom.empty) _dom.empty.style.display = "none";
        _dom.grid.style.display = "grid";

        const totalThumbPages = Math.ceil(total / THUMBS_PER_PAGE);
        if (_thumbPage >= totalThumbPages) _thumbPage = totalThumbPages - 1;
        if (_thumbPage < 0) _thumbPage = 0;

        const start = _thumbPage * THUMBS_PER_PAGE;
        const end = Math.min(start + THUMBS_PER_PAGE, total);
        const frag = document.createDocumentFragment();
        const encodedId = encodeURIComponent(_manga.id);

        for (let i = start; i < end; i += 1) {
            const page = _pages[i];
            const pageIndex = typeof page.index === "number" ? page.index : i;
            const item = document.createElement("button");
            item.type = "button";
            item.className = "cover-picker-item" + (_selectedIndex === pageIndex ? " is-selected" : "");
            item.dataset.pageIndex = String(pageIndex);
            item.title = _t(
                "cover_picker.item_hint",
                { page: pageIndex + 1 },
                "點擊選擇第 " + (pageIndex + 1) + " 頁（雙擊直接套用）"
            );

            item.innerHTML =
                '<img src="' + API_BASE + "/manga/" + encodedId + "/page/" + pageIndex + '/thumb" alt="" loading="lazy">' +
                '<span class="cover-picker-num">' + (pageIndex + 1) + "</span>" +
                '<span class="cover-picker-check" aria-hidden="true">' +
                '<svg class="ui-svg ui-svg-xs" viewBox="0 0 24 24"><path d="M20 6 9 17l-5-5"/></svg>' +
                "</span>";

            item.addEventListener("click", function () {
                if (_applying) return;
                selectPage(pageIndex);
            });
            item.addEventListener("dblclick", function () {
                if (_applying) return;
                selectPage(pageIndex);
                applySelected();
            });
            frag.appendChild(item);
        }

        _dom.grid.innerHTML = "";
        _dom.grid.appendChild(frag);

        if (_dom.pagination) {
            if (totalThumbPages > 1) {
                _dom.pagination.style.display = "flex";
                if (_dom.counter) {
                    _dom.counter.textContent = (_thumbPage + 1) + " / " + totalThumbPages;
                }
                if (_dom.btnPrev) _dom.btnPrev.disabled = _thumbPage <= 0;
                if (_dom.btnNext) _dom.btnNext.disabled = _thumbPage >= totalThumbPages - 1;
            } else {
                _dom.pagination.style.display = "none";
            }
        }
    }

    function selectPage(pageIndex) {
        if (typeof pageIndex !== "number" || pageIndex < 0) {
            clearSelection();
            return;
        }
        _selectedIndex = pageIndex;
        if (_dom.grid) {
            const items = _dom.grid.querySelectorAll(".cover-picker-item");
            for (let i = 0; i < items.length; i += 1) {
                items[i].classList.toggle("is-selected", Number(items[i].dataset.pageIndex) === pageIndex);
            }
        }
        _emitSelection();
    }

    function clearSelection() {
        _selectedIndex = null;
        if (_dom.grid) {
            const items = _dom.grid.querySelectorAll(".cover-picker-item.is-selected");
            for (let i = 0; i < items.length; i += 1) {
                items[i].classList.remove("is-selected");
            }
        }
        _emitSelection();
    }

    /** 開啟封面對話框時呼叫：載入漫畫內頁縮圖清單 */
    async function load(manga) {
        if (!_initialized || !manga || !manga.id) return;
        _manga = manga;
        _pages = [];
        _thumbPage = 0;
        _selectedIndex = null;
        _applying = false;
        const seq = ++_loadSeq;

        _emitSelection();
        if (_dom.section) _dom.section.style.display = "flex";
        if (_dom.grid) {
            _dom.grid.innerHTML = "";
            _dom.grid.style.display = "none";
        }
        if (_dom.empty) _dom.empty.style.display = "none";
        if (_dom.pagination) _dom.pagination.style.display = "none";
        if (_dom.loading) _dom.loading.style.display = "flex";

        try {
            const data = await _deps.apiCall("/manga/" + encodeURIComponent(manga.id) + "/pages");
            if (seq !== _loadSeq) return;
            _pages = (data && Array.isArray(data.pages)) ? data.pages : [];
        } catch {
            if (seq !== _loadSeq) return;
            _pages = [];
        } finally {
            if (seq === _loadSeq && _dom.loading) {
                _dom.loading.style.display = "none";
            }
        }

        if (seq !== _loadSeq) return;
        _renderPage();
    }

    /** 套用目前選中的內頁作為自訂封面 */
    async function applySelected() {
        if (!_manga || _selectedIndex === null || _applying || !_deps.apiCall) {
            return false;
        }
        const targetManga = _manga;
        const seq = _loadSeq;
        _applying = true;
        if (typeof _deps.onStatus === "function") {
            _deps.onStatus("loading", _t("modal.uploading", null, "⏳ 正在套用封面…"));
        }

        try {
            const result = await _deps.apiCall(
                "/manga/" + encodeURIComponent(targetManga.id) + "/cover-from-page",
                {
                    method: "POST",
                    body: JSON.stringify({ page_index: _selectedIndex }),
                }
            );
            if (result && result.success) {
                if (typeof _deps.onApplySuccess === "function") {
                    _deps.onApplySuccess(targetManga, result);
                }
                return true;
            }
            return false;
        } catch (err) {
            if (seq === _loadSeq && typeof _deps.onStatus === "function") {
                const msg = (err && err.message) ? err.message : "未知錯誤";
                _deps.onStatus("error", _t("toast.upload_failed", { msg: msg }, "❌ 設定封面失敗：" + msg));
            }
            return false;
        } finally {
            _applying = false;
        }
    }

    /** 關閉對話框後清理狀態（延後至退場動畫結束後呼叫） */
    function reset() {
        _loadSeq += 1;
        _manga = null;
        _pages = [];
        _thumbPage = 0;
        _selectedIndex = null;
        _applying = false;
        if (_dom.grid) _dom.grid.innerHTML = "";
        if (_dom.loading) _dom.loading.style.display = "none";
        if (_dom.empty) _dom.empty.style.display = "none";
        if (_dom.pagination) _dom.pagination.style.display = "none";
        if (_dom.selectedLabel) {
            _dom.selectedLabel.textContent = "";
            _dom.selectedLabel.style.display = "none";
        }
    }

    function getSelectedIndex() {
        return _selectedIndex;
    }

    function init(dependencies) {
        if (_initialized) return;
        _initialized = true;
        if (dependencies && typeof dependencies === "object") {
            _deps = Object.assign(_deps, dependencies);
        }
        _cacheDom();

        if (_dom.btnPrev) {
            _dom.btnPrev.addEventListener("click", function () {
                if (_thumbPage > 0) {
                    _thumbPage -= 1;
                    _renderPage();
                }
            });
        }
        if (_dom.btnNext) {
            _dom.btnNext.addEventListener("click", function () {
                const totalThumbPages = Math.ceil(_pages.length / THUMBS_PER_PAGE);
                if (_thumbPage < totalThumbPages - 1) {
                    _thumbPage += 1;
                    _renderPage();
                }
            });
        }
    }

    window.CoverPicker = {
        init: init,
        load: load,
        selectPage: selectPage,
        clearSelection: clearSelection,
        getSelectedIndex: getSelectedIndex,
        applySelected: applySelected,
        reset: reset,
    };
})();
