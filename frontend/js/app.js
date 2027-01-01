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

/** 每頁顯示漫畫數量預設值與上下限 */
const DEFAULT_PER_PAGE = 28;
const PER_PAGE_MIN = 10;
const PER_PAGE_MAX = 100;
const PER_PAGE_PRESETS = [12, 20, 28, 40, 60, 100];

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
    btnRescanFull: document.getElementById("btn-rescan-full"),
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
    perPageInput: document.getElementById("per-page-input"),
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

let _loadMangaController = null;
let _loadMangaSeq = 0;

/**
 * 從後端載入漫畫清單（支援分頁、搜尋、排序、書籤過濾）
 * 使用 AbortController + 序號中止過期請求，確保快速切換篩選／搜尋／翻頁時永遠呈現最新結果。
 * @param {number} [page] - 目標頁碼（不指定則使用當前 state.page）
 */
async function loadManga(page) {
    if (_loadMangaController) {
        _loadMangaController.abort();
    }
    const controller = typeof AbortController === "function" ? new AbortController() : null;
    _loadMangaController = controller;
    const seq = ++_loadMangaSeq;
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
        const data = await apiCall(
            `/manga?${params.toString()}`,
            controller ? { signal: controller.signal } : {}
        );

        if (seq !== _loadMangaSeq || !data) return;

        // 背景恢復中 → 顯示提示並啟動輪詢（v1.5.4）
        if (data.status === "restoring") {
            Loading.showRestore();
            DOM.emptyState.style.display = "none";
            if (DOM.viewBar) DOM.viewBar.style.display = "none";
            DOM.mangaGrid.style.display = "none";
            DOM.appFooter.style.display = "none";
            startRestorePolling();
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
        if (error && (error.isAborted || error.authRequired)) return;
        if (seq !== _loadMangaSeq) return;
        console.error("[載入] 漫畫清單載入失敗：", error);
    } finally {
        if (seq === _loadMangaSeq) {
            _loadMangaController = null;
            state.loading = false;
            Loading.hideGrid();
        }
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
            } catch (err) {
                if (err && err.authRequired) {
                    stopRestorePolling();
                    return;
                }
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
function renderGrid(options = {}) {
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
            (!filtering && state.serverCapabilities.canChangeFolder) ? "inline-flex" : "none";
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

    // 捲動到頂部（僅換頁／篩選時重設，原地書籤切換保留捲動位置）
    if (!options || !options.preserveScroll) {
        const appMain = document.getElementById("app-main");
        if (appMain) appMain.scrollTop = 0;
    }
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
            // 「僅顯示書籤」模式下取消書籤時重新載入以即時移出；其餘原地重繪並保留捲動位置
            if (state.bookmarkFilter && !result.bookmarked) {
                await loadManga(state.page);
            } else {
                renderGrid({ preserveScroll: true });
            }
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
                if (window.Reader) Reader.open(manga, { mode: "page", pageIndex: i });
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

    // 同步每頁數量選單與自訂輸入框
    syncPerPageUI(state.perPage);

    // 同步閱讀器雙頁與翻頁動畫偏好設定控制項
    if (window.Reader) Reader.syncSettingsUI();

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

/** 將每頁顯示數量夾取至合法範圍 [PER_PAGE_MIN, PER_PAGE_MAX] */
function clampPerPage(value) {
    const parsed = parseInt(value, 10);
    if (Number.isNaN(parsed)) return null;
    return Math.max(PER_PAGE_MIN, Math.min(PER_PAGE_MAX, parsed));
}

/** 同步設定對話框中的「每頁顯示數量」下拉選單與自訂數字輸入框（J7） */
function syncPerPageUI(value) {
    const val = clampPerPage(value) ?? DEFAULT_PER_PAGE;
    if (DOM.perPageInput) {
        DOM.perPageInput.value = String(val);
    }
    if (DOM.perPageSelect) {
        DOM.perPageSelect.value = PER_PAGE_PRESETS.includes(val) ? String(val) : "custom";
    }
}

/**
 * 套用每頁顯示漫畫數量（夾取 10~100，同步 UI、持久化並重新載入漫畫清單）
 * @param {number|string} rawValue
 */
function applyPerPage(rawValue) {
    const clamped = clampPerPage(rawValue);
    if (clamped === null) {
        syncPerPageUI(state.perPage);
        return;
    }

    syncPerPageUI(clamped);
    if (clamped === state.perPage) return;

    state.perPage = clamped;
    state.page = 1;

    // 持久化到後端
    apiCall("/settings", {
        method: "PUT",
        body: JSON.stringify({ per_page: clamped }),
    }).catch(() => {});

    // 重新載入漫畫清單
    loadManga();
}

/**
 * 下拉選單變更每頁顯示漫畫數量
 * 選擇「自訂」時自動聚焦右側數字輸入框；選擇預設值時立即生效
 */
function updatePerPage() {
    if (!DOM.perPageSelect) return;

    if (DOM.perPageSelect.value === "custom") {
        if (DOM.perPageInput) {
            DOM.perPageInput.focus();
            DOM.perPageInput.select();
        }
        return;
    }

    applyPerPage(DOM.perPageSelect.value);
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
        } else {
            DOM.cacheClearStatus.textContent = _tt("toast.cache_clear_failed", null, "❌ 清除快取失敗");
            DOM.cacheClearStatus.className = "cover-upload-status error";
        }
    } catch {
        DOM.cacheClearStatus.textContent = _tt("toast.cache_clear_failed", null, "❌ 清除快取失敗");
        DOM.cacheClearStatus.className = "cover-upload-status error";
    } finally {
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

    state.perPage = clampPerPage(defaults.per_page) ?? DEFAULT_PER_PAGE;
    syncPerPageUI(state.perPage);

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

    if (window.Reader) {
        Reader.resetSettings(defaults);
    }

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

    // 重設對話框狀態（全程使用 textContent + CSS white-space: pre-line，防範檔名 XSS）
    DOM.coverUploadTitle.textContent = isReplace
        ? _tt("modal.cover_change_title", {name: manga.name}, "更換封面：\n「" + manga.name + "」")
        : _tt("modal.cover_add_title", {name: manga.name}, "新增封面：\n「" + manga.name + "」");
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
    DOM.coverPreviewImage.removeAttribute("src");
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
        } else {
            DOM.deleteStatus.textContent = _tt("toast.delete_failed", {msg: "未知錯誤"}, "❌ 刪除失敗：未知錯誤");
            DOM.deleteStatus.className = "cover-upload-status error";
        }
    } catch (err) {
        DOM.deleteStatus.textContent = _tt("toast.delete_failed", {msg: (err.message || "未知錯誤")}, "❌ 刪除失敗：" + (err.message || "未知錯誤"));
        DOM.deleteStatus.className = "cover-upload-status error";
    } finally {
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
// 漫畫閱讀器 (Manga Reader) — 已拆分至獨立模組
// （reader.js / reader-prefs.js / reader-pages.js / reader-scroll.js /
//   reader-interaction.js / reader-controls.js，透過 window.Reader 協調）
// ==================================================================

// ==================================================================
// 操作：重新掃描 (Rescan)
// ==================================================================

/**
 * 重新掃描目前漫畫目錄（非同步背景任務 + 輪詢進度，防反向代理逾時）
 * @param {"incremental"|"full"} [mode="incremental"] - 預設快速增量掃描；"full" 為強制完整重掃
 */
async function rescanFolder(mode = "incremental") {
    const scanMode = mode === "full" ? "full" : "incremental";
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
    DOM.loadingIndicator.style.display = "flex";
    if (DOM.viewBar) DOM.viewBar.style.display = "none";
    DOM.mangaGrid.style.display = "none";
    DOM.emptyState.style.display = "none";
    DOM.appFooter.style.display = "none";

    const finalizeRescan = async (status) => {
        DOM.loadingIndicator.style.display = "none";
        if (status && status.last_scan_error) {
            restorePreviousView();
            showToast(
                _tt("toast.rescan_failed", { error: status.last_scan_error }, "❌ 掃描失敗：" + status.last_scan_error),
                "error"
            );
            return;
        }
        state.page = 1;
        state.total = (status && typeof status.manga_count === "number") ? status.manga_count : state.total;
        state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
        await loadManga(1);
        showToast(
            _tt("toast.rescan_complete", { count: state.total }, "🔄 掃描完成，共 " + state.total + " 部漫畫"),
            "success"
        );
        if (window.Tags) window.Tags.refreshAfterFolderScan();
        if (window.Bookshelf) await Bookshelf.refresh();
    };

    try {
        const data = await apiCall(`/rescan?mode=${encodeURIComponent(scanMode)}`, {
            method: "POST",
        });
        if (!data) {
            DOM.loadingIndicator.style.display = "none";
            restorePreviousView();
            return;
        }

        // 後端回傳 202 Accepted：交由 ScanProgress 輪詢直到 scan_state 回到 idle
        if (window.ScanProgress) {
            ScanProgress.start("loading-indicator", {
                stopOnIdle: true,
                pollIntervalMs: RESTORE_POLL_INTERVAL_MS,
                onIdle: (status) => {
                    finalizeRescan(status).catch(() => {
                        DOM.loadingIndicator.style.display = "none";
                        restorePreviousView();
                    });
                },
            });
            return;
        }

        // 降級路徑（ScanProgress 未載入時）：輪詢 /api/status 直到完成
        while (true) {
            await new Promise((r) => setTimeout(r, RESTORE_POLL_INTERVAL_MS));
            const status = await apiCall("/status");
            if (!status || status.scan_state === "idle") {
                await finalizeRescan(status);
                return;
            }
        }
    } catch {
        // apiCall 已顯示錯誤提示，還原先前畫面避免整頁變空白
        DOM.loadingIndicator.style.display = "none";
        if (window.ScanProgress) {
            ScanProgress.stop();
        }
        restorePreviousView();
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

        // 套用主題（初始化載入階段不重複發送 PUT /api/settings）
        if (settings.theme) {
            applyTheme(settings.theme, false);
        }

        // 套用每頁顯示數量（自動夾取至 10~100 並同步預設／自訂控制項）
        if (settings.per_page !== undefined && settings.per_page !== null) {
            const loadedPerPage = clampPerPage(settings.per_page);
            if (loadedPerPage !== null) {
                state.perPage = loadedPerPage;
            }
        }
        syncPerPageUI(state.perPage);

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

        // 同步閱讀器雙頁、畫質與翻頁動畫偏好（由 reader-prefs.js 集中管理）
        if (window.Reader) {
            Reader.applySettings(settings);
        }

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

            // 背景恢復中或新分頁遇空庫掃描進行中 → 接軌進度輪詢
            if (
                status
                && (
                    status.scan_state === "restoring"
                    || (status.scan_state === "scanning" && status.manga_count === 0)
                )
            ) {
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
                    console.log("[啟動] 後端未就緒，嘗試觸發背景增量掃描...");
                    Loading.showRestore();
                    try {
                        const rescanData = await apiCall("/rescan?mode=incremental", {
                            method: "POST",
                        });
                        if (rescanData && rescanData.accepted) {
                            startRestorePolling();
                            return;
                        }
                    } catch (rescanErr) {
                        console.warn("[啟動] 自動重新掃描失敗：", rescanErr);
                    }
                    Loading.hideRestore();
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

            // 書庫已就緒但目前為空（0 部漫畫且 idle）→ 直接顯示空狀態，避免空轉 30 次請求
            if (status && status.ready && status.manga_count === 0 && status.scan_state === "idle") {
                Loading.hideRestore();
                if (window.ScanProgress) ScanProgress.stop();
                state.total = 0;
                state.totalPages = 1;
                state.mangaItems = [];
                if (window.Bookshelf) await Bookshelf.refresh({ silent: true });
                renderGrid();
                updateHeaderCount();
                return;
            }

            if (attempt < maxRetries) {
                await new Promise((r) => setTimeout(r, 800));
            }
        } catch (err) {
            if (err && err.authRequired) {
                return;
            }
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
    DOM.btnRescan.addEventListener("click", () => rescanFolder("incremental"));
    if (DOM.btnRescanFull) {
        DOM.btnRescanFull.addEventListener("click", () => rescanFolder("full"));
    }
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
            closeReader: (options) => { if (window.Reader) Reader.close(options); },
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

    // --- 漫畫閱讀器（獨立模組 reader.js 協調各閱讀器子模組）---
    if (window.Reader) {
        Reader.init({
            apiBase: API_BASE,
            apiCall: apiCall,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            showToast: showToast,
            tt: _tt,
            openMangaPreview: openMangaPreview,
        });
    }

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
        setTimeout(() => { if (window.Reader) Reader.open(manga, { mode: "page", pageIndex: 0 }); }, MODAL_SWITCH_DELAY_MS);
    });
    if (DOM.previewReadDouble) {
        DOM.previewReadDouble.addEventListener("click", () => {
            if (!state.previewManga) return;
            const manga = state.previewManga;
            closeMangaPreview();
            setTimeout(() => { if (window.Reader) Reader.open(manga, { mode: "double", pageIndex: 0 }); }, MODAL_SWITCH_DELAY_MS);
        });
    }
    DOM.previewReadScroll.addEventListener("click", () => {
        if (!state.previewManga) return;
        const manga = state.previewManga;
        closeMangaPreview();
        setTimeout(() => { if (window.Reader) Reader.open(manga, { mode: "scroll", pageIndex: 0 }); }, MODAL_SWITCH_DELAY_MS);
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

    // 每頁數量選單與自訂數字輸入框（10 ~ 100）
    if (DOM.perPageSelect) {
        DOM.perPageSelect.addEventListener("change", updatePerPage);
    }
    if (DOM.perPageInput) {
        DOM.perPageInput.addEventListener("keydown", (e) => {
            if (e.key === "Enter") {
                e.preventDefault();
                applyPerPage(DOM.perPageInput.value);
                DOM.perPageInput.blur();
            }
        });
        DOM.perPageInput.addEventListener("change", () => {
            applyPerPage(DOM.perPageInput.value);
        });
        DOM.perPageInput.addEventListener("blur", () => {
            applyPerPage(DOM.perPageInput.value);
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
            if (window.Reader) Reader.refreshLocale();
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
        if (window.Reader && Reader.handleContextMenu(e)) {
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
        const readerPayload = window.Reader ? Reader.getSettingsPayload() : {};
        apiCall("/settings", {
            method: "PUT",
            keepalive: true,
            body: JSON.stringify(Object.assign({
                last_page: state.page,
                theme: state.theme,
                sort: state.sort,
                order: state.order,
                per_page: state.perPage,
                lang: state.lang,
            }, readerPayload)),
        }).catch(() => {});
    });
}

/** 判斷目前是否有任何模態框／詳情頁／燈箱開啟（用於隔離背景頁快捷鍵） */
function _hasAnyModalOpen() {
    return Boolean(
        (DOM.coverUploadModal && DOM.coverUploadModal.style.display !== "none")
        || (window.Scraper && Scraper.isOpen())
        || (window.FolderBrowser && FolderBrowser.isOpen())
        || (window.Bookshelf && Bookshelf.isModalOpen())
        || (DOM.renameModal && DOM.renameModal.style.display !== "none")
        || (DOM.deleteModal && DOM.deleteModal.style.display !== "none")
        || (window.AppReset && AppReset.isOpen())
        || (DOM.cacheClearModal && DOM.cacheClearModal.style.display !== "none")
        || (DOM.logsModal && DOM.logsModal.style.display !== "none")
        || (DOM.settingsModal && DOM.settingsModal.style.display !== "none")
        || (DOM.lightbox && DOM.lightbox.style.display !== "none")
        || (DOM.preview && DOM.preview.style.display !== "none")
    );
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

    // 閱讀器開啟時優先由閱讀器模組處理 ESC／方向鍵／Home／End／縮放／Alt
    if (window.Reader && Reader.handleKeydown(e, isInput)) {
        return;
    }

    // 任意模態框開啟時僅放行 Escape，避免背景封面牆誤翻頁或觸發重掃
    if (e.key !== "Escape" && _hasAnyModalOpen()) {
        return;
    }

    switch (e.key) {
        case "Escape":
            // ESC：依 z-index 由高到低一次只關閉最上層（v0.7.13 / v0.7.28 修正：
            // 對話框 z-index 1700 在詳情頁 1500 之上，必須優先關閉對話框）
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
            // ←：切換至上一頁（焦點在輸入框時保留原生游標移動）
            if (!isInput && state.page > 1) {
                e.preventDefault();
                goToPage(state.page - 1);
            }
            break;

        case "ArrowRight":
            // →：切換至下一頁（焦點在輸入框時保留原生游標移動）
            if (!isInput && state.page < state.totalPages) {
                e.preventDefault();
                goToPage(state.page + 1);
            }
            break;

        case "Home":
            // Home：跳至第一頁
            if (!isInput) {
                e.preventDefault();
                goToPage(1);
            }
            break;

        case "End":
            // End：跳至最後一頁
            if (!isInput) {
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
        const _teardownSensitiveUiForAuth = function () {
            if (_loadMangaController) {
                _loadMangaController.abort();
                _loadMangaController = null;
            }
            stopRestorePolling();
            if (window.ScanProgress) ScanProgress.stop();
            if (window.ScraperSettings) ScraperSettings.stopPolling();
            if (window.Logs && typeof Logs.stopAutoRefresh === "function") Logs.stopAutoRefresh();
            if (window.Scraper && Scraper.isOpen()) Scraper.closeSingleModal();
            if (window.UiShell) UiShell.closeAllMenus();
            if (window.Bookshelf) Bookshelf.resetUI();
            state.shelfId = "";
            if (window.ContextMenu) ContextMenu.hide(true);
            if (window.FolderBrowser && FolderBrowser.isOpen()) FolderBrowser.close();
            if (window.AppReset && AppReset.isOpen()) AppReset.close();
            if (window.Reader && Reader.isOpen()) Reader.close({ skipReturnPreview: true });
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
                if (DOM.gridLoadingOverlay) DOM.mangaGrid.appendChild(DOM.gridLoadingOverlay);
                DOM.mangaGrid.style.display = "none";
            }
            if (DOM.viewBar) DOM.viewBar.style.display = "none";
            if (DOM.appFooter) DOM.appFooter.style.display = "none";
            if (DOM.emptyState) DOM.emptyState.style.display = "none";
        };
        Auth.init({
            tt: _tt,
            openOverlay: openOverlay,
            closeOverlay: closeOverlay,
            onBeforePrompt: async function () {
                _teardownSensitiveUiForAuth();
                if (!_i18nPreloadedForAuth) {
                    _i18nPreloadedForAuth = true;
                    await I18n.load(state.lang);
                }
            },
            onAuthenticated: async function () {
                await loadSettings();
                await I18n.load(state.lang);
                if (window.Reader) Reader.syncSettingsUI();
                if (window.UiShell) {
                    UiShell.syncSort(state.sort);
                    UiShell.syncTheme(state.theme);
                }
            },
            onLogout: function () {
                _teardownSensitiveUiForAuth();
                showToast(_tt("auth.logged_out", null, "已登出"), "info");
            },
        });
        await Auth.checkAndEnsure();
    }

    // 載入設定（含主題、排序偏好、語言）
    await loadSettings();

    // 初始化語言（須在 loadSettings 之後，確保 state.lang 已設定）
    await I18n.load(state.lang);
    if (window.Reader) Reader.syncSettingsUI();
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