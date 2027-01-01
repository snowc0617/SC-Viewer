/**
 * SC-Viewer 書架管理模組 (Bookshelf)
 * ==================================
 * 管理頂欄左上角書架切換選單、無書架建立引導與自訂書架新增／重命名／刪除；
 * 單本漫畫加入／移出書架對話框委派給獨立模組 BookshelfAssign（遵守 J1 ≤ 1500 行）。
 */
(function () {
    "use strict";

    const OPEN_CLASS = "open";
    const ACTIVE_CLASS = "active";
    const FOCUS_DELAY_MS = 40;
    const MAX_SHELF_NAME_LEN = 50;

    let _deps = {
        apiCall: null,
        tt: function (key, params, fallback) { return fallback || key; },
        showToast: function () {},
        openOverlay: function () {},
        closeOverlay: function (el, cb) { if (typeof cb === "function") cb(); },
        onShelfSelect: null,
        onMembershipChanged: null,
        closeOtherMenus: null,
    };

    let _dom = {};
    let _initialized = false;
    let _shelves = [];        // [{ id, name, is_auto, count }]
    let _totalManga = 0;
    let _activeShelfId = "";
    let _formMode = "create"; // "create" | "rename"
    let _editingShelfId = null;
    let _deletingShelf = null;
    let _pendingReopenAssign = null;
    let _focusTimer = null;

    function _t(key, params, fallback) {
        return typeof _deps.tt === "function" ? _deps.tt(key, params, fallback) : (fallback || key);
    }

    function _el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function _onClick(els, handler) {
        els.forEach(function (el) { if (el) el.addEventListener("click", handler); });
    }

    function _cacheDom() {
        const byId = function (id) { return document.getElementById(id); };
        _dom = {
            btnShelf: byId("btn-bookshelf"),
            btnLabel: byId("bookshelf-btn-label"),
            menu: byId("bookshelf-menu"),
            menuList: byId("bookshelf-menu-list"),
            btnCreateFromMenu: byId("btn-bookshelf-create-menu"),
            ctxAddToShelf: byId("ctx-add-to-shelf"),
            previewAddToShelf: byId("preview-add-to-shelf"),

            modal: byId("bookshelf-modal"),
            modalBackdrop: byId("bookshelf-modal-backdrop"),
            modalClose: byId("bookshelf-modal-close"),
            modalTitle: byId("bookshelf-modal-title"),
            emptyNotice: byId("bookshelf-empty-notice"),
            modalDesc: byId("bookshelf-modal-desc"),
            nameInput: byId("bookshelf-name-input"),
            modalCancel: byId("bookshelf-modal-cancel"),
            modalConfirm: byId("bookshelf-modal-confirm"),
            modalStatus: byId("bookshelf-modal-status"),

            delModal: byId("bookshelf-delete-modal"),
            delBackdrop: byId("bookshelf-delete-backdrop"),
            delClose: byId("bookshelf-delete-close"),
            delDesc: byId("bookshelf-delete-desc"),
            delCancel: byId("bookshelf-delete-cancel"),
            delConfirm: byId("bookshelf-delete-confirm"),
            delStatus: byId("bookshelf-delete-status"),
        };
    }

    function _findShelf(shelfId) {
        if (!shelfId) return null;
        return _shelves.find(function (s) { return s.id === shelfId; }) || null;
    }

    function _clearFocusTimer() {
        if (_focusTimer !== null) {
            clearTimeout(_focusTimer);
            _focusTimer = null;
        }
    }

    function _showStatus(el, type, message) {
        if (!el) return;
        el.style.display = message ? "block" : "none";
        el.textContent = message || "";
        el.className = message ? ("cover-upload-status " + type) : "cover-upload-status";
    }

    function _makeIconSvg(kind) {
        if (kind === "folder") return '<img src="/icon/folder.svg" class="icon-svg-sm" alt="">';
        if (kind === "all") {
            return '<svg class="ui-svg ui-svg-sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>';
        }
        return '<svg class="ui-svg ui-svg-sm" viewBox="0 0 24 24" aria-hidden="true"><path d="m16 6 4 14"/><path d="M12 6v14"/><path d="M8 8v12"/><path d="M4 4v16"/></svg>';
    }

    function _syncEntryPoints() {
        const hasAny = _shelves.length > 0;
        if (_dom.ctxAddToShelf) _dom.ctxAddToShelf.hidden = !hasAny;
        if (_dom.previewAddToShelf) _dom.previewAddToShelf.hidden = !hasAny;
    }

    function _renderButton() {
        if (!_dom.btnShelf || !_dom.btnLabel) return;
        const active = _findShelf(_activeShelfId);
        _dom.btnShelf.classList.toggle(ACTIVE_CLASS, Boolean(active));
        _dom.btnLabel.textContent = active ? active.name : _t("shelf.btn_label", null, "書架");
        _dom.btnShelf.title = active
            ? _t("shelf.active_tooltip", { name: active.name }, "目前書架：" + active.name + "（點擊切換或管理）")
            : _t("shelf.btn_hint", null, "切換或管理書架");
    }

    function _applyShelves(nextShelves) {
        if (Array.isArray(nextShelves)) _shelves = nextShelves;
        _syncEntryPoints();
        _renderButton();
    }

    function _buildRowAction(icon, title, extraClass, onClick) {
        const btn = _el("button", "bookshelf-row-action-btn" + (extraClass ? " " + extraClass : ""));
        btn.type = "button";
        btn.title = title;
        btn.innerHTML = '<img src="/icon/' + icon + '" class="icon-svg-sm" alt="">';
        btn.addEventListener("click", function (e) {
            e.stopPropagation();
            closeMenu();
            onClick();
        });
        return btn;
    }

    function _renderMenu() {
        if (!_dom.menuList) return;
        _dom.menuList.innerHTML = "";
        const frag = document.createDocumentFragment();

        const allItem = _el("button", "popover-menu-item bookshelf-menu-item" + (!_activeShelfId ? " " + ACTIVE_CLASS : ""));
        allItem.type = "button";
        allItem.setAttribute("role", "menuitem");
        allItem.innerHTML = _makeIconSvg("all");
        allItem.appendChild(_el("span", "bookshelf-item-name", _t("shelf.all_manga", null, "全部漫畫")));
        allItem.appendChild(_el("span", "bookshelf-item-count", String(_totalManga)));
        allItem.addEventListener("click", function () { closeMenu(); selectShelf(""); });
        frag.appendChild(allItem);

        if (_shelves.length > 0) frag.appendChild(_el("div", "popover-menu-sep"));

        _shelves.forEach(function (shelf) {
            const isSel = shelf.id === _activeShelfId;
            const row = _el("div", "bookshelf-menu-row" + (isSel ? " " + ACTIVE_CLASS : ""));
            const btn = _el("button", "popover-menu-item bookshelf-menu-item" + (isSel ? " " + ACTIVE_CLASS : ""));
            btn.type = "button";
            btn.setAttribute("role", "menuitem");
            btn.innerHTML = _makeIconSvg(shelf.is_auto ? "folder" : "custom");

            const nameSpan = _el("span", "bookshelf-item-name", shelf.name);
            nameSpan.title = shelf.name;
            btn.appendChild(nameSpan);
            if (shelf.is_auto) btn.appendChild(_el("span", "bookshelf-auto-badge", _t("shelf.auto_badge", null, "資料夾")));
            btn.appendChild(_el("span", "bookshelf-item-count", String(shelf.count || 0)));
            btn.addEventListener("click", function () { closeMenu(); selectShelf(isSel ? "" : shelf.id); });
            row.appendChild(btn);

            if (!shelf.is_auto) {
                const actions = _el("div", "bookshelf-row-actions");
                actions.appendChild(_buildRowAction("square-pen.svg", _t("shelf.rename_btn", null, "重新命名"), "", function () { _openFormModal("rename", shelf); }));
                actions.appendChild(_buildRowAction("trash.svg", _t("shelf.delete_btn", null, "刪除書架"), "danger", function () { _openDeleteModal(shelf); }));
                row.appendChild(actions);
            }
            frag.appendChild(row);
        });
        _dom.menuList.appendChild(frag);
    }

    function openMenu() {
        if (!_dom.menu || !_dom.btnShelf) return;
        if (typeof _deps.closeOtherMenus === "function") _deps.closeOtherMenus();
        _renderMenu();
        _dom.menu.classList.add(OPEN_CLASS);
        _dom.btnShelf.setAttribute("aria-expanded", "true");
    }

    function closeMenu() {
        if (!_dom.menu) return;
        _dom.menu.classList.remove(OPEN_CLASS);
        if (_dom.btnShelf) _dom.btnShelf.setAttribute("aria-expanded", "false");
    }

    function isMenuOpen() {
        return Boolean(_dom.menu && _dom.menu.classList.contains(OPEN_CLASS));
    }

    function _openFormModal(mode, shelf, options) {
        if (!_dom.modal) return;
        const opts = options || {};
        _formMode = mode === "rename" ? "rename" : "create";
        _editingShelfId = shelf ? shelf.id : null;
        const isRename = _formMode === "rename";

        if (_dom.emptyNotice) _dom.emptyNotice.style.display = (opts.emptyPrompt && !isRename && _shelves.length === 0) ? "block" : "none";
        if (_dom.modalTitle) _dom.modalTitle.textContent = isRename ? _t("shelf.rename_title", null, "重新命名書架") : _t("shelf.create_title", null, "建立新書架");
        if (_dom.modalDesc) {
            _dom.modalDesc.textContent = isRename
                ? _t("shelf.rename_desc", { name: shelf ? shelf.name : "" }, "請輸入新的書架名稱")
                : _t("shelf.create_desc", null, "輸入書架名稱以分類收藏漫畫");
        }
        if (_dom.modalConfirm) {
            const label = isRename ? _t("modal.rename_confirm", null, "確認修改") : _t("shelf.create_confirm", null, "建立書架");
            _dom.modalConfirm.innerHTML = '<img src="/icon/check.svg" class="icon-svg-sm" alt=""><span>' + label + "</span>";
            _dom.modalConfirm.disabled = false;
        }
        if (_dom.nameInput) {
            _dom.nameInput.value = (isRename && shelf) ? shelf.name : "";
            _dom.nameInput.maxLength = MAX_SHELF_NAME_LEN;
        }
        _showStatus(_dom.modalStatus, "", "");

        _dom.modal.style.display = "flex";
        _deps.openOverlay(_dom.modal);
        _clearFocusTimer();
        _focusTimer = setTimeout(function () {
            _focusTimer = null;
            if (_dom.nameInput && _dom.modal && _dom.modal.style.display !== "none") {
                _dom.nameInput.focus();
                if (isRename) _dom.nameInput.select();
            }
        }, FOCUS_DELAY_MS);
    }

    function _closeFormModal() {
        if (!_dom.modal || _dom.modal.style.display === "none") return;
        _clearFocusTimer();
        const reopenManga = _pendingReopenAssign;
        _pendingReopenAssign = null;
        _deps.closeOverlay(_dom.modal, function () {
            _dom.modal.style.display = "none";
            if (_dom.nameInput) _dom.nameInput.value = "";
            _editingShelfId = null;
            _showStatus(_dom.modalStatus, "", "");
            if (reopenManga) openAssignModal(reopenManga);
        });
    }

    async function _handleFormSubmit() {
        if (!_dom.nameInput || !_deps.apiCall) return;
        const name = _dom.nameInput.value.trim();
        if (!name) {
            _showStatus(_dom.modalStatus, "error", _t("shelf.enter_name", null, "請輸入書架名稱"));
            _dom.nameInput.focus();
            return;
        }
        const isRename = _formMode === "rename" && _editingShelfId;
        if (_dom.modalConfirm) _dom.modalConfirm.disabled = true;
        _showStatus(_dom.modalStatus, "loading", isRename ? _t("shelf.renaming", null, "⏳ 正在重新命名…") : _t("shelf.creating", null, "⏳ 正在建立書架…"));

        try {
            const res = await _deps.apiCall(
                isRename ? "/shelves/" + encodeURIComponent(_editingShelfId) : "/shelves",
                { method: isRename ? "PUT" : "POST", body: JSON.stringify({ name: name }) }
            );
            if (res && res.success) {
                _applyShelves(res.shelves);
                _deps.showToast(
                    isRename
                        ? _t("shelf.toast_renamed", { name: name }, "✅ 書架已重新命名為「" + name + "」")
                        : _t("shelf.toast_created", { name: name }, "✅ 已建立書架「" + name + "」"),
                    "success"
                );
                _closeFormModal();
            }
        } catch (err) {
            _showStatus(_dom.modalStatus, "error", (err && err.message) || _t("shelf.action_failed", null, "操作失敗"));
        } finally {
            if (_dom.modalConfirm) _dom.modalConfirm.disabled = false;
        }
    }

    function _openDeleteModal(shelf) {
        if (!_dom.delModal || !shelf) return;
        _deletingShelf = shelf;
        if (_dom.delDesc) {
            _dom.delDesc.textContent = _t("shelf.delete_desc", { name: shelf.name }, "確定要刪除書架「" + shelf.name + "」嗎？此操作僅移除書架分類，不會刪除任何漫畫檔案。");
        }
        _showStatus(_dom.delStatus, "", "");
        if (_dom.delConfirm) _dom.delConfirm.disabled = false;
        _dom.delModal.style.display = "flex";
        _deps.openOverlay(_dom.delModal);
    }

    function _closeDeleteModal() {
        if (!_dom.delModal || _dom.delModal.style.display === "none") return;
        _deps.closeOverlay(_dom.delModal, function () {
            _dom.delModal.style.display = "none";
            _deletingShelf = null;
            _showStatus(_dom.delStatus, "", "");
        });
    }

    async function _handleDeleteConfirm() {
        if (!_deletingShelf || !_deps.apiCall) return;
        const target = _deletingShelf;
        if (_dom.delConfirm) _dom.delConfirm.disabled = true;
        _showStatus(_dom.delStatus, "loading", _t("modal.deleting", null, "⏳ 正在刪除…"));

        try {
            const res = await _deps.apiCall("/shelves/" + encodeURIComponent(target.id), { method: "DELETE" });
            if (res && res.success) {
                const wasActive = _activeShelfId === target.id;
                if (wasActive) _activeShelfId = "";
                _applyShelves(res.shelves);
                _closeDeleteModal();
                _deps.showToast(_t("shelf.toast_deleted", { name: target.name }, "已刪除書架「" + target.name + "」"), "success");
                if (wasActive && typeof _deps.onShelfSelect === "function") _deps.onShelfSelect("");
            } else {
                _showStatus(_dom.delStatus, "error", _t("shelf.action_failed", null, "操作失敗"));
            }
        } catch (err) {
            _showStatus(_dom.delStatus, "error", (err && err.message) || _t("shelf.action_failed", null, "操作失敗"));
        } finally {
            if (_dom.delConfirm) _dom.delConfirm.disabled = false;
        }
    }

    function openAssignModal(manga) {
        if (!manga || !manga.id) return;
        if (_shelves.length === 0) {
            _openFormModal("create", null, { emptyPrompt: true });
            return;
        }
        if (window.BookshelfAssign) BookshelfAssign.open(manga);
    }

    async function refresh(options) {
        if (!_deps.apiCall) return;
        const opts = options || {};
        try {
            const data = await _deps.apiCall("/shelves");
            if (!data) return;
            _totalManga = typeof data.total_manga === "number" ? data.total_manga : 0;
            _shelves = Array.isArray(data.shelves) ? data.shelves : [];

            let cleared = false;
            if (_activeShelfId && !_findShelf(_activeShelfId)) {
                _activeShelfId = "";
                cleared = true;
            }
            _syncEntryPoints();
            _renderButton();
            if (isMenuOpen()) {
                if (_shelves.length === 0) closeMenu();
                else _renderMenu();
            }
            if (cleared && !opts.silent && typeof _deps.onShelfSelect === "function") _deps.onShelfSelect("");
        } catch {
            // apiCall 已處理錯誤提示
        }
    }

    function selectShelf(shelfId, silent) {
        const nextId = typeof shelfId === "string" ? shelfId : "";
        if (nextId && !_findShelf(nextId)) return;
        if (_activeShelfId === nextId && !silent) return;
        _activeShelfId = nextId;
        _renderButton();
        if (!silent && typeof _deps.onShelfSelect === "function") _deps.onShelfSelect(_activeShelfId);
    }

    function isModalOpen() {
        return Boolean(
            (window.BookshelfAssign && BookshelfAssign.isOpen()) ||
            (_dom.delModal && _dom.delModal.style.display !== "none") ||
            (_dom.modal && _dom.modal.style.display !== "none")
        );
    }

    function closeTopModal() {
        if (window.BookshelfAssign && BookshelfAssign.isOpen()) { BookshelfAssign.close(); return true; }
        if (_dom.delModal && _dom.delModal.style.display !== "none") { _closeDeleteModal(); return true; }
        if (_dom.modal && _dom.modal.style.display !== "none") { _closeFormModal(); return true; }
        return false;
    }

    function refreshLocale() {
        _renderButton();
        if (isMenuOpen()) _renderMenu();
        if (window.BookshelfAssign && BookshelfAssign.isOpen()) BookshelfAssign.renderList();
    }

    function resetUI() {
        closeMenu();
        _clearFocusTimer();
        _shelves = [];
        _totalManga = 0;
        _activeShelfId = "";
        _pendingReopenAssign = null;
        if (_dom.modal && _dom.modal.style.display !== "none") _closeFormModal();
        if (_dom.delModal && _dom.delModal.style.display !== "none") _closeDeleteModal();
        if (window.BookshelfAssign && BookshelfAssign.isOpen()) BookshelfAssign.close();
        _syncEntryPoints();
        _renderButton();
    }

    function init(dependencies) {
        if (_initialized) return;
        _initialized = true;
        if (dependencies && typeof dependencies === "object") _deps = Object.assign(_deps, dependencies);
        _cacheDom();
        _syncEntryPoints();
        _renderButton();

        if (window.BookshelfAssign) {
            BookshelfAssign.init({
                apiCall: _deps.apiCall,
                tt: _deps.tt,
                showToast: _deps.showToast,
                openOverlay: _deps.openOverlay,
                closeOverlay: _deps.closeOverlay,
                getShelves: function () { return _shelves; },
                setShelves: _applyShelves,
                makeIconSvg: _makeIconSvg,
                onCreateRequested: function (manga) {
                    _pendingReopenAssign = manga;
                    _openFormModal("create", null, { emptyPrompt: false });
                },
                onMembershipChanged: _deps.onMembershipChanged,
            });
        }

        if (_dom.btnShelf) {
            _dom.btnShelf.addEventListener("click", function (e) {
                e.stopPropagation();
                if (_shelves.length === 0) {
                    closeMenu();
                    _openFormModal("create", null, { emptyPrompt: true });
                    return;
                }
                if (isMenuOpen()) closeMenu();
                else openMenu();
            });
        }
        if (_dom.btnCreateFromMenu) {
            _dom.btnCreateFromMenu.addEventListener("click", function (e) {
                e.stopPropagation();
                closeMenu();
                _openFormModal("create", null, { emptyPrompt: false });
            });
        }

        _onClick([_dom.modalClose, _dom.modalBackdrop, _dom.modalCancel], _closeFormModal);
        _onClick([_dom.modalConfirm], _handleFormSubmit);
        _onClick([_dom.delClose, _dom.delBackdrop, _dom.delCancel], _closeDeleteModal);
        _onClick([_dom.delConfirm], _handleDeleteConfirm);

        if (_dom.nameInput) {
            _dom.nameInput.addEventListener("keydown", function (e) {
                if (e.key === "Enter") { e.preventDefault(); _handleFormSubmit(); }
                else if (e.key === "Escape") { e.preventDefault(); _closeFormModal(); }
            });
        }

        document.addEventListener("click", function (e) {
            if (!isMenuOpen()) return;
            if (_dom.menu && _dom.menu.contains(e.target)) return;
            if (_dom.btnShelf && _dom.btnShelf.contains(e.target)) return;
            closeMenu();
        });
        window.addEventListener("scroll", function () { if (isMenuOpen()) closeMenu(); }, true);
    }

    window.Bookshelf = {
        init: init,
        refresh: refresh,
        selectShelf: selectShelf,
        getActiveShelfId: function () { return _activeShelfId; },
        getActiveShelf: function () { return _findShelf(_activeShelfId); },
        hasShelves: function () { return _shelves.length > 0; },
        openAssignModal: openAssignModal,
        closeMenu: closeMenu,
        isMenuOpen: isMenuOpen,
        isModalOpen: isModalOpen,
        closeTopModal: closeTopModal,
        refreshLocale: refreshLocale,
        resetUI: resetUI,
    };
})();
