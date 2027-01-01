/**
 * SC-Viewer 前端主程式
 * =====================
 * 負責 UI 渲染、API 通訊、延遲載入、分頁、搜尋、排序、
 * 主題切換、書籤管理、燈箱預覽等所有前端互動邏輯。
 *
 * 設計原則：
 * - 純 Vanilla JavaScript，無外部依賴
 * - 使用 Intersection Observer 實現圖片延遲載入
 * - 狀態集中管理，UI 由狀態驅動
 * - 所有 API 請求經過統一錯誤處理
 */

// ==================================================================
// 全域常數 (Constants)
// ==================================================================

/** 後端 API 基礎 URL（與 FastAPI 伺服器同源） */
const API_BASE = "/api";

/** 預設 API 請求逾時（毫秒），避免後端無回應時前端永久鎖在載入狀態 */
const DEFAULT_API_TIMEOUT_MS = 20000;

/** 長時間作業 API 逾時（毫秒，供重掃、路徑掃描、清除大量快取等使用） */
const LONG_API_TIMEOUT_MS = 60000;

/** 每頁顯示漫畫數量預設值（作為備用） */
const DEFAULT_PER_PAGE = 28;

/** 圖片延遲載入的根元素邊界（提前 200px 開始載入） */
const OBSERVER_ROOT_MARGIN = "200px";

/** 搜尋防抖延遲（毫秒） */
const SEARCH_DEBOUNCE_MS = 300;

/** 支援的圖片副檔名 */
const IMAGE_EXTENSIONS = [".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"];

// ==================================================================
// 應用狀態 (Application State)
// ==================================================================

const state = {
    /** 當前頁碼（從 1 開始） */
    page: 1,
    /** 總頁數 */
    totalPages: 1,
    /** 漫畫總數（搜尋過濾後） */
    total: 0,
    /** 當前搜尋關鍵字 */
    searchQuery: "",
    /** 排序欄位 */
    sort: "name",
    /** 排序方向 */
    order: "asc",
    /** 隨機排序種子（sort=random 時產生，切換時重置為新值） */
    randomSeed: null,
    /** 是否僅顯示書籤 */
    bookmarkFilter: false,
    /** 目前選定的標籤過濾 ID 陣列（空 = 不啟用） */
    tagFilter: [],
    /** 多標籤比對模式："or" | "and" */
    tagMode: "or",
    /** 檔案類型過濾："" | "folder" | "archive" | "pdf" */
    fileType: "",
    /** 是否僅顯示無封面漫畫 */
    noCoverOnly: false,
    /** 是否僅顯示可能重複的漫畫 */
    duplicatesOnly: false,
    /** 重複漫畫模式下的重複群組數 */
    duplicateGroups: 0,
    /** 目前選中的書架 ID（空字串 = 全部漫畫） */
    shelfId: "",
    /** 當前主題名稱 */
    theme: "dark",
    /** 當前語言代碼 */
    lang: "zh-TW",
    /** 已啟用之刮削來源清單 */
    scraperSources: ["local", "dlsite", "bangumi", "ehentai"],
    /** 當前頁面的漫畫資料陣列 */
    mangaItems: [],
    /** 是否正在載入中 */
    loading: false,
    /** 燈箱中預覽的漫畫資料 */
    lightboxManga: null,
    /** 搜尋防抖計時器 ID */
    searchTimer: null,
    /** 每頁顯示漫畫數量 */
    perPage: DEFAULT_PER_PAGE,
    /** 封面新增對話框狀態 */
    coverUploadManga: null,   // 目前正在新增封面的漫畫資料
    coverUploadFile: null,    // 使用者選擇的封面檔案（HTML 檔案選擇流程）
    coverUploadPath: null,    // 原生對話框選取的封面路徑（pick-cover-file 流程）
    renameManga: null,        // 目前正在重新命名的漫畫資料（v1.5.3）
    deleteManga: null,        // 目前正在刪除的漫畫資料（v1.5.3）

    /** 漫畫預覽頁狀態 */
    previewManga: null,           // 目前預覽的漫畫資料
    previewPages: [],             // 所有頁面列表
    previewThumbPage: 0,         // 縮圖網格當前頁碼（0-based）
    PREVIEW_THUMBS_PER_PAGE: 21, // 每頁顯示縮圖數

    /** 漫畫閱讀器狀態 */
    readerManga: null,        // 目前正在閱讀的漫畫資料
    readerSourceManga: null,  // 記錄閱讀器從何處開啟（返回預覽頁時使用）
    readerPages: [],          // 頁面列表 [{index, filename, size_bytes}, ...]
    readerPageIndex: 0,       // 目前顯示的頁面索引
    readerSpreadIndex: 0,     // 雙頁模式目前顯示的跨頁索引（0-based）
    readerMode: "page",       // 閱讀模式："page" = 單頁翻頁，"double" = 雙頁顯示，"scroll" = 長條式
    readerDoubleFirstSingle: true, // 雙頁模式：首頁是否為半邊（true=單頁起手，false=雙頁起手）
    readerDoubleDirection: "rtl",  // 雙頁模式閱讀方向："rtl"（右至左，日漫）| "ltr"（左至右）
    readerPageTurnAnim: true,      // 雙頁模式是否啟用 3D 翻頁動畫
    readerSpineShadow: true,       // 雙頁模式是否顯示中央書脊陰影（中央黑線）
    readerZoom: 1.0,          // 目前縮放倍率（1.0 = 適合螢幕）
    readerPanX: 0,            // 水平平移偏移（px）
    readerPanY: 0,            // 垂直平移偏移（px）
    readerDragging: false,    // 是否正在拖曳平移中
    readerDragStartX: 0,      // 拖曳起始 X（螢幕座標）
    readerDragStartY: 0,      // 拖曳起始 Y（螢幕座標）
    readerPanStartX: 0,       // 拖曳開始時的平移 X
    readerPanStartY: 0,       // 拖曳開始時的平移 Y

    /** 伺服器環境能力旗標（由 /api/status 同步，相容無頭／Docker 模式） */
    serverCapabilities: {
        headless: false,
        canOpenFolder: true,
        canChangeFolder: true,
        useWebFolderPicker: false,
        mangaBaseDir: null,
        readOnly: false,
        canModifyFiles: true,
        authEnabled: false,
    },
};

// 背景恢復輪詢計時器（v1.5.4，v0.7.24 縮短間隔並整併至 ScanProgress 單一輪詢）
let _restorePollTimer = null;
let _restorePollInFlight = false;
const RESTORE_POLL_INTERVAL_MS = 250;

// 長條模式捲到底部的容差（px，v0.6.1 下一話推薦橫幅觸發用）
const SCROLL_END_TOLERANCE_PX = 30;

// 長條模式延遲載入 Observer（J3：重建前必須 disconnect，關閉閱讀器時一併釋放）
let stripObserver = null;

// 詳情頁與燈箱請求序號／控制器（防止快速切換或退場期間舊回應覆寫新狀態）
let previewLoadSeq = 0;
let previewLoadController = null;
let lightboxLoadSeq = 0;

// --- Toast 生命週期（v0.7.13）---
// 必須與 css/style.css 的 .toast 動畫同步：進場 300ms（0→300）→
// 停留至 2500ms → 退場 300ms（2500→2800）。
// 原本固定 3000ms 移除會讓已透明的元素多佔位 200ms，改成動畫結束就移除。
const TOAST_HOLD_MS = 2500;
const TOAST_EXIT_MS = 300;
/** Toast 從插入到移除的總時長（= 停留 + 退場，進場與停留重疊） */
const TOAST_LIFETIME_MS = TOAST_HOLD_MS + TOAST_EXIT_MS;

// --- 燈箱轉換延遲（v0.7.13）---
// 燈箱要切換到預覽頁／改名／更換封面時，先讓燈箱退場再開新視窗。
// 刻意比 Motion.EXIT_MODAL_MS（160ms）短 10ms，讓兩段動效重疊一格，
// 避免中間閃爍一格封面牆。
const MODAL_SWITCH_DELAY_MS = 150;

/** 重複漫畫分組色帶循環數（需與 style.css data-dup-palette="0..5" 同步） */
const DUP_PALETTE_COUNT = 6;

/** 可用主題（需與 style.css 的 body.theme-* 與 index.html 的 #theme-select 同步） */
const AVAILABLE_THEMES = ["dark", "light", "sepia", "midnight", "obsidian", "prism"];
const DEFAULT_THEME = "dark";

// ==================================================================
// DOM 元素參考快取 (DOM References Cache)
// ==================================================================

const DOM = {
    // 頁首
    headerCount: document.getElementById("header-count"),
    searchInput: document.getElementById("search-input"),
    searchClear: document.getElementById("search-clear"),
    sortSelect: document.getElementById("sort-select"),
    orderToggle: document.getElementById("order-toggle"),
    orderIcon: document.getElementById("order-icon"),
    btnRandom: document.getElementById("btn-random"),
    btnBookmarkFilter: document.getElementById("btn-bookmark-filter"),
    bookmarkFilterIcon: document.getElementById("bookmark-filter-icon"),
    btnRescan: document.getElementById("btn-rescan"),
    btnLogs: document.getElementById("btn-logs"),
    btnChangeFolder: document.getElementById("btn-change-folder"),
    btnSettings: document.getElementById("btn-settings"),
    themeSelect: document.getElementById("theme-select"),

    // 主要內容
    viewBar: document.getElementById("view-bar"),
    viewSummary: document.getElementById("view-summary"),
    emptyState: document.getElementById("empty-state"),
    btnSelectFolderEmpty: document.getElementById("btn-select-folder-empty"),
    btnExitShelfEmpty: document.getElementById("btn-exit-shelf-empty"),
    mangaGrid: document.getElementById("manga-grid"),
    gridLoadingOverlay: document.getElementById("grid-loading-overlay"),
    loadingIndicator: document.getElementById("loading-indicator"),

    // 頁尾
    appFooter: document.getElementById("app-footer"),
    btnFirstPage: document.getElementById("btn-first-page"),
    btnPrevPage: document.getElementById("btn-prev-page"),
    btnNextPage: document.getElementById("btn-next-page"),
    btnLastPage: document.getElementById("btn-last-page"),
    pageCurrent: document.getElementById("page-current"),
    pageTotal: document.getElementById("page-total"),
    totalCount: document.getElementById("total-count"),

    // 純大圖封面燈箱（由詳情頁點擊封面開啟）
    lightbox: document.getElementById("lightbox"),
    lightboxBackdrop: document.getElementById("lightbox-backdrop"),
    lightboxClose: document.getElementById("lightbox-close"),
    lightboxImage: document.getElementById("lightbox-image"),

    // 重新命名對話框（v1.5.3）
    renameModal: document.getElementById("rename-modal"),
    renameBackdrop: document.getElementById("rename-backdrop"),
    renameClose: document.getElementById("rename-close"),
    renameTitle: document.getElementById("rename-title"),
    renameDesc: document.getElementById("rename-desc"),
    renameInput: document.getElementById("rename-input"),
    renameConfirmBtn: document.getElementById("rename-confirm-btn"),
    renameCancelBtn: document.getElementById("rename-cancel-btn"),
    renameStatus: document.getElementById("rename-status"),

    // 刪除確認對話框（v1.5.3）
    deleteModal: document.getElementById("delete-modal"),
    deleteBackdrop: document.getElementById("delete-backdrop"),
    deleteClose: document.getElementById("delete-close"),
    deleteTitle: document.getElementById("delete-title"),
    deleteDesc: document.getElementById("delete-desc"),
    deleteConfirmBtn: document.getElementById("delete-confirm-btn"),
    deleteCancelBtn: document.getElementById("delete-cancel-btn"),
    deleteStatus: document.getElementById("delete-status"),

    // 清除快取確認對話框
    cacheClearModal: document.getElementById("cache-clear-modal"),
    cacheClearBackdrop: document.getElementById("cache-clear-backdrop"),
    cacheClearClose: document.getElementById("cache-clear-close"),
    cacheClearConfirmBtn: document.getElementById("cache-clear-confirm-btn"),
    cacheClearCancelBtn: document.getElementById("cache-clear-cancel-btn"),
    cacheClearStatus: document.getElementById("cache-clear-status"),

    // 應用程式日誌對話框（v0.7.11）
    logsModal: document.getElementById("logs-modal"),

    // 漫畫閱讀器
    reader: document.getElementById("reader"),
    readerClose: document.getElementById("reader-close"),
    readerTitle: document.getElementById("reader-title"),
    readerPageInfo: document.getElementById("reader-page-info"),
    readerImage: document.getElementById("reader-image"),
    readerViewport: document.getElementById("reader-viewport"),
    readerPrevBtn: document.getElementById("reader-prev-btn"),
    readerNextBtn: document.getElementById("reader-next-btn"),
    readerPrevZone: document.getElementById("reader-prev-zone"),
    readerNextZone: document.getElementById("reader-next-zone"),
    readerPageFirst: document.getElementById("reader-page-first"),
    readerPagePrev: document.getElementById("reader-page-prev"),
    readerPageNext: document.getElementById("reader-page-next"),
    readerPageLast: document.getElementById("reader-page-last"),
    readerPageCounter: document.getElementById("reader-page-counter"),
    readerSpreadBadge: document.getElementById("reader-spread-badge"),
    readerPageInput: document.getElementById("reader-page-input"),
    readerPageTotal: document.getElementById("reader-page-total"),
    readerZoomControls: document.getElementById("reader-zoom-controls"),
    readerZoomOut: document.getElementById("reader-zoom-out"),
    readerZoomReset: document.getElementById("reader-zoom-reset"),
    readerZoomIn: document.getElementById("reader-zoom-in"),
    readerSpread: document.getElementById("reader-spread"),
    readerSpreadStage: document.getElementById("reader-spread-stage"),
    readerStrip: document.getElementById("reader-strip"),
    readerPageNav: document.getElementById("reader-page-nav"),
    readerScrollIndicator: document.getElementById("reader-scroll-indicator"),

    // 漫畫詳情頁（合併原 Lightbox + Preview）
    preview: document.getElementById("manga-preview"),
    previewBackdrop: document.getElementById("preview-backdrop"),
    previewClose: document.getElementById("preview-close"),
    previewPath: document.getElementById("preview-path"),
    previewCoverWrap: document.getElementById("preview-cover-wrap"),
    previewCover: document.getElementById("preview-cover"),
    previewTitle: document.getElementById("preview-title"),
    previewDetails: document.getElementById("preview-details"),
    previewReadPage: document.getElementById("preview-read-page"),
    previewReadDouble: document.getElementById("preview-read-double"),
    previewReadScroll: document.getElementById("preview-read-scroll"),
    previewScrape: document.getElementById("preview-scrape"),
    previewBookmark: document.getElementById("preview-bookmark"),
    previewOpenFolder: document.getElementById("preview-open-folder"),
    previewAddToShelf: document.getElementById("preview-add-to-shelf"),
    previewChangeCover: document.getElementById("preview-change-cover"),
    previewRename: document.getElementById("preview-rename"),
    previewDelete: document.getElementById("preview-delete"),
    previewMoreMenu: document.getElementById("preview-more-menu"),
    ctxRename: document.getElementById("ctx-rename"),
    ctxDelete: document.getElementById("ctx-delete"),
    previewPagesGrid: document.getElementById("preview-pages-grid"),
    previewPagesPagination: document.getElementById("preview-pages-pagination"),
    previewThumbFirst: document.getElementById("preview-thumb-first"),
    previewThumbPrev: document.getElementById("preview-thumb-prev"),
    previewThumbNext: document.getElementById("preview-thumb-next"),
    previewThumbLast: document.getElementById("preview-thumb-last"),
    previewThumbCounter: document.getElementById("preview-thumb-counter"),
    previewTagsList: document.getElementById("preview-tags-list"),

    // 設定對話框
    settingsModal: document.getElementById("settings-modal"),
    settingsBackdrop: document.getElementById("settings-backdrop"),
    settingsClose: document.getElementById("settings-close"),
    settingsDoneBtn: document.getElementById("settings-done-btn"),
    perPageSelect: document.getElementById("per-page-select"),
    readerFirstPageSelect: document.getElementById("reader-first-page-select"),
    readerDirectionSelect: document.getElementById("reader-direction-select"),
    readerPageTurnAnimToggle: document.getElementById("reader-page-turn-anim-toggle"),
    readerSpineShadowToggle: document.getElementById("reader-spine-shadow-toggle"),
    btnClearCache: document.getElementById("btn-clear-cache"),
    cacheStatsText: document.getElementById("cache-stats-text"),

    // 封面新增對話框
    coverUploadModal: document.getElementById("cover-upload-modal"),
    coverUploadBackdrop: document.getElementById("cover-upload-backdrop"),
    coverUploadClose: document.getElementById("cover-upload-close"),
    coverUploadTitle: document.getElementById("cover-upload-title"),
    coverFileInput: document.getElementById("cover-file-input"),
    coverPreviewArea: document.getElementById("cover-preview-area"),
    coverPreviewImage: document.getElementById("cover-preview-image"),
    coverUploadSelectBtn: document.getElementById("cover-upload-select-btn"),
    coverUploadConfirmBtn: document.getElementById("cover-upload-confirm-btn"),
    coverUploadCancelBtn: document.getElementById("cover-upload-cancel-btn"),
    coverUploadStatus: document.getElementById("cover-upload-status"),

    // Toast 容器
    toastContainer: document.getElementById("toast-container"),
};

// ==================================================================
// 動效與收合輔助 (Motion Helpers, v0.7.13)
// ==================================================================
// 全站 overlay 的開／關都走這兩個函式，確保：
// 1. 開啟前取消殘留的退場狀態（快速重開不會卡在透明）
// 2. 關閉時先播退場動效，結束後才執行清理（J6 模式的第 6 步）
// 3. 背景捲動鎖一律由 Motion.syncScrollLock() 重算，
//    不用裸賦值，避免延遲解鎖把後開的模態框解鎖

/**
 * 開啟 overlay：設定 display 後呼叫，取消殘留退場並鎖住背景捲動
 * @param {HTMLElement} el - overlay 根元素（已設好 display）
 */
function openOverlay(el) {
    if (!el) return;
    if (window.Motion) {
        Motion.enter(el);
    } else {
        document.body.style.overflow = "hidden";
    }
}

/**
 * 關閉 overlay：先播退場動效，動畫結束後才執行清理
 * @param {HTMLElement} el - overlay 根元素
 * @param {function} cleanup - 收合邏輯（設 display:none、清 DOM、重設 state）
 * @param {number} [duration] - 退場時長（毫秒），預設 Motion.EXIT_MODAL_MS
 */
function closeOverlay(el, cleanup, duration) {
    if (window.Motion) {
        Motion.exit(el, cleanup, duration);
        return;
    }
    // Motion 未載入時的降級路徑：立即收合，行為與 v0.7.12 相同
    if (typeof cleanup === "function") cleanup();
    document.body.style.overflow = "";
}

// ==================================================================
// API 通訊層 (API Communication Layer)
// ==================================================================

/**
 * 統一的 API 請求函式
 * 封裝 fetch、逾時中斷（AbortController）與錯誤處理，所有前端 API 呼叫均透過此函式
 * @param {string} endpoint - API 端點（不含 /api/ 前綴）
 * @param {object} [options] - fetch 選項，另支援 timeoutMs（毫秒，<=0 表示不設逾時）與 signal
 * @returns {Promise<any>} API 回應的 JSON 資料
 */
async function apiCall(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    const opts = options && typeof options === "object" ? options : {};
    const {
        timeoutMs = DEFAULT_API_TIMEOUT_MS,
        signal: externalSignal,
        ...restOptions
    } = opts;

    const controller = typeof AbortController === "function" ? new AbortController() : null;
    let timeoutId = null;
    let timedOut = false;
    let onExternalAbort = null;

    if (controller) {
        if (externalSignal) {
            if (externalSignal.aborted) {
                controller.abort();
            } else {
                onExternalAbort = () => controller.abort();
                externalSignal.addEventListener("abort", onExternalAbort, { once: true });
            }
        }
        if (typeof timeoutMs === "number" && timeoutMs > 0) {
            timeoutId = setTimeout(() => {
                timedOut = true;
                controller.abort();
            }, timeoutMs);
        }
    }

    try {
        const fetchOptions = {
            ...restOptions,
            headers: { ...(restOptions.headers || {}) },
        };
        if (controller) {
            fetchOptions.signal = controller.signal;
        }
        // 只有攜帶 JSON body 時才設定 Content-Type，
        // 避免無 body 的 POST/PUT 觸發不必要的 CORS preflight
        if (fetchOptions.body && !fetchOptions.headers["Content-Type"]) {
            fetchOptions.headers["Content-Type"] = "application/json";
        }
        const response = await fetch(url, fetchOptions);

        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            const err = new Error(errorData.detail || `HTTP ${response.status}: ${response.statusText}`);
            if (response.status === 401 && window.Auth && !endpoint.startsWith("/auth/")) {
                err.authRequired = true;
                Auth.requireLogin();
            }
            throw err;
        }

        // 若為 204 No Content 或內容為空，回傳 null
        const contentType = response.headers.get("content-type");
        if (!contentType || !contentType.includes("application/json")) {
            return null;
        }
        return await response.json();
    } catch (error) {
        if (error && error.authRequired) {
            // 已彈出登入驗證視窗，不重複彈出錯誤 Toast 洗版
            throw error;
        }
        if (error && error.name === "AbortError") {
            if (timedOut) {
                const timeoutErr = new Error(_tt("toast.api_timeout", null, "請求逾時，請稍後再試"));
                timeoutErr.isTimeout = true;
                console.error(`[API] 請求逾時 (${timeoutMs}ms)：`, endpoint);
                showToast(`❌ ${timeoutErr.message}`, "error");
                throw timeoutErr;
            }
            // 主動取消（例如切換漫畫或關閉視窗）不彈出錯誤 Toast
            error.isAborted = true;
            throw error;
        }
        // 網路錯誤（後端未啟動等）
        if (error.name === "TypeError" && error.message.includes("fetch")) {
            showToast(_tt("toast.api_error", null, "❌ 無法連線到後端伺服器，請確認應用程式已正確啟動"), "error");
        } else {
            console.error("[API] 請求失敗：", error);
            showToast(`❌ ${error.message}`, "error");
        }
        throw error;
    } finally {
        if (timeoutId !== null) {
            clearTimeout(timeoutId);
            timeoutId = null;
        }
        if (externalSignal && onExternalAbort) {
            externalSignal.removeEventListener("abort", onExternalAbort);
        }
    }
}

// ==================================================================
// 漫畫資料載入 (Data Loading)
// ==================================================================

/**
 * 從後端載入漫畫清單（支援分頁、搜尋、排序、書籤過濾）
 * @param {number} [page] - 目標頁碼（不指定則使用當前 state.page）
 */
