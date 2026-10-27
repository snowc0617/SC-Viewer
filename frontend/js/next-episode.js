/**
 * 下一話推薦模組（v0.6.1）
 * =========================
 * 提供兩處「下一話」入口：
 * 1. 燈箱按鈕：`check(manga)` — 開啟燈箱時查詢 /api/manga/{id}/next-episode，
 *    有明確推薦才顯示 #lightbox-next-episode 按鈕（title 為候選名稱）。
 * 2. 閱讀器底部橫幅：`onReaderPageChange(manga, current, total)` — 翻到最後一頁時
 *    顯示 #reader-next-banner。⚠ 此橫幅呈現方式為初步實作，後期可能改為
 *    其他提示形式（如 Toast），修改範圍僅限本模組與 index.html 的橫幅區塊。
 *
 * 依賴注入（J1 規範：不依賴 app.js 全域符號）：
 *   NextEpisode.init({ apiCall, tt, closeLightbox, openMangaPreview, closeReader })
 */
(function () {
    "use strict";

    const LIGHTBOX_BUTTON_ID = "lightbox-next-episode";
    const READER_BANNER_ID = "reader-next-banner";
    const READER_BANNER_TEXT_ID = "reader-next-banner-text";
    const READER_BANNER_OPEN_ID = "reader-next-banner-open";
    const OPEN_DELAY_MS = 150;

    let deps = null;
    let button = null;
    let nextManga = null;
    let banner = null;
    let bannerText = null;
    let readerNextManga = null;
    let readerCheckedMangaId = null;

    /** 初始化：快取 DOM 參考並綁定點擊事件（燈箱按鈕 + 閱讀器橫幅） */
    function init(dependencies) {
        deps = dependencies || null;
        button = document.getElementById(LIGHTBOX_BUTTON_ID);
        if (button) {
            button.addEventListener("click", onButtonClick);
        }
        banner = document.getElementById(READER_BANNER_ID);
        bannerText = document.getElementById(READER_BANNER_TEXT_ID);
        const bannerOpen = document.getElementById(READER_BANNER_OPEN_ID);
        if (bannerOpen) {
            bannerOpen.addEventListener("click", onReaderBannerClick);
        }
    }

    /** 燈箱開啟時呼叫：查詢並顯示/隱藏「下一話」按鈕 */
    function check(manga) {
        if (!button) return;
        button.style.display = "none";
        nextManga = null;
        if (!deps || !manga || !manga.id) return;

        deps.apiCall(`/manga/${encodeURIComponent(manga.id)}/next-episode`)
            .then(function (data) {
                if (!data || !data.found || !data.next) return;
                nextManga = data.next;
                button.style.display = "";
                button.title = nextManga.name;
            })
            .catch(function () { /* 推薦失敗時僅隱藏按鈕，不干擾使用者 */ });
    }

    /** 點擊燈箱「下一話」：關閉燈箱並開啟候選（沿用燈箱「閱讀」的延遲慣例） */
    function onButtonClick() {
        if (!deps || !nextManga) return;
        deps.closeLightbox();
        setTimeout(function () {
            deps.openMangaPreview(nextManga);
        }, OPEN_DELAY_MS);
    }

    /**
     * 閱讀器翻頁時呼叫：最後一頁顯示「下一話」橫幅，其他頁隱藏
     * @param {object} manga - 目前閱讀的漫畫
     * @param {number} current - 目前頁碼索引（0 起）
     * @param {number} total - 總頁數
     */
    function onReaderPageChange(manga, current, total) {
        if (!banner || !deps) return;
        const isLastPage = total > 0 && current >= total - 1;

        if (!isLastPage) {
            banner.style.display = "none";
            return;
        }
        if (!manga || !manga.id) return;

        // 同一本漫畫只查詢一次，之後直接沿用結果
        if (readerCheckedMangaId === manga.id) {
            if (readerNextManga) {
                showReaderBanner(readerNextManga);
            }
            return;
        }
        readerCheckedMangaId = manga.id;
        readerNextManga = null;
        banner.style.display = "none";

        deps.apiCall(`/manga/${encodeURIComponent(manga.id)}/next-episode`)
            .then(function (data) {
                if (!data || !data.found || !data.next) return;
                readerNextManga = data.next;
                showReaderBanner(data.next);
            })
            .catch(function () { /* 推薦失敗時不顯示橫幅 */ });
    }

    /** 顯示閱讀器橫幅（文字帶候選名稱） */
    function showReaderBanner(next) {
        if (!banner || !bannerText || !deps) return;
        bannerText.textContent = deps.tt(
            "reader.next_episode_banner",
            { name: next.name },
            "下一話：" + next.name
        );
        banner.style.display = "";
    }

    /** 關閉閱讀器時呼叫：隱藏橫幅並重置查詢狀態 */
    function hideReaderBanner() {
        if (banner) banner.style.display = "none";
        readerNextManga = null;
        readerCheckedMangaId = null;
    }

    /** 點擊閱讀器橫幅「開啟」：關閉閱讀器並開啟候選 */
    function onReaderBannerClick() {
        if (!deps || !readerNextManga) return;
        const target = readerNextManga;
        hideReaderBanner();
        deps.closeReader();
        setTimeout(function () {
            deps.openMangaPreview(target);
        }, OPEN_DELAY_MS);
    }

    window.NextEpisode = {
        init: init,
        check: check,
        onReaderPageChange: onReaderPageChange,
        hideReaderBanner: hideReaderBanner,
    };
})();
