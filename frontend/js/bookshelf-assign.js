/**
 * SC-Viewer 加入書架核取對話框模組 (BookshelfAssign)
 * ==================================================
 * 負責右鍵選單與詳情頁觸發的「加入書架」對話框（#shelf-assign-modal），
 * 以核取清單即時切換單部漫畫在各書架（含資料夾預設與自訂書架）的收錄狀態。
 *
 * 設計原則（遵循 AGENTS.md J1 / J2 / J4 / J5 / J6 / J8 / G1）：
 * - 獨立 IIFE 模組，僅暴露 window.BookshelfAssign，由 bookshelf.js 協調呼叫
 */
(function () {
    "use strict";

    const SWITCH_DELAY_MS = 150;

    let _deps = {
        apiCall: null,
        tt: function (key, params, fallback) { return fallback || key; },
        showToast: function () {},
        openOverlay: function () {},
        closeOverlay: function (el, cb) { if (typeof cb === "function") cb(); },
        getShelves: function () { return []; },
        setShelves: function () {},
        makeIconSvg: function () { return ""; },
        onCreateRequested: null,
        onMembershipChanged: null,
    };

    let _dom = {};
    let _initialized = false;
    let _manga = null;
    let _shelfIds = new Set();
    let _loadSeq = 0;

    function _t(key, params, fallback) {
        return typeof _deps.tt === "function" ? _deps.tt(key, params, fallback) : (fallback || key);
    }

    function _cacheDom() {
        _dom = {
            modal: document.getElementById("shelf-assign-modal"),
            backdrop: document.getElementById("shelf-assign-backdrop"),
            closeBtn: document.getElementById("shelf-assign-close"),
            mangaName: document.getElementById("shelf-assign-manga-name"),
            list: document.getElementById("shelf-assign-list"),
            status: document.getElementById("shelf-assign-status"),
            createBtn: document.getElementById("shelf-assign-create-btn"),
            doneBtn: document.getElementById("shelf-assign-done-btn"),
        };
    }

    function _showStatus(type, message) {
        if (!_dom.status) return;
        if (!message) {
            _dom.status.style.display = "none";
            _dom.status.textContent = "";
            _dom.status.className = "cover-upload-status";
            return;
        }
        _dom.status.style.display = "block";
        _dom.status.textContent = message;
        _dom.status.className = "cover-upload-status " + type;
    }

    function renderList() {
        if (!_dom.list) return;
        _dom.list.innerHTML = "";
        const shelves = _deps.getShelves();

        if (!shelves || shelves.length === 0) {
            const empty = document.createElement("div");
            empty.className = "shelf-assign-empty";
            empty.textContent = _t("shelf.empty_notice", null, "目前尚無書架，請先建立書架。");
            _dom.list.appendChild(empty);
            return;
        }

        const frag = document.createDocumentFragment();
        shelves.forEach(function (shelf) {
            const checked = _shelfIds.has(shelf.id);
            const item = document.createElement("label");
            item.className = "shelf-assign-item" + (checked ? " is-checked" : "");

            const checkbox = document.createElement("input");
            checkbox.type = "checkbox";
            checkbox.className = "shelf-assign-checkbox";
            checkbox.checked = checked;
            checkbox.dataset.shelfId = shelf.id;

            const iconWrap = document.createElement("span");
            iconWrap.className = "shelf-assign-icon";
            iconWrap.innerHTML = _deps.makeIconSvg(shelf.is_auto ? "folder" : "custom");

            const nameSpan = document.createElement("span");
            nameSpan.className = "shelf-assign-name";
            nameSpan.textContent = shelf.name;

            item.appendChild(checkbox);
            item.appendChild(iconWrap);
            item.appendChild(nameSpan);

            if (shelf.is_auto) {
                const badge = document.createElement("span");
                badge.className = "bookshelf-auto-badge";
                badge.textContent = _t("shelf.auto_badge", null, "資料夾");
                item.appendChild(badge);
            }

            const countSpan = document.createElement("span");
            countSpan.className = "bookshelf-item-count";
            countSpan.textContent = String(shelf.count || 0);
            item.appendChild(countSpan);

            checkbox.addEventListener("change", function () {
                _handleToggle(shelf, checkbox);
            });
            frag.appendChild(item);
        });
        _dom.list.appendChild(frag);
    }

    async function _handleToggle(shelf, checkbox) {
        if (!_manga || !_deps.apiCall) return;
        const target = _manga;
        const willAdd = checkbox.checked;
        checkbox.disabled = true;
        _showStatus("", "");

        try {
            const res = await _deps.apiCall(
                "/shelves/" + encodeURIComponent(shelf.id) + "/manga/" + encodeURIComponent(target.id),
                { method: willAdd ? "POST" : "DELETE" }
            );
            if (res && res.success) {
                if (Array.isArray(res.shelves)) {
                    _deps.setShelves(res.shelves);
                }
                if (Array.isArray(res.shelf_ids)) {
                    _shelfIds = new Set(res.shelf_ids);
                } else if (willAdd) {
                    _shelfIds.add(shelf.id);
                } else {
                    _shelfIds.delete(shelf.id);
                }
                renderList();
                _deps.showToast(
                    willAdd
                        ? _t("shelf.toast_added", { shelf: shelf.name }, "✅ 已加入書架「" + shelf.name + "」")
                        : _t("shelf.toast_removed", { shelf: shelf.name }, "已移出書架「" + shelf.name + "」"),
                    "success"
                );
                if (typeof _deps.onMembershipChanged === "function") {
                    _deps.onMembershipChanged(shelf.id, target.id, willAdd);
                }
            } else {
                checkbox.checked = !willAdd;
                checkbox.disabled = false;
            }
        } catch (err) {
            checkbox.checked = !willAdd;
            checkbox.disabled = false;
            _showStatus("error", (err && err.message) || _t("shelf.action_failed", null, "操作失敗"));
        }
    }

    async function open(manga) {
        if (!manga || !manga.id || !_dom.modal || !_deps.apiCall) return;
        _manga = { id: manga.id, name: manga.name || "" };
        _shelfIds = new Set();
        const seq = ++_loadSeq;

        if (_dom.mangaName) {
            _dom.mangaName.textContent = _manga.name;
            _dom.mangaName.title = _manga.name;
        }
        if (_dom.list) {
            _dom.list.innerHTML = '<div class="shelf-assign-loading"><div class="spinner"></div></div>';
        }
        _showStatus("", "");

        _dom.modal.style.display = "flex";
        _deps.openOverlay(_dom.modal);

        try {
            const data = await _deps.apiCall("/manga/" + encodeURIComponent(_manga.id) + "/shelves");
            if (seq !== _loadSeq || !_manga || _manga.id !== manga.id) return;
            if (data) {
                if (Array.isArray(data.shelves)) _deps.setShelves(data.shelves);
                _shelfIds = new Set(Array.isArray(data.shelf_ids) ? data.shelf_ids : []);
                renderList();
            }
        } catch (err) {
            if (seq !== _loadSeq) return;
            _showStatus("error", (err && err.message) || _t("shelf.load_failed", null, "載入書架資訊失敗"));
        }
    }

    function close() {
        if (!_dom.modal || _dom.modal.style.display === "none") return;
        _loadSeq += 1;
        _deps.closeOverlay(_dom.modal, function () {
            _dom.modal.style.display = "none";
            _manga = null;
            _shelfIds = new Set();
            if (_dom.list) _dom.list.innerHTML = "";
            _showStatus("", "");
        });
    }

    function isOpen() {
        return Boolean(_dom.modal && _dom.modal.style.display !== "none");
    }

    function init(dependencies) {
        if (_initialized) return;
        _initialized = true;
        if (dependencies && typeof dependencies === "object") {
            _deps = Object.assign(_deps, dependencies);
        }
        _cacheDom();

        if (_dom.closeBtn) _dom.closeBtn.addEventListener("click", close);
        if (_dom.backdrop) _dom.backdrop.addEventListener("click", close);
        if (_dom.doneBtn) _dom.doneBtn.addEventListener("click", close);
        if (_dom.createBtn) {
            _dom.createBtn.addEventListener("click", function () {
                const target = _manga ? { id: _manga.id, name: _manga.name } : null;
                close();
                setTimeout(function () {
                    if (typeof _deps.onCreateRequested === "function") {
                        _deps.onCreateRequested(target);
                    }
                }, SWITCH_DELAY_MS);
            });
        }
    }

    window.BookshelfAssign = {
        init: init,
        open: open,
        close: close,
        isOpen: isOpen,
        renderList: renderList,
    };
})();
