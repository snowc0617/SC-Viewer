/**
 * SC-Viewer 網頁版目錄選擇器模組 (FolderBrowser)
 * ===============================================
 * 供無頭／Web 模式（Linux NAS / Docker）瀏覽伺服器端資料夾並選擇漫畫根目錄，
 * 取代無頭環境無法使用的 tkinter 原生資料夾對話框。
 *
 * 設計原則（遵守 AGENTS.md J1 / J2 / J4 / J6 / J8 / G1）：
 * - 獨立 IIFE 封裝，僅暴露 window.FolderBrowser
 * - 依賴注入 apiCall / tt / openOverlay / closeOverlay / onFolderSelected
 * - DOM 參考僅於 init() 快取一次
 * - 對話框開關統一走 openOverlay / closeOverlay（含退場動效與捲動鎖）
 */
(function () {
    "use strict";

    let _deps = {
        apiCall: null,
        tt: function (key, params, fallback) { return fallback || key; },
        openOverlay: null,
        closeOverlay: null,
        onFolderSelected: null,
    };

    let _dom = null;
    let _initialized = false;
    let _loading = false;
    let _loadSeq = 0;
    let _currentPath = "";
    let _parentPath = null;

    function _t(key, params, fallback) {
        if (typeof _deps.tt === "function") {
            return _deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    function _cacheDom() {
        if (_dom) return _dom;
        const modal = document.getElementById("folder-browser-modal");
        if (!modal) return null;

        _dom = {
            modal: modal,
            backdrop: document.getElementById("folder-browser-backdrop"),
            closeBtn: document.getElementById("folder-browser-close"),
            upBtn: document.getElementById("folder-browser-up"),
            currentPath: document.getElementById("folder-browser-path"),
            list: document.getElementById("folder-browser-list"),
            status: document.getElementById("folder-browser-status"),
            cancelBtn: document.getElementById("folder-browser-cancel"),
            confirmBtn: document.getElementById("folder-browser-confirm"),
        };
        return _dom;
    }

    function isOpen() {
        return Boolean(_dom && _dom.modal && _dom.modal.style.display !== "none");
    }

    function _setStatus(message, type) {
        if (!_dom || !_dom.status) return;
        if (!message) {
            _dom.status.style.display = "none";
            _dom.status.textContent = "";
            return;
        }
        _dom.status.style.display = "block";
        _dom.status.textContent = message;
        _dom.status.className = "cover-upload-status " + (type || "loading");
    }

    function _renderList(folders) {
        if (!_dom || !_dom.list) return;
        _dom.list.innerHTML = "";

        if (!Array.isArray(folders) || folders.length === 0) {
            const empty = document.createElement("div");
            empty.className = "folder-browser-empty";
            empty.textContent = _t("folder_browser.empty", null, "此目錄下沒有子資料夾");
            _dom.list.appendChild(empty);
            return;
        }

        const fragment = document.createDocumentFragment();
        folders.forEach(function (item) {
            if (!item || typeof item.path !== "string") return;
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "folder-browser-item";
            btn.title = item.path;

            const icon = document.createElement("img");
            icon.src = "/icon/folder.svg";
            icon.className = "icon-svg-sm";
            icon.alt = "";

            const label = document.createElement("span");
            label.className = "folder-browser-item-name";
            label.textContent = item.name || item.path;

            btn.appendChild(icon);
            btn.appendChild(label);
            btn.addEventListener("click", function () {
                _loadDirectory(item.path);
            });
            fragment.appendChild(btn);
        });
        _dom.list.appendChild(fragment);
    }

    async function _loadDirectory(targetPath) {
        if (!_dom || typeof _deps.apiCall !== "function") return;
        const seq = ++_loadSeq;
        _loading = true;
        if (_dom.upBtn) _dom.upBtn.disabled = true;
        if (_dom.confirmBtn) _dom.confirmBtn.disabled = true;
        _setStatus(_t("folder_browser.loading", null, "載入目錄清單…"), "loading");

        const query = targetPath ? "?path=" + encodeURIComponent(targetPath) : "";
        try {
            const data = await _deps.apiCall("/folders" + query);
            if (seq !== _loadSeq) return;
            if (!data) {
                throw new Error("empty_response");
            }
            _currentPath = data.current || "";
            _parentPath = typeof data.parent === "string" ? data.parent : null;

            if (_dom.currentPath) {
                _dom.currentPath.textContent = _currentPath;
                _dom.currentPath.title = _currentPath;
            }
            if (_dom.upBtn) _dom.upBtn.disabled = _parentPath === null;
            if (_dom.confirmBtn) _dom.confirmBtn.disabled = !_currentPath;

            _renderList(data.folders || []);
            _setStatus("", "");
        } catch (err) {
            if (seq !== _loadSeq) return;
            const detail = err && err.message && err.message !== "empty_response" ? "：" + err.message : "";
            _setStatus(
                _t("folder_browser.load_failed", null, "無法讀取目錄清單") + detail,
                "error"
            );
            if (_dom.upBtn) _dom.upBtn.disabled = _parentPath === null;
            if (_dom.confirmBtn) _dom.confirmBtn.disabled = !_currentPath;
        } finally {
            if (seq === _loadSeq) {
                _loading = false;
            }
        }
    }

    function open(initialPath) {
        if (!_dom || !_dom.modal) return;
        _loadSeq += 1;
        _loading = false;
        _currentPath = "";
        _parentPath = null;
        if (_dom.list) _dom.list.innerHTML = "";
        if (_dom.currentPath) _dom.currentPath.textContent = "";
        _dom.modal.style.display = "flex";
        if (typeof _deps.openOverlay === "function") {
            _deps.openOverlay(_dom.modal);
        }
        _loadDirectory(initialPath || "");
    }

    function close() {
        if (!_dom || !_dom.modal) return;
        _loadSeq += 1;
        _loading = false;
        const modal = _dom.modal;
        if (typeof _deps.closeOverlay === "function") {
            _deps.closeOverlay(modal, function () {
                modal.style.display = "none";
            });
        } else {
            modal.style.display = "none";
        }
    }

    function _handleConfirm() {
        if (!_currentPath || _loading) return;
        const selected = _currentPath;
        close();
        if (typeof _deps.onFolderSelected === "function") {
            _deps.onFolderSelected(selected);
        }
    }

    function _handleUp() {
        if (_parentPath === null || _loading) return;
        _loadDirectory(_parentPath);
    }

    function init(deps) {
        if (_initialized) return;
        if (deps && typeof deps === "object") {
            _deps = Object.assign({}, _deps, deps);
        }
        const dom = _cacheDom();
        if (!dom) return;

        if (dom.closeBtn) dom.closeBtn.addEventListener("click", close);
        if (dom.backdrop) dom.backdrop.addEventListener("click", close);
        if (dom.cancelBtn) dom.cancelBtn.addEventListener("click", close);
        if (dom.upBtn) dom.upBtn.addEventListener("click", _handleUp);
        if (dom.confirmBtn) dom.confirmBtn.addEventListener("click", _handleConfirm);

        _initialized = true;
    }

    window.FolderBrowser = {
        init: init,
        open: open,
        close: close,
        isOpen: isOpen,
    };
})();