async function loadManga(page) {
    if (state.loading) return; // 防止重複請求
    state.loading = true;

    var hadContent = state.mangaItems.length > 0 && DOM.mangaGrid.style.display !== "none";
    if (hadContent) { Loading.showGrid(); }

    const targetPage = page || state.page;

    // 建立查詢參數
    const params = new URLSearchParams({
        page: targetPage,
        per_page: state.perPage,
        search: state.searchQuery,
        sort: state.sort,
        order: state.order,
        bookmarked_only: state.bookmarkFilter,
    });

    // 隨機排序：每次切換時產生新種子，翻頁沿用同一種子以維持順序穩定
    if (state.sort === "random") {
        if (state.randomSeed === null) {
            state.randomSeed = newRandomSeed();
        }
        params.set("random_seed", state.randomSeed);
    }

    // 標籤與進階篩選（A+ 方案）
    if (state.tagFilter.length > 0) {
        params.set("tag_ids", state.tagFilter.join(","));
        params.set("tag_mode", state.tagMode || "or");
    }
    if (state.fileType) {
        params.set("file_type", state.fileType);
    }
    if (state.noCoverOnly) {
        params.set("no_cover_only", "true");
    }
    if (state.duplicatesOnly) {
        params.set("duplicates_only", "true");
    }
    if (state.shelfId) {
        params.set("shelf_id", state.shelfId);
    }

    try {
        const data = await apiCall(`/manga?${params.toString()}`);

        if (!data) return;

        // 背景恢復中 → 顯示提示並啟動輪詢（v1.5.4）
        if (data.status === "restoring") {
            Loading.showRestore();
            DOM.emptyState.style.display = "none";
            if (DOM.viewBar) DOM.viewBar.style.display = "none";
            DOM.mangaGrid.style.display = "none";
            DOM.appFooter.style.display = "none";
            startRestorePolling();
            state.loading = false;
            return;
        }

        // 更新狀態
        state.mangaItems = data.items || [];
        state.total = data.total || 0;
        state.duplicateGroups = typeof data.duplicate_groups === "number" ? data.duplicate_groups : 0;
        state.page = data.page || 1;
        state.totalPages = data.total_pages || 1;

        // 若當前頁碼超出範圍，重設到第一頁
        if (state.page > state.totalPages && state.totalPages > 0) {
            state.page = 1;
            state.loading = false;
            await loadManga(1);
            return;
        }

        // 更新 UI
        renderGrid();
        updatePagination();
        updateHeaderCount();

        // 儲存目前頁碼到設定
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({ last_page: state.page }),
        }).catch(() => {}); // 靜默處理設定儲存失敗

        // 確保 Header 篩選按鈕可見（初次載入時）
        if (window.Tags) {
            window.Tags.loadDefinitions().then(function () {
                if (window.Tags._buildFilterPopup) window.Tags._buildFilterPopup();
            });
        }

    } catch (error) {
        console.error("[載入] 漫畫清單載入失敗：", error);
    } finally {
        state.loading = false;
        Loading.hideGrid();
    }
}

/**
 * 啟動背景恢復輪詢：定時檢查伺服器掃描狀態，完成後自動載入漫畫清單（v1.5.4，v0.7.24 整併防重疊）
 */
function startRestorePolling() {
    stopRestorePolling();
    if (window.ScanProgress) {
        // 整併至單一輪詢器：串列 setTimeout + inFlight 保護，避免雙輪詢重複打 /api/status
        ScanProgress.start("restore-indicator", {
            stopOnIdle: true,
            pollIntervalMs: RESTORE_POLL_INTERVAL_MS,
            onIdle: function () {
                Loading.hideRestore();
                if (window.Bookshelf) Bookshelf.refresh({ silent: true });
                loadManga(1);
            },
        });
        return;
    }

    // 降級路徑（ScanProgress 未載入時）：串列 setTimeout + inFlight 防重疊
    const scheduleFallback = () => {
        _restorePollTimer = setTimeout(async () => {
            if (_restorePollInFlight) return;
            _restorePollInFlight = true;
            try {
                const status = await apiCall("/status");
                if (status && status.scan_state === "idle") {
                    stopRestorePolling();
                    Loading.hideRestore();
                    await loadManga(1);
                    return;
                }
            } catch {
                // 輪詢失敗不中斷，下個間隔重試
            } finally {
                _restorePollInFlight = false;
            }
            if (_restorePollTimer !== null) {
                scheduleFallback();
            }
        }, RESTORE_POLL_INTERVAL_MS);
    };
    scheduleFallback();
}

/**
 * 釋放背景恢復輪詢計時器（v1.5.4）
 */
function stopRestorePolling() {
    if (window.ScanProgress) {
        ScanProgress.stop();
    }
    if (_restorePollTimer) {
        clearTimeout(_restorePollTimer);
        _restorePollTimer = null;
    }
    _restorePollInFlight = false;
}

// ==================================================================
// 封面網格渲染 (Grid Rendering)
// ==================================================================

/**
 * 目前是否啟用了任何搜尋或篩選條件（搜尋、書籤、標籤、格式、無封面）
 * @returns {boolean}
 */
function hasActiveFilters() {
    return Boolean(
        state.shelfId ||
        state.searchQuery ||
        state.bookmarkFilter ||
        (state.tagFilter && state.tagFilter.length > 0) ||
        state.fileType ||
        state.noCoverOnly ||
        state.duplicatesOnly
    );
}

/**
 * 渲染漫畫封面網格
 * 使用 DocumentFragment 批次插入 DOM，避免多次回流 (reflow)
 */
function renderGrid() {
    const grid = DOM.mangaGrid;
    const fragment = document.createDocumentFragment();

    if (state.mangaItems.length === 0) {
        // 無漫畫時的提示：區分「空書架」、「搜尋／篩選無結果」、「無重複漫畫」與「尚未選擇目錄／目錄為空」
        const filtering = hasActiveFilters();
        const onlyShelfFilter = Boolean(state.shelfId)
            && !state.searchQuery
            && !state.bookmarkFilter
            && (!state.tagFilter || state.tagFilter.length === 0)
            && !state.fileType
            && !state.noCoverOnly
            && !state.duplicatesOnly;
        const onlyDuplicatesFilter = state.duplicatesOnly
            && !state.searchQuery
            && !state.bookmarkFilter
            && (!state.tagFilter || state.tagFilter.length === 0)
            && !state.fileType
            && !state.noCoverOnly;
        const activeShelf = window.Bookshelf ? Bookshelf.getActiveShelf() : null;
        const shelfName = activeShelf ? activeShelf.name : "";
        DOM.mangaGrid.style.display = "none";
        if (DOM.viewBar) DOM.viewBar.style.display = "none";
        DOM.emptyState.style.display = "flex";
        DOM.emptyState.querySelector("h2").textContent =
            onlyShelfFilter
                ? _tt("shelf.empty_shelf_title", { name: shelfName }, "書架「" + shelfName + "」尚無漫畫")
                : onlyDuplicatesFilter
                    ? _tt("grid.no_duplicates", null, "沒有偵測到重複漫畫")
                    : filtering
                        ? _tt("grid.no_match", null, "找不到符合的漫畫")
                        : _tt("grid.no_manga", null, "沒有漫畫");
        DOM.emptyState.querySelector("p").textContent =
            onlyShelfFilter
                ? _tt("shelf.empty_shelf_desc", null, "切換回「全部漫畫」後，對任意漫畫點擊右鍵並選擇「加入書架」即可收錄作品")
                : onlyDuplicatesFilter
                    ? _tt("grid.no_duplicates_desc", null, "目前漫畫庫中未發現標題或編號重複的作品")
                    : state.searchQuery
                        ? _tt("grid.no_name_match", {q: state.searchQuery}, "沒有名稱包含「" + state.searchQuery + "」的漫畫，請嘗試其他關鍵字")
                        : filtering
                            ? _tt("grid.no_filter_match", null, "沒有符合目前篩選條件的漫畫，請調整或清除篩選條件")
                            : _tt("grid.select_folder_hint", null, "請選擇包含漫畫子資料夾的目錄");
        DOM.btnSelectFolderEmpty.style.display =
            filtering ? "none" : "inline-flex";
        if (DOM.btnExitShelfEmpty) {
            DOM.btnExitShelfEmpty.style.display = onlyShelfFilter ? "inline-flex" : "none";
        }
        DOM.appFooter.style.display = "none";
        return;
    }

    // 隱藏空狀態，顯示視圖微條與網格
    DOM.emptyState.style.display = "none";
    if (DOM.btnExitShelfEmpty) DOM.btnExitShelfEmpty.style.display = "none";
    if (DOM.viewBar) DOM.viewBar.style.display = "flex";
    DOM.mangaGrid.style.display = "grid";
    DOM.appFooter.style.display = "flex";

    // 建立每個漫畫卡片
    state.mangaItems.forEach((manga, index) => {
        const card = createMangaCard(manga, index);
        fragment.appendChild(card);
    });

    // 清空並重新填充網格
    grid.innerHTML = "";
    grid.appendChild(fragment);

    // 載入覆蓋層是網格的子元素，上面的 innerHTML 清空會把它一起移除；
    // 沒有重新掛回的話，第一次渲染之後 Loading.showGrid() 就永遠找不到元素，
    // 翻頁／篩選時的「載入中」提示會靜默失效（v0.7.13 修復）
    if (DOM.gridLoadingOverlay) {
        grid.appendChild(DOM.gridLoadingOverlay);
    }

    // 捲動到頂部
    document.getElementById("app-main").scrollTop = 0;
}

/**
 * 建立單一漫畫卡片元素
 * @param {object} manga - 漫畫中繼資料
 * @param {number} index - 在當前頁面中的索引
 * @returns {HTMLElement} 漫畫卡片 DOM 元素
 */
function createMangaCard(manga, index) {
    const card = document.createElement("div");
    card.className = "manga-card";
    if (manga.bookmarked) {
        card.classList.add("bookmarked");
    }
    if (!manga.has_cover) {
        card.classList.add("no-cover"); // 無封面漫畫的特殊樣式
    }
    card.setAttribute("data-manga-id", manga.id);
    card.setAttribute("data-index", index);

    // 封面圖片容器
    const coverWrapper = document.createElement("div");
    coverWrapper.className = "card-cover-wrapper";

    // 右上角毛玻璃書籤按鈕（點擊直接切換書籤，不觸發開詳情）
    const bookmarkBtn = document.createElement("button");
    bookmarkBtn.type = "button";
    bookmarkBtn.className = "card-bookmark-btn";
    bookmarkBtn.title = manga.bookmarked
        ? _tt("lightbox.unbookmark", null, "取消書籤")
        : _tt("lightbox.bookmark", null, "加入書籤");
    bookmarkBtn.innerHTML =
        '<svg class="ui-svg ui-svg-sm" viewBox="0 0 24 24" aria-hidden="true">' +
        '<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>' +
        "</svg>";
    bookmarkBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        toggleBookmark(manga.id);
    });

    // 左上角格式角標（壓縮檔 / PDF；資料夾不顯示）
    let formatPill = null;
    if (manga.type === "archive") {
        formatPill = document.createElement("span");
        formatPill.className = "card-format-pill";
        formatPill.textContent = manga.relative_path
            ? manga.relative_path.split(".").pop().toUpperCase()
            : "ARCHIVE";
    } else if (manga.type === "pdf") {
        formatPill = document.createElement("span");
        formatPill.className = "card-format-pill";
        formatPill.textContent = _tt("card.pdf", null, "PDF");
    }

    if (manga.has_cover) {
        // --- 有封面：正常顯示圖片與延遲載入 ---
        const placeholder = document.createElement("div");
        placeholder.className = "card-placeholder";
        var imgPlaceholder = document.createElement("img");
        imgPlaceholder.src = "/icon/book-open.svg";
        imgPlaceholder.className = "icon-hero";
        imgPlaceholder.alt = "";
        placeholder.appendChild(imgPlaceholder);

        const img = document.createElement("img");
        img.className = "card-cover";
        const coverSuffix = manga._coverRev ? `?v=${manga._coverRev}` : "";
        img.setAttribute("data-src", `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}${coverSuffix}`);
        img.alt = manga.name;
        img.loading = "lazy";

        img.onload = () => { img.classList.add("loaded"); };
        img.onerror = () => {
            // 載入失敗時換成問號圖標
            imgPlaceholder.src = "/icon/circle-question-mark.svg";
        };

        coverWrapper.appendChild(img);
        coverWrapper.appendChild(placeholder);
        if (formatPill) coverWrapper.appendChild(formatPill);
        coverWrapper.appendChild(bookmarkBtn);
    } else {
        // --- 無封面：顯示新增封面提示 ---
        const noCoverPlaceholder = document.createElement("div");
        noCoverPlaceholder.className = "card-placeholder no-cover-placeholder";
        noCoverPlaceholder.innerHTML =
            '<span class="no-cover-icon"><img src="/icon/file-question-mark.svg" style="width:2.5rem;height:2.5rem;opacity:0.6" alt=""></span>' +
            '<span class="no-cover-text">' + _tt("card.click_add_cover", null, "點擊新增封面") + '</span>';
        noCoverPlaceholder.style.opacity = "1";

        const noCoverBadge = document.createElement("span");
        noCoverBadge.className = "card-no-cover-badge";
        noCoverBadge.textContent = _tt("card.no_cover", null, "無封面");

        coverWrapper.appendChild(noCoverPlaceholder);
        if (formatPill) coverWrapper.appendChild(formatPill);
        coverWrapper.appendChild(bookmarkBtn);
        coverWrapper.appendChild(noCoverBadge);
    }

    // 重複漫畫分組角標（僅在重複漫畫模式時顯示，不同組別輪換色系方便比對）
    if (typeof manga.duplicate_group === "number" && manga.duplicate_group > 0) {
        const paletteIdx = (manga.duplicate_group - 1) % DUP_PALETTE_COUNT;
        card.classList.add("is-duplicate");
        card.setAttribute("data-dup-palette", String(paletteIdx));

        const dupBadge = document.createElement("span");
        dupBadge.className = "card-dup-badge" + (manga.has_cover ? "" : " pos-right");
        const groupSize = manga.duplicate_group_size || 2;
        dupBadge.textContent = "#" + manga.duplicate_group + " \u00B7 " + groupSize;

        const reasonKeyMap = {
            dlsite: ["card.dup_reason_dlsite", "相同作品編號"],
            exact_title: ["card.dup_reason_exact", "標題相同"],
            similar_title: ["card.dup_reason_similar", "標題高度相似"],
        };
        const reasonPair = reasonKeyMap[manga.duplicate_reason] || reasonKeyMap.exact_title;
        const reasonText = _tt(reasonPair[0], null, reasonPair[1]);
        dupBadge.title = _tt(
            "card.dup_group_tooltip",
            { group: manga.duplicate_group, count: groupSize, reason: reasonText },
            "可能重複 #" + manga.duplicate_group + "（共 " + groupSize + " 本 · " + reasonText + "）"
        );
        coverWrapper.appendChild(dupBadge);
    }

    // 卡片資訊區
    const cardInfo = document.createElement("div");
    cardInfo.className = "card-info";

    const title = document.createElement("div");
    title.className = "card-title";
    title.textContent = manga.name;
    // 重複模式下若有子目錄路徑，於 tooltip 附帶相對路徑方便分辨兩份檔案位置
    if (manga.duplicate_group && manga.relative_path && manga.relative_path.indexOf("/") >= 0) {
        title.title = manga.name + "\n" + manga.relative_path;
    } else {
        title.title = manga.name;
    }

    const meta = document.createElement("div");
    meta.className = "card-meta";

    const badgesGroup = document.createElement("div");
    badgesGroup.className = "card-badges";

    const fileCount = document.createElement("span");
    fileCount.className = "card-file-count";
    if (manga.type === "archive") {
        fileCount.innerHTML = '<img src="/icon/package.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);
    } else if (manga.type === "pdf") {
        fileCount.innerHTML = '<img src="/icon/file-text.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);
    } else {
        fileCount.innerHTML = '<img src="/icon/image.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);
    }

    // 標題特殊標示徽章（格式角標已移至封面左上角，底部可完整顯示最多 3 個特殊標示）
    if (window.CardBadges && typeof window.CardBadges.createElements === "function") {
        const specialBadges = window.CardBadges.createElements(manga.name, _tt, {
            hasFormatBadge: false,
        });
        specialBadges.forEach((badgeEl) => badgesGroup.appendChild(badgeEl));
    }

    meta.appendChild(badgesGroup);
    meta.appendChild(fileCount);
    cardInfo.appendChild(title);
    cardInfo.appendChild(meta);

    card.appendChild(coverWrapper);
    card.appendChild(cardInfo);

    // 點擊事件：有封面→直接開統一漫畫詳情頁，無封面→封面新增對話框
    card.addEventListener("click", () => {
        if (manga.has_cover) {
            openMangaPreview(manga);
        } else {
            openCoverUploadModal(manga);
        }
    });

    // 右鍵選單（v1.5.3）
    card.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        e.stopPropagation();
        ContextMenu.show(manga.id, e.clientX, e.clientY);
    });

    return card;
}

// ==================================================================
// Intersection Observer — 圖片延遲載入 (Lazy Loading)
// ==================================================================

/**
 * 建立 Intersection Observer 實例
 * 監控所有帶有 data-src 屬性的 <img> 元素，
 * 當元素進入可視區域時才載入實際圖片。
 */
const imageObserver = new IntersectionObserver(
    (entries) => {
        entries.forEach((entry) => {
            if (!entry.isIntersecting) return;

            const img = entry.target;
            const src = img.getAttribute("data-src");
            if (!src) return;

            // 設定 src 觸發圖片載入
            img.src = src;
            img.removeAttribute("data-src");

            // 停止監控已載入的圖片
            imageObserver.unobserve(img);
        });
    },
    {
        root: document.getElementById("app-main"),    // 以主內容區為觀測根元素
        rootMargin: OBSERVER_ROOT_MARGIN,             // 提前 200px 開始載入
        threshold: 0.01,                              // 1% 可見即觸發
    }
);

/**
 * 在每次網格渲染後，使用 MutationObserver 自動觀測新增的圖片元素
 * 確保所有延遲載入圖片都被 Intersection Observer 監控
 */
const gridMutationObserver = new MutationObserver((mutations) => {
    mutations.forEach((mutation) => {
        mutation.addedNodes.forEach((node) => {
            // 直接新增的 img 元素
            if (node.nodeType === Node.ELEMENT_NODE) {
                observeImagesInElement(node);
            }
        });
    });
});

/**
 * 遞迴搜尋元素中的所有延遲圖片並開始觀測
 * @param {HTMLElement} element - 父元素
 */
function observeImagesInElement(element) {
    if (element.tagName === "IMG" && element.hasAttribute("data-src")) {
        imageObserver.observe(element);
    }
    // 搜尋子元素中的圖片
    const imgs = element.querySelectorAll ? element.querySelectorAll("img[data-src]") : [];
    imgs.forEach((img) => imageObserver.observe(img));
}

// 開始監控漫畫網格的 DOM 變化
gridMutationObserver.observe(DOM.mangaGrid, { childList: true, subtree: true });

// ==================================================================
// 分頁控制 (Pagination)
// ==================================================================

/** 更新分頁控制項的狀態與顯示 */
function updatePagination() {
    DOM.pageCurrent.value = state.page;
    DOM.pageTotal.textContent = state.totalPages;
    DOM.totalCount.textContent = state.total;

    // 第一頁 / 上一頁按鈕：在第一頁時禁用
    DOM.btnFirstPage.disabled = state.page <= 1;
    DOM.btnPrevPage.disabled = state.page <= 1;

    // 下一頁 / 最後一頁按鈕：在最後一頁時禁用
    DOM.btnNextPage.disabled = state.page >= state.totalPages;
    DOM.btnLastPage.disabled = state.page >= state.totalPages;

    // 無資料時隱藏分頁
    DOM.appFooter.style.display = state.total > 0 ? "flex" : "none";
}

/** 跳轉到指定頁碼 */
async function goToPage(page) {
    const target = Math.max(1, Math.min(page, state.totalPages));
    if (target === state.page) return;
    state.page = target;
    await loadManga();
}

/**
 * 首頁分頁輸入框：Enter / 失焦時跳轉到指定頁碼
 * 輸入無效或超出範圍時由 goToPage 夾取，載入後 updatePagination 會同步顯示值
 */
function handlePageInputCommit() {
    const val = parseInt(DOM.pageCurrent.value, 10);
    if (Number.isNaN(val)) {
        DOM.pageCurrent.value = state.page;
        return;
    }
    const clamped = Math.max(1, Math.min(val, state.totalPages));
    if (clamped !== state.page) {
        goToPage(clamped);
    } else {
        DOM.pageCurrent.value = state.page;
    }
}

// ==================================================================
// 排序 (Sorting)
// ==================================================================

/** 產生新的隨機排序種子（31 位元整數，符合後端 int 參數） */
function newRandomSeed() {
    return Math.floor(Math.random() * 0x7fffffff);
}

/** 依目前排序模式同步升冪/降冪按鈕狀態（隨機排序時禁用） */
function syncOrderToggle() {
    DOM.orderToggle.disabled = state.sort === "random";
}

/** 更新排序設定並重新載入 */
async function updateSort() {
    state.sort = DOM.sortSelect.value;
    if (state.sort === "random") {
        // 每次打開隨機排序都產生新種子，讓每部漫畫的出現順序不同
        state.randomSeed = newRandomSeed();
    } else {
        state.randomSeed = null;
    }
    syncOrderToggle();
    if (window.UiShell) UiShell.syncSort(state.sort);
    state.page = 1; // 排序變更時回到第一頁
    await loadManga();
}

/** 切換排序方向 */
async function toggleOrder() {
    if (state.sort === "random") return; // 隨機排序沒有升冪/降冪之分
    state.order = state.order === "asc" ? "desc" : "asc";
    if (state.order === "asc") {
        DOM.orderIcon.classList.add("rotated");
    } else {
        DOM.orderIcon.classList.remove("rotated");
    }
    DOM.orderToggle.title = state.order === "asc" ? _tt("header.sort_asc", null, "目前：升冪排序") : _tt("header.sort_desc", null, "目前：降冪排序");
    state.page = 1;
    await loadManga();
}

// ==================================================================
// 搜尋 (Search)
// ==================================================================

/**
 * 處理搜尋輸入（含防抖）
 * 使用者停止輸入 300ms 後才觸發查詢，避免過多 API 請求
 */
function handleSearchInput() {
    const query = DOM.searchInput.value.trim();

    // 顯示/隱藏清除按鈕
    if (query) {
        DOM.searchClear.classList.add("visible");
    } else {
        DOM.searchClear.classList.remove("visible");
    }

    // 清除之前的計時器
    if (state.searchTimer) {
        clearTimeout(state.searchTimer);
    }

    // 設定新的防抖計時器
    state.searchTimer = setTimeout(async () => {
        state.searchQuery = query;
        state.page = 1;
        if (window.FilterPanel) FilterPanel.syncExternalState();
        await loadManga();
    }, SEARCH_DEBOUNCE_MS);
}

/** 清除搜尋內容 */
function clearSearch(silent = false) {
    const isSilent = silent === true;
    DOM.searchInput.value = "";
    DOM.searchClear.classList.remove("visible");
    state.searchQuery = "";
    state.page = 1;
    // 若之前有未觸發的搜尋計時器則清除
    if (state.searchTimer) {
        clearTimeout(state.searchTimer);
    }
    if (window.FilterPanel) FilterPanel.syncExternalState();
    if (!isSilent) {
        loadManga();
    }
}

// ==================================================================
// 書籤過濾 (Bookmark Filter)
// ==================================================================

