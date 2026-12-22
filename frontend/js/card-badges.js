/**
 * 封面牆特殊標題徽章模組（v0.7.17）
 *
 * 依漫畫標題中的關鍵術語偵測特殊屬性（全彩、無修、合集、去碼、試閱、DL版、特典、單行本），
 * 並在封面牆卡片底部資訊列（檔案格式徽章／頁數旁）以單行不換行方式渲染；
 * 超出顯示上限時自動摺疊為「+N」徽章並以 tooltip 顯示其餘完整項目。
 *
 * 遵循 AGENTS.md J1 / J5 / J8 / G1：
 * - 獨立 IIFE 模組，僅暴露 window.CardBadges
 * - 比對規則與顯示上限集中定義為模組常數
 * - 對輸入參數進行防禦性檢查
 */
(function () {
    "use strict";

    /** 單行顯示上限：有 ZIP/PDF 格式徽章時最多 2 個特殊徽章；資料夾漫畫最多 3 個 */
    const MAX_VISIBLE_WITH_FORMAT = 2;
    const MAX_VISIBLE_WITHOUT_FORMAT = 3;

    /**
     * 特殊標示規則表（順序即卡片上的顯示優先順序）
     * 全彩 → 無修 → 合集 → 去碼 → 試閱 → DL版 → 特典 → 單行本
     */
    const BADGE_RULES = [
        {
            id: "full_color",
            className: "card-badge-full-color",
            labelKey: "card.badge_full_color",
            fallbackLabel: "全彩",
            titleKey: "card.badge_full_color_title",
            fallbackTitle: "全彩漫畫",
            pattern: /(?:全彩|彩色版|カラー版|フルカラー|オールカラー|\bfull[\s-]?color\b)/i,
        },
        {
            id: "uncensored",
            className: "card-badge-uncensored",
            labelKey: "card.badge_uncensored",
            fallbackLabel: "無修",
            titleKey: "card.badge_uncensored_title",
            fallbackTitle: "無修正／無碼",
            pattern: /(?:無修正|无修正|無修|无修|無碼|无码|步兵|\buncensored\b)/i,
        },
        {
            id: "collection",
            className: "card-badge-collection",
            labelKey: "card.badge_collection",
            fallbackLabel: "合集",
            titleKey: "card.badge_collection_title",
            fallbackTitle: "合集／完全版",
            pattern: /(?:完全版|合集|合輯|合辑|總集篇|总集篇|精選集|精选集)/,
        },
        {
            id: "decensored",
            className: "card-badge-decensored",
            labelKey: "card.badge_decensored",
            fallbackLabel: "去碼",
            titleKey: "card.badge_decensored_title",
            fallbackTitle: "AI 去碼／解碼",
            pattern: /(?:去碼|去码|解碼|解码|\bdecensored\b)/i,
        },
        {
            id: "sample",
            className: "card-badge-sample",
            labelKey: "card.badge_sample",
            fallbackLabel: "試閱",
            titleKey: "card.badge_sample_title",
            fallbackTitle: "試閱／預覽版",
            pattern: /(?:試閱|试阅|試讀|试读|預覽|预览|\bsample\b|\bpreview\b)/i,
        },
        {
            id: "dl_edition",
            className: "card-badge-dl",
            labelKey: "card.badge_dl",
            fallbackLabel: "DL版",
            titleKey: "card.badge_dl_title",
            fallbackTitle: "數位／電子版",
            pattern: /(?:DL版|デジタル版|電子版|电子版|\bdigital\b)/i,
        },
        {
            id: "bonus",
            className: "card-badge-bonus",
            labelKey: "card.badge_bonus",
            fallbackLabel: "特典",
            titleKey: "card.badge_bonus_title",
            fallbackTitle: "含特典／限定版",
            pattern: /(?:特典|特別收錄|特别收录|特別収録|限定版)/,
        },
        {
            id: "tankobon",
            className: "card-badge-tankobon",
            labelKey: "card.badge_tankobon",
            fallbackLabel: "單行本",
            titleKey: "card.badge_tankobon_title",
            fallbackTitle: "單行本",
            pattern: /(?:單行本|单行本|単行本)/,
        },
    ];

    /**
     * 從漫畫標題偵測符合的特殊徽章規則清單（依優先順序排列）
     * @param {string} title - 漫畫名稱
     * @returns {Array<{id: string, className: string, labelKey: string, fallbackLabel: string, titleKey: string, fallbackTitle: string}>}
     */
    function detect(title) {
        if (typeof title !== "string" || title.length === 0) {
            return [];
        }
        const matched = [];
        for (let i = 0; i < BADGE_RULES.length; i++) {
            const rule = BADGE_RULES[i];
            if (rule.pattern.test(title)) {
                matched.push(rule);
            }
        }
        return matched;
    }

    /**
     * 依單行顯示上限切分可見徽章與摺疊徽章
     * @param {Array} rules - detect() 回傳的命中規則
     * @param {boolean} hasFormatBadge - 卡片左側是否已有 ZIP/PDF 格式徽章
     * @returns {{visible: Array, hidden: Array}}
     */
    function partition(rules, hasFormatBadge) {
        if (!Array.isArray(rules) || rules.length === 0) {
            return { visible: [], hidden: [] };
        }
        const limit = hasFormatBadge
            ? MAX_VISIBLE_WITH_FORMAT
            : MAX_VISIBLE_WITHOUT_FORMAT;
        if (rules.length <= limit) {
            return { visible: rules.slice(), hidden: [] };
        }
        return {
            visible: rules.slice(0, limit),
            hidden: rules.slice(limit),
        };
    }

    /**
     * 建立指定標題的特殊徽章 DOM 元素陣列（含超出上限時的「+N」摺疊徽章）
     * @param {string} title - 漫畫名稱
     * @param {function} [translate] - 翻譯函式 (key, params, fallback) => string
     * @param {{hasFormatBadge?: boolean}} [options] - 顯示選項
     * @returns {HTMLElement[]}
     */
    function createElements(title, translate, options) {
        const rules = detect(title);
        if (rules.length === 0) {
            return [];
        }
        const tt = typeof translate === "function"
            ? translate
            : function (_key, _params, fallback) { return fallback; };
        const hasFormatBadge = Boolean(options && options.hasFormatBadge);
        const parts = partition(rules, hasFormatBadge);

        const elements = parts.visible.map(function (rule) {
            const badge = document.createElement("span");
            badge.className = "card-special-badge " + rule.className;
            badge.setAttribute("data-badge-type", rule.id);
            badge.setAttribute("data-i18n", rule.labelKey);
            badge.setAttribute("data-i18n-title", rule.titleKey);
            badge.textContent = tt(rule.labelKey, null, rule.fallbackLabel);
            badge.title = tt(rule.titleKey, null, rule.fallbackTitle);
            return badge;
        });

        if (parts.hidden.length > 0) {
            const moreBadge = document.createElement("span");
            moreBadge.className = "card-special-badge card-badge-more";
            moreBadge.setAttribute("data-badge-type", "more");
            moreBadge.textContent = "+" + parts.hidden.length;
            const sep = tt("card.badge_more_sep", null, "、");
            const hiddenLabels = parts.hidden.map(function (rule) {
                return tt(rule.labelKey, null, rule.fallbackLabel);
            });
            moreBadge.title = hiddenLabels.join(sep);
            elements.push(moreBadge);
        }

        return elements;
    }

    const api = {
        MAX_VISIBLE_WITH_FORMAT: MAX_VISIBLE_WITH_FORMAT,
        MAX_VISIBLE_WITHOUT_FORMAT: MAX_VISIBLE_WITHOUT_FORMAT,
        detect: detect,
        partition: partition,
        createElements: createElements,
    };

    if (typeof window !== "undefined") {
        window.CardBadges = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
