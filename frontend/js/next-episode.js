/**
 * 下一話推薦模組（v0.6.1；v0.7.19 整合進統一漫畫詳情頁）
 * =====================================================
 * 提供兩處「下一話」入口：
 * 1. 詳情頁推薦卡片：`check(manga)` — 開啟漫畫詳情頁時查詢 /api/manga/{id}/next-episode，
 *    有明確推薦才顯示 #preview-next-episode 卡片並呈現候選名稱。
 * 2. 閱讀器底部橫幅：`onReaderPageChange(manga, current, total)` — 翻到最後一頁時
 *    顯示 #reader-next-banner。
 *
 * 依賴注入（J1 規範：不依賴 app.js 全域符號）：
 *   NextEpisode.init({ apiCall, tt, openMangaPreview, closeReader })
 */
(function () {
    "use strict";

    const PREVIEW_CARD_ID = "preview-next-episode";
    const PREVIEW_CARD_TITLE_ID = "preview-next-episode-title";
    const READER_BANNER_ID = "reader-next-banner";
    const READER_BANNER_TEXT_ID = "reader-next-banner-text";
    const READER_BANNER_OPEN_ID = "reader-next-banner-open";
    const OPEN_DELAY_MS = 150;

    let deps = null;
    let card = null;
    let cardTitle = null;
    let nextManga = null;
    let checkSeq = 0;
    let banner = null;
    let bannerText = null;
    let readerNextManga = null;
    let readerCheckedMangaId = null;
    let readerQuerySeq = 0;

    /** 初始化：快取 DOM 參考並綁定點擊事件（詳情頁卡片 + 閱讀器橫幅） */
    function init(dependencies) {
        deps = dependencies || null;
        card = document.getElementById(PREVIEW_CARD_ID);
        cardTitle = document.getElementById(PREVIEW_CARD_TITLE_ID);
        if (card) {
            card.addEventListener("click", onCardClick);
        }
        banner = document.getElementById(READER_BANNER_ID);
        bannerText = document.getElementById(READER_BANNER_TEXT_ID);
        const bannerOpen = document.getElementById(READER_BANNER_OPEN_ID);
        if (bannerOpen) {
            bannerOpen.addEventListener("click", onReaderBannerClick);
        }
    }

    /** 詳情頁開啟時呼叫：查詢並顯示/隱藏「下一話」推薦卡片 */
    function check(manga) {
        if (!card) return;
        card.style.display = "none";
        if (cardTitle) cardTitle.textContent = "";
        nextManga = null;
        const seq = ++checkSeq;
        if (!deps || !manga || !manga.id) return;

        deps.apiCall(`/manga/${encodeURIComponent(manga.id)}/next-episode`)
            .then(function (data) {
                if (seq !== checkSeq) return;
                if (!data || !data.found || !data.next) return;
                nextManga = data.next;
                if (cardTitle) cardTitle.textContent = nextManga.name;
                card.title = nextManga.name;
                card.style.display = "flex";
            })
            .catch(function () { /* 推薦失敗時僅隱藏卡片，不干擾使用者 */ });
    }

    /** 重置詳情頁推薦狀態（關閉詳情頁時呼叫） */
    function clearPreview() {
        checkSeq += 1;
        nextManga = null;
        if (card) card.style.display = "none";
        if (cardTitle) cardTitle.textContent = "";
    }

    /** 點擊詳情頁「下一話」卡片：直接切換到候選漫畫詳情頁 */
    function onCardClick() {
        if (!deps || !nextManga) return;
        const target = nextManga;
        deps.openMangaPreview(target);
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
            readerQuerySeq += 1;
            hideBanner();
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
        const seq = ++readerQuerySeq;
        readerCheckedMangaId = manga.id;
        readerNextManga = null;
        hideBanner();

        deps.apiCall(`/manga/${encodeURIComponent(manga.id)}/next-episode`)
            .then(function (data) {
                if (seq !== readerQuerySeq || readerCheckedMangaId !== manga.id) return;
                if (!data || !data.found || !data.next) return;
                readerNextManga = data.next;
                showReaderBanner(data.next);
            })
            .catch(function () { /* 推薦失敗時不顯示橫幅 */ });
    }

    /**
     * 隱藏閱讀器橫幅（v0.7.13：加上退場動效）
     * @param {boolean} [instant] - true 時略過動效（父層已在播退場時使用）
     */
    function hideBanner(instant) {
        if (!banner) return;
        var el = banner;
        var cleanup = function () { el.style.display = "none"; };

        if (window.Motion && !instant) {
            Motion.exit(el, cleanup, Motion.EXIT_BANNER_MS);
        } else {
            if (window.Motion) Motion.abort(el);
            cleanup();
        }
    }

    /** 顯示閱讀器橫幅（文字帶候選名稱） */
    function showReaderBanner(next) {
        if (!banner || !bannerText || !deps) return;
        bannerText.textContent = deps.tt(
            "reader.next_episode_banner",
            { name: next.name },
            "下一話：" + next.name
        );
        // 取消殘留的退場狀態，避免快速翻頁時橫幅卡在透明
        if (window.Motion) Motion.abort(banner);
        banner.style.display = "";
    }

    /** 關閉閱讀器時呼叫：隱藏橫幅並重置查詢狀態 */
    function hideReaderBanner() {
        // 閱讀器整個 root 已經在播退場動效，橫幅直接收合即可，不必再淡出一次
        readerQuerySeq += 1;
        hideBanner(true);
        readerNextManga = null;
        readerCheckedMangaId = null;
    }

    /** 點擊閱讀器橫幅「開啟」：關閉閱讀器並開啟候選（略過重開舊漫畫詳情頁） */
    function onReaderBannerClick() {
        if (!deps || !readerNextManga) return;
        const target = readerNextManga;
        hideReaderBanner();
        deps.closeReader({ skipReturnPreview: true });
        setTimeout(function () {
            deps.openMangaPreview(target);
        }, OPEN_DELAY_MS);
    }

    window.NextEpisode = {
        init: init,
        check: check,
        clearPreview: clearPreview,
        onReaderPageChange: onReaderPageChange,
        hideReaderBanner: hideReaderBanner,
    };
})();
