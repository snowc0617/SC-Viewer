(function () {
    "use strict";

    var LANG_ASSET_VERSION = "1.4";
    var _translations = {};
    var _currentLang = "zh-TW";
    var _supported = { "zh-TW": true, "zh-CN": true, "en": true };

    /**
     * 解析翻譯條目：
     * - 字串：直接回傳（空字串視為缺失）
     * - 陣列：過濾非空字串後隨機挑選一項（用於多句趣味輪替）
     */
    function _resolveEntry(raw, randomFn) {
        if (typeof raw === "string") {
            return raw.length > 0 ? raw : null;
        }
        if (Array.isArray(raw)) {
            var candidates = [];
            for (var i = 0; i < raw.length; i++) {
                if (typeof raw[i] === "string" && raw[i].length > 0) {
                    candidates.push(raw[i]);
                }
            }
            if (candidates.length === 0) return null;
            var rng = typeof randomFn === "function" ? randomFn : Math.random;
            var r = rng();
            if (typeof r !== "number" || !isFinite(r)) r = 0;
            var idx = Math.floor(r * candidates.length);
            if (idx < 0) idx = 0;
            if (idx >= candidates.length) idx = candidates.length - 1;
            return candidates[idx];
        }
        return null;
    }

    async function load(lang) {
        if (!_supported[lang]) { lang = "zh-TW"; }
        try {
            var resp = await fetch("/lang/" + lang + ".json?v=" + LANG_ASSET_VERSION);
            if (!resp.ok) throw new Error("HTTP " + resp.status);
            _translations = await resp.json();
            _currentLang = lang;
        } catch (e) {
            _translations = {};
            _currentLang = "zh-TW";
        }
        applyToDOM();
    }

    function t(key, params) {
        if (!key || typeof key !== "string" || !_translations) return null;
        var text = _resolveEntry(_translations[key]);
        if (!text) return null;
        if (params && typeof params === "object") {
            Object.keys(params).forEach(function (k) {
                var val = params[k] === undefined || params[k] === null ? "" : String(params[k]);
                text = text.replace("{" + k + "}", function () { return val; });
            });
        }
        return text;
    }

    function getLang() { return _currentLang; }

    function applyToDOM() {
        if (typeof document === "undefined") return;

        if (document.documentElement) {
            document.documentElement.lang = _currentLang;
        }
        var appTitle = t("app.title");
        var appSubtitle = t("app.subtitle");
        if (appTitle && appSubtitle) {
            document.title = appTitle + " - " + appSubtitle;
        } else if (appTitle) {
            document.title = appTitle;
        }

        var els = document.querySelectorAll("[data-i18n]");
        for (var i = 0; i < els.length; i++) {
            var el = els[i];
            var key = el.getAttribute("data-i18n");
            if (!key) continue;
            var val = t(key);
            if (val !== null) el.textContent = val;
        }

        var phEls = document.querySelectorAll("[data-i18n-placeholder]");
        for (var j = 0; j < phEls.length; j++) {
            var phEl = phEls[j];
            var phKey = phEl.getAttribute("data-i18n-placeholder");
            if (!phKey) continue;
            var phVal = t(phKey);
            if (phVal !== null) phEl.placeholder = phVal;
        }

        var titleEls = document.querySelectorAll("[data-i18n-title]");
        for (var k = 0; k < titleEls.length; k++) {
            var titleEl = titleEls[k];
            var titleKey = titleEl.getAttribute("data-i18n-title");
            if (!titleKey) continue;
            var titleVal = t(titleKey);
            if (titleVal !== null) titleEl.title = titleVal;
        }
    }

    window.I18n = {
        load: load,
        t: t,
        getLang: getLang,
        applyToDOM: applyToDOM,
        _resolveEntry: _resolveEntry,
    };
})();