/** 設定書籤過濾模式 */
async function setBookmarkFilter(enabled, silent = false) {
    state.bookmarkFilter = Boolean(enabled);
    state.page = 1;

    // 更新按鈕樣式
    if (state.bookmarkFilter) {
        DOM.btnBookmarkFilter.classList.add("active");
        DOM.bookmarkFilterIcon.classList.remove("icon-star-inactive");
    } else {
        DOM.btnBookmarkFilter.classList.remove("active");
        DOM.bookmarkFilterIcon.classList.add("icon-star-inactive");
    }

    if (window.FilterPanel) FilterPanel.syncExternalState();
    if (!silent) {
        await loadManga();
    }
}

/** 切換書籤過濾模式 */
async function toggleBookmarkFilter() {
    await setBookmarkFilter(!state.bookmarkFilter);
}

// ==================================================================
// 書籤切換 (Bookmark Toggle)
// ==================================================================

/**
 * 切換指定漫畫的書籤狀態
 * @param {string} mangaId - 漫畫 ID
 * @returns {Promise<boolean>} 切換後是否已書籤
 */
async function toggleBookmark(mangaId) {
    try {
        const result = await apiCall(`/bookmark/${encodeURIComponent(mangaId)}`, {
            method: "POST",
        });
        if (result) {
            // 更新記憶體中的書籤狀態
            const manga = state.mangaItems.find((m) => m.id === mangaId);
            if (manga) {
                manga.bookmarked = result.bookmarked;
            }
            // 若在詳情頁中，同步更新詳情頁書籤按鈕
            if (state.previewManga && state.previewManga.id === mangaId) {
                state.previewManga.bookmarked = result.bookmarked;
                updatePreviewBookmarkButton();
            }
            showToast(
                result.bookmarked ? _tt("toast.bookmark_added_full", null, "⭐ 已加入書籤") : _tt("toast.bookmark_removed_full", null, "已取消書籤"),
                "success"
            );
            // 重新渲染當前頁面以更新卡片書籤圖示
            renderGrid();
        }
        return result ? result.bookmarked : false;
    } catch {
        return false;
    }
}

// ==================================================================
// 純大圖封面燈箱 (Lightbox) — 僅於詳情頁點擊封面時開啟
// ==================================================================

/**
 * 開啟純大圖封面賞析燈箱
 * @param {object} manga - 漫畫中繼資料
 */
function openLightbox(manga) {
    if (!manga || !manga.id) return;

    // 先取消殘留的退場計時器，避免 160ms 前的 closeLightbox 清理回呼覆寫新狀態
    if (window.Motion) Motion.abort(DOM.lightbox);

    const seq = ++lightboxLoadSeq;
    state.lightboxManga = manga;

    Loading.showLightbox();
    const lbSuffix = manga._coverRev ? `?v=${manga._coverRev}` : "";
    DOM.lightboxImage.onload = null;
    DOM.lightboxImage.onerror = null;
    DOM.lightboxImage.removeAttribute("src");
    DOM.lightboxImage.onload = function () {
        if (seq === lightboxLoadSeq) Loading.hideLightbox();
    };
    DOM.lightboxImage.onerror = function () {
        if (seq === lightboxLoadSeq) Loading.hideLightbox();
    };
    DOM.lightboxImage.src = `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}${lbSuffix}`;

    DOM.lightbox.style.display = "flex";
    openOverlay(DOM.lightbox);
}

/** 關閉燈箱（立即作廢舊載入回呼；退場結束後才清圖片與狀態，避免動畫中內容先消失） */
function closeLightbox() {
    lightboxLoadSeq += 1;
    DOM.lightboxImage.onload = null;
    DOM.lightboxImage.onerror = null;
    Loading.hideLightbox(true);
    closeOverlay(DOM.lightbox, () => {
        DOM.lightbox.style.display = "none";
        DOM.lightboxImage.removeAttribute("src");
        Loading.hideLightbox(true);
        state.lightboxManga = null;
    });
}

/** 更新詳情頁中的書籤按鈕狀態與文字 */
function updatePreviewBookmarkButton() {
    if (!state.previewManga || !DOM.previewBookmark) return;
    const isBookmarked = Boolean(state.previewManga.bookmarked);
    DOM.previewBookmark.classList.toggle("active", isBookmarked);
    DOM.previewBookmark.innerHTML = isBookmarked
        ? '<img src="/icon/star.svg" class="icon-svg-sm" alt=""><span>' + _tt("lightbox.unbookmark", null, "取消書籤") + "</span>"
        : '<img src="/icon/star.svg" class="icon-svg-sm icon-star-inactive" alt=""><span>' + _tt("lightbox.bookmark", null, "加入書籤") + "</span>";
}

// ==================================================================
// 統一漫畫詳情頁 (Manga Preview) — 封面、資訊、標籤、操作與頁面總覽
// ==================================================================

/** 中止進行中的詳情頁頁面清單請求（遵守 J3） */
function abortPreviewLoad() {
    if (previewLoadController) {
        previewLoadController.abort();
        previewLoadController = null;
    }
}

/**
 * 開啟統一漫畫詳情頁（合併原 Lightbox 與 Preview）
 * @param {object} manga - 漫畫資料
 */
async function openMangaPreview(manga) {
    if (!manga || !manga.id) return;

    // 先取消殘留的退場動畫與清理回呼，避免 160ms 前的 closeMangaPreview 覆寫新狀態
    if (window.Motion) Motion.abort(DOM.preview);

    // 遞增載入序號並中止前一個進行中的頁面清單請求
    abortPreviewLoad();
    const seq = ++previewLoadSeq;
    const controller = typeof AbortController === "function" ? new AbortController() : null;
    previewLoadController = controller;

    // 立即清空前一本漫畫的頁面與標籤 DOM，避免舊內容閃現或混入新漫畫
    state.previewManga = manga;
    state.previewPages = [];
    state.previewThumbPage = 0;
    window._previewMangaId = manga.id;
    if (DOM.previewPagesGrid) DOM.previewPagesGrid.innerHTML = "";
    if (DOM.previewPagesPagination) DOM.previewPagesPagination.style.display = "none";
    if (DOM.previewTagsList) DOM.previewTagsList.innerHTML = "";

    if (window.UiShell) UiShell.closeAllMenus();

    const isArchive = manga.type === "archive";
    const isPdf = manga.type === "pdf";
    var typeIconHtml = isArchive
        ? '<img src="/icon/package.svg" class="icon-svg-sm" alt="">'
        : isPdf
            ? '<img src="/icon/file-text.svg" class="icon-svg-sm" alt="">'
            : '<img src="/icon/folder.svg" class="icon-svg-sm" alt="">';
    var typeText = isArchive
        ? _tt("filter.type_archive", null, "壓縮檔")
        : isPdf
            ? _tt("filter.type_pdf", null, "PDF")
            : _tt("filter.type_folder", null, "資料夾");

    // 路徑麵包屑與封面（先清除舊 src 再指派，避免慢載時短暫顯示前一本封面）
    if (DOM.previewPath) {
        DOM.previewPath.textContent = manga.relative_path || manga.name;
        DOM.previewPath.title = manga.relative_path || manga.name;
    }
    const previewSuffix = manga._coverRev ? `?v=${manga._coverRev}` : "";
    DOM.previewCover.removeAttribute("src");
    DOM.previewCover.src = `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}${previewSuffix}`;
    DOM.previewTitle.textContent = manga.name;

    DOM.previewDetails.innerHTML =
        '<span class="preview-meta-chip">' + typeIconHtml + " " + typeText + "</span>" +
        '<span class="preview-meta-chip"><img src="/icon/image.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0) + "</span>";

    // 更新「開啟資料夾 / 壓縮檔 / PDF」按鈕（無頭模式隱藏）
    if (DOM.previewOpenFolder) {
        if (!state.serverCapabilities.canOpenFolder) {
            DOM.previewOpenFolder.style.display = "none";
        } else {
            DOM.previewOpenFolder.style.display = "";
            DOM.previewOpenFolder.innerHTML = isArchive
                ? '<img src="/icon/package.svg" class="icon-svg-sm" alt=""><span>' + _tt("lightbox.open_archive", null, "開啟壓縮檔") + "</span>"
                : isPdf
                    ? '<img src="/icon/file-text.svg" class="icon-svg-sm" alt=""><span>' + _tt("lightbox.open_pdf", null, "開啟 PDF") + "</span>"
                    : '<img src="/icon/folder.svg" class="icon-svg-sm" alt=""><span>' + _tt("lightbox.open_folder", null, "開啟資料夾") + "</span>";
        }
    }

    updatePreviewBookmarkButton();

    // 查詢下一話推薦（v0.7.19 整合進詳情頁卡片）
    if (window.NextEpisode) {
        NextEpisode.check(manga);
    }

    // 載入作品簡介與刮削中繼資料
    if (window.Metadata) {
        Metadata.load(manga.id);
    }

    // 顯示詳情頁（先顯示資訊區，縮圖區顯示 loading）
    DOM.preview.style.display = "flex";
    openOverlay(DOM.preview);
    Loading.showPreview();

    // 載入頁面列表
    let pagesData = null;
    try {
        pagesData = await apiCall(`/manga/${encodeURIComponent(manga.id)}/pages`, {
            signal: controller ? controller.signal : undefined,
        });
    } catch {
        pagesData = null;
    } finally {
        if (previewLoadController === controller) {
            previewLoadController = null;
        }
    }

    // 競態防衛：若期間已切換漫畫或關閉詳情頁，直接丟棄過期回應
    if (seq !== previewLoadSeq || !state.previewManga || state.previewManga.id !== manga.id) {
        return;
    }

    state.previewPages = (pagesData && Array.isArray(pagesData.pages)) ? pagesData.pages : [];
    Loading.hidePreview();

    // 渲染縮圖
    renderPreviewThumbnails();

    // 渲染標籤（v1.5）
    window._previewMangaId = manga.id;
    if (window.Tags) {
        window.Tags.renderMangaTags(manga.id, DOM.previewTagsList);
        window.Tags._buildComboBox(manga.id);
    }
}

/** 關閉漫畫詳情頁（立即作廢舊載入；清空標籤與圖片延後到退場結束） */
function closeMangaPreview() {
    previewLoadSeq += 1;
    abortPreviewLoad();
    Loading.hidePreview(true);
    if (window.UiShell) UiShell.closeAllMenus();
    closeOverlay(DOM.preview, () => {
        DOM.preview.style.display = "none";
        DOM.previewCover.removeAttribute("src");
        state.previewManga = null;
        state.previewPages = [];
        state.previewThumbPage = 0;
        window._previewMangaId = null;
        if (DOM.previewPagesGrid) DOM.previewPagesGrid.innerHTML = "";
        if (DOM.previewPagesPagination) DOM.previewPagesPagination.style.display = "none";
        if (DOM.previewTagsList) DOM.previewTagsList.innerHTML = "";
        if (window.NextEpisode && typeof NextEpisode.clearPreview === "function") {
            NextEpisode.clearPreview();
        }
        if (window.Metadata) {
            Metadata.clear();
        }
    });
}

/**
 * 渲染當前頁的頁面縮圖網格
 */
function renderPreviewThumbnails() {
    const grid = DOM.previewPagesGrid;
    if (!grid) return;

    const totalPages = state.previewPages.length;
    const perPage = state.PREVIEW_THUMBS_PER_PAGE;
    const currentPage = state.previewThumbPage;
    const totalThumbPages = Math.max(1, Math.ceil(totalPages / perPage));

    // 清空網格
    grid.innerHTML = "";

    if (totalPages === 0) {
        grid.innerHTML = '<div class="preview-pages-empty">' + _tt("preview.no_pages", null, "尚無頁面資訊") + '</div>';
        DOM.previewPagesPagination.style.display = "none";
        return;
    }

    const startIdx = currentPage * perPage;
    const endIdx = Math.min(startIdx + perPage, totalPages);

    for (let i = startIdx; i < endIdx; i++) {
        const page = state.previewPages[i];
        const card = document.createElement("div");
        card.className = "preview-page-thumb";
        card.title = _tt("preview.page_hint", {page: i+1, file: page.filename}, "第 " + (i+1) + " 頁 — " + page.filename);
        card.addEventListener("click", () => {
            const manga = state.previewManga;
            closeMangaPreview();
            setTimeout(() => {
                openReader(manga, { mode: "page", pageIndex: i });
            }, MODAL_SWITCH_DELAY_MS);
        });

        const img = document.createElement("img");
        img.src = `${API_BASE}/manga/${encodeURIComponent(state.previewManga.id)}/page/${i}/thumb`;
        img.alt = _tt("preview.page_num", {page: i+1}, "第 " + (i+1) + " 頁");
        img.loading = "lazy";

        const idxLabel = document.createElement("span");
        idxLabel.className = "page-thumb-index";
        idxLabel.textContent = i + 1;

        card.appendChild(img);
        card.appendChild(idxLabel);
        grid.appendChild(card);
    }

    // 更新分頁控制
    const pagination = DOM.previewPagesPagination;
    if (totalThumbPages <= 1) {
        pagination.style.display = "none";
    } else {
        pagination.style.display = "flex";
        DOM.previewThumbCounter.textContent = `${currentPage + 1} / ${totalThumbPages}`;
        DOM.previewThumbFirst.disabled = currentPage <= 0;
        DOM.previewThumbPrev.disabled = currentPage <= 0;
        DOM.previewThumbNext.disabled = currentPage >= totalThumbPages - 1;
        DOM.previewThumbLast.disabled = currentPage >= totalThumbPages - 1;
    }
}

/**
 * 縮圖網格翻頁
 * @param {string} direction - "first" | "prev" | "next" | "last"
 */
function navigatePreviewThumbs(direction) {
    const totalPages = state.previewPages.length;
    const perPage = state.PREVIEW_THUMBS_PER_PAGE;
    const totalThumbPages = Math.max(1, Math.ceil(totalPages / perPage));

    switch (direction) {
        case "first":
            state.previewThumbPage = 0;
            break;
        case "prev":
            state.previewThumbPage = Math.max(0, state.previewThumbPage - 1);
            break;
        case "next":
            state.previewThumbPage = Math.min(totalThumbPages - 1, state.previewThumbPage + 1);
            break;
        case "last":
            state.previewThumbPage = totalThumbPages - 1;
            break;
    }

    renderPreviewThumbnails();
}

// ==================================================================
// 日誌對話框 (Logs Modal, v0.7.11)
// ==================================================================

/** 開啟應用程式日誌對話框（實際 DOM 操作由 logs.js 負責） */
function openLogsModal() {
    if (window.Logs) Logs.open();
}

/** 關閉應用程式日誌對話框 */
function closeLogsModal() {
    if (window.Logs) Logs.close();
}

// ==================================================================
// 設定對話框 (Settings Modal)
// ==================================================================

/**
 * 開啟設定對話框
 * 載入標籤管理面板、快取統計資訊並顯示設定介面
 */
function openSettingsModal() {
    DOM.settingsModal.style.display = "flex";
    openOverlay(DOM.settingsModal);

    // 同步每頁數量下拉選單（直接取 DOM 元素，避免任何參考問題）
    const perPageEl = document.getElementById("per-page-select");
    if (perPageEl) {
        perPageEl.value = String(state.perPage);
    }

    // 同步閱讀器雙頁與翻頁動畫偏好設定控制項
    syncReaderSettingsUI();

    // 載入快取統計
    loadCacheStats();

    // 初始化標籤管理面板（v1.5）
    if (window.Tags) {
        window.Tags.initSettingsPanel();
    }

    // 載入刮削設定、翻譯字典與批次進度
    if (window.ScraperSettings) {
        ScraperSettings.onSettingsOpen();
    }
}

/** 關閉設定對話框 */
function closeSettingsModal() {
    if (window.ScraperSettings) {
        ScraperSettings.onSettingsClose();
    }
    closeOverlay(DOM.settingsModal, () => {
        DOM.settingsModal.style.display = "none";
    });
}

/**
 * 更新每頁顯示漫畫數量
 * 立即生效並重新載入目前頁面
 */
function updatePerPage() {
    const perPageEl = document.getElementById("per-page-select");
    if (!perPageEl) return;

    const newPerPage = parseInt(perPageEl.value, 10);
    if (isNaN(newPerPage) || newPerPage === state.perPage) return;

    state.perPage = newPerPage;
    state.page = 1;
    state.loading = false;

    // 持久化到後端
    apiCall("/settings", {
        method: "PUT",
        body: JSON.stringify({ per_page: newPerPage }),
    }).catch(() => {});

    // 重新載入漫畫清單
    loadManga();
}

/**
 * 載入快取統計資訊
 */
async function loadCacheStats() {
    const statsEl = DOM.cacheStatsText;
    if (!statsEl) return;

    try {
        const stats = await apiCall("/cache/stats");
        if (!stats) throw new Error("empty stats");
        statsEl.textContent = _tt("settings.cache_stats_detail", {count: stats.file_count, size: stats.total_size}, stats.file_count + " 個檔案，共 " + stats.total_size);
    } catch {
        statsEl.textContent = _tt("settings.cache_stats_unavailable", null, "無法取得統計");
    }
}

/**
 * 清除所有縮圖快取
 * 需要使用者二次確認，清除後顯示結果
 */
function openCacheClearModal() {
    DOM.cacheClearStatus.style.display = "none";
    DOM.cacheClearConfirmBtn.disabled = false;
    DOM.cacheClearModal.style.display = "flex";
    openOverlay(DOM.cacheClearModal);
}

function closeCacheClearModal() {
    closeOverlay(DOM.cacheClearModal, () => {
        DOM.cacheClearModal.style.display = "none";
    });
}

async function handleCacheClearConfirm() {
    DOM.cacheClearConfirmBtn.disabled = true;
    DOM.cacheClearStatus.style.display = "block";
    DOM.cacheClearStatus.textContent = _tt("modal.clearing", null, "⏳ 正在清除…");
    DOM.cacheClearStatus.className = "cover-upload-status loading";

    try {
        const result = await apiCall("/cache/clear", {
            method: "POST",
            timeoutMs: LONG_API_TIMEOUT_MS,
        });
        if (result && result.success) {
            closeCacheClearModal();
            showToast(result.message, "success");
            await loadCacheStats();
        }
    } catch {
        DOM.cacheClearStatus.textContent = _tt("toast.cache_clear_failed", null, "❌ 清除快取失敗");
        DOM.cacheClearStatus.className = "cover-upload-status error";
        DOM.cacheClearConfirmBtn.disabled = false;
    }
}

/**
 * 處理「重置所有本地資料」完成後的前端狀態同步
 * 將 UI、篩選條件、設定與封面牆回復至剛啟動的初始畫面
 * @param {object} result - POST /api/app/reset 回傳資料
 */
async function handleAppResetComplete(result) {
    stopRestorePolling();
    closeSettingsModal();

    const defaults = (result && result.settings) || {};

    // 1. 重設偏好設定與主題（不重複打 PUT /settings）
    applyTheme(defaults.theme || "dark", false);

    state.perPage = defaults.per_page || DEFAULT_PER_PAGE;
    if (DOM.perPageSelect) {
        DOM.perPageSelect.value = String(state.perPage);
    }

    state.sort = defaults.sort || "name";
    state.randomSeed = null;
    DOM.sortSelect.value = state.sort;
    syncOrderToggle();
    if (window.UiShell) UiShell.syncSort(state.sort);

    state.order = defaults.order || "asc";
    if (state.order === "asc") {
        DOM.orderIcon.classList.add("rotated");
    } else {
        DOM.orderIcon.classList.remove("rotated");
    }

    state.scraperSources = (Array.isArray(defaults.scraper_sources) && defaults.scraper_sources.length > 0)
        ? defaults.scraper_sources
        : ["local", "dlsite", "bangumi", "ehentai"];

    state.readerDoubleFirstSingle = typeof defaults.reader_double_first_single === "boolean"
        ? defaults.reader_double_first_single
        : true;
    state.readerDoubleDirection = defaults.reader_double_direction === "ltr" ? "ltr" : "rtl";
    state.readerPageTurnAnim = typeof defaults.reader_page_turn_anim === "boolean"
        ? defaults.reader_page_turn_anim
        : true;
    state.readerSpineShadow = typeof defaults.reader_spine_shadow === "boolean"
        ? defaults.reader_spine_shadow
        : true;
    syncReaderSettingsUI();

    if (defaults.lang) {
        state.lang = defaults.lang;
        const langEl = document.getElementById("lang-select");
        if (langEl) langEl.value = state.lang;
        if (window.I18n && typeof window.I18n.load === "function") {
            await window.I18n.load(state.lang);
        }
    }

    // 2. 清空搜尋、書籤與篩選條件（靜默重設，不觸發 loadManga）
    clearSearch(true);
    await setBookmarkFilter(false, true);
    state.tagFilter = [];
    state.tagMode = "or";
    state.fileType = "";
    state.noCoverOnly = false;
    state.duplicatesOnly = false;
    state.duplicateGroups = 0;
    state.shelfId = "";

    if (window.Bookshelf) {
        Bookshelf.resetUI();
    }

    if (window.FilterPanel) {
        FilterPanel.setDefinitions([]);
        if (typeof FilterPanel.resetLocalFilters === "function") {
            FilterPanel.resetLocalFilters();
        }
        FilterPanel.close();
        FilterPanel.syncExternalState();
    }
    if (window.Tags && typeof window.Tags.loadDefinitions === "function") {
        await window.Tags.loadDefinitions();
    }

    // 3. 清空漫畫清單並回到歡迎畫面
    state.page = 1;
    state.total = 0;
    state.totalPages = 1;
    state.mangaItems = [];

    DOM.mangaGrid.innerHTML = "";
    DOM.mangaGrid.style.display = "none";
    if (DOM.viewBar) DOM.viewBar.style.display = "none";
    DOM.appFooter.style.display = "none";
    if (DOM.btnSelectFolderEmpty) {
        DOM.btnSelectFolderEmpty.style.display = state.serverCapabilities.canChangeFolder
            ? "inline-flex"
            : "none";
    }
    if (!defaults.lang && window.I18n && typeof window.I18n.applyToDOM === "function") {
        window.I18n.applyToDOM();
    }
    updateHeaderCount();

    const freedSize = (result && result.freed_size) || "0 bytes";
    showToast(
        _tt("toast.reset_app_success", { size: freedSize }, `已重置所有本地資料（釋放 ${freedSize}），您的漫畫檔案未受影響`),
        "success"
    );

    if (result && (result.rescan_started || result.root_folder)) {
        DOM.emptyState.style.display = "none";
        checkExistingScan();
    } else {
        DOM.emptyState.style.display = "flex";
    }
}

// ==================================================================
// 封面新增對話框 (Cover Upload Modal)
// ==================================================================

/**
 * 開啟封面新增對話框
 * 供無封面的漫畫讓使用者選擇圖片作為封面
 * @param {object} manga - 無封面的漫畫資料
 */
