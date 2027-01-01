/**
 * SC-Viewer 右鍵選單模組（v1.5.3）
 * ==================================
 * 在漫畫卡片上點擊右鍵時顯示自訂操作選單。
 *
 * 設計原則：
 * - IIFE 封裝，僅暴露 window.ContextMenu 命名空間
 * - 選單項目：修改標題、更換封面、刪除
 */

(function () {
    "use strict";

    var _menu = null;
    var _currentMangaId = null;
    var _onAddToShelf = null;
    var _onRename = null;
    var _onDelete = null;
    var _onCoverChange = null;

    function _ensureMenu() {
        if (_menu) return;
        _menu = document.getElementById("context-menu");
    }

    /**
     * 顯示右鍵選單
     * @param {string} mangaId - 漫畫 ID
     * @param {number} x - 像素 X 座標
     * @param {number} y - 像素 Y 座標
     */
    function show(mangaId, x, y) {
        _ensureMenu();
        if (!_menu) return;
        _currentMangaId = mangaId;

        // 取消殘留的退場狀態，避免快速重開時卡在透明（v0.7.13）
        if (window.Motion) Motion.abort(_menu);

        // 確保選單不超出視窗邊界
        var menuW = _menu.offsetWidth || 180;
        var menuH = _menu.offsetHeight || 130;
        var winW = window.innerWidth;
        var winH = window.innerHeight;
        if (x + menuW > winW) x = winW - menuW - 8;
        if (y + menuH > winH) y = winH - menuH - 8;

        _menu.style.display = "block";
        _menu.style.left = x + "px";
        _menu.style.top = y + "px";
    }

    /**
     * 隱藏選單（v0.7.13：加上退場動效；動畫結束後才設 display:none）
     * @param {boolean} [instant] - true 時略過動效（例如選單已被捲動推出視窗）
     */
    function hide(instant) {
        if (!_menu) return;
        var menu = _menu;
        _currentMangaId = null;

        var cleanup = function () {
            menu.style.display = "none";
        };

        if (window.Motion && !instant) {
            Motion.exit(menu, cleanup, Motion.EXIT_POPUP_MS);
        } else {
            if (window.Motion) Motion.abort(menu);
            cleanup();
        }
    }

    function _handleAddToShelf() {
        var id = _currentMangaId;
        hide();
        if (_onAddToShelf && id) _onAddToShelf(id);
    }

    function _handleRename() {
        var id = _currentMangaId;
        hide();
        if (_onRename && id) _onRename(id);
    }

    function _handleDelete() {
        var id = _currentMangaId;
        hide();
        if (_onDelete && id) _onDelete(id);
    }

    function _handleCoverChange() {
        var id = _currentMangaId;
        hide();
        if (_onCoverChange && id) _onCoverChange(id);
    }

    /**
     * 初始化選單事件（僅需呼叫一次）
     * @param {{onRename: function, onCoverChange: function, onDelete: function}} callbacks
     */
    function init(callbacks) {
        _ensureMenu();
        if (!_menu || _menu._bound) return;
        _menu._bound = true;

        _onAddToShelf = (callbacks && callbacks.onAddToShelf) || null;
        _onRename = (callbacks && callbacks.onRename) || null;
        _onCoverChange = (callbacks && callbacks.onCoverChange) || null;
        _onDelete = (callbacks && callbacks.onDelete) || null;

        var btnAddToShelf = document.getElementById("ctx-add-to-shelf");
        var btnRename = document.getElementById("ctx-rename");
        var btnCoverChange = document.getElementById("ctx-change-cover");
        var btnDelete = document.getElementById("ctx-delete");
        if (btnAddToShelf) btnAddToShelf.addEventListener("click", _handleAddToShelf);
        if (btnRename) btnRename.addEventListener("click", _handleRename);
        if (btnCoverChange) btnCoverChange.addEventListener("click", _handleCoverChange);
        if (btnDelete) btnDelete.addEventListener("click", _handleDelete);

        // 點擊選單外部關閉
        document.addEventListener("click", function (e) {
            if (_menu && _menu.style.display === "block") {
                if (!_menu.contains(e.target)) hide();
            }
        });

        // ESC 關閉
        document.addEventListener("keydown", function (e) {
            if (e.key === "Escape") hide();
        });

        // 捲動時隱藏（避免選單位置錯位）— 捲動時直接收合，不播退場動效，
        // 否則選單會「一邊捲走一邊淡出」而與畫面脫節
        document.addEventListener("scroll", function () { hide(true); }, true);
    }

    window.ContextMenu = {
        show: show,
        hide: hide,
        init: init,
    };

})();
