/**
 * SC-Viewer 標籤系統模組 (Tags Module) v1.5
 * =========================================
 * 標籤管理（新增/編輯/刪除/匯出/匯入）、Header 多標籤過濾 popup、
 * 預覽頁 combobox 標籤選擇。
 *
 * 設計原則（遵循 agent.md J1）：
 * - IIFE 封裝，暴露 window.Tags API
 * - 標籤顏色跟隨主題（使用 CSS var(--accent)）
 */

(function () {
    "use strict";

    function _tt(key, params, fallback) {
        if (window.I18n && typeof window.I18n.t === "function") {
            var v = window.I18n.t(key, params);
            if (v !== null) return v;
        }
        return fallback || key;
    }

    var _definitions = [];
    var _selectedTagIds = [];   // Header 過濾選中的 tag_id 陣列

    // ---- DOM 參考（延遲初始化） ----
    var _dom = {};

    function _ensureDom() {
        if (!_dom.tagsManageList) {
            _dom.tagsManageList     = document.getElementById("tags-manage-list");
            _dom.tagNewName         = document.getElementById("tag-new-name");
            _dom.btnTagAdd          = document.getElementById("btn-tag-add");
            _dom.btnTagsExport      = document.getElementById("btn-tags-export");
            _dom.btnTagsImport      = document.getElementById("btn-tags-import");
            _dom.tagsImportInput    = document.getElementById("tags-import-input");

            _dom.tagFilterWrapper   = document.getElementById("tag-filter-wrapper");
            _dom.btnTagFilter       = document.getElementById("btn-tag-filter");
            _dom.tagFilterPopup     = document.getElementById("tag-filter-popup");
            _dom.tagFilterCount     = document.getElementById("tag-filter-count");

            _dom.previewTagsList    = document.getElementById("preview-tags-list");
            _dom.previewTagsCombo   = document.getElementById("preview-tags-combo");
            _dom.previewTagsDropdown = document.getElementById("preview-tags-dropdown");
        }
    }

    function _api(endpoint, options) {
        if (typeof apiCall === "function") return apiCall(endpoint, options);
        return fetch("/api" + endpoint, options).then(function (r) {
            if (!r.ok) throw new Error(r.statusText);
            return r.json();
        });
    }

    function _showToast(msg, type) {
        if (typeof showToast === "function") showToast(msg, type);
    }

    // ==================================================================
    // 標籤定義載入
    // ==================================================================
    async function loadDefinitions() {
        try {
            var data = await _api("/tags/definitions");
            _definitions = (data && data.tags) ? data.tags : [];
        } catch (e) { _definitions = []; }
        return _definitions;
    }

    // ==================================================================
    // 徽章渲染（預覽頁）
    // ==================================================================
    function _createBadge(tag, removable, isAuto) {
        var span = document.createElement("span");
        span.className = "tag-badge" + (removable ? " removable" : "") + (isAuto ? " auto-tag" : "");
        if (!isAuto) span.style.backgroundColor = "";
        span.textContent = tag.name || tag;
        if (removable && tag.id) {
            span.title = _tt("tags.click_remove", null, "點擊移除");
        }
        // Badge 本體點擊 → 導回首頁依照此標籤過濾
        span.addEventListener("click", function (e) {
            e.stopPropagation();
            var tid = tag.id;
            // 自動標籤：從定義中按名稱查找 ID
            if (!tid && tag.name) {
                var found = _definitions.filter(function (d) { return d.name === tag.name; });
                if (found.length > 0) tid = found[0].id;
            }
            if (tid) _navigateToFilter(tid);
        });
        if (removable && tag.id) {
            var x = document.createElement("span");
            x.className = "tag-remove-x";
            x.textContent = "\u00D7";
            x.addEventListener("click", function (e) {
                e.stopPropagation();
                _removeTagFromCurrentManga(tag.id);
            });
            span.appendChild(x);
        }
        return span;
    }

    function _navigateToFilter(tagId) {
        _selectedTagIds = [tagId];
        _applyFilterState();
        buildFilterPopup();
        _notifyFilterChanged();
        if (typeof window._onTagNavigateToFilter === "function") {
            window._onTagNavigateToFilter();
        }
    }

    async function renderMangaTags(mangaId, containerEl) {
        if (!containerEl) return;
        _ensureDom();
        containerEl.innerHTML = "";
        try {
            var data = await _api("/manga/" + encodeURIComponent(mangaId) + "/tags");
            if (!data) { containerEl.innerHTML = ""; return; }
            var tags = data.tags || [];
            var autoTags = data.auto_tags || [];
            tags.forEach(function (t) { containerEl.appendChild(_createBadge(t, true, false)); });
            autoTags.forEach(function (n) { containerEl.appendChild(_createBadge({ name: n }, false, true)); });
            if (tags.length === 0 && autoTags.length === 0) {
                var hint = document.createElement("span");
                hint.style.cssText = "font-size:0.8rem;color:var(--text-muted);font-style:italic;";
                hint.textContent = _tt("tags.no_tags", null, "尚無標籤");
                containerEl.appendChild(hint);
            }
        } catch (e) { containerEl.innerHTML = ""; }
    }

    async function _removeTagFromCurrentManga(tagId) {
        var mangaId = window._previewMangaId;
        if (!mangaId) return;
        try {
            var data = await _api("/manga/" + encodeURIComponent(mangaId) + "/tags");
            if (!data) return;
            var ids = (data.tags || []).map(function (t) { return t.id; });
            var newIds = ids.filter(function (id) { return id !== tagId; });
            await _api("/manga/" + encodeURIComponent(mangaId) + "/tags", {
                method: "POST",
                body: JSON.stringify(newIds),
            });
            await loadDefinitions();
            _refreshPreviewTags(mangaId);
        } catch (e) { /* ignore */ }
    }

    async function _refreshPreviewTags(mangaId) {
        _ensureDom();
        if (_dom.previewTagsList) await renderMangaTags(mangaId, _dom.previewTagsList);
        _buildComboBox(mangaId);
    }

    // ==================================================================
    // 預覽頁 Combobox
    // ==================================================================
    async function _buildComboBox(mangaId) {
        _ensureDom();
        if (!_dom.previewTagsCombo || !_dom.previewTagsDropdown) return;

        var currentIds = [];
        try {
            var d = await _api("/manga/" + encodeURIComponent(mangaId) + "/tags");
            if (d && d.tags) currentIds = d.tags.map(function (t) { return t.id; });
        } catch (e) { /* ignore */ }

        _dom.previewTagsCombo._currentIds = currentIds;
        _dom.previewTagsCombo._mangaId = mangaId;
        _dom.previewTagsDropdown.innerHTML = "";
        _filterComboOptions();
    }

    function _filterComboOptions() {
        _ensureDom();
        var dropdown = _dom.previewTagsDropdown;
        var combo = _dom.previewTagsCombo;
        if (!dropdown || !combo) return;

        var kw = (combo.value || "").toLowerCase();
        var currentIds = combo._currentIds || [];
        dropdown.innerHTML = "";

        // 只顯示使用者自訂標籤（不含自動標籤）
        var userTags = _definitions.filter(function (t) { return !t.is_auto; });
        var filtered = userTags.filter(function (t) {
            if (currentIds.indexOf(t.id) >= 0) return false;
            if (kw && t.name.toLowerCase().indexOf(kw) < 0) return false;
            return true;
        });

        if (filtered.length === 0) {
            var empty = document.createElement("div");
            empty.className = "preview-tags-dropdown-empty";
            empty.textContent = kw ? _tt("tags.no_match", null, "無符合標籤") : _tt("tags.all_added", null, "所有標籤已加入");
            dropdown.appendChild(empty);
        } else {
            filtered.forEach(function (tag) {
                var item = document.createElement("div");
                item.className = "preview-tags-dropdown-item";
                item.textContent = tag.name;
                item.addEventListener("mousedown", function (e) {
                    e.preventDefault();
                    _addTagAndRefresh(combo._mangaId, tag.id);
                });
                dropdown.appendChild(item);
            });
        }
    }

    async function _addTagAndRefresh(mangaId, tagId) {
        if (!mangaId) return;
        _ensureDom();
        try {
            var d = await _api("/manga/" + encodeURIComponent(mangaId) + "/tags");
            var ids = (d && d.tags) ? d.tags.map(function (t) { return t.id; }) : [];
            if (ids.indexOf(tagId) >= 0) return;
            ids.push(tagId);
            await _api("/manga/" + encodeURIComponent(mangaId) + "/tags", {
                method: "POST", body: JSON.stringify(ids),
            });
            await loadDefinitions();
            _refreshPreviewTags(mangaId);
            if (_dom.previewTagsCombo) {
                _dom.previewTagsCombo.value = "";
                _dom.previewTagsDropdown.classList.remove("show");
            }
        } catch (e) { /* ignore */ }
    }

    function openComboDropdown() {
        _ensureDom();
        if (_dom.previewTagsDropdown) {
            _filterComboOptions();
            _dom.previewTagsDropdown.classList.add("show");
        }
    }

    function closeComboDropdown() {
        _ensureDom();
        if (_dom.previewTagsDropdown) _dom.previewTagsDropdown.classList.remove("show");
    }

    // ==================================================================
    // Header 多標籤過濾 Popup
    // ==================================================================
    async function buildFilterPopup() {
        _ensureDom();
        _bindCoreEvents();  // 確保漏斗按鈕點擊、popup 關閉等事件已綁定
        if (!_dom.tagFilterPopup || !_dom.tagFilterWrapper) return;

        _dom.tagFilterPopup.innerHTML = "";
        if (_definitions.length === 0) {
            _dom.tagFilterWrapper.style.display = "none";
            return;
        }
        _dom.tagFilterWrapper.style.display = "";

        // 搜尋框
        var searchEl = _dom.tagFilterPopup.querySelector(".tag-filter-popup-search");
        if (!searchEl) {
            var s = document.createElement("input");
            s.type = "text";
            s.className = "tag-filter-popup-search";
            s.placeholder = _tt("tags.search_placeholder", null, "搜尋標籤…");
            s.autocomplete = "off";
            s.addEventListener("input", function () { _filterPopupItems(); });
            _dom.tagFilterPopup.appendChild(s);
        }

        // 排序：已選排上方
        var sorted = _definitions.slice().sort(function (a, b) {
            var aSel = _selectedTagIds.indexOf(a.id) >= 0 ? 0 : 1;
            var bSel = _selectedTagIds.indexOf(b.id) >= 0 ? 0 : 1;
            return aSel - bSel || a.name.localeCompare(b.name);
        });

        _dom.tagFilterPopup._allItems = sorted;

        var listContainer = _dom.tagFilterPopup.querySelector("._popup-list");
        if (listContainer) listContainer.remove();
        listContainer = document.createElement("div");
        listContainer.className = "_popup-list";
        _dom.tagFilterPopup.appendChild(listContainer);

        sorted.forEach(function (tag) {
            var item = document.createElement("div");
            item.className = "tag-filter-popup-item";
            item.setAttribute("data-tag-id", tag.id);
            if (_selectedTagIds.indexOf(tag.id) >= 0) item.classList.add("selected");

            var check = document.createElement("span");
            check.className = "tag-filter-popup-check";
            if (_selectedTagIds.indexOf(tag.id) >= 0) check.textContent = "\u2713";
            item.appendChild(check);

            var label = document.createElement("span");
            label.textContent = tag.name;
            item.appendChild(label);

            item.addEventListener("click", function () {
                _toggleFilterTag(tag.id, item);
            });
            listContainer.appendChild(item);
        });

        // 清除按鈕
        var clear = _dom.tagFilterPopup.querySelector(".tag-filter-popup-clear");
        if (!clear) {
            clear = document.createElement("div");
            clear.className = "tag-filter-popup-clear";
            clear.textContent = _tt("tags.clear_filter", null, "清除篩選");
            _dom.tagFilterPopup.appendChild(clear);
        }
        clear.onclick = function () {
            _selectedTagIds = [];
            _applyFilterState();
            buildFilterPopup();
        };

        _applyFilterState();
    }

    function _filterPopupItems() {
        _ensureDom();
        var searchEl = _dom.tagFilterPopup && _dom.tagFilterPopup.querySelector(".tag-filter-popup-search");
        var kw = searchEl ? (searchEl.value || "").toLowerCase() : "";
        var items = _dom.tagFilterPopup.querySelectorAll(".tag-filter-popup-item");
        items.forEach(function (item) {
            var label = item.querySelector("span:last-child");
            if (!label) return;
            if (!kw || label.textContent.toLowerCase().indexOf(kw) >= 0) {
                item.style.display = "";
            } else {
                item.style.display = "none";
            }
        });
    }

    function _toggleFilterTag(tagId, itemEl) {
        var idx = _selectedTagIds.indexOf(tagId);
        if (idx >= 0) {
            _selectedTagIds.splice(idx, 1);
        } else {
            _selectedTagIds.push(tagId);
        }
        // 就地更新 UI（不重建整個 popup）
        if (itemEl) {
            var isSel = _selectedTagIds.indexOf(tagId) >= 0;
            if (isSel) itemEl.classList.add("selected");
            else itemEl.classList.remove("selected");
            var chk = itemEl.querySelector(".tag-filter-popup-check");
            if (chk) chk.textContent = isSel ? "\u2713" : "";
        }
        _applyFilterState();
        _notifyFilterChanged();
    }

    function _applyFilterState() {
        _ensureDom();
        if (_dom.btnTagFilter) {
            var img = _dom.btnTagFilter.querySelector("img");
            if (_selectedTagIds.length > 0) {
                _dom.btnTagFilter.classList.add("active-tag");
                if (img) img.classList.remove("icon-star-inactive");
            } else {
                _dom.btnTagFilter.classList.remove("active-tag");
                if (img) img.classList.add("icon-star-inactive");
            }
        }
        if (_dom.tagFilterCount) {
            if (_selectedTagIds.length > 0) {
                _dom.tagFilterCount.textContent = _selectedTagIds.length;
                _dom.tagFilterCount.classList.add("show");
            } else {
                _dom.tagFilterCount.classList.remove("show");
            }
        }
    }

    function toggleFilterPopup() {
        _ensureDom();
        if (!_dom.tagFilterPopup) return;
        var isOpen = _dom.tagFilterPopup.classList.contains("show");
        if (isOpen) {
            _dom.tagFilterPopup.classList.remove("show");
        } else {
            buildFilterPopup();
            _dom.tagFilterPopup.classList.add("show");
        }
    }

    function closeFilterPopup() {
        _ensureDom();
        if (_dom.tagFilterPopup) _dom.tagFilterPopup.classList.remove("show");
    }

    function _notifyFilterChanged() {
        if (typeof window._onTagFilterChanged === "function") {
            window._onTagFilterChanged();
        }
    }

    function getSelectedTagIds() {
        return _selectedTagIds.slice();
    }

    // ==================================================================
    // 設定面板：標籤管理
    // ==================================================================
    function _renderTagManageList() {
        _ensureDom();
        if (!_dom.tagsManageList) return;
        _dom.tagsManageList.innerHTML = "";
        // 只顯示使用者自訂標籤（排除自動標籤）
        var userTags = _definitions.filter(function (t) { return !t.is_auto; });
        if (userTags.length === 0) {
            var empty = document.createElement("span");
            empty.className = "tags-manage-empty";
            empty.textContent = _tt("tags.no_custom", null, "尚無自訂標籤");
            _dom.tagsManageList.appendChild(empty);
            return;
        }
        userTags.forEach(function (tag) {
            var item = document.createElement("div");
            item.className = "tag-manage-item";
            var badge = _createBadge(tag, false, false);
            item.appendChild(badge);

            var editBtn = document.createElement("button");
            editBtn.className = "tag-manage-btn";
            editBtn.textContent = "\u270E";
            editBtn.title = _tt("tags.edit", null, "編輯");
            editBtn.addEventListener("click", function () { _startEditTag(tag, item); });
            item.appendChild(editBtn);

            var delBtn = document.createElement("button");
            delBtn.className = "tag-manage-btn";
            delBtn.textContent = "\u2715";
            delBtn.title = _tt("tags.delete", null, "刪除");
            delBtn.addEventListener("click", function () { _deleteTag(tag.id); });
            item.appendChild(delBtn);

            _dom.tagsManageList.appendChild(item);
        });
    }

    function _startEditTag(tag, itemEl) {
        var input = document.createElement("input");
        input.type = "text";
        input.className = "tag-manage-edit-input";
        input.value = tag.name;
        input.maxLength = 30;

        var saveBtn = document.createElement("button");
        saveBtn.className = "tag-manage-btn";
        saveBtn.textContent = "\u2713";
        var cancelBtn = document.createElement("button");
        cancelBtn.className = "tag-manage-btn";
        cancelBtn.textContent = "\u2715";

        while (itemEl.firstChild) itemEl.removeChild(itemEl.firstChild);
        itemEl.appendChild(input);
        itemEl.appendChild(saveBtn);
        itemEl.appendChild(cancelBtn);
        input.focus();
        input.select();

        function finish() { _renderTagManageList(); }

        saveBtn.addEventListener("click", async function () {
            var n = input.value.trim();
            if (!n) return;
            try {
                await _api("/tags/definition/" + encodeURIComponent(tag.id), {
                    method: "PUT", body: JSON.stringify({ name: n }),
                });
                await loadDefinitions();
                finish();
                _showToast(_tt("tags.toast_updated", null, "標籤已更新"), "success");
            } catch (e) { /* ignore */ }
        });
        cancelBtn.addEventListener("click", finish);
        input.addEventListener("keydown", function (e) {
            if (e.key === "Enter") saveBtn.click();
            if (e.key === "Escape") cancelBtn.click();
        });
    }

    async function _deleteTag(tagId) {
        try {
            await _api("/tags/definition/" + encodeURIComponent(tagId), { method: "DELETE" });
            await loadDefinitions();
            _renderTagManageList();
            buildFilterPopup();
        } catch (e) { /* ignore */ }
    }

    async function _addTagFromSettings() {
        _ensureDom();
        var name = (_dom.tagNewName && _dom.tagNewName.value || "").trim();
        if (!name) { _showToast(_tt("tags.toast_enter_name", null, "請輸入標籤名稱"), "error"); return; }
        try {
            await _api("/tags/definition", { method: "POST", body: JSON.stringify({ name: name }) });
            await loadDefinitions();
            _renderTagManageList();
            buildFilterPopup();
            if (_dom.tagNewName) _dom.tagNewName.value = "";
            _showToast(_tt("tags.toast_added", null, "標籤已新增"), "success");
        } catch (err) {
            _showToast((err.message || _tt("tags.toast_add_failed", null, "新增失敗")), "error");
        }
    }

    function _exportTags() { window.open("/api/tags/export", "_blank"); }
    function _triggerImport() { _ensureDom(); if (_dom.tagsImportInput) _dom.tagsImportInput.click(); }

    async function _handleImportFile(event) {
        var file = event.target.files[0];
        if (!file) return;
        try {
            var fd = new FormData(); fd.append("file", file);
            var r = await fetch("/api/tags/import", { method: "POST", body: fd });
            if (!r.ok) throw new Error((await r.json().catch(function(){return{};})).detail || _tt("tags.toast_import_failed", null, "匯入失敗"));
            var result = await r.json();
            await loadDefinitions();
            _renderTagManageList();
            buildFilterPopup();
            _showToast((result.message || _tt("tags.toast_imported", null, "匯入完成")), "success");
        } catch (err) { _showToast((err.message || _tt("tags.toast_import_failed", null, "匯入失敗")), "error"); }
        if (_dom.tagsImportInput) _dom.tagsImportInput.value = "";
    }

    // ==================================================================
    // 事件綁定
    // ==================================================================
    function _bindCoreEvents() {
        _ensureDom();
        // Header 過濾漏斗按鈕 — 點擊切換 popup
        if (_dom.btnTagFilter && !_dom.btnTagFilter._bound) {
            _dom.btnTagFilter._bound = true;
            _dom.btnTagFilter.addEventListener("click", function (e) { e.stopPropagation(); toggleFilterPopup(); });
        }

        // 點擊 popup 外部區域關閉
        if (!_dom._globalClickBound) {
            _dom._globalClickBound = true;
            document.addEventListener("click", function (e) {
                if (_dom.tagFilterPopup && _dom.tagFilterPopup.classList.contains("show")) {
                    if (!_dom.tagFilterWrapper.contains(e.target)) closeFilterPopup();
                }
                if (_dom.previewTagsDropdown && _dom.previewTagsDropdown.classList.contains("show")) {
                    if (!_dom.previewTagsAddRowEl) _dom.previewTagsAddRowEl = document.getElementById("preview-tags-add-row");
                    if (_dom.previewTagsAddRowEl && !_dom.previewTagsAddRowEl.contains(e.target)) closeComboDropdown();
                }
            });
        }

        // 預覽頁 combobox — 聚焦展開、輸入過濾
        if (_dom.previewTagsCombo && !_dom.previewTagsCombo._bound) {
            _dom.previewTagsCombo._bound = true;
            _dom.previewTagsCombo.addEventListener("focus", function () { openComboDropdown(); });
            _dom.previewTagsCombo.addEventListener("input", function () { _filterComboOptions(); });
            _dom.previewTagsCombo.addEventListener("keydown", function (e) {
                if (e.key === "Escape") closeComboDropdown();
            });
        }
    }

    function bindSettingsEvents() {
        _ensureDom();
        if (_dom.btnTagAdd && !_dom.btnTagAdd._bound) {
            _dom.btnTagAdd._bound = true;
            _dom.btnTagAdd.addEventListener("click", _addTagFromSettings);
        }
        if (_dom.tagNewName && !_dom.tagNewName._bound) {
            _dom.tagNewName._bound = true;
            _dom.tagNewName.addEventListener("keydown", function (e) { if (e.key === "Enter") _addTagFromSettings(); });
        }
        if (_dom.btnTagsExport && !_dom.btnTagsExport._bound) {
            _dom.btnTagsExport._bound = true;
            _dom.btnTagsExport.addEventListener("click", _exportTags);
        }
        if (_dom.btnTagsImport && !_dom.btnTagsImport._bound) {
            _dom.btnTagsImport._bound = true;
            _dom.btnTagsImport.addEventListener("click", _triggerImport);
        }
        if (_dom.tagsImportInput && !_dom.tagsImportInput._bound) {
            _dom.tagsImportInput._bound = true;
            _dom.tagsImportInput.addEventListener("change", _handleImportFile);
        }
    }

    // ==================================================================
    // 初始化
    // ==================================================================
    async function initSettingsPanel() {
        _ensureDom();
        bindSettingsEvents();
        await loadDefinitions();
        _renderTagManageList();
        buildFilterPopup();
    }

    async function refreshAfterFolderScan() {
        _ensureDom();
        await loadDefinitions();
        buildFilterPopup();
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    window.Tags = {
        initSettingsPanel: initSettingsPanel,
        refreshAfterFolderScan: refreshAfterFolderScan,
        renderMangaTags: renderMangaTags,
        _buildComboBox: _buildComboBox,
        _buildFilterPopup: buildFilterPopup,
        getSelectedTagIds: getSelectedTagIds,
        loadDefinitions: loadDefinitions,
        addTagToManga: _addTagAndRefresh,
    };

})();