function openCoverUploadModal(manga) {
    state.coverUploadManga = manga;
    state.coverUploadFile = null;
    state.coverUploadPath = null;

    // 判斷是「新增封面」還是「更換封面」
    const isReplace = manga.has_cover;

    // 重設對話框狀態
    DOM.coverUploadTitle.innerHTML = isReplace
        ? _tt("modal.cover_change_title", {name: manga.name}, "更換封面：<br>「" + manga.name + "」")
        : _tt("modal.cover_add_title", {name: manga.name}, "新增封面：<br>「" + manga.name + "」");
    const descEl = DOM.coverUploadModal.querySelector(".modal-description");
    if (descEl) {
        descEl.textContent = _tt(
            "cover_picker.desc",
            null,
            "直接點擊下方任一漫畫內頁作為封面（雙擊可立即套用），或從本機選擇其他圖片。"
        );
    }
    const iconImg = DOM.coverUploadModal.querySelector(".dialog-head-title img");
    if (iconImg) {
        iconImg.src = isReplace ? "/icon/refresh-cw.svg" : "/icon/image.svg";
    }

    DOM.coverFileInput.value = "";
    DOM.coverPreviewArea.style.display = "none";
    DOM.coverPreviewImage.src = "";
    DOM.coverUploadSelectBtn.style.display = "";
    DOM.coverUploadConfirmBtn.style.display = "";
    DOM.coverUploadConfirmBtn.disabled = true;
    DOM.coverUploadStatus.style.display = "none";
    DOM.coverUploadStatus.textContent = "";
    DOM.coverUploadStatus.className = "cover-upload-status";

    // 顯示對話框並載入漫畫內頁縮圖供直接挑選
    DOM.coverUploadModal.style.display = "flex";
    openOverlay(DOM.coverUploadModal);
    if (window.CoverPicker) {
        CoverPicker.load(manga);
    }
}

/** 關閉封面新增對話框 */
function closeCoverUploadModal() {
    closeOverlay(DOM.coverUploadModal, () => {
        DOM.coverUploadModal.style.display = "none";
        state.coverUploadManga = null;
        state.coverUploadFile = null;
        state.coverUploadPath = null;
        if (window.CoverPicker) {
            CoverPicker.reset();
        }
    });
}

/**
 * 觸發本機外部圖片選擇對話框（次要選項：想使用非漫畫內頁的圖片時使用）
 */
async function triggerFileSelect() {
    const manga = state.coverUploadManga;
    if (!manga) return;

    // 無頭模式直接使用瀏覽器檔案上傳，略過原生 tkinter 對話框 API
    if (state.serverCapabilities.headless) {
        DOM.coverFileInput.click();
        return;
    }

    const title = _tt("modal.cover_pick_title", null, "請選擇封面圖片");

    // 原生對話框選取 → 顯示預覽 → 確認後套用（互動對話框不設逾時，避免使用者挑選時中斷）
    try {
        const result = await apiCall(
            `/pick-cover-file/${encodeURIComponent(manga.id)}?title=${encodeURIComponent(title)}`,
            { method: "POST", timeoutMs: 0 }
        );
        if (!result || result.cancelled) return;

        if (window.CoverPicker) CoverPicker.clearSelection();
        state.coverUploadFile = null;
        state.coverUploadPath = result.path;
        DOM.coverPreviewImage.src = result.data_url;
        DOM.coverPreviewArea.style.display = "block";
        DOM.coverUploadConfirmBtn.disabled = false;
        DOM.coverUploadStatus.style.display = "none";
    } catch (error) {
        // 原生對話框不可用時退回 HTML 檔案選擇流程
        console.error("[封面] 選擇失敗，退回 HTML 選擇：", error);
        DOM.coverFileInput.click();
    }
}

/**
 * 處理使用者選擇的封面圖片預覽
 * 當使用者從檔案對話框中選擇圖片後呼叫
 */
function handleCoverFileSelected(event) {
    const file = event.target.files[0];
    if (!file) return;

    // 驗證檔案類型
    const allowedTypes = ["image/jpeg", "image/png", "image/webp", "image/bmp", "image/gif"];
    if (!allowedTypes.includes(file.type)) {
        showToast(_tt("toast.unsupported_format", null, "❌ 不支援的圖片格式，請使用 JPG、PNG、WebP、BMP 或 GIF"), "error");
        DOM.coverFileInput.value = "";
        return;
    }

    // 驗證檔案大小（限制 20MB）
    if (file.size > 20 * 1024 * 1024) {
        showToast(_tt("toast.file_too_large", null, "❌ 圖片檔案過大，請選擇小於 20MB 的圖片"), "error");
        DOM.coverFileInput.value = "";
        return;
    }

    if (window.CoverPicker) CoverPicker.clearSelection();
    state.coverUploadFile = file;
    state.coverUploadPath = null;

    // 顯示圖片預覽
    const reader = new FileReader();
    reader.onload = (e) => {
        DOM.coverPreviewImage.src = e.target.result;
        DOM.coverPreviewArea.style.display = "block";
        DOM.coverUploadConfirmBtn.disabled = false;
        DOM.coverUploadStatus.style.display = "none";
    };
    reader.readAsDataURL(file);
}

/**
 * 封面套用成功後的共用處理：更新漫畫資料與時間戳 → 關閉對話框並即時重渲染網格
 * @param {object} manga - 漫畫資料（會被原地更新）
 * @param {object} result - 後端回應（含 cover_path）
 */
function handleCoverApplySuccess(manga, result) {
    const wasReplace = manga.has_cover === true;
    const rev = Date.now();

    // 同步更新當前物件與列表中的漫畫參考，附上 _coverRev 避開瀏覽器縮圖快取
    const syncTarget = (m) => {
        if (!m) return;
        m.has_cover = true;
        m.is_custom_cover = true;
        m.cover_path = result.cover_path;
        m._coverRev = rev;
    };
    syncTarget(manga);
    const inList = state.mangaItems.find((item) => item.id === manga.id);
    if (inList && inList !== manga) syncTarget(inList);
    if (state.previewManga && state.previewManga.id === manga.id) {
        if (state.previewManga !== manga) syncTarget(state.previewManga);
        DOM.previewCover.src = `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}?v=${rev}`;
    }

    DOM.coverUploadStatus.style.display = "block";
    DOM.coverUploadStatus.textContent = _tt("modal.cover_success", null, "✅ 封面設定成功！");
    DOM.coverUploadStatus.className = "cover-upload-status success";

    setTimeout(() => {
        closeCoverUploadModal();
        renderGrid();
        const msg = wasReplace
            ? _tt("toast.cover_replaced", {name: manga.name}, "🔄 「" + manga.name + "」的封面已更換")
            : _tt("toast.cover_set_done", {name: manga.name}, "✅ 「" + manga.name + "」的封面已設定完成");
        showToast(msg, "success");
    }, 350);
}

/**
 * 確認並套用封面圖片到後端：
 * - 若已在內頁挑選器選擇頁碼 → CoverPicker.applySelected()（cover-from-page）
 * - 原生對話框外部圖 → apply-cover；HTML 檔案選擇 → set-cover（FormData）
 */
async function confirmCoverUpload() {
    if (!state.coverUploadManga) return;

    if (window.CoverPicker && CoverPicker.getSelectedIndex() !== null) {
        DOM.coverUploadConfirmBtn.disabled = true;
        const ok = await CoverPicker.applySelected();
        if (!ok) {
            DOM.coverUploadConfirmBtn.disabled = false;
        }
        return;
    }

    if (!state.coverUploadFile && !state.coverUploadPath) return;

    const manga = state.coverUploadManga;

    DOM.coverUploadConfirmBtn.disabled = true;
    DOM.coverUploadStatus.style.display = "block";
    DOM.coverUploadStatus.textContent = _tt("modal.uploading", null, "⏳ 正在上傳並處理封面…");
    DOM.coverUploadStatus.className = "cover-upload-status loading";

    try {
        let result;
        if (state.coverUploadPath) {
            result = await apiCall(`/apply-cover/${encodeURIComponent(manga.id)}`, {
                method: "POST",
                body: JSON.stringify({ path: state.coverUploadPath }),
            });
        } else {
            const formData = new FormData();
            formData.append("file", state.coverUploadFile);

            const response = await fetch(
                `${API_BASE}/set-cover/${encodeURIComponent(manga.id)}`,
                { method: "POST", body: formData, credentials: "same-origin" }
            );

            if (!response.ok) {
                const errorData = await response.json().catch(() => ({}));
                if (response.status === 401 && window.Auth) {
                    Auth.requireLogin();
                }
                throw new Error(errorData.detail || `HTTP ${response.status}`);
            }
            result = await response.json();
        }

        handleCoverApplySuccess(manga, result);

    } catch (error) {
        console.error("[封面] 上傳失敗：", error);
        DOM.coverUploadStatus.textContent = _tt("toast.upload_failed", {msg: error.message}, "❌ 上傳失敗：" + error.message);
        DOM.coverUploadStatus.className = "cover-upload-status error";
    } finally {
        DOM.coverUploadConfirmBtn.disabled = false;
    }
}

// ==================================================================
// 操作：重新命名漫畫（v1.5.3）
// ==================================================================

function findMangaById(mangaId) {
    var manga = state.mangaItems.find(function (m) { return m.id === mangaId; });
    if (manga) return manga;
    if (state.lightboxManga && state.lightboxManga.id === mangaId) return state.lightboxManga;
    if (state.previewManga && state.previewManga.id === mangaId) return state.previewManga;
    return null;
}

function openRenameModal(manga) {
    if (!state.serverCapabilities.canModifyFiles) {
        showToast(_tt("toast.read_only_mode", null, "唯讀模式已啟用，無法修改或刪除漫畫檔案"), "warning");
        return;
    }
    state.renameManga = manga;
    DOM.renameTitle.textContent = _tt("modal.rename_title_inline", null, "修改標題");
    DOM.renameDesc.textContent = _tt("modal.rename_current", {name: manga.name}, "當前名稱：" + manga.name);
    DOM.renameInput.value = manga.name;
    DOM.renameStatus.style.display = "none";
    DOM.renameModal.style.display = "flex";
    openOverlay(DOM.renameModal);
    DOM.renameInput.focus();
    DOM.renameInput.select();
}

function closeRenameModal() {
    closeOverlay(DOM.renameModal, () => {
        DOM.renameModal.style.display = "none";
        DOM.renameInput.value = "";
        state.renameManga = null;
    });
}

async function handleRenameSubmit() {
    if (!state.renameManga) return;
    var newName = DOM.renameInput.value.trim();
    if (!newName) {
        showToast(_tt("toast.enter_new_name", null, "請輸入新名稱"), "error");
        return;
    }
    if (newName === state.renameManga.name) {
        closeRenameModal();
        return;
    }

    const oldId = state.renameManga.id;
    DOM.renameConfirmBtn.disabled = true;
    DOM.renameStatus.style.display = "block";
    DOM.renameStatus.textContent = _tt("modal.renaming", null, "⏳ 正在重新命名…");
    DOM.renameStatus.className = "cover-upload-status loading";

    try {
        var data = await apiCall("/manga/" + encodeURIComponent(oldId) + "/rename", {
            method: "PUT",
            body: JSON.stringify({ new_name: newName }),
        });
        if (data && data.ok) {
            closeRenameModal();
            showToast(_tt("toast.rename_done", {name: newName}, "✅ 已重新命名為「" + newName + "」"), "success");
            await loadManga(1);
            if (window.Tags) window.Tags.refreshAfterFolderScan();
            if (window.Bookshelf) Bookshelf.refresh({ silent: true });
            // 若詳情頁仍開啟且為同一部漫畫，原地刷新為改名後的新資料
            if (state.previewManga && state.previewManga.id === oldId && data.manga) {
                openMangaPreview(data.manga);
            }
        }
    } catch (err) {
        DOM.renameStatus.textContent = _tt("toast.rename_failed", {msg: (err.message || "未知錯誤")}, "❌ 重新命名失敗：" + (err.message || "未知錯誤"));
        DOM.renameStatus.className = "cover-upload-status error";
    } finally {
        DOM.renameConfirmBtn.disabled = false;
    }
}

// ==================================================================
// 操作：刪除漫畫（v1.5.3）
// ==================================================================

function openDeleteModal(mangaId, mangaName) {
    state.deleteManga = { id: mangaId, name: mangaName };
    DOM.deleteDesc.textContent = _tt("modal.delete_desc_inline", {name: mangaName}, "確定要刪除「" + mangaName + "」嗎？此操作無法復原，將會永久刪除檔案！");
    DOM.deleteStatus.style.display = "none";
    DOM.deleteConfirmBtn.disabled = false;
    DOM.deleteModal.style.display = "flex";
    openOverlay(DOM.deleteModal);
}

function closeDeleteModal() {
    closeOverlay(DOM.deleteModal, () => {
        DOM.deleteModal.style.display = "none";
        state.deleteManga = null;
    });
}

async function handleDeleteConfirm() {
    if (!state.deleteManga) return;
    var id = state.deleteManga.id;
    var name = state.deleteManga.name;

    DOM.deleteConfirmBtn.disabled = true;
    DOM.deleteStatus.style.display = "block";
    DOM.deleteStatus.textContent = _tt("modal.deleting", null, "⏳ 正在刪除…");
    DOM.deleteStatus.className = "cover-upload-status loading";

    try {
        var data = await apiCall("/manga/" + encodeURIComponent(id), {
            method: "DELETE",
        });
        if (data && data.ok) {
            closeDeleteModal();
            if (state.previewManga && state.previewManga.id === id) {
                closeMangaPreview();
            }
            showToast(_tt("toast.delete_done", {name: name}, "🗑 已刪除「" + name + "」"), "success");
            await loadManga(1);
            if (window.Tags) window.Tags.refreshAfterFolderScan();
            if (window.Bookshelf) Bookshelf.refresh({ silent: true });
        }
    } catch (err) {
        DOM.deleteStatus.textContent = _tt("toast.delete_failed", {msg: (err.message || "未知錯誤")}, "❌ 刪除失敗：" + (err.message || "未知錯誤"));
        DOM.deleteStatus.className = "cover-upload-status error";
        DOM.deleteConfirmBtn.disabled = false;
    }
}

function handleDeleteManga(mangaId, mangaName) {
    if (!state.serverCapabilities.canModifyFiles) {
        showToast(_tt("toast.read_only_mode", null, "唯讀模式已啟用，無法修改或刪除漫畫檔案"), "warning");
        return;
    }
    openDeleteModal(mangaId, mangaName);
}

// ==================================================================
// 操作：開啟資料夾 (Open Folder)
// ==================================================================

/**
 * 呼叫後端 API 以系統檔案總管開啟漫畫資料夾
 * @param {string} mangaId - 漫畫 ID
 */
async function openMangaFolder(mangaId) {
    try {
        // 判斷漫畫類型以顯示對應訊息
        const manga = findMangaById(mangaId);
        const isArchive = manga && manga.type === "archive";
        const isPdf = manga && manga.type === "pdf";

        await apiCall(`/open/${encodeURIComponent(mangaId)}`, { method: "POST" });

        if (isArchive) {
            showToast(_tt("toast.archive_opened", null, "📦 已使用預設程式開啟壓縮檔"), "success");
        } else if (isPdf) {
            showToast(_tt("toast.pdf_opened", null, "📄 已使用預設程式開啟 PDF"), "success");
        } else {
            showToast(_tt("toast.folder_opened", null, "📂 已在檔案總管中開啟"), "success");
        }
    } catch {
        // apiCall 已顯示錯誤提示
    }
}

// ==================================================================
// 漫畫閱讀器 (Manga Reader) — 內建逐頁瀏覽
// ==================================================================

/**
 * 開啟漫畫閱讀器
 * 從後端取得頁面列表後，以全螢幕模式逐頁瀏覽漫畫圖片
 * @param {object} manga - 漫畫中繼資料
 */
/** 同步閱讀器摺疊工具面板內的所有控制項與頂欄狀態摘要 */
function syncReaderToolbar() {
    if (!window.ReaderToolbar) return;
    ReaderToolbar.sync({
        mode: state.readerMode,
        zoom: state.readerZoom,
        firstPageSingle: state.readerDoubleFirstSingle,
        direction: state.readerDoubleDirection,
        pageTurnAnim: state.readerPageTurnAnim,
        spineShadow: state.readerSpineShadow,
    });
}

/**
 * 同步閱讀器相關設定於「設定對話框」、「雙頁舞台」與「摺疊工具面板」（集中更新，符合 J7）
 */
function syncReaderSettingsUI() {
    if (DOM.readerFirstPageSelect) {
        DOM.readerFirstPageSelect.value = state.readerDoubleFirstSingle ? "single" : "double";
    }
    if (DOM.readerDirectionSelect) {
        DOM.readerDirectionSelect.value = state.readerDoubleDirection;
    }
    if (DOM.readerPageTurnAnimToggle) {
        DOM.readerPageTurnAnimToggle.checked = Boolean(state.readerPageTurnAnim);
    }
    if (DOM.readerSpineShadowToggle) {
        DOM.readerSpineShadowToggle.checked = Boolean(state.readerSpineShadow);
    }
    if (DOM.readerSpread) {
        DOM.readerSpread.classList.toggle("no-spine-shadow", !state.readerSpineShadow);
    }
    syncReaderToolbar();
}

/**
 * 設定雙頁模式是否顯示中央書脊黑線（陰影）
 * @param {boolean} enabled
 * @param {object} [options]
 */
function setReaderSpineShadow(enabled, options = {}) {
    const { persist = true } = options;
    const nextVal = Boolean(enabled);
    const changed = nextVal !== state.readerSpineShadow;
    state.readerSpineShadow = nextVal;
    syncReaderSettingsUI();

    if (persist && changed) {
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({ reader_spine_shadow: nextVal }),
        }).catch(() => {});
    }
}

/**
 * 設定雙頁模式第一頁是否為半邊（單頁起手）
 * @param {boolean} isSingle
 * @param {object} [options]
 */
function setReaderFirstPageSingle(isSingle, options = {}) {
    const { persist = true, silent = false } = options;
    const nextVal = Boolean(isSingle);
    const changed = nextVal !== state.readerDoubleFirstSingle;
    state.readerDoubleFirstSingle = nextVal;
    syncReaderSettingsUI();

    if (persist && changed) {
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({ reader_double_first_single: nextVal }),
        }).catch(() => {});
    }

    if (changed && DOM.reader && DOM.reader.style.display !== "none" && state.readerMode === "double" && window.ReaderDouble) {
        const nextSpreadIdx = ReaderDouble.findSpreadIndexForPage(
            state.readerPageIndex,
            state.readerPages.length,
            state.readerDoubleFirstSingle
        );
        loadReaderSpread(nextSpreadIdx, { animate: false });
    }

    if (changed && !silent) {
        showToast(
            nextVal
                ? _tt("toast.first_page_single", null, "首頁已切換為半邊（單頁起手）")
                : _tt("toast.first_page_double", null, "首頁已切換為雙邊（雙頁起手）"),
            "info"
        );
    }
}

/**
 * 設定雙頁模式閱讀方向（"rtl" | "ltr"）
 * @param {string} direction
 * @param {object} [options]
 */
function setReaderDoubleDirection(direction, options = {}) {
    const { persist = true, silent = false } = options;
    const nextDir = direction === "ltr" ? "ltr" : "rtl";
    const changed = nextDir !== state.readerDoubleDirection;
    state.readerDoubleDirection = nextDir;
    syncReaderSettingsUI();

    if (persist && changed) {
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({ reader_double_direction: nextDir }),
        }).catch(() => {});
    }

    if (changed && DOM.reader && DOM.reader.style.display !== "none" && state.readerMode === "double") {
        loadReaderSpread(state.readerSpreadIndex, { animate: false });
    }

    if (changed && !silent) {
        showToast(
            nextDir === "ltr"
                ? _tt("toast.dir_ltr", null, "雙頁方向已切換為左至右")
                : _tt("toast.dir_rtl", null, "雙頁方向已切換為右至左（日漫）"),
            "info"
        );
    }
}

/**
 * 設定雙頁模式 3D 翻頁動畫開關
 * @param {boolean} enabled
 * @param {object} [options]
 */
function setReaderPageTurnAnim(enabled, options = {}) {
    const { persist = true } = options;
    const nextVal = Boolean(enabled);
    const changed = nextVal !== state.readerPageTurnAnim;
    state.readerPageTurnAnim = nextVal;
    syncReaderSettingsUI();

    if (!nextVal && window.ReaderDouble) {
        ReaderDouble.cancelFlip();
    }

    if (persist && changed) {
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({ reader_page_turn_anim: nextVal }),
        }).catch(() => {});
    }
}

/**
 * 開啟漫畫閱讀器
 * @param {object} manga - 漫畫資料
 * @param {object} [options] - 可選參數
 * @param {string} [options.mode="page"] - 閱讀模式："page" = 單頁，"double" = 雙頁，"scroll" = 長條式
 * @param {number} [options.pageIndex=0] - 起始頁碼索引（0-based）
 */
async function openReader(manga, options = {}) {
    const { mode = "page", pageIndex = 0 } = options;

    // 記錄來源，關閉閱讀器時可返回預覽頁
    state.readerSourceManga = manga;

    try {
        const pagesData = await apiCall(`/manga/${encodeURIComponent(manga.id)}/pages`);
        if (!pagesData || pagesData.total_pages === 0) {
            showToast(_tt("toast.no_images", null, "❌ 此漫畫資料夾內沒有圖片"), "error");
            return;
        }

        // 儲存閱讀器狀態（切換漫畫前先清空上一本的預載快取與暫存計時器）
        if (window.ReaderPreloader) ReaderPreloader.clearAll();
        if (window.ReaderDouble) ReaderDouble.reset();
        if (window.ReaderToolbar) ReaderToolbar.close();
        DOM.readerImage.removeAttribute("src");
        DOM.readerImage.style.visibility = "hidden";
        state.readerManga = manga;
        state.readerPages = pagesData.pages;
        state.readerMode = (mode === "scroll" || mode === "double") ? mode : "page";
        state.readerPageIndex = Math.max(0, Math.min(pageIndex, pagesData.total_pages - 1));
        state.readerSpreadIndex = window.ReaderDouble
            ? ReaderDouble.findSpreadIndexForPage(state.readerPageIndex, pagesData.total_pages, state.readerDoubleFirstSingle)
            : 0;

        // 更新標題
        DOM.readerTitle.textContent = manga.name;

        // 顯示閱讀器
        DOM.reader.style.display = "flex";
        openOverlay(DOM.reader);

        // 根據目前模式初始化
        applyReaderMode();

    } catch {
        showToast(_tt("toast.cannot_load_pages", null, "❌ 無法載入漫畫頁面"), "error");
    }
}

/**
 * 關閉漫畫閱讀器
 * 退場期間保留目前頁面畫面（不清 src），淡出結束後才做重清理；
 * 若閱讀器是從預覽頁開啟，清理完成後自動返回預覽頁。
 */
