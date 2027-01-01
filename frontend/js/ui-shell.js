/**
 * SC-Viewer 介面外殼互動模組 (UiShell) — v0.7.19
 * ================================================
 * 遵循 AGENTS.md J1 / J2 / J5 / J8 / G1：將新版頁首選單、自訂排序選單、
 * 封面密度切換、詳情頁更多選單與設定頁主題色塊選擇器拆分為獨立 IIFE 模組，
 * 避免 app.js 繼續膨脹。
 *
 * 公開 API：window.UiShell
 *   - init({ onSortChange, onThemeChange, getSort, getTheme })
 *   - syncSort(sortValue)
 *   - syncTheme(themeName)
 *   - closeAllMenus()
 *   - hasOpenMenu()
 */
(function () {
    "use strict";

    /** 封面密度三檔（對應 CSS 變數 --card-min-w 的 px 值） */
    const DENSITY_PRESETS = {
        compact: 148,
        normal: 186,
        large: 238,
    };
    const DEFAULT_DENSITY = "normal";
    const OPEN_CLASS = "open";
    const ACTIVE_CLASS = "active";
    const TOGGLE_ALL_COMMAND = "--toggle-all";
    const SUPPORTS_INVOKER_COMMANDS =
        typeof HTMLButtonElement !== "undefined" &&
        Object.prototype.hasOwnProperty.call(HTMLButtonElement.prototype, "commandForElement");

    /** 排序值與對應翻譯鍵（與 index.html 的 #sort-select 選項同步） */
    const SORT_I18N_KEYS = {
        name: "header.sort_name_opt",
        date_modified: "header.sort_date_opt",
        file_count: "header.sort_count_opt",
        random: "header.sort_random_opt",
    };

    let _deps = {
        onSortChange: null,
        onThemeChange: null,
    };

    let _dom = {};
    let _initialized = false;
    let _currentDensity = DEFAULT_DENSITY;
    let _currentSort = "name";
    let _currentTheme = "dark";

    function _cacheDom() {
        _dom = {
            btnMoreMenu: document.getElementById("btn-more-menu"),
            moreMenu: document.getElementById("more-menu"),
            btnSortMenu: document.getElementById("btn-sort-menu"),
            sortMenu: document.getElementById("sort-menu"),
            sortLabel: document.getElementById("sort-current-label"),
            densitySwitch: document.getElementById("density-switch"),
            previewMoreBtn: document.getElementById("preview-more-btn"),
            previewMoreMenu: document.getElementById("preview-more-menu"),
            themeSwatches: document.getElementById("settings-theme-swatches"),
            settingsSections: document.getElementById("settings-sections"),
            settingsToggleAll: document.getElementById("settings-toggle-all"),
        };
    }

    /** 取得設定對話框內所有頂層可折疊分類 */
    function _getSettingsGroups() {
        if (!_dom.settingsSections) return [];
        return Array.prototype.slice.call(
            _dom.settingsSections.querySelectorAll(":scope > details.settings-group")
        );
    }

    /** 同步設定頁「全部展開／全部收合」按鈕的 aria-expanded 狀態 */
    function _syncSettingsToggleAll() {
        if (!_dom.settingsToggleAll) return;
        const groups = _getSettingsGroups();
        const allOpen = groups.length > 0 && groups.every(function (d) { return d.open; });
        _dom.settingsToggleAll.setAttribute("aria-expanded", String(allOpen));
    }

    /** 切換全部設定分類為展開或收合 */
    function _toggleAllSettingsGroups() {
        if (!_dom.settingsToggleAll) return;
        const expand = _dom.settingsToggleAll.getAttribute("aria-expanded") !== "true";
        const groups = _getSettingsGroups();
        for (let i = 0; i < groups.length; i += 1) {
            groups[i].open = expand;
        }
        _syncSettingsToggleAll();
    }

    /** 取得所有受管彈出選單元素 */
    function _getMenus() {
        return [_dom.moreMenu, _dom.sortMenu, _dom.previewMoreMenu].filter(Boolean);
    }

    /** 關閉所有彈出選單 */
    function closeAllMenus() {
        const menus = _getMenus();
        for (let i = 0; i < menus.length; i += 1) {
            menus[i].classList.remove(OPEN_CLASS);
        }
        if (_dom.btnMoreMenu) _dom.btnMoreMenu.setAttribute("aria-expanded", "false");
        if (_dom.btnSortMenu) _dom.btnSortMenu.setAttribute("aria-expanded", "false");
        if (_dom.previewMoreBtn) _dom.previewMoreBtn.setAttribute("aria-expanded", "false");
        if (window.Bookshelf && typeof Bookshelf.isMenuOpen === "function" && Bookshelf.isMenuOpen()) {
            Bookshelf.closeMenu();
        }
    }

    /** 目前是否有任何彈出選單開啟 */
    function hasOpenMenu() {
        const menus = _getMenus();
        for (let i = 0; i < menus.length; i += 1) {
            if (menus[i].classList.contains(OPEN_CLASS)) return true;
        }
        return false;
    }

    /** 綁定觸發鈕與對應彈出選單 */
    function _bindPopover(triggerEl, menuEl) {
        if (!triggerEl || !menuEl) return;
        triggerEl.addEventListener("click", function (e) {
            e.stopPropagation();
            const willOpen = !menuEl.classList.contains(OPEN_CLASS);
            closeAllMenus();
            if (willOpen) {
                menuEl.classList.add(OPEN_CLASS);
                triggerEl.setAttribute("aria-expanded", "true");
            }
        });
    }

    /** 套用封面密度並同步按鈕狀態 */
    function setDensity(preset) {
        const key = Object.prototype.hasOwnProperty.call(DENSITY_PRESETS, preset)
            ? preset
            : DEFAULT_DENSITY;
        _currentDensity = key;
        document.documentElement.style.setProperty("--card-min-w", DENSITY_PRESETS[key] + "px");
        if (_dom.densitySwitch) {
            const buttons = _dom.densitySwitch.querySelectorAll("[data-density]");
            for (let i = 0; i < buttons.length; i += 1) {
                buttons[i].classList.toggle(ACTIVE_CLASS, buttons[i].dataset.density === key);
            }
        }
    }

    /** 同步排序選單的顯示文字與勾選狀態 */
    function syncSort(sortValue) {
        if (typeof sortValue === "string" && sortValue) {
            _currentSort = sortValue;
        }
        if (_dom.sortLabel) {
            const i18nKey = SORT_I18N_KEYS[_currentSort] || SORT_I18N_KEYS.name;
            _dom.sortLabel.setAttribute("data-i18n", i18nKey);
            if (window.I18n && typeof window.I18n.t === "function") {
                const translated = window.I18n.t(i18nKey);
                if (translated !== null) {
                    _dom.sortLabel.textContent = translated;
                }
            }
        }
        if (_dom.sortMenu) {
            const items = _dom.sortMenu.querySelectorAll("[data-sort-value]");
            for (let i = 0; i < items.length; i += 1) {
                items[i].classList.toggle(ACTIVE_CLASS, items[i].dataset.sortValue === _currentSort);
            }
        }
    }

    /** 同步設定頁主題色塊的選中狀態 */
    function syncTheme(themeName) {
        if (typeof themeName === "string" && themeName) {
            _currentTheme = themeName;
        }
        if (!_dom.themeSwatches) return;
        const buttons = _dom.themeSwatches.querySelectorAll("[data-theme-value]");
        for (let i = 0; i < buttons.length; i += 1) {
            const isSelected = buttons[i].dataset.themeValue === _currentTheme;
            buttons[i].classList.toggle(ACTIVE_CLASS, isSelected);
            buttons[i].setAttribute("aria-pressed", String(isSelected));
        }
    }

    /** 初始化所有介面外殼互動 */
    function init(dependencies) {
        if (_initialized) return;
        _initialized = true;
        if (dependencies && typeof dependencies === "object") {
            _deps = Object.assign(_deps, dependencies);
        }
        _cacheDom();

        _bindPopover(_dom.btnMoreMenu, _dom.moreMenu);
        _bindPopover(_dom.btnSortMenu, _dom.sortMenu);
        _bindPopover(_dom.previewMoreBtn, _dom.previewMoreMenu);

        // 點選「更多」或「詳情更多」內項目後自動關閉選單
        if (_dom.moreMenu) {
            _dom.moreMenu.addEventListener("click", function (e) {
                if (e.target.closest(".popover-menu-item")) {
                    closeAllMenus();
                }
            });
        }
        if (_dom.previewMoreMenu) {
            _dom.previewMoreMenu.addEventListener("click", function (e) {
                if (e.target.closest(".popover-menu-item")) {
                    closeAllMenus();
                }
            });
        }

        // 自訂排序選單項目點擊
        if (_dom.sortMenu) {
            _dom.sortMenu.addEventListener("click", function (e) {
                const item = e.target.closest("[data-sort-value]");
                if (!item) return;
                const value = item.dataset.sortValue;
                closeAllMenus();
                syncSort(value);
                if (typeof _deps.onSortChange === "function") {
                    _deps.onSortChange(value);
                }
            });
        }

        // 封面密度切換
        if (_dom.densitySwitch) {
            _dom.densitySwitch.addEventListener("click", function (e) {
                const btn = e.target.closest("[data-density]");
                if (!btn) return;
                setDensity(btn.dataset.density);
            });
        }

        // 設定頁主題色塊點擊
        if (_dom.themeSwatches) {
            _dom.themeSwatches.addEventListener("click", function (e) {
                const btn = e.target.closest("[data-theme-value]");
                if (!btn) return;
                const themeName = btn.dataset.themeValue;
                syncTheme(themeName);
                if (typeof _deps.onThemeChange === "function") {
                    _deps.onThemeChange(themeName);
                }
            });
        }

        // 設定頁可折疊分類：全部展開／全部收合（優先使用原生 Invoker Commands，否則降級 click）
        if (_dom.settingsSections && _dom.settingsToggleAll) {
            if (SUPPORTS_INVOKER_COMMANDS) {
                _dom.settingsSections.addEventListener("command", function (e) {
                    if (e.command !== TOGGLE_ALL_COMMAND) return;
                    _toggleAllSettingsGroups();
                });
            } else {
                _dom.settingsToggleAll.addEventListener("click", _toggleAllSettingsGroups);
            }

            // 單獨切換任一頂層分類時同步按鈕狀態（toggle 事件不冒泡，須使用 capture）
            _dom.settingsSections.addEventListener("toggle", function (e) {
                const target = e.target;
                if (
                    target &&
                    target.parentElement === _dom.settingsSections &&
                    target.matches &&
                    target.matches("details.settings-group")
                ) {
                    _syncSettingsToggleAll();
                }
            }, true);

            _syncSettingsToggleAll();
        }

        // 點擊外部或捲動時關閉所有彈出選單
        document.addEventListener("click", function (e) {
            if (!hasOpenMenu()) return;
            if (e.target.closest(".popover-menu")) return;
            closeAllMenus();
        });
        window.addEventListener("scroll", function () {
            if (hasOpenMenu()) closeAllMenus();
        }, true);

        setDensity(_currentDensity);
    }

    window.UiShell = {
        init: init,
        setDensity: setDensity,
        syncSort: syncSort,
        syncTheme: syncTheme,
        closeAllMenus: closeAllMenus,
        hasOpenMenu: hasOpenMenu,
    };
})();
