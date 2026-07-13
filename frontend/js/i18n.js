(function () {
    "use strict";

    var _translations = {};
    var _currentLang = "zh-TW";
    var _supported = { "zh-TW": true, "zh-CN": true, "en": true };

    async function load(lang) {
        if (!_supported[lang]) { lang = "zh-TW"; }
        try {
            var resp = await fetch("/lang/" + lang + ".json");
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
        var text = (_translations && _translations[key]) ? _translations[key] : "";
        if (!text) return null;
        if (params) {
            Object.keys(params).forEach(function (k) {
                text = text.replace("{" + k + "}", params[k]);
            });
        }
        return text;
    }

    function getLang() { return _currentLang; }

    function applyToDOM() {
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

    window.I18n = { load: load, t: t, getLang: getLang, applyToDOM: applyToDOM };
})();