function closeReader() {
    const sourceManga = state.readerSourceManga;

    // 下一話推薦橫幅清理（v0.6.1）— 先停自動更新與查詢狀態
    if (window.NextEpisode) {
        NextEpisode.hideReaderBanner();
    }
    if (window.ReaderPreloader) {
        ReaderPreloader.cancelPageLoad();
    }
    if (window.ReaderDouble) {
        ReaderDouble.cancelFlip();
    }
    if (window.ReaderToolbar) {
        ReaderToolbar.close();
    }
    Loading.hideReader(true);

    closeOverlay(DOM.reader, () => {
        DOM.reader.style.display = "none";
        // 長條模式清理（Observer 與佔位計時器必須一併釋放，符合 J3）
        if (stripObserver) {
            stripObserver.disconnect();
            stripObserver = null;
        }
        if (window.ReaderPreloader) {
            ReaderPreloader.clearAll();
        }
        if (window.ReaderDouble) {
            ReaderDouble.reset();
        }
        if (window.ReaderZoom) {
            ReaderZoom.resetScrollStyles(DOM.readerStrip);
        }
        DOM.readerStrip.innerHTML = "";
        DOM.readerStrip.style.display = "none";
        if (DOM.readerSpread) DOM.readerSpread.style.display = "none";
        if (DOM.readerSpreadBadge) DOM.readerSpreadBadge.style.display = "none";
        if (DOM.readerPageInput) DOM.readerPageInput.style.display = "";
        DOM.readerViewport.classList.remove("scroll-mode");
        // 翻頁模式清理：移除 src 屬性而非設空字串，避免觸發瀏覽器破圖請求
        DOM.readerImage.onload = null;
        DOM.readerImage.onerror = null;
        DOM.readerImage.removeAttribute("src");
        DOM.readerImage.style.visibility = "";
        Loading.hideReader(true);
        DOM.readerImage.style.display = "";
        DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        if (DOM.readerPrevZone) DOM.readerPrevZone.style.pointerEvents = "";
        if (DOM.readerNextZone) DOM.readerNextZone.style.pointerEvents = "";
        // 狀態重設
        state.readerManga = null;
        state.readerSourceManga = null;
        state.readerPages = [];
        state.readerPageIndex = 0;
        state.readerSpreadIndex = 0;
        state.readerZoom = 1.0;
        state.readerPanX = 0;
        state.readerPanY = 0;
        state.readerDragging = false;
        syncReaderZoomUI();
        DOM.readerScrollIndicator.style.display = "none";

        if (sourceManga) {
            // 從預覽頁進入的閱讀器：淡出結束後返回預覽頁（不再需要額外延遲）
            openMangaPreview(sourceManga);
        }
    }, window.Motion ? Motion.EXIT_READER_MS : 0);
}

/**
 * 載入閱讀器的指定頁面（單頁翻頁模式）
 * @param {number} index - 頁面索引（從 0 開始）
 */
function loadReaderPage(index) {
    if (!state.readerManga || state.readerPages.length === 0) return;

    const total = state.readerPages.length;
    if (index < 0 || index >= total) return;

    state.readerPageIndex = index;
    const page = state.readerPages[index];
    const encodedId = encodeURIComponent(state.readerManga.id);
    const buildPageUrl = (idx) => `${API_BASE}/manga/${encodedId}/page/${idx}`;
    const url = buildPageUrl(index);
    const altText = _tt("reader.page_alt", {page: index+1, file: page.filename}, "第 " + (index+1) + " 頁 - " + page.filename);

    // 重設縮放與平移狀態（DOM transform 延至新圖就緒時一起套用，避免舊圖先跳回 100%）
    state.readerZoom = 1.0;
    state.readerPanX = 0;
    state.readerPanY = 0;

    // 立即更新頁碼／檔名／按鈕 UI，操作回饋零延遲
    updateReaderUI();

    // 延遲顯示載入覆蓋層（由 loading.js 門檻控管，快速載入／預載命中零閃爍）
    Loading.showReader();

    if (window.ReaderPreloader) {
        ReaderPreloader.loadPage(url, {
            onReady: function (loadedUrl) {
                Loading.hideReader();
                DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
                applyReaderTransform();
                DOM.readerImage.alt = altText;
                DOM.readerImage.src = loadedUrl;
                DOM.readerImage.style.visibility = "";
                ReaderPreloader.preloadAround(buildPageUrl, index, total);
            },
            onError: function () {
                Loading.hideReader();
                showToast(_tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
            },
        });
        return;
    }

    // 降級路徑（ReaderPreloader 未載入時）
    DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
    applyReaderTransform();
    DOM.readerImage.onload = function () {
        Loading.hideReader();
        DOM.readerImage.style.visibility = "";
    };
    DOM.readerImage.onerror = function () {
        Loading.hideReader();
        showToast(_tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
    };
    DOM.readerImage.alt = altText;
    DOM.readerImage.src = url;
}

/**
 * 載入閱讀器的指定雙頁跨頁（委派至 ReaderDouble，支援 3D 翻頁動畫與預載）
 * @param {number} spreadIndex - 跨頁索引（0-based）
 * @param {object} [options]
 * @param {boolean} [options.animate=false]
 * @param {number} [options.navDelta=0]
 */
function loadReaderSpread(spreadIndex, options = {}) {
    if (!state.readerManga || state.readerPages.length === 0 || !window.ReaderDouble) return;

    const { animate = false, navDelta = 0 } = options;
    const total = state.readerPages.length;
    const spreads = ReaderDouble.buildSpreads(total, state.readerDoubleFirstSingle);
    if (spreads.length === 0) return;

    const safeIdx = Math.max(0, Math.min(spreadIndex, spreads.length - 1));
    const spread = spreads[safeIdx];
    state.readerSpreadIndex = safeIdx;
    state.readerPageIndex = spread.pages[0];

    // 重設縮放與平移狀態
    state.readerZoom = 1.0;
    state.readerPanX = 0;
    state.readerPanY = 0;
    applyReaderTransform();

    // 立即更新頁碼／檔名／按鈕 UI
    updateReaderUI();

    const encodedId = encodeURIComponent(state.readerManga.id);
    const buildPageUrl = (idx) => `${API_BASE}/manga/${encodedId}/page/${idx}`;

    ReaderDouble.renderSpread({
        pages: state.readerPages,
        spreadIndex: safeIdx,
        firstPageSingle: state.readerDoubleFirstSingle,
        direction: state.readerDoubleDirection,
        animate: animate,
        navDelta: navDelta,
        animEnabled: state.readerPageTurnAnim,
        buildPageUrl: buildPageUrl,
        buildAlt: (idx, pg) => _tt(
            "reader.page_alt",
            { page: idx + 1, file: pg ? pg.filename : "" },
            "第 " + (idx + 1) + " 頁 - " + (pg ? pg.filename : "")
        ),
        onBeforeLoad: () => {
            Loading.showReader();
        },
        onLoaded: (info) => {
            Loading.hideReader();
            if (info && info.failedUrls && info.failedUrls.length > 0) {
                showToast(_tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
            }
        },
        onError: () => {
            Loading.hideReader();
            showToast(_tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
        },
    });
}

/**
 * 更新閱讀器的 UI 控制項（頁碼、按鈕狀態、檔名，支援單頁與雙頁模式）
 */
function updateReaderUI() {
    const total = state.readerPages.length;
    if (total === 0) return;

    if (state.readerMode === "double" && window.ReaderDouble) {
        const spreads = ReaderDouble.buildSpreads(total, state.readerDoubleFirstSingle);
        const safeSpreadIdx = Math.max(0, Math.min(state.readerSpreadIndex, spreads.length - 1));
        const spread = spreads[safeSpreadIdx];
        const firstIdx = spread.pages[0];
        const lastIdx = spread.pages[spread.pages.length - 1];
        const sep = _tt("label.separator", null, " ｜ ");

        // 統一膠囊頁碼顯示（雙頁顯示「2–3 / 總頁數」，單頁半邊顯示「1 / 總頁數」，點擊後切換輸入框）
        DOM.readerPageInput.value = firstIdx + 1;
        DOM.readerPageTotal.textContent = total;
        if (DOM.readerSpreadBadge) {
            DOM.readerSpreadBadge.textContent = spread.pages.length >= 2
                ? (firstIdx + 1) + "–" + (lastIdx + 1)
                : String(firstIdx + 1);
            if (document.activeElement !== DOM.readerPageInput) {
                DOM.readerSpreadBadge.style.display = "";
                DOM.readerPageInput.style.display = "none";
            }
        }

        // 頂欄檔名資訊
        const firstPage = state.readerPages[firstIdx];
        const secondPage = spread.pages.length >= 2 ? state.readerPages[lastIdx] : null;
        if (firstPage && secondPage) {
            DOM.readerPageInfo.textContent = firstPage.filename + sep + secondPage.filename;
        } else if (firstPage) {
            DOM.readerPageInfo.textContent = firstPage.filename;
        }

        const atFirst = safeSpreadIdx <= 0;
        const atLast = safeSpreadIdx >= spreads.length - 1;
        const isRtl = state.readerDoubleDirection !== "ltr";

        // 底部邏輯翻頁按鈕（上一組／下一組）
        DOM.readerPageFirst.disabled = atFirst;
        DOM.readerPagePrev.disabled = atFirst;
        DOM.readerPageNext.disabled = atLast;
        DOM.readerPageLast.disabled = atLast;

        // 視口左右懸浮鈕與點擊區提示（依 RTL / LTR 動態對應）
        const leftDisabled = isRtl ? atLast : atFirst;
        const rightDisabled = isRtl ? atFirst : atLast;
        DOM.readerPrevBtn.style.display = leftDisabled ? "none" : "";
        DOM.readerNextBtn.style.display = rightDisabled ? "none" : "";
        const leftTitle = isRtl
            ? _tt("reader.nav_next_left", null, "下一頁 (←)")
            : _tt("reader.nav_prev_left", null, "上一頁 (←)");
        const rightTitle = isRtl
            ? _tt("reader.nav_prev_right", null, "上一頁 (→)")
            : _tt("reader.nav_next_right", null, "下一頁 (→)");
        DOM.readerPrevBtn.title = leftTitle;
        DOM.readerPrevZone.title = leftTitle;
        DOM.readerNextBtn.title = rightTitle;
        DOM.readerNextZone.title = rightTitle;

        syncReaderZoomUI();

        if (window.NextEpisode) {
            NextEpisode.onReaderPageChange(state.readerManga, lastIdx, total);
        }
        return;
    }

    // --- 單頁翻頁模式 ---
    const current = state.readerPageIndex;
    const page = state.readerPages[current];

    DOM.readerPageInput.value = current + 1;
    DOM.readerPageTotal.textContent = total;
    if (DOM.readerSpreadBadge) {
        DOM.readerSpreadBadge.style.display = "none";
    }
    DOM.readerPageInput.style.display = "";

    if (page) {
        DOM.readerPageInfo.textContent = page.filename;
    }

    DOM.readerPageFirst.disabled = current <= 0;
    DOM.readerPagePrev.disabled = current <= 0;
    DOM.readerPageNext.disabled = current >= total - 1;
    DOM.readerPageLast.disabled = current >= total - 1;

    DOM.readerPrevBtn.style.display = current <= 0 ? "none" : "";
    DOM.readerNextBtn.style.display = current >= total - 1 ? "none" : "";
    const prevTitle = _tt("reader.nav_prev_left", null, "上一頁 (←)");
    const nextTitle = _tt("reader.nav_next_right", null, "下一頁 (→)");
    DOM.readerPrevBtn.title = prevTitle;
    DOM.readerPrevZone.title = prevTitle;
    DOM.readerNextBtn.title = nextTitle;
    DOM.readerNextZone.title = nextTitle;

    syncReaderZoomUI();

    if (window.NextEpisode) {
        NextEpisode.onReaderPageChange(state.readerManga, current, total);
    }
}

/**
 * 閱讀器翻頁（邏輯方向：-1 上一頁／上一組，+1 下一頁／下一組）
 * @param {number} direction - -1 或 +1
 */
function readerNavigate(direction) {
    if (state.readerMode === "double" && window.ReaderDouble) {
        const spreads = ReaderDouble.buildSpreads(state.readerPages.length, state.readerDoubleFirstSingle);
        const newSpread = state.readerSpreadIndex + direction;
        if (newSpread >= 0 && newSpread < spreads.length) {
            loadReaderSpread(newSpread, { animate: true, navDelta: direction });
        }
        return;
    }
    const newIndex = state.readerPageIndex + direction;
    if (newIndex >= 0 && newIndex < state.readerPages.length) {
        loadReaderPage(newIndex);
    }
}

/**
 * 依畫面左／右操作觸發翻頁（雙頁模式下尊重 RTL／LTR 方向）
 * @param {"left"|"right"} side
 */
function readerNavigateBySide(side) {
    if (state.readerMode === "double" && window.ReaderDouble) {
        const delta = ReaderDouble.getDirectionalStep(side, state.readerDoubleDirection);
        readerNavigate(delta);
        return;
    }
    readerNavigate(side === "left" ? -1 : 1);
}

/**
 * 閱讀器跳至首頁或末頁（支援單頁與雙頁模式）
 * @param {"first"|"last"} target
 */
function readerGoToEdge(target) {
    if (state.readerPages.length === 0) return;
    if (state.readerMode === "double" && window.ReaderDouble) {
        const spreads = ReaderDouble.buildSpreads(state.readerPages.length, state.readerDoubleFirstSingle);
        if (spreads.length === 0) return;
        const idx = target === "last" ? spreads.length - 1 : 0;
        if (idx !== state.readerSpreadIndex) {
            loadReaderSpread(idx, { animate: false });
        }
        return;
    }
    loadReaderPage(target === "last" ? state.readerPages.length - 1 : 0);
}

/** 雙頁模式點擊頁碼膠囊：展開輸入框以輸入跳轉頁碼 */
function enterReaderSpreadJumpEdit() {
    if (state.readerMode !== "double" || !DOM.readerSpreadBadge || !DOM.readerPageInput) return;
    DOM.readerSpreadBadge.style.display = "none";
    DOM.readerPageInput.style.display = "";
    DOM.readerPageInput.value = state.readerPageIndex + 1;
    DOM.readerPageInput.focus();
    DOM.readerPageInput.select();
}

/** 雙頁模式結束頁碼輸入並還原顯示統一跨頁膠囊 */
function exitReaderSpreadJumpEdit() {
    if (state.readerMode !== "double" || !DOM.readerSpreadBadge || !DOM.readerPageInput) return;
    DOM.readerPageInput.value = state.readerPageIndex + 1;
    DOM.readerPageInput.style.display = "none";
    DOM.readerSpreadBadge.style.display = "";
}

/**
 * 閱讀器頁碼輸入框：Enter / 失焦時跳轉到指定頁
 * 輸入無效或超出範圍時夾取，載入完成後 updateReaderUI 會同步顯示值
 */
function handleReaderPageCommit() {
    const val = parseInt(DOM.readerPageInput.value, 10);
    if (Number.isNaN(val)) {
        DOM.readerPageInput.value = state.readerPageIndex + 1;
        exitReaderSpreadJumpEdit();
        return;
    }
    const idx = Math.max(0, Math.min(val - 1, state.readerPages.length - 1));
    if (state.readerMode === "double" && window.ReaderDouble) {
        const targetSpread = ReaderDouble.findSpreadIndexForPage(
            idx,
            state.readerPages.length,
            state.readerDoubleFirstSingle
        );
        exitReaderSpreadJumpEdit();
        if (targetSpread !== state.readerSpreadIndex) {
            loadReaderSpread(targetSpread, { animate: false });
        }
        return;
    }
    if (idx !== state.readerPageIndex) {
        loadReaderPage(idx);
    } else {
        DOM.readerPageInput.value = state.readerPageIndex + 1;
    }
}

// ==================================================================
// 閱讀模式切換 (Page ⇄ Double ⇄ Scroll)
// ==================================================================

/**
 * 套用目前的閱讀模式（單頁翻頁、雙頁顯示或長條式）
 * 在開啟閱讀器與切換模式時呼叫
 */
function applyReaderMode() {
    syncReaderSettingsUI();

    if (state.readerMode === "scroll") {
        // --- 長條模式 ---
        if (window.ReaderPreloader) ReaderPreloader.cancelPageLoad();
        if (window.ReaderDouble) ReaderDouble.reset();
        Loading.hideReader(true);
        DOM.readerViewport.classList.add("scroll-mode");
        DOM.readerImage.style.display = "none";
        DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        if (DOM.readerSpread) DOM.readerSpread.style.display = "none";
        if (DOM.readerSpreadBadge) DOM.readerSpreadBadge.style.display = "none";
        DOM.readerStrip.style.display = "";
        DOM.readerPrevZone.style.display = "none";
        DOM.readerNextZone.style.display = "none";
        DOM.readerPrevBtn.style.display = "none";
        DOM.readerNextBtn.style.display = "none";
        DOM.readerPageNav.style.display = "none";
        DOM.readerScrollIndicator.style.display = "";
        state.readerZoom = 1.0;
        state.readerPanX = 0;
        state.readerPanY = 0;
        if (window.ReaderZoom) ReaderZoom.resetScrollStyles(DOM.readerStrip);
        syncReaderZoomUI();

        buildScrollStrip();
        DOM.readerViewport.scrollTop = 0;
        return;
    }

    // 切離長條模式前統一釋放 Observer 與佔位計時器（J3）
    if (stripObserver) {
        stripObserver.disconnect();
        stripObserver = null;
    }
    if (window.ReaderPreloader) ReaderPreloader.clearStripTimers();
    if (window.ReaderZoom) ReaderZoom.resetScrollStyles(DOM.readerStrip);
    DOM.readerViewport.classList.remove("scroll-mode");
    DOM.readerStrip.innerHTML = "";
    DOM.readerStrip.style.display = "none";
    DOM.readerPrevZone.style.display = "";
    DOM.readerNextZone.style.display = "";
    DOM.readerPrevBtn.style.display = "";
    DOM.readerNextBtn.style.display = "";
    DOM.readerPageNav.style.display = "";
    DOM.readerScrollIndicator.style.display = "none";

    state.readerZoom = 1.0;
    state.readerPanX = 0;
    state.readerPanY = 0;
    DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
    DOM.readerImage.style.transform = "";

    if (state.readerMode === "double") {
        // --- 雙頁模式 ---
        DOM.readerImage.style.display = "none";
        if (DOM.readerSpread) DOM.readerSpread.style.display = "";
        if (window.ReaderDouble) {
            ReaderDouble.reset();
            state.readerSpreadIndex = ReaderDouble.findSpreadIndexForPage(
                state.readerPageIndex,
                state.readerPages.length,
                state.readerDoubleFirstSingle
            );
        }
        syncReaderZoomUI();
        loadReaderSpread(state.readerSpreadIndex, { animate: false });
        return;
    }

    // --- 單頁翻頁模式 ---
    if (window.ReaderDouble) ReaderDouble.reset();
    if (DOM.readerSpread) DOM.readerSpread.style.display = "none";
    if (DOM.readerSpreadBadge) DOM.readerSpreadBadge.style.display = "none";
    DOM.readerPageInput.style.display = "";
    DOM.readerImage.style.display = "";
    if (!DOM.readerImage.getAttribute("src")) {
        DOM.readerImage.style.visibility = "hidden";
    }
    syncReaderZoomUI();
    loadReaderPage(state.readerPageIndex);
}

/**
 * 切換閱讀模式（單頁 ⇄ 雙頁 ⇄ 長條）
 * @param {"page"|"double"|"scroll"} nextMode
 */
function setReaderMode(nextMode) {
    if (!state.readerManga) return;
    if (nextMode !== "page" && nextMode !== "double" && nextMode !== "scroll") return;
    if (nextMode === state.readerMode) return;

    // 從長條模式切換到單頁／雙頁時，保留目前捲動到的頁碼位置
    if (state.readerMode === "scroll") {
        state.readerPageIndex = getScrollCurrentPageIndex();
    }

    state.readerMode = nextMode;
    applyReaderMode();

    const modeName = nextMode === "scroll"
        ? _tt("reader.scroll_mode", null, "長條式")
        : nextMode === "double"
            ? _tt("reader.double_mode", null, "雙頁")
            : _tt("reader.page_mode", null, "翻頁式");
    showToast("\u{1F4D6} " + _tt("toast.mode_changed", { mode: modeName }, "已切換為" + modeName + "閱讀"), "info");
}

/**
 * 建構長條模式的圖片內容
 * 使用 Intersection Observer 延遲載入圖片以節省記憶體
 */
function buildScrollStrip() {
    const strip = DOM.readerStrip;

    // 重建前先斷開舊 Observer 並清除佔位計時器（J3）
    if (stripObserver) {
        stripObserver.disconnect();
        stripObserver = null;
    }
    if (window.ReaderPreloader) {
        ReaderPreloader.clearStripTimers();
    }

    strip.innerHTML = "";
    if (window.ReaderZoom) {
        ReaderZoom.resetScrollStyles(strip);
    } else {
        strip.style.alignItems = "center";
    }

    if (state.readerPages.length === 0) return;

    const total = state.readerPages.length;

    // 建立每頁的容器（wrapper 包住 placeholder + img）
    // wrapper 提供 aspect-ratio 佔位高度，確保 IntersectionObserver 能正確偵測
    const pageWrappers = [];
    state.readerPages.forEach((page, i) => {
        const wrapper = document.createElement("div");
        wrapper.className = "reader-strip-wrapper";
        wrapper.setAttribute("data-page-index", i);

        // 佔位圖示（預設透明，載入超過門檻才平滑淡入，避免快速載入時閃爍）
        const placeholder = document.createElement("div");
        placeholder.className = "reader-strip-placeholder";
        placeholder.innerHTML = '<img src="/icon/book-open.svg" class="icon-hero" alt="">';

        // 實際圖片元素 — 初始隱藏，載入後才顯示
        const img = document.createElement("img");
        img.className = "reader-strip-img";
        img.alt = `${i + 1} / ${total} — ${page.filename}`;
        img.setAttribute("data-src", `${API_BASE}/manga/${encodeURIComponent(state.readerManga.id)}/page/${i}`);
        img.style.display = "none";

        img.onload = () => {
            if (window.ReaderPreloader) ReaderPreloader.finishStripWrapper(wrapper);
            placeholder.style.display = "none";
            img.style.display = "block";
            // 圖片載入後切換為自然高度（以 class 覆蓋預設 aspect-ratio，橫頁不留空）
            // 寬度由 #reader-strip 的 --scroll-zoom-width CSS 變數統一控制，自動繼承當前縮放
            wrapper.classList.add("loaded");
        };
        img.onerror = () => {
            if (window.ReaderPreloader) ReaderPreloader.finishStripWrapper(wrapper);
            wrapper.classList.add("is-error");
            placeholder.innerHTML = '<img src="/icon/circle-x.svg" class="icon-hero" alt="">';
        };

        wrapper.appendChild(placeholder);
        wrapper.appendChild(img);
        strip.appendChild(wrapper);
        pageWrappers.push(wrapper);
    });

    const triggerLoad = (wrapper) => {
        if (window.ReaderPreloader) {
            ReaderPreloader.triggerStripWrapper(wrapper);
            return;
        }
        const img = wrapper.querySelector("img[data-src]");
        if (!img) return;
        const src = img.getAttribute("data-src");
        if (!src) return;
        img.src = src;
        img.removeAttribute("data-src");
    };

    // 前 N 頁立即載入（不依賴 IntersectionObserver），確保開篇捲動零等待
    const eagerLimit = window.ReaderPreloader ? ReaderPreloader.STRIP_EAGER_COUNT : 6;
    const EAGER_COUNT = Math.min(eagerLimit, pageWrappers.length);
    for (let i = 0; i < EAGER_COUNT; i++) {
        triggerLoad(pageWrappers[i]);
    }

    // Intersection Observer 延遲載入剩餘頁面（大邊界提前數頁預載）
    const rootMargin = window.ReaderPreloader
        ? ReaderPreloader.computeStripRootMargin(DOM.readerViewport)
        : "2800px 0px";
    const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const wrapper = entry.target;
            triggerLoad(wrapper);
            observer.unobserve(wrapper);
        });
    }, {
        root: DOM.readerViewport,
        rootMargin: rootMargin,
        threshold: 0.01,
    });
    stripObserver = observer;

    // 只觀察預載頁之後的 wrapper
    for (let i = EAGER_COUNT; i < pageWrappers.length; i++) {
        observer.observe(pageWrappers[i]);
    }

    // 初始化進度
    updateScrollIndicator();
}

