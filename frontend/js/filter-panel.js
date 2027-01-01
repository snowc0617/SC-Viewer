/**
 * SC-Viewer 篩選面板模組 (FilterPanel) — A+ 方案
 * ==============================================
 * Header 下方全寬可折疊篩選面板 + 已啟用篩選條件列（Active Filter Bar），
 * 專為直立與橫向螢幕最佳化：充分利用橫向寬度排列標籤 Chip，並即時預覽封面牆結果。
 *
 * 設計原則（遵循 AGENTS.md J1 / J2 / J5 / J8 / G1）：
 * - 獨立 IIFE 模組，僅暴露 window.FilterPanel
 * - 透過 init(deps) 注入外部回調，不直接存取 app.js 內部變數
 * - DOM 參考於 init 時快取一次
 */
(function () {
    "use strict";

    const FOCUS_DELAY_MS = 60;
    const VALID_TABS = ["all", "user", "auto"];
    const VALID_MODES = ["or", "and"];
    const VALID_FILE_TYPES = ["", "folder", "archive", "pdf"];

    let _deps = {
        tt: function (key, params, fallback) { return fallback || key; },
        onFilterChange: null,
        onClearSearch: null,
        getSearchQuery: function () { return ""; },
        onSetBookmark: null,
        getBookmarkFilter: function () { return false; },
    };

    let _dom = {};
    let _initialized = false;
    let _isOpen = false;
    let _focusTimer = null;

    let _definitions = [];     // [{ id, name, is_auto, count }]
    let _selectedTagIds = [];  // 已選 tag_id 陣列
    let _tagMode = "or";       // "or" | "and"
    let _fileType = "";        // "" | "folder" | "archive" | "pdf"
    let _noCoverOnly = false;
    let _duplicatesOnly = false;
    let _activeTab = "all";    // "all" | "user" | "auto"
    let _tagSearch = "";

    function _t(key, params, fallback) {
        if (typeof _deps.tt === "function") {
            return _deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    function _cacheDom() {
        _dom = {
            btnToggle: document.getElementById("btn-tag-filter"),
            badgeCount: document.getElementById("tag-filter-count"),
            panel: document.getElementById("filter-panel"),
            btnBookmark: document.getElementById("fp-bookmark-btn"),
            btnNoCover: document.getElementById("fp-no-cover-btn"),
            btnDuplicates: document.getElementById("fp-duplicates-btn"),
            fileTypeGroup: document.getElementById("fp-file-type-group"),
            btnClearAll: document.getElementById("fp-clear-all"),
            btnClose: document.getElementById("fp-close-btn"),
            tagTabs: document.getElementById("fp-tag-tabs"),
            tabCountAll: document.getElementById("fp-tab-count-all"),
            tabCountUser: document.getElementById("fp-tab-count-user"),
            tabCountAuto: document.getElementById("fp-tab-count-auto"),
            tagSearch: document.getElementById("fp-tag-search"),
            tagSearchClear: document.getElementById("fp-tag-search-clear"),
            tagModeGroup: document.getElementById("fp-tag-mode-group"),
            tagCloud: document.getElementById("fp-tag-cloud"),
            activeBar: document.getElementById("active-filter-bar"),
            activeChips: document.getElementById("active-filter-chips"),
            afbClearAll: document.getElementById("afb-clear-all"),
        };
    }

    function _emitChange() {
        if (typeof _deps.onFilterChange === "function") {
            _deps.onFilterChange(getState());
        }
    }

    function _findDef(tagId) {
        for (let i = 0; i < _definitions.length; i++) {
            if (_definitions[i].id === tagId) return _definitions[i];
        }
        return null;
    }

    function _getActiveFilterCount() {
        let count = _selectedTagIds.length;
        if (_fileType) count += 1;
        if (_noCoverOnly) count += 1;
        if (_duplicatesOnly) count += 1;
        if (_deps.getBookmarkFilter()) count += 1;
        return count;
    }

    function _hasAnyActiveCondition() {
        return _getActiveFilterCount() > 0 || Boolean(_deps.getSearchQuery());
    }

    // ==================================================================
    // 面板開合控制
    // ==================================================================
    function open() {
        if (!_initialized || !_dom.panel) return;
        _isOpen = true;
        _dom.panel.classList.add("is-open");
        _dom.panel.setAttribute("aria-hidden", "false");
        if (_dom.btnToggle) _dom.btnToggle.setAttribute("aria-expanded", "true");

        if (_focusTimer) clearTimeout(_focusTimer);
        _focusTimer = setTimeout(function () {
            _focusTimer = null;
            if (_isOpen && _dom.tagSearch) {
                _dom.tagSearch.focus({ preventScroll: true });
            }
        }, FOCUS_DELAY_MS);
    }

    function close() {
        if (!_initialized || !_dom.panel) return;
        _isOpen = false;
        if (_focusTimer) {
            clearTimeout(_focusTimer);
            _focusTimer = null;
        }
        _dom.panel.classList.remove("is-open");
        _dom.panel.setAttribute("aria-hidden", "true");
        if (_dom.btnToggle) _dom.btnToggle.setAttribute("aria-expanded", "false");
    }

    function toggle() {
        if (_isOpen) close();
        else open();
    }

    function isOpen() {
        return _isOpen;
    }

    // ==================================================================
    // 渲染函式
    // ==================================================================
    function _renderHeaderBadge() {
        const count = _getActiveFilterCount();
        if (_dom.btnToggle) {
            const img = _dom.btnToggle.querySelector("img");
            if (count > 0 || _isOpen) {
                _dom.btnToggle.classList.add("active-tag");
                if (img) img.classList.remove("icon-star-inactive");
            } else {
                _dom.btnToggle.classList.remove("active-tag");
                if (img) img.classList.add("icon-star-inactive");
            }
        }
        if (_dom.badgeCount) {
            if (count > 0) {
                _dom.badgeCount.textContent = String(count);
                _dom.badgeCount.classList.add("show");
            } else {
                _dom.badgeCount.classList.remove("show");
            }
        }
        if (_dom.btnClearAll) {
            _dom.btnClearAll.disabled = !_hasAnyActiveCondition();
        }
    }

    function _renderQuickControls() {
        if (_dom.btnBookmark) {
            _dom.btnBookmark.classList.toggle("active", Boolean(_deps.getBookmarkFilter()));
        }
        if (_dom.btnNoCover) {
            _dom.btnNoCover.classList.toggle("active", _noCoverOnly);
        }
        if (_dom.btnDuplicates) {
            _dom.btnDuplicates.classList.toggle("active", _duplicatesOnly);
            _dom.btnDuplicates.setAttribute("aria-pressed", _duplicatesOnly ? "true" : "false");
        }
        if (_dom.fileTypeGroup) {
            const btns = _dom.fileTypeGroup.querySelectorAll(".filter-seg-btn");
            btns.forEach(function (btn) {
                btn.classList.toggle("active", (btn.dataset.fileType || "") === _fileType);
            });
        }
        if (_dom.tagModeGroup) {
            const btns = _dom.tagModeGroup.querySelectorAll(".filter-seg-btn");
            btns.forEach(function (btn) {
                btn.classList.toggle("active", btn.dataset.tagMode === _tagMode);
            });
        }
    }

    function _renderTabs() {
        let userCount = 0;
        let autoCount = 0;
        _definitions.forEach(function (t) {
            if (t.is_auto) autoCount += 1;
            else userCount += 1;
        });
        if (_dom.tabCountAll) _dom.tabCountAll.textContent = String(_definitions.length);
        if (_dom.tabCountUser) _dom.tabCountUser.textContent = String(userCount);
        if (_dom.tabCountAuto) _dom.tabCountAuto.textContent = String(autoCount);

        if (_dom.tagTabs) {
            const tabs = _dom.tagTabs.querySelectorAll(".filter-tab");
            tabs.forEach(function (tab) {
                tab.classList.toggle("active", tab.dataset.tab === _activeTab);
            });
        }
    }

    function _renderTagCloud() {
        if (!_dom.tagCloud) return;
        _dom.tagCloud.innerHTML = "";

        const kw = _tagSearch.trim().toLowerCase();
        const filtered = _definitions.filter(function (tag) {
            if (_activeTab === "user" && tag.is_auto) return false;
            if (_activeTab === "auto" && !tag.is_auto) return false;
            if (kw && tag.name.toLowerCase().indexOf(kw) < 0) return false;
            return true;
        });

        if (filtered.length === 0) {
            const empty = document.createElement("div");
            empty.className = "filter-tag-empty";
            empty.textContent = kw
                ? _t("tags.no_match", null, "無符合標籤")
                : _t("tags.no_tags", null, "尚無標籤");
            _dom.tagCloud.appendChild(empty);
            return;
        }

        // 排序：已選優先 → 漫畫數多優先 → 名稱字母序
        filtered.sort(function (a, b) {
            const aSel = _selectedTagIds.indexOf(a.id) >= 0 ? 0 : 1;
            const bSel = _selectedTagIds.indexOf(b.id) >= 0 ? 0 : 1;
            if (aSel !== bSel) return aSel - bSel;
            const aCnt = typeof a.count === "number" ? a.count : 0;
            const bCnt = typeof b.count === "number" ? b.count : 0;
            if (aCnt !== bCnt) return bCnt - aCnt;
            return a.name.localeCompare(b.name);
        });

        const frag = document.createDocumentFragment();
        filtered.forEach(function (tag) {
            const isSel = _selectedTagIds.indexOf(tag.id) >= 0;
            const chip = document.createElement("button");
            chip.type = "button";
            chip.className = "filter-tag-chip"
                + (tag.is_auto ? " auto-tag" : "")
                + (isSel ? " selected" : "");
            chip.dataset.tagId = tag.id;
            chip.setAttribute("aria-pressed", isSel ? "true" : "false");

            const nameEl = document.createElement("span");
            nameEl.className = "filter-tag-chip-name";
            nameEl.textContent = tag.name;
            chip.appendChild(nameEl);

            if (typeof tag.count === "number") {
                const cntEl = document.createElement("span");
                cntEl.className = "filter-tag-chip-count";
                cntEl.textContent = String(tag.count);
                chip.appendChild(cntEl);
            }

            chip.addEventListener("click", function () {
                _toggleTag(tag.id);
            });
            frag.appendChild(chip);
        });
        _dom.tagCloud.appendChild(frag);
    }

    function _createActiveChip(label, onRemove, extraClass) {
        const chip = document.createElement("span");
        chip.className = "active-filter-chip" + (extraClass ? " " + extraClass : "");

        const text = document.createElement("span");
        text.textContent = label;
        chip.appendChild(text);

        if (typeof onRemove === "function") {
            const btnX = document.createElement("button");
            btnX.type = "button";
            btnX.className = "active-filter-chip-x";
            btnX.textContent = "\u00D7";
            btnX.title = _t("tags.click_remove", null, "點擊移除");
            btnX.addEventListener("click", onRemove);
            chip.appendChild(btnX);
        }
        return chip;
    }

    function _renderActiveBar() {
        if (!_dom.activeBar || !_dom.activeChips) return;
        _dom.activeChips.innerHTML = "";

        const searchQ = (_deps.getSearchQuery() || "").trim();
        const isBookmarked = Boolean(_deps.getBookmarkFilter());
        const hasAny = _hasAnyActiveCondition();

        _dom.activeBar.hidden = !hasAny;
        if (!hasAny) return;

        const frag = document.createDocumentFragment();

        // 1. 搜尋關鍵字 Chip
        if (searchQ) {
            const label = _t("filter.chip_search", { q: searchQ }, "搜尋：「" + searchQ + "」");
            frag.appendChild(_createActiveChip(label, function () {
                if (typeof _deps.onClearSearch === "function") _deps.onClearSearch();
            }));
        }

        // 2. 書籤 Chip
        if (isBookmarked) {
            const label = "\u2605 " + _t("filter.bookmark_only", null, "僅顯示書籤");
            frag.appendChild(_createActiveChip(label, function () {
                if (typeof _deps.onSetBookmark === "function") _deps.onSetBookmark(false);
            }));
        }

        // 3. 檔案格式 Chip
        if (_fileType) {
            const typeKeyMap = {
                folder: ["filter.type_folder", "資料夾"],
                archive: ["filter.type_archive", "壓縮檔"],
                pdf: ["filter.type_pdf", "PDF"],
            };
            const pair = typeKeyMap[_fileType] || ["", _fileType];
            frag.appendChild(_createActiveChip(_t(pair[0], null, pair[1]), function () {
                _fileType = "";
                _renderAll();
                _emitChange();
            }));
        }

        // 4. 無封面 Chip
        if (_noCoverOnly) {
            frag.appendChild(_createActiveChip(_t("filter.no_cover_only", null, "無封面"), function () {
                _noCoverOnly = false;
                _renderAll();
                _emitChange();
            }));
        }

        // 4.5 重複漫畫 Chip
        if (_duplicatesOnly) {
            frag.appendChild(_createActiveChip(_t("filter.duplicates_only", null, "重複漫畫"), function () {
                _duplicatesOnly = false;
                _renderAll();
                _emitChange();
            }));
        }

        // 5. 多標籤時顯示可快速切換的 OR / AND 徽章
        if (_selectedTagIds.length > 1) {
            const modeChip = document.createElement("button");
            modeChip.type = "button";
            modeChip.className = "active-filter-chip active-filter-chip-mode";
            modeChip.textContent = _tagMode === "and"
                ? _t("filter.mode_and", null, "全部 (AND)")
                : _t("filter.mode_or", null, "任一 (OR)");
            modeChip.title = _t("filter.tag_mode_hint", null, "點擊切換多標籤比對方式");
            modeChip.addEventListener("click", function () {
                _setTagMode(_tagMode === "or" ? "and" : "or");
            });
            frag.appendChild(modeChip);
        }

        // 6. 已選標籤 Chips
        _selectedTagIds.forEach(function (tid) {
            const def = _findDef(tid);
            const name = def ? def.name : tid;
            const cls = def && def.is_auto ? "auto-tag" : "";
            frag.appendChild(_createActiveChip(name, function () {
                _toggleTag(tid);
            }, cls));
        });

        _dom.activeChips.appendChild(frag);
    }

    function _renderAll() {
        _renderHeaderBadge();
        _renderQuickControls();
        _renderTabs();
        _renderTagCloud();
        _renderActiveBar();
    }

    // ==================================================================
    // 狀態變更動作
    // ==================================================================
    function _toggleTag(tagId) {
        if (!tagId || typeof tagId !== "string") return;
        const idx = _selectedTagIds.indexOf(tagId);
        if (idx >= 0) {
            _selectedTagIds.splice(idx, 1);
        } else {
            _selectedTagIds.push(tagId);
        }
        _renderAll();
        _emitChange();
    }

    function _setTagMode(mode) {
        if (VALID_MODES.indexOf(mode) < 0 || mode === _tagMode) return;
        _tagMode = mode;
        _renderQuickControls();
        _renderActiveBar();
        if (_selectedTagIds.length > 1) {
            _emitChange();
        }
    }

    function _setFileType(ft) {
        if (VALID_FILE_TYPES.indexOf(ft) < 0 || ft === _fileType) return;
        _fileType = ft;
        _renderAll();
        _emitChange();
    }

    function selectSingleTag(tagId) {
        if (!tagId || typeof tagId !== "string") return;
        _selectedTagIds = [tagId];
        _renderAll();
        _emitChange();
    }

    function clearAll() {
        const hadSearch = Boolean((_deps.getSearchQuery() || "").trim());
        const hadBookmark = Boolean(_deps.getBookmarkFilter());

        _selectedTagIds = [];
        _fileType = "";
        _noCoverOnly = false;
        _duplicatesOnly = false;
        _tagSearch = "";
        if (_dom.tagSearch) _dom.tagSearch.value = "";
        if (_dom.tagSearchClear) _dom.tagSearchClear.hidden = true;

        if (hadBookmark && typeof _deps.onSetBookmark === "function") {
            _deps.onSetBookmark(false, true); // silent=true，避免重複 loadManga
        }
        if (hadSearch && typeof _deps.onClearSearch === "function") {
            _deps.onClearSearch(true); // silent=true，避免重複 loadManga
        }

        _renderAll();
        _emitChange();
    }

    function setDefinitions(defs) {
        _definitions = Array.isArray(defs) ? defs.slice() : [];
        // 移除已不存在於定義中的 tagId
        if (_selectedTagIds.length > 0) {
            const validIds = {};
            _definitions.forEach(function (d) { validIds[d.id] = true; });
            _selectedTagIds = _selectedTagIds.filter(function (id) { return Boolean(validIds[id]); });
        }
        if (_initialized) {
            _renderAll();
        }
    }

    function syncExternalState() {
        if (!_initialized) return;
        _renderHeaderBadge();
        _renderQuickControls();
        _renderActiveBar();
    }

    function getState() {
        return {
            tagIds: _selectedTagIds.slice(),
            tagMode: _tagMode,
            fileType: _fileType,
            noCoverOnly: _noCoverOnly,
            duplicatesOnly: _duplicatesOnly,
        };
    }

    function resetLocalFilters() {
        _selectedTagIds = [];
        _tagMode = "or";
        _fileType = "";
        _noCoverOnly = false;
        _duplicatesOnly = false;
        _tagSearch = "";
        if (_dom.tagSearch) _dom.tagSearch.value = "";
        if (_dom.tagSearchClear) _dom.tagSearchClear.hidden = true;
        if (_initialized) {
            _renderAll();
        }
    }

    // ==================================================================
    // 事件綁定與初始化
    // ==================================================================
    function _bindEvents() {
        if (_dom.btnToggle) {
            _dom.btnToggle.addEventListener("click", function () {
                toggle();
                _renderHeaderBadge();
            });
        }
        if (_dom.btnClose) {
            _dom.btnClose.addEventListener("click", function () {
                close();
                _renderHeaderBadge();
            });
        }
        if (_dom.btnClearAll) {
            _dom.btnClearAll.addEventListener("click", clearAll);
        }
        if (_dom.afbClearAll) {
            _dom.afbClearAll.addEventListener("click", clearAll);
        }
        if (_dom.btnBookmark) {
            _dom.btnBookmark.addEventListener("click", function () {
                if (typeof _deps.onSetBookmark === "function") {
                    _deps.onSetBookmark(!_deps.getBookmarkFilter());
                }
            });
        }
        if (_dom.btnNoCover) {
            _dom.btnNoCover.addEventListener("click", function () {
                _noCoverOnly = !_noCoverOnly;
                _renderAll();
                _emitChange();
            });
        }
        if (_dom.btnDuplicates) {
            _dom.btnDuplicates.addEventListener("click", function () {
                _duplicatesOnly = !_duplicatesOnly;
                _renderAll();
                _emitChange();
            });
        }
        if (_dom.fileTypeGroup) {
            _dom.fileTypeGroup.addEventListener("click", function (e) {
                const btn = e.target.closest(".filter-seg-btn");
                if (!btn) return;
                _setFileType(btn.dataset.fileType || "");
            });
        }
        if (_dom.tagModeGroup) {
            _dom.tagModeGroup.addEventListener("click", function (e) {
                const btn = e.target.closest(".filter-seg-btn");
                if (!btn) return;
                _setTagMode(btn.dataset.tagMode || "or");
            });
        }
        if (_dom.tagTabs) {
            _dom.tagTabs.addEventListener("click", function (e) {
                const tab = e.target.closest(".filter-tab");
                if (!tab) return;
                const nextTab = tab.dataset.tab;
                if (VALID_TABS.indexOf(nextTab) < 0 || nextTab === _activeTab) return;
                _activeTab = nextTab;
                _renderTabs();
                _renderTagCloud();
            });
        }
        if (_dom.tagSearch) {
            _dom.tagSearch.addEventListener("input", function () {
                _tagSearch = _dom.tagSearch.value || "";
                if (_dom.tagSearchClear) _dom.tagSearchClear.hidden = !_tagSearch;
                _renderTagCloud();
            });
            _dom.tagSearch.addEventListener("keydown", function (e) {
                if (e.key === "Escape") {
                    if (_tagSearch) {
                        e.stopPropagation();
                        _tagSearch = "";
                        _dom.tagSearch.value = "";
                        if (_dom.tagSearchClear) _dom.tagSearchClear.hidden = true;
                        _renderTagCloud();
                    }
                }
            });
        }
        if (_dom.tagSearchClear) {
            _dom.tagSearchClear.addEventListener("click", function () {
                _tagSearch = "";
                if (_dom.tagSearch) {
                    _dom.tagSearch.value = "";
                    _dom.tagSearch.focus();
                }
                _dom.tagSearchClear.hidden = true;
                _renderTagCloud();
            });
        }
    }

    function init(deps) {
        if (_initialized) return;
        if (deps && typeof deps === "object") {
            _deps = Object.assign({}, _deps, deps);
        }
        _cacheDom();
        _bindEvents();
        _initialized = true;
        _renderAll();
    }

    window.FilterPanel = {
        init: init,
        open: open,
        close: close,
        toggle: toggle,
        isOpen: isOpen,
        setDefinitions: setDefinitions,
        selectSingleTag: selectSingleTag,
        syncExternalState: syncExternalState,
        clearAll: clearAll,
        resetLocalFilters: resetLocalFilters,
        getState: getState,
    };
})();