/**
 * 計算長條模式目前展示的頁碼（依 wrapper 位置精準計算，非比例估算）
 * @returns {number} 頁面索引（0-based）
 */
function getScrollCurrentPageIndex() {
    const vp = DOM.readerViewport;
    const wrappers = vp.querySelectorAll(".reader-strip-wrapper[data-page-index]");
    if (wrappers.length === 0) return 0;

    // 捲到底部時（例如最後一頁高度小於視窗高度或縮小檢視）直接視為最後一頁
    const maxScrollTop = vp.scrollHeight - vp.clientHeight;
    if (maxScrollTop > 0 && vp.scrollTop >= maxScrollTop - SCROLL_END_TOLERANCE_PX) {
        return wrappers.length - 1;
    }

    // +1px 容差：頁面頂部恰好與捲動位置壓線時視為進入該頁
    const scrollTop = vp.scrollTop + 1;
    let idx = 0;
    for (let i = 0; i < wrappers.length; i++) {
        if (wrappers[i].offsetTop <= scrollTop) {
            idx = i;
        } else {
            break;
        }
    }
    return idx;
}

/**
 * 更新長條模式的捲動進度指示器
 */
function updateScrollIndicator() {
    const vp = DOM.readerViewport;
    if (!vp || state.readerMode !== "scroll") return;

    const scrollTop = vp.scrollTop;
    const scrollHeight = vp.scrollHeight - vp.clientHeight;

    if (scrollHeight <= 0) {
        DOM.readerScrollIndicator.textContent = _tt("reader.page_counter_simple", {current:1,total:1}, "1 / 1");
        const firstPage = state.readerPages[0];
        if (firstPage) DOM.readerPageInfo.textContent = firstPage.filename;
        // 內容不足一頁視同已到最後一頁（下一話推薦橫幅，v0.6.1）
        notifyScrollReachedEnd(true);
        return;
    }

    // 依 wrapper 位置精準計算目前展示的頁碼
    const total = state.readerPages.length;
    const currentIdx = getScrollCurrentPageIndex();
    const currentPage = currentIdx + 1;

    // 主動前瞻預載目前頁碼前後數頁（不受單頁極高或快捲影響）
    if (window.ReaderPreloader && DOM.readerStrip) {
        ReaderPreloader.preloadStripAround(DOM.readerStrip.children, currentIdx);
    }

    DOM.readerScrollIndicator.textContent = _tt("reader.page_counter", {current: currentPage, total: total}, currentPage + " / " + total + " 頁");

    // 更新右上角檔名顯示
    const page = state.readerPages[currentIdx];
    if (page) {
        DOM.readerPageInfo.textContent = page.filename;
    }

    // 捲到底部（含 30px 容差）→ 下一話推薦橫幅（v0.6.1）
    notifyScrollReachedEnd(scrollTop >= scrollHeight - SCROLL_END_TOLERANCE_PX);
}

/**
 * 長條模式捲動位置 → 下一話推薦橫幅（v0.6.1）
 * 捲到底部時視為「最後一頁」觸發 NextEpisode，否則隱藏
 * @param {boolean} [atEnd=false] - 是否已捲到底部
 */
function notifyScrollReachedEnd(atEnd) {
    if (!window.NextEpisode || !state.readerManga) return;
    const total = state.readerPages.length;
    NextEpisode.onReaderPageChange(
        state.readerManga,
        atEnd ? total - 1 : 0,
        total
    );
}

/**
 * 將目前的縮放/平移設定套用到圖片或雙頁舞台元素
 * 使用 CSS transform 實現高效縮放與平移
 */
function applyReaderTransform() {
    const zoom = state.readerZoom;
    const px = state.readerPanX;
    const py = state.readerPanY;
    const isZoomed = zoom > 1.01;

    if (DOM.readerPrevZone) DOM.readerPrevZone.style.pointerEvents = isZoomed ? "none" : "";
    if (DOM.readerNextZone) DOM.readerNextZone.style.pointerEvents = isZoomed ? "none" : "";

    if (state.readerMode === "double" && window.ReaderDouble) {
        ReaderDouble.applyTransform(zoom, px, py);
        return;
    }

    if (zoom <= 1.01 && Math.abs(px) < 1 && Math.abs(py) < 1) {
        // 未放大，移除所有 transform
        DOM.readerImage.style.transform = "";
        DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
    } else {
        DOM.readerImage.style.transform = `scale(${zoom}) translate(${px / zoom}px, ${py / zoom}px)`;
        DOM.readerImage.classList.add("zoomed");
    }
}

/**
 * 同步閱讀器頂部縮放控制組的顯示狀態
 */
function syncReaderZoomUI() {
    if (window.ReaderZoom) {
        ReaderZoom.syncControls({
            outBtn: DOM.readerZoomOut,
            resetBtn: DOM.readerZoomReset,
            inBtn: DOM.readerZoomIn,
            mode: state.readerMode,
            zoom: state.readerZoom,
        });
    }
    syncReaderToolbar();
}

/**
 * 統一設定閱讀器縮放倍率（支援長條模式、單頁模式與雙頁模式）
 * @param {number}  targetZoom - 目標縮放倍率
 * @param {number} [anchorX]   - viewport 內水平錨點（預設中心）
 * @param {number} [anchorY]   - viewport 內垂直錨點（預設中心）
 */
function setReaderZoom(targetZoom, anchorX, anchorY) {
    if (DOM.reader.style.display === "none") return;

    if (state.readerMode === "scroll") {
        applyScrollZoom(targetZoom, anchorX, anchorY);
        updateScrollIndicator();
        syncReaderZoomUI();
        return;
    }

    // 雙頁模式若正播翻頁動畫，縮放前先即時收尾避免變形錯位
    if (state.readerMode === "double" && window.ReaderDouble && ReaderDouble.isFlipping()) {
        ReaderDouble.cancelFlip();
    }

    // 單頁／雙頁模式：滑鼠指向式或中心縮放
    const vpRect = DOM.readerViewport.getBoundingClientRect();
    const cx = vpRect.width / 2;
    const cy = vpRect.height / 2;
    const ax = typeof anchorX === "number" ? anchorX : cx;
    const ay = typeof anchorY === "number" ? anchorY : cy;
    const oldZoom = state.readerZoom;
    const nextZoom = window.ReaderZoom
        ? ReaderZoom.clampZoom(targetZoom, state.readerMode)
        : Math.max(1.0, Math.min(5.0, targetZoom));

    state.readerZoom = nextZoom;

    if (state.readerZoom <= 1.01) {
        state.readerZoom = 1.0;
        state.readerPanX = 0;
        state.readerPanY = 0;
    } else if (oldZoom > 1.0) {
        const scale = state.readerZoom / oldZoom;
        const rx = ax - cx;
        const ry = ay - cy;
        state.readerPanX = rx + (state.readerPanX - rx) * scale;
        state.readerPanY = ry + (state.readerPanY - ry) * scale;
    }

    applyReaderTransform();
    syncReaderZoomUI();
}

/**
 * 依按鈕或鍵盤方向步進調整縮放倍率（+1 放大 / -1 縮小）
 * @param {number} direction
 */
function stepReaderZoom(direction) {
    if (DOM.reader.style.display === "none") return;
    const nextZoom = window.ReaderZoom
        ? ReaderZoom.computeSteppedZoom(state.readerZoom, direction, state.readerMode)
        : state.readerZoom + (direction > 0 ? 0.15 : -0.15);
    setReaderZoom(nextZoom);
}

/**
 * 處理閱讀器中的滑鼠滾輪事件 — 縮放
 * - 長條模式：滾輪自然捲動；Ctrl / Alt + 滾輪（含觸控板雙指捏合）縮放（30% ~ 500%）
 * - 翻頁模式：滾輪直接滑鼠指向式縮放（100% ~ 500%）
 */
function handleReaderWheel(e) {
    if (DOM.reader.style.display === "none") return;

    // 取得滑鼠在 viewport 內的座標（用於滑鼠指向式縮放）
    const vpRect = DOM.readerViewport.getBoundingClientRect();
    const mx = e.clientX - vpRect.left;
    const my = e.clientY - vpRect.top;

    // 長條模式：滾輪自然捲動，Ctrl / Cmd / Alt + 滾輪（含觸控板捏合）縮放圖片
    if (state.readerMode === "scroll") {
        if (e.ctrlKey || e.metaKey || e.altKey) {
            e.preventDefault();
            const newZoom = window.ReaderZoom
                ? ReaderZoom.computeWheelZoom(state.readerZoom, e.deltaY, e.deltaMode, "scroll", e.ctrlKey)
                : Math.max(0.3, Math.min(5.0, state.readerZoom + (e.deltaY < 0 ? 0.15 : -0.15)));
            setReaderZoom(newZoom, mx, my);
        }
        // 無修飾鍵：不攔截，讓瀏覽器自然捲動
        return;
    }

    // 翻頁模式：滾輪縮放（滑鼠指向式）
    e.preventDefault();
    const newZoom = window.ReaderZoom
        ? ReaderZoom.computeWheelZoom(state.readerZoom, e.deltaY, e.deltaMode, "page", e.ctrlKey)
        : Math.max(1.0, Math.min(5.0, state.readerZoom + (e.deltaY < 0 ? 0.15 : -0.15)));
    setReaderZoom(newZoom, mx, my);
}

/**
 * 閱讀器圖片開始拖曳
 */
function readerDragStart(e) {
    // 長條模式拖曳：直接拖曳捲動 viewport（利用原生 overflow 捲動機制）
    if (state.readerMode === "scroll") {
        e.preventDefault();
        state.readerDragging = true;
        state.readerDragStartX = e.clientX;
        state.readerDragStartY = e.clientY;
        state.readerPanStartX = DOM.readerViewport.scrollLeft;
        state.readerPanStartY = DOM.readerViewport.scrollTop;
        DOM.readerStrip.style.cursor = "grabbing";
        return;
    }

    // 單頁／雙頁模式拖曳（僅在放大時）
    if (state.readerZoom <= 1.01) return;
    e.preventDefault();
    state.readerDragging = true;
    state.readerDragStartX = e.clientX;
    state.readerDragStartY = e.clientY;
    state.readerPanStartX = state.readerPanX;
    state.readerPanStartY = state.readerPanY;
    if (state.readerMode === "double" && window.ReaderDouble) {
        ReaderDouble.setDragging(true);
    } else {
        DOM.readerImage.classList.add("dragging", "no-transition");
    }
}

/**
 * 閱讀器圖片拖曳中
 */
function readerDragMove(e) {
    if (!state.readerDragging) return;

    if (state.readerMode === "scroll") {
        const dx = e.clientX - state.readerDragStartX;
        const dy = e.clientY - state.readerDragStartY;
        DOM.readerViewport.scrollLeft = state.readerPanStartX - dx;
        DOM.readerViewport.scrollTop = state.readerPanStartY - dy;
        return;
    }

    // 單頁／雙頁模式
    e.preventDefault();
    const dx = e.clientX - state.readerDragStartX;
    const dy = e.clientY - state.readerDragStartY;

    state.readerPanX = state.readerPanStartX + dx;
    state.readerPanY = state.readerPanStartY + dy;

    applyReaderTransform();
}

/**
 * 閱讀器圖片停止拖曳
 */
function readerDragEnd(e) {
    if (!state.readerDragging) return;
    state.readerDragging = false;

    if (state.readerMode === "scroll") {
        // 拖曳結束後恢復 grab 游標（若仍在縮放狀態）
        const isDefault = window.ReaderZoom
            ? ReaderZoom.isDefaultZoom(state.readerZoom)
            : Math.abs(state.readerZoom - 1.0) < 0.01;
        DOM.readerStrip.style.cursor = isDefault ? "" : "grab";
        return;
    }

    if (state.readerMode === "double" && window.ReaderDouble) {
        ReaderDouble.setDragging(false);
    } else {
        DOM.readerImage.classList.remove("dragging", "no-transition");
    }
}

/**
 * 在長條模式中套用縮放 — 委派至獨立模組 ReaderZoom（CSS 變數寬度 + 精準錨點補償）
 *
 * @param {number}  newZoom  - 新縮放倍率
 * @param {number} [anchorX] - 水平錨點（viewport 座標），用於滑鼠指向式縮放
 * @param {number} [anchorY] - 垂直錨點（viewport 座標）
 */
function applyScrollZoom(newZoom, anchorX, anchorY) {
    if (window.ReaderZoom) {
        state.readerZoom = ReaderZoom.applyScrollZoom(
            DOM.readerViewport,
            DOM.readerStrip,
            state.readerZoom,
            newZoom,
            anchorX,
            anchorY
        );
        return;
    }
    state.readerZoom = newZoom;
}

/** 判斷滑鼠事件是否在導覽區域（左/右 15%），用於區分點擊翻頁與拖曳 */
function isClickInNavZone(e) {
    if (state.readerZoom > 1.01) return false; // 放大時不使用導覽區域
    const rect = DOM.readerViewport.getBoundingClientRect();
    const relX = e.clientX - rect.left;
    const ratio = relX / rect.width;
    return ratio < 0.3 || ratio > 0.7;
}

// ==================================================================
// 操作：重新掃描 (Rescan)
// ==================================================================

/** 重新掃描目前漫畫目錄 */
async function rescanFolder() {
    const prevShowGrid = DOM.mangaGrid.style.display !== "none" && state.mangaItems.length > 0;
    const restorePreviousView = () => {
        if (prevShowGrid) {
            if (DOM.viewBar) DOM.viewBar.style.display = "flex";
            DOM.mangaGrid.style.display = "grid";
            DOM.appFooter.style.display = "flex";
            DOM.emptyState.style.display = "none";
        } else {
            if (DOM.viewBar) DOM.viewBar.style.display = "none";
            DOM.mangaGrid.style.display = "none";
            DOM.appFooter.style.display = "none";
            DOM.emptyState.style.display = "flex";
        }
    };

    stopRestorePolling();
    if (window.ScanProgress) {
        ScanProgress.start("loading-indicator");
    }
    DOM.loadingIndicator.style.display = "flex";
    if (DOM.viewBar) DOM.viewBar.style.display = "none";
    DOM.mangaGrid.style.display = "none";
    DOM.emptyState.style.display = "none";
    DOM.appFooter.style.display = "none";

    try {
        const data = await apiCall("/rescan", {
            method: "POST",
            timeoutMs: LONG_API_TIMEOUT_MS,
        });
        if (data) {
            state.page = 1;
            state.mangaItems = data.manga_list || [];
            state.total = data.total || 0;
            state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
            await loadManga(1);
            showToast(_tt("toast.rescan_complete", {count: state.total}, "🔄 掃描完成，共 " + state.total + " 部漫畫"), "success");
            if (window.Tags) window.Tags.refreshAfterFolderScan();
            if (window.Bookshelf) await Bookshelf.refresh();
        } else {
            restorePreviousView();
        }
    } catch {
        // apiCall 已顯示錯誤提示，還原先前畫面避免整頁變空白
        restorePreviousView();
    } finally {
        DOM.loadingIndicator.style.display = "none";
        if (window.ScanProgress) {
            ScanProgress.stop();
        }
    }
}

// ==================================================================
// 操作：選擇漫畫資料夾 (Select Folder)
// ==================================================================

/** 依後端 /api/status 回傳的能力旗標調整桌面專屬 UI */
function applyServerCapabilities(status) {
    if (!status || typeof status !== "object") return;
    const caps = state.serverCapabilities;
    caps.headless = Boolean(status.headless);
    caps.canOpenFolder = status.can_open_folder !== false;
    caps.canChangeFolder = status.can_change_folder !== false;
    caps.useWebFolderPicker = Boolean(status.use_web_folder_picker);
    caps.mangaBaseDir = status.manga_base_dir || null;
    caps.readOnly = Boolean(status.read_only);
    caps.canModifyFiles = status.can_modify_files !== false;
    caps.authEnabled = Boolean(status.auth_enabled);

    if (DOM.previewOpenFolder) {
        DOM.previewOpenFolder.style.display = caps.canOpenFolder ? "" : "none";
    }
    if (DOM.btnChangeFolder) {
        DOM.btnChangeFolder.disabled = !caps.canChangeFolder;
        if (!caps.canChangeFolder) {
            DOM.btnChangeFolder.setAttribute("data-i18n-title", "toast.folder_locked");
            DOM.btnChangeFolder.title = _tt("toast.folder_locked", null, "漫畫目錄已由伺服器鎖定");
        } else {
            DOM.btnChangeFolder.setAttribute("data-i18n-title", "header.change_folder");
            DOM.btnChangeFolder.title = _tt("header.change_folder", null, "更換目錄");
        }
    }
    if (DOM.btnSelectFolderEmpty) {
        DOM.btnSelectFolderEmpty.style.display = caps.canChangeFolder ? "" : "none";
    }

    // 唯讀模式隱藏修改標題與刪除操作（詳情頁選單 + 右鍵選單，使用快取 DOM 節點遵守 J2）
    const modifyDisplay = caps.canModifyFiles ? "" : "none";
    [DOM.previewRename, DOM.previewDelete, DOM.ctxRename, DOM.ctxDelete].forEach((el) => {
        if (el) el.style.display = modifyDisplay;
    });
    if (DOM.previewMoreMenu) {
        const sep = DOM.previewMoreMenu.querySelector(".popover-menu-sep");
        if (sep) sep.style.display = modifyDisplay;
    }
}

/** 執行選定漫畫目錄後的統一掃描與畫面更新流程 */
async function _runFolderSelection(requestFn) {
    stopRestorePolling();
    Loading.hideRestore();
    if (window.ScanProgress) {
        ScanProgress.start("loading-indicator");
    }
    DOM.loadingIndicator.style.display = "flex";
    if (DOM.viewBar) DOM.viewBar.style.display = "none";
    DOM.mangaGrid.style.display = "none";
    DOM.emptyState.style.display = "none";
    DOM.appFooter.style.display = "none";

    try {
        const data = await requestFn();

        if (data && !data.cancelled) {
            state.page = 1;
            state.shelfId = "";
            if (window.Bookshelf) Bookshelf.selectShelf("", true);
            state.total = data.total || 0;
            state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
            // 從設定載入上次的排序與主題偏好（剛掃描完成，略過重複檢查掃描狀態）
            await loadSettings({ skipScanCheck: true });
            if (window.Bookshelf) await Bookshelf.refresh({ silent: true });
            await loadManga(1);
            showToast(_tt("toast.scan_complete", {count: state.total}, "✅ 掃描完成，共 " + state.total + " 部漫畫"), "success");
            if (window.Tags) window.Tags.refreshAfterFolderScan();
        } else {
            // 使用者取消選擇或 data 為 null，恢復先前狀態
            if (state.total > 0) {
                if (DOM.viewBar) DOM.viewBar.style.display = "flex";
                DOM.mangaGrid.style.display = "grid";
                DOM.appFooter.style.display = "flex";
            } else {
                DOM.emptyState.style.display = "flex";
            }
        }
    } catch {
        DOM.emptyState.style.display = "flex";
    } finally {
        DOM.loadingIndicator.style.display = "none";
        if (window.ScanProgress) {
            ScanProgress.stop();
        }
    }
}

/** 透過伺服器端路徑選擇漫畫資料夾（網頁版目錄選擇器回呼） */
async function selectFolderByPath(folderPath) {
    if (!folderPath) return;
    await _runFolderSelection(() =>
        apiCall("/select-folder-path", {
            method: "POST",
            body: JSON.stringify({ path: folderPath }),
            timeoutMs: LONG_API_TIMEOUT_MS,
        })
    );
}

/** 開啟資料夾選擇對話框並進行初始掃描（桌面原生 / 無頭網頁版自動分流） */
async function selectAndScanFolder() {
    if (!state.serverCapabilities.canChangeFolder) {
        showToast(_tt("toast.folder_locked", null, "漫畫目錄已由伺服器鎖定，無法變更"), "warning");
        return;
    }
    if (state.serverCapabilities.useWebFolderPicker && window.FolderBrowser) {
        FolderBrowser.open();
        return;
    }
    // 原生目錄對話框等待使用者操作，不設 client 逾時
    await _runFolderSelection(() => apiCall("/select-folder", { method: "POST", timeoutMs: 0 }));
}

// ==================================================================
// 操作：隨機選擇 (Random Manga)
// ==================================================================

/** 從後端取得隨機漫畫並直接開啟統一漫畫詳情頁 */
async function showRandomManga() {
    try {
        const endpoint = state.shelfId
            ? `/random?shelf_id=${encodeURIComponent(state.shelfId)}`
            : "/random";
        const manga = await apiCall(endpoint);
        if (manga) {
            manga.bookmarked = manga.bookmarked || false;
            openMangaPreview(manga);
        }
    } catch {
        // apiCall 已顯示錯誤提示
    }
}

// ==================================================================
// 主題管理 (Theme Management)
// ==================================================================

/**
 * 切換應用的色彩主題
 * 未知主題名稱（例如 v0.7.18 移除的 forest、v0.7.22 移除的 mono）一律回退為 DEFAULT_THEME，
 * 避免舊設定檔套到不存在的 class、設定下拉選單變成空白。
 * @param {string} themeName - 主題名稱：見 AVAILABLE_THEMES
 */
function applyTheme(themeName, persist = true) {
    const isKnown = AVAILABLE_THEMES.includes(themeName);
    if (!isKnown) {
        console.warn(`[Theme] unknown theme "${themeName}", fallback to ${DEFAULT_THEME}`);
        themeName = DEFAULT_THEME;
        persist = true;  // 把失效的舊值覆寫掉
    }
    // 移除所有主題類別（含已移除的舊主題）
    document.body.classList.remove(
        ...AVAILABLE_THEMES.map((name) => `theme-${name}`), "theme-forest", "theme-mono"
    );
    // 套用新主題
    document.body.classList.add(`theme-${themeName}`);
    state.theme = themeName;
    if (DOM.themeSelect) DOM.themeSelect.value = themeName;
    if (window.UiShell) UiShell.syncTheme(themeName);

    if (!persist) return;

    // 持久化主題設定
    apiCall("/settings", {
        method: "PUT",
        body: JSON.stringify({ theme: themeName }),
    }).catch(() => {});
}

// ==================================================================
// 設定同步 (Settings Sync)
// ==================================================================

/** 從後端載入使用者設定並套用 */
async function loadSettings(options = {}) {
    try {
        const settings = await apiCall("/settings");
        if (!settings) return;

        // 套用主題
        if (settings.theme) {
            applyTheme(settings.theme);
        }

        // 套用每頁顯示數量
        if (settings.per_page) {
            state.perPage = settings.per_page;
            const perPageEl = document.getElementById("per-page-select");
            if (perPageEl) {
                perPageEl.value = String(settings.per_page);
            }
        }

        // 套用排序設定
        if (settings.sort) {
            state.sort = settings.sort;
            DOM.sortSelect.value = settings.sort;
            if (state.sort === "random") {
                // 每次啟動套用隨機排序時產生新種子，順序不與上次相同
                state.randomSeed = newRandomSeed();
            }
            syncOrderToggle();
            if (window.UiShell) UiShell.syncSort(state.sort);
        }
        if (settings.order) {
            state.order = settings.order;
            if (state.order === "asc") {
                DOM.orderIcon.classList.add("rotated");
            } else {
                DOM.orderIcon.classList.remove("rotated");
            }
        }

        // 套用語言設定
        if (settings.lang) {
            state.lang = settings.lang;
            var langEl = document.getElementById("lang-select");
            if (langEl) langEl.value = settings.lang;
        }

        // 套用上次頁碼
        if (settings.last_page) {
            state.page = settings.last_page;
        }

        // 同步刮削來源設定
        if (Array.isArray(settings.scraper_sources) && settings.scraper_sources.length > 0) {
            state.scraperSources = settings.scraper_sources;
        }

        // 同步閱讀器雙頁與翻頁動畫偏好
        if (typeof settings.reader_double_first_single === "boolean") {
            state.readerDoubleFirstSingle = settings.reader_double_first_single;
        }
        if (settings.reader_double_direction === "ltr" || settings.reader_double_direction === "rtl") {
            state.readerDoubleDirection = settings.reader_double_direction;
        }
        if (typeof settings.reader_page_turn_anim === "boolean") {
            state.readerPageTurnAnim = settings.reader_page_turn_anim;
        }
        if (typeof settings.reader_spine_shadow === "boolean") {
            state.readerSpineShadow = settings.reader_spine_shadow;
        }
        syncReaderSettingsUI();

        // 同步伺服器執行環境能力（無頭模式 / 目錄鎖定），並決定是否自動恢復掃描
        let status = null;
        try {
            status = await apiCall("/status");
            applyServerCapabilities(status);
        } catch {
            // 忽略單次狀態查詢失敗，維持預設能力旗標
        }

        // 若已設定根目錄或伺服器透過 SCVIEWER_MANGA_DIR 啟動掃描，自動檢查狀態；否則顯示空狀態
        if (!options.skipScanCheck) {
            if (
                settings.root_folder ||
                (status && (status.root_folder || status.scan_state !== "idle"))
            ) {
                checkExistingScan();
            } else if (DOM.emptyState && state.total === 0) {
                DOM.emptyState.style.display = "flex";
            }
        }
    } catch {
        console.warn("[設定] 無法載入設定，使用預設值");
    }
}

/**
 * 檢查後端是否已有掃描結果（應用重啟時）
 * 若有則直接載入漫畫清單，無需重新掃描
 */
async function checkExistingScan(maxRetries = 30) {
    /**
     * 檢查後端是否已有掃描結果（應用重啟時）。
     * 後端啟動時會在背景非同步恢復掃描（v1.5.4），
     * 前端輪詢直到掃描完成或逾時。
     */
    let lastError = null;
    for (let attempt = 1; attempt <= maxRetries; attempt++) {
        try {
            const status = await apiCall("/status");
            if (status && status.ready && status.manga_count > 0) {
                // 後端已有資料，直接載入
                Loading.hideRestore();
                if (window.ScanProgress) {
                    ScanProgress.stop();
                }
                state.total = status.manga_count;
                state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
                if (window.Bookshelf) await Bookshelf.refresh({ silent: true });
                await loadManga(state.page);
                updateHeaderCount();
                return;
            }

            // 背景恢復中（v1.5.4）
            if (status && status.scan_state === "restoring") {
                Loading.showRestore();
                DOM.emptyState.style.display = "none";
                if (DOM.viewBar) DOM.viewBar.style.display = "none";
                DOM.mangaGrid.style.display = "none";
                DOM.appFooter.style.display = "none";
                startRestorePolling();
                return;
            }

            if (status && !status.ready) {
                if (status.root_folder) {
                    console.log("[啟動] 後端未就緒，嘗試觸發重新掃描...");
                    Loading.showRestore();
                    if (window.ScanProgress) {
                        // 不用 stopOnIdle：這裡是「先啟動輪詢、再送出 rescan」，
                        // 第一個輪詢可能在 POST 設定 scanning 狀態前就回傳 idle。
                        ScanProgress.start("restore-indicator");
                    }
                    try {
                        const rescanData = await apiCall("/rescan", {
                            method: "POST",
                            timeoutMs: LONG_API_TIMEOUT_MS,
                        });
                        if (rescanData && rescanData.total > 0) {
                            Loading.hideRestore();
                            if (window.ScanProgress) {
                                ScanProgress.stop();
                            }
                            state.total = rescanData.total;
                            state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
                            state.page = 1;
                            if (window.Bookshelf) await Bookshelf.refresh({ silent: true });
                            await loadManga(1);
                            updateHeaderCount();
                            return;
                        }
                    } catch (rescanErr) {
                        console.warn("[啟動] 自動重新掃描失敗：", rescanErr);
                    }
                    Loading.hideRestore();
                    if (window.ScanProgress) {
                        ScanProgress.stop();
                    }
                }
                if (attempt < maxRetries) {
                    await new Promise((r) => setTimeout(r, 800));
                    continue;
                }
                DOM.emptyState.style.display = "flex";
                if (DOM.viewBar) DOM.viewBar.style.display = "none";
                DOM.mangaGrid.style.display = "none";
                DOM.appFooter.style.display = "none";
                return;
            }
        } catch (err) {
            lastError = err;
            if (attempt < maxRetries) {
                await new Promise((r) => setTimeout(r, 1000));
            }
        }
    }
    console.warn("[啟動] 無法連線到後端：", lastError);
    DOM.emptyState.style.display = "flex";
}

// ==================================================================
// UI 輔助函式 (UI Helpers)
// ==================================================================

/** 更新頁首與視圖微條的漫畫數量顯示 */
function updateHeaderCount() {
    let text;
    if (state.total > 0) {
        text = _tt("header.manga_count", {count: state.total}, "共 " + state.total + " 部漫畫");
    } else if (state.total === 0 && hasActiveFilters()) {
        text = _tt("header.no_results", null, "無搜尋結果");
    } else {
        text = _tt("header.no_folder", null, "尚未選擇目錄");
    }
    DOM.headerCount.textContent = text;
    if (DOM.viewSummary) {
        const activeShelf = state.shelfId && window.Bookshelf ? Bookshelf.getActiveShelf() : null;
        if (state.total > 0 && state.duplicatesOnly && state.duplicateGroups > 0) {
            const dupText = _tt(
                "filter.duplicates_summary",
                { count: state.total, groups: state.duplicateGroups },
                "共 " + state.total + " 部漫畫（" + state.duplicateGroups + " 組重複）"
            );
            DOM.viewSummary.textContent = activeShelf
                ? _tt("shelf.view_summary_prefix", { name: activeShelf.name }, "書架「" + activeShelf.name + "」・") + dupText
                : dupText;
        } else if (state.total > 0) {
            DOM.viewSummary.textContent = activeShelf
                ? _tt("shelf.view_summary_prefix", { name: activeShelf.name }, "書架「" + activeShelf.name + "」・") + text
                : text;
        } else {
            DOM.viewSummary.textContent = "";
        }
    }
}

/**
 * 翻譯輔助函式：從 I18n 取得翻譯，找不到時回傳 fallback
 */
function _tt(key, params, fallback) {
    if (window.I18n && typeof window.I18n.t === "function") {
        var v = window.I18n.t(key, params);
        if (v !== null) return v;
    }
    return fallback || key;
}

/**
 * 顯示 Toast 通知
 * @param {string} message - 通知訊息或 I18n key
 * @param {string} [type="info"] - 通知類型：info, success, error
 */
function showToast(message, type = "info") {
    const toast = document.createElement("div");
    toast.className = `toast toast-${type}`;
    toast.textContent = message;

    DOM.toastContainer.appendChild(toast);

    // 生命週期與 CSS 動畫同步（進場 + 停留 + 退場），尾端不再留 200ms 空轉
    setTimeout(() => {
        if (toast.parentNode) {
            toast.remove();
        }
    }, TOAST_LIFETIME_MS);
}

// ==================================================================
// 事件監聽綁定 (Event Listeners)
// ==================================================================

/**
 * 初始化所有事件監聽器
 * 將 DOM 事件與對應處理函式綁定
 */
function bindEvents() {
    // --- 掃描進度條（v0.7.10，獨立模組）---
    if (window.ScanProgress) {
        ScanProgress.init({ apiCall: apiCall, tt: _tt });
    }

    // --- 日誌檢視（v0.7.11，獨立模組）---
    if (window.Logs) {
        Logs.init({ apiCall: apiCall, tt: _tt });
    }

    // --- 介面外殼互動（v0.7.19，獨立模組：更多選單 / 自訂排序 / 密度切換 / 主題色塊）---
    if (window.UiShell) {
        UiShell.init({
            onSortChange: (value) => {
                DOM.sortSelect.value = value;
                updateSort();
            },
            onThemeChange: (themeName) => {
                applyTheme(themeName);
            },
        });
    }

    // --- 搜尋 ---
    DOM.searchInput.addEventListener("input", handleSearchInput);
    DOM.searchClear.addEventListener("click", () => clearSearch());
    // ESC 鍵清除搜尋
    DOM.searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            clearSearch();
            DOM.searchInput.blur();
        }
    });

    // --- 排序 ---
    DOM.sortSelect.addEventListener("change", updateSort);
    DOM.orderToggle.addEventListener("click", toggleOrder);

    // --- 工具列按鈕 ---
    DOM.btnRandom.addEventListener("click", showRandomManga);
    DOM.btnBookmarkFilter.addEventListener("click", toggleBookmarkFilter);
    DOM.btnRescan.addEventListener("click", rescanFolder);
    if (DOM.btnLogs) DOM.btnLogs.addEventListener("click", openLogsModal);
    DOM.btnChangeFolder.addEventListener("click", selectAndScanFolder);
    DOM.btnSettings.addEventListener("click", openSettingsModal);

    // --- 頂部篩選面板（A+ 方案，由 filter-panel.js 管理）---
    if (window.FilterPanel) {
        FilterPanel.init({
            tt: _tt,
            onFilterChange: async (fpState) => {
                state.tagFilter = fpState.tagIds || [];
                state.tagMode = fpState.tagMode || "or";
                state.fileType = fpState.fileType || "";
                state.noCoverOnly = Boolean(fpState.noCoverOnly);
                state.duplicatesOnly = Boolean(fpState.duplicatesOnly);
                state.page = 1;
                await loadManga();
            },
            onClearSearch: (silent) => clearSearch(silent),
            getSearchQuery: () => state.searchQuery,
            onSetBookmark: (enabled, silent) => setBookmarkFilter(enabled, silent),
            getBookmarkFilter: () => state.bookmarkFilter,
        });
    }

    // 相容回調（若有外部模組呼叫）
    window._onTagFilterChanged = async () => {
        if (window.FilterPanel) {
            const fpState = FilterPanel.getState();
            state.tagFilter = fpState.tagIds || [];
            state.tagMode = fpState.tagMode || "or";
            state.fileType = fpState.fileType || "";
            state.noCoverOnly = Boolean(fpState.noCoverOnly);
            state.duplicatesOnly = Boolean(fpState.duplicatesOnly);
        } else {
            state.tagFilter = window.Tags ? window.Tags.getSelectedTagIds() : [];
        }
        state.page = 1;
        await loadManga();
    };

    // 預覽頁點擊標籤 → 關閉預覽，導回首頁過濾
    window._onTagNavigateToFilter = () => {
        if (DOM.preview && DOM.preview.style.display !== "none") {
            closeMangaPreview();
        }
        if (DOM.lightbox && DOM.lightbox.style.display !== "none") {
            closeLightbox();
        }
    };

    // --- 預覽頁標籤 combobox（v1.5）— 由 tags.js 透過 focus/input 事件管理 ---

    // --- 主題切換 ---
    DOM.themeSelect.addEventListener("change", (e) => {
        applyTheme(e.target.value);
    });

    // --- 選擇資料夾與書架管理 ---
    DOM.btnSelectFolderEmpty.addEventListener("click", selectAndScanFolder);
    if (DOM.btnExitShelfEmpty) {
        DOM.btnExitShelfEmpty.addEventListener("click", () => {
            if (window.Bookshelf) Bookshelf.selectShelf("");
        });
    }
    if (window.Bookshelf) {
        Bookshelf.init({
            apiCall: apiCall,
            tt: _tt,
            showToast: showToast,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            closeOtherMenus: () => {
                if (window.UiShell) UiShell.closeAllMenus();
            },
            onShelfSelect: async (shelfId) => {
                state.shelfId = shelfId || "";
                state.page = 1;
                await loadManga(1);
            },
            onMembershipChanged: async (shelfId) => {
                // 若正在瀏覽受影響的書架，立即刷新封面牆以反映新增或移出
                if (state.shelfId && state.shelfId === shelfId) {
                    await loadManga(state.page);
                }
            },
        });
    }

    // --- 分頁 ---
    DOM.btnFirstPage.addEventListener("click", () => goToPage(1));
    DOM.btnPrevPage.addEventListener("click", () => goToPage(state.page - 1));
    DOM.btnNextPage.addEventListener("click", () => goToPage(state.page + 1));
    DOM.btnLastPage.addEventListener("click", () => goToPage(state.totalPages));
    // 頁碼輸入跳轉（Enter 提交並失焦；失焦變更也提交）
    DOM.pageCurrent.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            DOM.pageCurrent.blur();
        }
    });
    DOM.pageCurrent.addEventListener("change", handlePageInputCommit);

    // --- 純大圖封面燈箱（詳情頁點封面時開啟）---
    DOM.lightboxClose.addEventListener("click", closeLightbox);
    DOM.lightboxBackdrop.addEventListener("click", closeLightbox);
    DOM.lightboxImage.addEventListener("click", closeLightbox);

    // 下一話推薦（v0.6.1，v0.7.19 整合進詳情頁卡片）
    if (window.NextEpisode) {
        NextEpisode.init({
            apiCall: apiCall,
            tt: _tt,
            openMangaPreview: openMangaPreview,
            closeReader: closeReader,
        });
    }

    // 作品簡介與同人誌刮削模組
    if (window.Metadata) {
        Metadata.init({
            apiCall: apiCall,
            tt: _tt,
            showToast: showToast,
        });
    }
    if (window.Scraper) {
        Scraper.init({
            apiCall: apiCall,
            tt: _tt,
            showToast: showToast,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            getScraperSources: () => state.scraperSources,
            onApplied: (mangaId, res) => {
                if (window.Metadata && res && res.metadata) {
                    Metadata.render(res.metadata, mangaId);
                }
                if (window.Tags) {
                    Tags.loadDefinitions().then(() => {
                        if (state.previewManga && state.previewManga.id === mangaId) {
                            Tags.renderMangaTags(mangaId, DOM.previewTagsList);
                            Tags._buildComboBox(mangaId);
                        }
                    });
                }
            },
        });
    }
    if (window.ScraperSettings) {
        ScraperSettings.init({
            apiCall: apiCall,
            tt: _tt,
            showToast: showToast,
            onSettingsUpdated: (updated) => {
                if (updated && Array.isArray(updated.scraper_sources)) {
                    state.scraperSources = updated.scraper_sources;
                }
            },
            onBatchFinished: () => {
                if (window.Tags) {
                    Tags.refreshAfterFolderScan();
                    Tags.initSettingsPanel();
                }
                if (state.previewManga && window.Metadata) {
                    Metadata.load(state.previewManga.id);
                }
            },
            onTagsLocalized: () => {
                if (window.Tags) {
                    Tags.refreshAfterFolderScan();
                    Tags.initSettingsPanel();
                    if (state.previewManga) {
                        Tags.renderMangaTags(state.previewManga.id, DOM.previewTagsList);
                        Tags._buildComboBox(state.previewManga.id);
                    }
                }
            },
        });
    }
    if (DOM.previewScrape) {
        DOM.previewScrape.addEventListener("click", () => {
            if (state.previewManga && window.Scraper) {
                Scraper.openSingleModal(state.previewManga);
            }
        });
    }

    // 重新命名對話框（v1.5.3）
    DOM.renameClose.addEventListener("click", closeRenameModal);
    DOM.renameBackdrop.addEventListener("click", closeRenameModal);
    DOM.renameCancelBtn.addEventListener("click", closeRenameModal);
    DOM.renameConfirmBtn.addEventListener("click", handleRenameSubmit);
    DOM.renameInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") handleRenameSubmit();
        if (e.key === "Escape") closeRenameModal();
    });

    // 刪除確認對話框（v1.5.3）
    DOM.deleteClose.addEventListener("click", closeDeleteModal);
    DOM.deleteBackdrop.addEventListener("click", closeDeleteModal);
    DOM.deleteCancelBtn.addEventListener("click", closeDeleteModal);
    DOM.deleteConfirmBtn.addEventListener("click", handleDeleteConfirm);

    // --- 漫畫閱讀器 ---
    DOM.readerClose.addEventListener("click", closeReader);
    DOM.readerPrevBtn.addEventListener("click", () => readerNavigateBySide("left"));
    DOM.readerNextBtn.addEventListener("click", () => readerNavigateBySide("right"));
    DOM.readerPrevZone.addEventListener("click", () => {
        if (state.readerZoom <= 1.01) readerNavigateBySide("left");
    });
    DOM.readerNextZone.addEventListener("click", () => {
        if (state.readerZoom <= 1.01) readerNavigateBySide("right");
    });
    DOM.readerPageFirst.addEventListener("click", () => readerGoToEdge("first"));
    DOM.readerPagePrev.addEventListener("click", () => readerNavigate(-1));
    DOM.readerPageNext.addEventListener("click", () => readerNavigate(1));
    DOM.readerPageLast.addEventListener("click", () => readerGoToEdge("last"));
    // 頁碼輸入跳轉（雙頁膠囊點擊開啟輸入；Enter 提交並失焦；失焦還原膠囊）
    if (DOM.readerSpreadBadge) {
        DOM.readerSpreadBadge.addEventListener("click", enterReaderSpreadJumpEdit);
    }
    DOM.readerPageInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            DOM.readerPageInput.blur();
        }
    });
    DOM.readerPageInput.addEventListener("change", handleReaderPageCommit);
    DOM.readerPageInput.addEventListener("blur", () => {
        if (state.readerMode === "double") {
            exitReaderSpreadJumpEdit();
        }
    });

    // 放大/縮小（滑鼠滾輪；在整個閱讀器層攔截 Ctrl/Cmd + 滾輪以防 WebView2 誤縮放整頁）
    DOM.readerViewport.addEventListener("wheel", handleReaderWheel, { passive: false });
    DOM.reader.addEventListener("wheel", (e) => {
        if (DOM.reader.style.display === "none") return;
        if (e.ctrlKey || e.metaKey) {
            e.preventDefault();
        }
    }, { passive: false });

    // 頂部工具列縮放控制按鈕（點擊後 blur 避免後續空白鍵誤觸）
    if (DOM.readerZoomOut) {
        DOM.readerZoomOut.addEventListener("click", () => {
            stepReaderZoom(-1);
            DOM.readerZoomOut.blur();
        });
    }
    if (DOM.readerZoomReset) {
        DOM.readerZoomReset.addEventListener("click", () => {
            setReaderZoom(1.0);
            DOM.readerZoomReset.blur();
        });
    }
    if (DOM.readerZoomIn) {
        DOM.readerZoomIn.addEventListener("click", () => {
            stepReaderZoom(1);
            DOM.readerZoomIn.blur();
        });
    }

    // 視窗大小變更時同步重算長條縮放寬度，並收尾雙頁進行中的翻頁動畫（rAF 節流，符合 J3）
    let readerResizeRaf = 0;
    window.addEventListener("resize", () => {
        if (DOM.reader.style.display === "none") return;
        if (state.readerMode === "double" && window.ReaderDouble && ReaderDouble.isFlipping()) {
            ReaderDouble.cancelFlip();
            return;
        }
        if (state.readerMode !== "scroll") return;
        if (!window.ReaderZoom || ReaderZoom.isDefaultZoom(state.readerZoom)) return;
        if (readerResizeRaf) cancelAnimationFrame(readerResizeRaf);
        readerResizeRaf = requestAnimationFrame(() => {
            readerResizeRaf = 0;
            if (DOM.reader.style.display === "none" || state.readerMode !== "scroll") return;
            ReaderZoom.handleScrollResize(DOM.readerViewport, DOM.readerStrip, state.readerZoom);
            updateScrollIndicator();
        });
    });

    // 拖曳平移（放大後）
    DOM.readerImage.addEventListener("mousedown", readerDragStart);
    if (DOM.readerSpreadStage) {
        DOM.readerSpreadStage.addEventListener("mousedown", readerDragStart);
    }
    DOM.readerStrip.addEventListener("mousedown", readerDragStart);
    DOM.readerViewport.addEventListener("mousemove", readerDragMove);
    DOM.readerViewport.addEventListener("mouseup", readerDragEnd);
    DOM.readerViewport.addEventListener("mouseleave", readerDragEnd);

    // 可摺疊閱讀工具面板（獨立模組 reader-toolbar.js）
    if (window.ReaderToolbar) {
        ReaderToolbar.init({
            tt: _tt,
            onModeChange: (mode) => setReaderMode(mode),
            onFirstPageChange: (isSingle) => setReaderFirstPageSingle(isSingle),
            onDirectionChange: (dir) => setReaderDoubleDirection(dir),
            onAnimChange: (enabled) => setReaderPageTurnAnim(enabled),
            onSpineShadowChange: (enabled) => setReaderSpineShadow(enabled),
        });
    }

    // 長條模式 — 捲動進度更新
    DOM.readerViewport.addEventListener("scroll", () => {
        if (state.readerMode === "scroll") {
            updateScrollIndicator();
        }
    });

    // 雙擊重設縮放（單頁與雙頁模式）
    DOM.readerImage.addEventListener("dblclick", () => {
        if (state.readerMode === "page" && state.readerZoom > 1.01) {
            setReaderZoom(1.0);
        }
    });
    if (DOM.readerSpreadStage) {
        DOM.readerSpreadStage.addEventListener("dblclick", () => {
            if (state.readerMode === "double" && state.readerZoom > 1.01) {
                setReaderZoom(1.0);
            }
        });
    }

    // 雙擊重設縮放（長條模式：以雙擊位置為錨點重設，保留目前閱讀頁位）
    DOM.readerStrip.addEventListener("dblclick", (e) => {
        const isDefault = window.ReaderZoom
            ? ReaderZoom.isDefaultZoom(state.readerZoom)
            : Math.abs(state.readerZoom - 1.0) < 0.01;
        if (state.readerMode === "scroll" && !isDefault) {
            const vpRect = DOM.readerViewport.getBoundingClientRect();
            setReaderZoom(1.0, e.clientX - vpRect.left, e.clientY - vpRect.top);
        }
    });

    // --- 統一漫畫詳情頁 ---
    DOM.previewClose.addEventListener("click", closeMangaPreview);
    DOM.previewBackdrop.addEventListener("click", closeMangaPreview);

    // 點擊封面開啟純大圖賞析燈箱
    if (DOM.previewCoverWrap) {
        DOM.previewCoverWrap.addEventListener("click", () => {
            if (state.previewManga) {
                openLightbox(state.previewManga);
            }
        });
    }

    // 閱讀模式按鈕
    DOM.previewReadPage.addEventListener("click", () => {
        if (!state.previewManga) return;
        const manga = state.previewManga;
        closeMangaPreview();
        setTimeout(() => openReader(manga, { mode: "page", pageIndex: 0 }), MODAL_SWITCH_DELAY_MS);
    });
    if (DOM.previewReadDouble) {
        DOM.previewReadDouble.addEventListener("click", () => {
            if (!state.previewManga) return;
            const manga = state.previewManga;
            closeMangaPreview();
            setTimeout(() => openReader(manga, { mode: "double", pageIndex: 0 }), MODAL_SWITCH_DELAY_MS);
        });
    }
    DOM.previewReadScroll.addEventListener("click", () => {
        if (!state.previewManga) return;
        const manga = state.previewManga;
        closeMangaPreview();
        setTimeout(() => openReader(manga, { mode: "scroll", pageIndex: 0 }), MODAL_SWITCH_DELAY_MS);
    });

    // 詳情頁：書籤 / 開啟資料夾 / 更多管理選單（先存參考再關閉，遵循陷阱 4）
    if (DOM.previewBookmark) {
        DOM.previewBookmark.addEventListener("click", async () => {
            if (state.previewManga) {
                await toggleBookmark(state.previewManga.id);
            }
        });
    }
    if (DOM.previewOpenFolder) {
        DOM.previewOpenFolder.addEventListener("click", () => {
            if (state.previewManga) {
                openMangaFolder(state.previewManga.id);
            }
        });
    }
    if (DOM.previewAddToShelf) {
        DOM.previewAddToShelf.addEventListener("click", () => {
            if (!state.previewManga || !window.Bookshelf) return;
            if (window.UiShell) UiShell.closeAllMenus();
            Bookshelf.openAssignModal(state.previewManga);
        });
    }
    if (DOM.previewChangeCover) {
        DOM.previewChangeCover.addEventListener("click", () => {
            if (!state.previewManga) return;
            if (window.UiShell) UiShell.closeAllMenus();
            openCoverUploadModal(state.previewManga);
        });
    }
    if (DOM.previewRename) {
        DOM.previewRename.addEventListener("click", () => {
            if (!state.previewManga) return;
            if (window.UiShell) UiShell.closeAllMenus();
            openRenameModal(state.previewManga);
        });
    }
    if (DOM.previewDelete) {
        DOM.previewDelete.addEventListener("click", () => {
            if (!state.previewManga) return;
            if (window.UiShell) UiShell.closeAllMenus();
            handleDeleteManga(state.previewManga.id, state.previewManga.name);
        });
    }

    // 縮圖分頁按鈕
    DOM.previewThumbFirst.addEventListener("click", () => navigatePreviewThumbs("first"));
    DOM.previewThumbPrev.addEventListener("click", () => navigatePreviewThumbs("prev"));
    DOM.previewThumbNext.addEventListener("click", () => navigatePreviewThumbs("next"));
    DOM.previewThumbLast.addEventListener("click", () => navigatePreviewThumbs("last"));

    // --- 封面新增／內頁挑選對話框 ---
    if (window.CoverPicker) {
        CoverPicker.init({
            apiCall: apiCall,
            tt: _tt,
            onSelectChange: (pageIndex) => {
                if (pageIndex !== null) {
                    // 選中內頁時清除外部圖片預覽，專注內頁套用
                    state.coverUploadFile = null;
                    state.coverUploadPath = null;
                    DOM.coverPreviewArea.style.display = "none";
                    DOM.coverPreviewImage.src = "";
                    DOM.coverUploadConfirmBtn.disabled = false;
                } else {
                    DOM.coverUploadConfirmBtn.disabled = !(state.coverUploadFile || state.coverUploadPath);
                }
            },
            onStatus: (type, message) => {
                DOM.coverUploadStatus.style.display = "block";
                DOM.coverUploadStatus.textContent = message;
                DOM.coverUploadStatus.className = "cover-upload-status " + type;
            },
            onApplySuccess: (manga, result) => {
                handleCoverApplySuccess(manga, result);
            },
        });
    }
    DOM.coverUploadClose.addEventListener("click", closeCoverUploadModal);
    DOM.coverUploadBackdrop.addEventListener("click", closeCoverUploadModal);
    DOM.coverUploadSelectBtn.addEventListener("click", triggerFileSelect);
    DOM.coverUploadConfirmBtn.addEventListener("click", confirmCoverUpload);
    DOM.coverUploadCancelBtn.addEventListener("click", closeCoverUploadModal);
    DOM.coverFileInput.addEventListener("change", handleCoverFileSelected);

    // --- 設定對話框 ---
    DOM.settingsClose.addEventListener("click", closeSettingsModal);
    DOM.settingsBackdrop.addEventListener("click", closeSettingsModal);
    DOM.settingsDoneBtn.addEventListener("click", closeSettingsModal);

    // 每頁數量選單（直接取元素，確保綁定成功）
    const perPageEl = document.getElementById("per-page-select");
    if (perPageEl) {
        perPageEl.addEventListener("change", updatePerPage);
    }

    // 閱讀器偏好設定（首頁半邊／雙邊、閱讀方向、翻頁動畫開關）
    if (DOM.readerFirstPageSelect) {
        DOM.readerFirstPageSelect.addEventListener("change", () => {
            setReaderFirstPageSingle(DOM.readerFirstPageSelect.value === "single", { silent: true });
        });
    }
    if (DOM.readerDirectionSelect) {
        DOM.readerDirectionSelect.addEventListener("change", () => {
            setReaderDoubleDirection(DOM.readerDirectionSelect.value, { silent: true });
        });
    }
    if (DOM.readerPageTurnAnimToggle) {
        DOM.readerPageTurnAnimToggle.addEventListener("change", () => {
            setReaderPageTurnAnim(DOM.readerPageTurnAnimToggle.checked);
        });
    }
    if (DOM.readerSpineShadowToggle) {
        DOM.readerSpineShadowToggle.addEventListener("change", () => {
            setReaderSpineShadow(DOM.readerSpineShadowToggle.checked);
        });
    }

    // 語言選單
    const langEl = document.getElementById("lang-select");
    if (langEl) {
        langEl.addEventListener("change", async function () {
            var newLang = langEl.value;
            state.lang = newLang;
            await I18n.load(newLang);
            if (window.UiShell) UiShell.syncSort(state.sort);
            updateHeaderCount();
            syncReaderSettingsUI();
            if (DOM.reader && DOM.reader.style.display !== "none" && state.readerMode !== "scroll") {
                updateReaderUI();
            }
            loadCacheStats();
            if (window.Tags && typeof window.Tags.refreshSettingsList === "function") {
                window.Tags.refreshSettingsList();
            }
            if (window.ScraperSettings && typeof window.ScraperSettings.refreshLocale === "function") {
                window.ScraperSettings.refreshLocale();
            }
            if (window.Bookshelf && typeof window.Bookshelf.refreshLocale === "function") {
                window.Bookshelf.refreshLocale();
            }
            await apiCall("/settings", {
                method: "PUT",
                body: JSON.stringify({ lang: newLang }),
            }).catch(function () {});
        });
    }

    // 清除快取按鈕 → 開啟確認對話框
    const clearCacheEl = document.getElementById("btn-clear-cache");
    if (clearCacheEl) {
        clearCacheEl.addEventListener("click", openCacheClearModal);
    }

    // 清除快取確認對話框事件
    DOM.cacheClearClose.addEventListener("click", closeCacheClearModal);
    DOM.cacheClearBackdrop.addEventListener("click", closeCacheClearModal);
    DOM.cacheClearCancelBtn.addEventListener("click", closeCacheClearModal);
    DOM.cacheClearConfirmBtn.addEventListener("click", handleCacheClearConfirm);

    // 重置所有本地資料模組（獨立模組 app-reset.js）
    if (window.AppReset) {
        AppReset.init({
            apiCall: apiCall,
            tt: _tt,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            onResetSuccess: handleAppResetComplete,
        });
    }

    // --- 鍵盤快捷鍵 ---
    document.addEventListener("keydown", handleKeyboardShortcuts);

    // 右鍵動作視為 ESC 鍵：依 z-index 由高到低關閉最上層
    document.addEventListener("contextmenu", (e) => {
        // 登入驗證視窗開啟時不可關閉底層視窗
        if (window.Auth && Auth.isOpen()) {
            e.preventDefault();
            return;
        }
        if (DOM.reader.style.display !== "none") {
            e.preventDefault();
            if (window.ReaderToolbar && ReaderToolbar.isOpen()) {
                ReaderToolbar.close();
            } else {
                closeReader();
            }
            return;
        }
        if (DOM.coverUploadModal.style.display !== "none") {
            e.preventDefault();
            closeCoverUploadModal();
            return;
        }
        if (window.Scraper && Scraper.isOpen()) {
            e.preventDefault();
            Scraper.closeSingleModal();
            return;
        }
        if (window.FolderBrowser && FolderBrowser.isOpen()) {
            e.preventDefault();
            FolderBrowser.close();
            return;
        }
        if (window.Bookshelf && Bookshelf.isModalOpen()) {
            e.preventDefault();
            Bookshelf.closeTopModal();
            return;
        }
        if (DOM.renameModal.style.display !== "none") {
            e.preventDefault();
            closeRenameModal();
            return;
        }
        if (DOM.deleteModal.style.display !== "none") {
            e.preventDefault();
            closeDeleteModal();
            return;
        }
        if (window.AppReset && AppReset.isOpen()) {
            e.preventDefault();
            AppReset.close();
            return;
        }
        if (DOM.cacheClearModal.style.display !== "none") {
            e.preventDefault();
            closeCacheClearModal();
            return;
        }
        if (DOM.logsModal && DOM.logsModal.style.display !== "none") {
            e.preventDefault();
            closeLogsModal();
            return;
        }
        if (DOM.settingsModal.style.display !== "none") {
            e.preventDefault();
            closeSettingsModal();
            return;
        }
        if (DOM.lightbox.style.display !== "none") {
            e.preventDefault();
            closeLightbox();
            return;
        }
        if (DOM.preview.style.display !== "none") {
            e.preventDefault();
            closeMangaPreview();
            return;
        }
        // 右鍵選單由 context-menu.js 自行管理關閉
    });

    // Alt 鍵釋放時恢復閱讀器焦點，防止 Windows 選單列搶走焦點導致滾輪失效
    document.addEventListener("keyup", (e) => {
        if (e.key === "Alt" && DOM.reader.style.display !== "none") {
            DOM.readerViewport.focus({ preventScroll: true });
        }
    });

    // --- 視窗關閉前儲存設定 ---
    window.addEventListener("beforeunload", () => {
        if (window.Auth && Auth.isOpen()) return;
        stopRestorePolling();
        if (window.Logs) {
            Logs.close();
        }
        if (window.ScraperSettings) {
            ScraperSettings.stopPolling();
        }
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({
                last_page: state.page,
                theme: state.theme,
                sort: state.sort,
                order: state.order,
                per_page: state.perPage,
                lang: state.lang,
                reader_double_first_single: state.readerDoubleFirstSingle,
                reader_double_direction: state.readerDoubleDirection,
                reader_page_turn_anim: state.readerPageTurnAnim,
                reader_spine_shadow: state.readerSpineShadow,
            }),
        }).catch(() => {});
    });
}

/**
 * 全域鍵盤快捷鍵處理
 * @param {KeyboardEvent} e
 */
function handleKeyboardShortcuts(e) {
    // 登入驗證視窗開啟時停用所有全域快捷鍵
    if (window.Auth && Auth.isOpen()) {
        return;
    }
    // 若焦點在輸入框中，不觸發快捷鍵（ESC 除外）
    const tag = document.activeElement ? document.activeElement.tagName : "";
    const isInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    switch (e.key) {
        case "Escape":
            // ESC：依 z-index 由高到低一次只關閉最上層（v0.7.13 / v0.7.28 修正：
            // 對話框 z-index 1700 在詳情頁 1500 之上，必須優先關閉對話框）
            if (DOM.reader.style.display !== "none") {
                e.preventDefault();
                if (document.activeElement === DOM.readerPageInput && state.readerMode === "double") {
                    DOM.readerPageInput.value = state.readerPageIndex + 1;
                    DOM.readerPageInput.blur();
                    exitReaderSpreadJumpEdit();
                } else if (window.ReaderToolbar && ReaderToolbar.isOpen()) {
                    ReaderToolbar.close();
                } else {
                    closeReader();
                }
                break;
            }
            if (DOM.coverUploadModal.style.display !== "none") {
                e.preventDefault();
                closeCoverUploadModal();
                break;
            }
            if (window.Scraper && Scraper.isOpen()) {
                e.preventDefault();
                Scraper.closeSingleModal();
                break;
            }
            if (window.FolderBrowser && FolderBrowser.isOpen()) {
                e.preventDefault();
                FolderBrowser.close();
                break;
            }
            if (window.Bookshelf && Bookshelf.isModalOpen()) {
                e.preventDefault();
                Bookshelf.closeTopModal();
                break;
            }
            if (DOM.renameModal.style.display !== "none") {
                e.preventDefault();
                closeRenameModal();
                break;
            }
            if (DOM.deleteModal.style.display !== "none") {
                e.preventDefault();
                closeDeleteModal();
                break;
            }
            if (window.AppReset && AppReset.isOpen()) {
                e.preventDefault();
                AppReset.close();
                break;
            }
            if (DOM.cacheClearModal.style.display !== "none") {
                e.preventDefault();
                closeCacheClearModal();
                break;
            }
            if (DOM.logsModal && DOM.logsModal.style.display !== "none") {
                e.preventDefault();
                closeLogsModal();
                break;
            }
            if (DOM.settingsModal.style.display !== "none") {
                e.preventDefault();
                closeSettingsModal();
                break;
            }
            if (DOM.lightbox.style.display !== "none") {
                e.preventDefault();
                closeLightbox();
                break;
            }
            if (DOM.preview.style.display !== "none") {
                e.preventDefault();
                if (window.Metadata && Metadata.isEditing()) {
                    Metadata.cancelEdit();
                } else {
                    closeMangaPreview();
                }
                break;
            }
            if (window.Bookshelf && Bookshelf.isMenuOpen()) {
                e.preventDefault();
                Bookshelf.closeMenu();
                break;
            }
            if (window.UiShell && UiShell.hasOpenMenu()) {
                e.preventDefault();
                UiShell.closeAllMenus();
                break;
            }
            if (window.FilterPanel && FilterPanel.isOpen()) {
                e.preventDefault();
                FilterPanel.close();
                FilterPanel.syncExternalState();
                break;
            }
            break;

        case "ArrowLeft":
            // ←：閱讀器（單頁→上一頁；雙頁→依 RTL/LTR 翻向左側方向；長條→上捲），否則切換分頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollBy({ top: -300, behavior: "smooth" });
                } else {
                    readerNavigateBySide("left");
                }
            } else if (!isInput && state.page > 1) {
                e.preventDefault();
                goToPage(state.page - 1);
            }
            break;

        case "ArrowRight":
            // →：閱讀器（單頁→下一頁；雙頁→依 RTL/LTR 翻向右側方向；長條→下捲），否則切換分頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollBy({ top: 300, behavior: "smooth" });
                } else {
                    readerNavigateBySide("right");
                }
            } else if (!isInput && state.page < state.totalPages) {
                e.preventDefault();
                goToPage(state.page + 1);
            }
            break;

        case "Home":
            // Home：閱讀器（單頁／雙頁→第一頁；長條→捲到頂），否則第一頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollTo({ top: 0, behavior: "smooth" });
                } else {
                    readerGoToEdge("first");
                }
            } else if (!isInput) {
                e.preventDefault();
                goToPage(1);
            }
            break;

        case "End":
            // End：閱讀器（單頁／雙頁→最後一頁；長條→捲到底），否則最後一頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollTo({ top: DOM.readerViewport.scrollHeight, behavior: "smooth" });
                } else {
                    readerGoToEdge("last");
                }
            } else if (!isInput) {
                e.preventDefault();
                goToPage(state.totalPages);
            }
            break;

        case "f":
        case "F":
            // Ctrl+F / Cmd+F：聚焦搜尋框
            if ((e.ctrlKey || e.metaKey) && !isInput) {
                e.preventDefault();
                DOM.searchInput.focus();
                DOM.searchInput.select();
            }
            break;

        case "r":
        case "R":
            // Ctrl+R：重新掃描（焦點不在輸入框時）
            if (e.ctrlKey && !isInput) {
                e.preventDefault();
                rescanFolder();
            }
            break;

        case "o":
        case "O":
            // Ctrl+Shift+O：更換漫畫目錄（目錄鎖定時略過）
            if (e.ctrlKey && e.shiftKey && !isInput && state.serverCapabilities.canChangeFolder) {
                e.preventDefault();
                selectAndScanFolder();
            }
            break;

        case "+":
        case "=":
            // + / =（含 Ctrl/Cmd 組合與小鍵盤）：閱讀器放大，同時阻止瀏覽器整頁縮放
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                stepReaderZoom(1);
            }
            break;

        case "-":
        case "_":
            // - / _（含 Ctrl/Cmd 組合與小鍵盤）：閱讀器縮小，同時阻止瀏覽器整頁縮放
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                stepReaderZoom(-1);
            }
            break;

        case "0":
            // 0（含 Ctrl/Cmd 組合與小鍵盤）：閱讀器重設縮放為 100%
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                setReaderZoom(1.0);
            }
            break;

        case "Alt":
            // 閱讀器開啟時阻止 Alt 鍵預設行為，避免 Windows 選單列搶走焦點
            if (DOM.reader.style.display !== "none") {
                e.preventDefault();
            }
            break;

        default:
            break;
    }
}

// ==================================================================
// 應用初始化 (App Initialization)
// ==================================================================

/**
 * 應用程式進入點
 * 1. 載入使用者設定
 * 2. 檢查後端狀態
 * 3. 綁定 UI 事件
 */
async function initApp() {
    console.log("📚 SC-Viewer 初始化中…");

    // 綁定所有事件監聽器
    bindEvents();

    // 初始化右鍵選單（v1.5.3）
    ContextMenu.init({
        onAddToShelf: function (mangaId) {
            var manga = findMangaById(mangaId);
            if (manga && window.Bookshelf) Bookshelf.openAssignModal(manga);
        },
        onRename: function (mangaId) {
            var manga = findMangaById(mangaId);
            if (manga) openRenameModal(manga);
        },
        onCoverChange: function (mangaId) {
            var manga = findMangaById(mangaId);
            if (manga) openCoverUploadModal(manga);
        },
        onDelete: function (mangaId) {
            var manga = findMangaById(mangaId);
            if (manga) handleDeleteManga(mangaId, manga.name);
        },
    });

    // 初始化網頁版目錄選擇器（無頭／Docker 模式）
    if (window.FolderBrowser) {
        FolderBrowser.init({
            apiCall: apiCall,
            tt: _tt,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            onFolderSelected: selectFolderByPath,
        });
    }

    // 初始化登入認證模組（僅在後端設定 SCVIEWER_AUTH_PASS 時顯示登入框）
    if (window.Auth) {
        let _i18nPreloadedForAuth = false;
        Auth.init({
            tt: _tt,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            onBeforePrompt: async function () {
                if (!_i18nPreloadedForAuth) {
                    _i18nPreloadedForAuth = true;
                    await I18n.load(state.lang);
                }
            },
            onAuthenticated: async function () {
                await loadSettings();
                await I18n.load(state.lang);
                syncReaderSettingsUI();
                if (window.UiShell) {
                    UiShell.syncSort(state.sort);
                    UiShell.syncTheme(state.theme);
                }
            },
            onLogout: function () {
                stopRestorePolling();
                if (window.ScanProgress) ScanProgress.stop();
                if (window.ScraperSettings) {
                    ScraperSettings.stopPolling();
                }
                if (window.Scraper && Scraper.isOpen()) {
                    Scraper.closeSingleModal();
                }
                if (window.UiShell) UiShell.closeAllMenus();
                if (window.Bookshelf) Bookshelf.resetUI();
                state.shelfId = "";
                if (window.ContextMenu) ContextMenu.hide(true);
                if (window.FolderBrowser && FolderBrowser.isOpen()) FolderBrowser.close();
                if (window.AppReset && AppReset.isOpen()) AppReset.close();
                if (DOM.reader && DOM.reader.style.display !== "none") closeReader();
                if (DOM.coverUploadModal && DOM.coverUploadModal.style.display !== "none") closeCoverUploadModal();
                if (DOM.renameModal && DOM.renameModal.style.display !== "none") closeRenameModal();
                if (DOM.deleteModal && DOM.deleteModal.style.display !== "none") closeDeleteModal();
                if (DOM.cacheClearModal && DOM.cacheClearModal.style.display !== "none") closeCacheClearModal();
                if (DOM.logsModal && DOM.logsModal.style.display !== "none") closeLogsModal();
                if (DOM.settingsModal && DOM.settingsModal.style.display !== "none") closeSettingsModal();
                if (DOM.lightbox && DOM.lightbox.style.display !== "none") closeLightbox();
                if (DOM.preview && DOM.preview.style.display !== "none") closeMangaPreview();
                if (window.FilterPanel) {
                    FilterPanel.setDefinitions([]);
                    FilterPanel.close();
                }
                state.mangaItems = [];
                state.total = 0;
                state.previewManga = null;
                state.lightboxManga = null;
                if (DOM.mangaGrid) {
                    DOM.mangaGrid.innerHTML = "";
                    DOM.mangaGrid.style.display = "none";
                }
                if (DOM.viewBar) DOM.viewBar.style.display = "none";
                if (DOM.appFooter) DOM.appFooter.style.display = "none";
                if (DOM.emptyState) DOM.emptyState.style.display = "none";
                showToast(_tt("auth.logged_out", null, "已登出"), "info");
            },
        });
        await Auth.checkAndEnsure();
    }

    // 載入設定（含主題、排序偏好、語言）
    await loadSettings();

    // 初始化語言（須在 loadSettings 之後，確保 state.lang 已設定）
    await I18n.load(state.lang);
    syncReaderSettingsUI();
    if (window.UiShell) {
        UiShell.syncSort(state.sort);
        UiShell.syncTheme(state.theme);
    }
    if (window.Bookshelf) {
        Bookshelf.refresh({ silent: true });
    }

    // 更新排序圖示
    if (state.order === "asc") {
        DOM.orderIcon.classList.add("rotated");
    } else {
        DOM.orderIcon.classList.remove("rotated");
    }

    console.log("✅ SC-Viewer 初始化完成");
}

// 當 DOM 完全載入後啟動應用
document.addEventListener("DOMContentLoaded", initApp);