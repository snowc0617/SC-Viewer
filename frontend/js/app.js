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
    /** 當前主題名稱 */
    theme: "dark",
    /** 當前語言代碼 */
    lang: "zh-TW",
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
    readerMode: "page",       // 閱讀模式："page" = 翻頁式，"scroll" = 長條式
    readerZoom: 1.0,          // 目前縮放倍率（1.0 = 適合螢幕）
    readerPanX: 0,            // 水平平移偏移（px）
    readerPanY: 0,            // 垂直平移偏移（px）
    readerDragging: false,    // 是否正在拖曳平移中
    readerDragStartX: 0,      // 拖曳起始 X（螢幕座標）
    readerDragStartY: 0,      // 拖曳起始 Y（螢幕座標）
    readerPanStartX: 0,       // 拖曳開始時的平移 X
    readerPanStartY: 0,       // 拖曳開始時的平移 Y
};

// 背景恢復輪詢計時器（v1.5.4）
let _restorePollTimer = null;
const RESTORE_POLL_INTERVAL_MS = 1500;

// 長條模式捲到底部的容差（px，v0.6.1 下一話推薦橫幅觸發用）
const SCROLL_END_TOLERANCE_PX = 30;

// 長條模式延遲載入 Observer（J3：重建前必須 disconnect，關閉閱讀器時一併釋放）
let stripObserver = null;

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
    btnChangeFolder: document.getElementById("btn-change-folder"),
    btnSettings: document.getElementById("btn-settings"),
    themeSelect: document.getElementById("theme-select"),

    // 主要內容
    emptyState: document.getElementById("empty-state"),
    btnSelectFolderEmpty: document.getElementById("btn-select-folder-empty"),
    mangaGrid: document.getElementById("manga-grid"),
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

    // 燈箱
    lightbox: document.getElementById("lightbox"),
    lightboxBackdrop: document.getElementById("lightbox-backdrop"),
    lightboxClose: document.getElementById("lightbox-close"),
    lightboxImage: document.getElementById("lightbox-image"),
    lightboxTitle: document.getElementById("lightbox-title"),
    lightboxDetails: document.getElementById("lightbox-details"),
    lightboxRead: document.getElementById("lightbox-read"),
    lightboxOpenFolder: document.getElementById("lightbox-open-folder"),
    lightboxBookmark: document.getElementById("lightbox-bookmark"),
    lightboxChangeCover: document.getElementById("lightbox-change-cover"),
    lightboxRename: document.getElementById("lightbox-rename"),
    lightboxDelete: document.getElementById("lightbox-delete"),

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
    readerPageInput: document.getElementById("reader-page-input"),
    readerPageTotal: document.getElementById("reader-page-total"),
    readerZoomBadge: document.getElementById("reader-zoom-badge"),
    readerModeToggle: document.getElementById("reader-mode-toggle"),
    readerStrip: document.getElementById("reader-strip"),
    readerPageNav: document.getElementById("reader-page-nav"),
    readerScrollIndicator: document.getElementById("reader-scroll-indicator"),

    // 漫畫預覽頁
    preview: document.getElementById("manga-preview"),
    previewBackdrop: document.getElementById("preview-backdrop"),
    previewClose: document.getElementById("preview-close"),
    previewCover: document.getElementById("preview-cover"),
    previewTitle: document.getElementById("preview-title"),
    previewDetails: document.getElementById("preview-details"),
    previewReadPage: document.getElementById("preview-read-page"),
    previewReadScroll: document.getElementById("preview-read-scroll"),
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
// API 通訊層 (API Communication Layer)
// ==================================================================

/**
 * 統一的 API 請求函式
 * 封裝 fetch 與錯誤處理，所有前端 API 呼叫均透過此函式
 * @param {string} endpoint - API 端點（不含 /api/ 前綴）
 * @param {object} [options] - fetch 選項
 * @returns {Promise<any>} API 回應的 JSON 資料
 */
async function apiCall(endpoint, options = {}) {
    const url = `${API_BASE}${endpoint}`;
    try {
        const fetchOptions = { ...options };
        if (!fetchOptions.headers) {
            fetchOptions.headers = {};
        }
        // 只有攜帶 JSON body 時才設定 Content-Type，
        // 避免無 body 的 POST/PUT 觸發不必要的 CORS preflight
        if (fetchOptions.body && !fetchOptions.headers["Content-Type"]) {
            fetchOptions.headers["Content-Type"] = "application/json";
        }
        const response = await fetch(url, fetchOptions);

        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(errorData.detail || `HTTP ${response.status}: ${response.statusText}`);
        }

        // 若為 204 No Content 或內容為空，回傳 null
        const contentType = response.headers.get("content-type");
        if (!contentType || !contentType.includes("application/json")) {
            return null;
        }
        return await response.json();
    } catch (error) {
        // 網路錯誤（後端未啟動等）
        if (error.name === "TypeError" && error.message.includes("fetch")) {
            showToast(_tt("toast.api_error", null, "❌ 無法連線到後端伺服器，請確認應用程式已正確啟動"), "error");
        } else {
            console.error("[API] 請求失敗：", error);
            showToast(`❌ ${error.message}`, "error");
        }
        throw error;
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

    // 標籤過濾（v1.5）
    if (state.tagFilter.length > 0) {
        params.set("tag_ids", state.tagFilter.join(","));
    }

    try {
        const data = await apiCall(`/manga?${params.toString()}`);

        if (!data) return;

        // 背景恢復中 → 顯示提示並啟動輪詢（v1.5.4）
        if (data.status === "restoring") {
            Loading.showRestore();
            DOM.emptyState.style.display = "none";
            DOM.mangaGrid.style.display = "none";
            DOM.appFooter.style.display = "none";
            startRestorePolling();
            state.loading = false;
            return;
        }

        // 更新狀態
        state.mangaItems = data.items || [];
        state.total = data.total || 0;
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
 * 啟動背景恢復輪詢：定時檢查伺服器掃描狀態，完成後自動載入漫畫清單（v1.5.4）
 */
function startRestorePolling() {
    stopRestorePolling();
    _restorePollTimer = setInterval(async () => {
        try {
            const status = await apiCall("/status");
            if (status && status.scan_state === "idle") {
                stopRestorePolling();
                Loading.hideRestore();
                await loadManga(1);
            }
        } catch {
            // 輪詢失敗不中斷，下個間隔重試
        }
    }, RESTORE_POLL_INTERVAL_MS);
}

/**
 * 釋放背景恢復輪詢計時器（v1.5.4）
 */
function stopRestorePolling() {
    if (_restorePollTimer) {
        clearInterval(_restorePollTimer);
        _restorePollTimer = null;
    }
}

// ==================================================================
// 封面網格渲染 (Grid Rendering)
// ==================================================================

/**
 * 渲染漫畫封面網格
 * 使用 DocumentFragment 批次插入 DOM，避免多次回流 (reflow)
 */
function renderGrid() {
    const grid = DOM.mangaGrid;
    const fragment = document.createDocumentFragment();

    if (state.mangaItems.length === 0) {
        // 無漫畫時的提示
        DOM.mangaGrid.style.display = "none";
        DOM.emptyState.style.display = "flex";
        DOM.emptyState.querySelector("h2").textContent =
            state.searchQuery ? _tt("grid.no_match", null, "找不到符合的漫畫") : _tt("grid.no_manga", null, "沒有漫畫");
        DOM.emptyState.querySelector("p").textContent =
            state.searchQuery
                ? _tt("grid.no_name_match", {q: state.searchQuery}, "沒有名稱包含「" + state.searchQuery + "」的漫畫，請嘗試其他關鍵字")
                : _tt("grid.select_folder_hint", null, "請選擇包含漫畫子資料夾的目錄");
        DOM.btnSelectFolderEmpty.style.display =
            state.searchQuery ? "none" : "inline-block";
        DOM.appFooter.style.display = "none";
        return;
    }

    // 隱藏空狀態，顯示網格
    DOM.emptyState.style.display = "none";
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
        img.setAttribute("data-src", `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}`);
        img.alt = manga.name;
        img.loading = "lazy";

        img.onload = () => { img.classList.add("loaded"); };
        img.onerror = () => {
            // 載入失敗時換成問號圖標
            imgPlaceholder.src = "/icon/circle-question-mark.svg";
        };

        // 書籤指示器
        const bookmarkIndicator = document.createElement("span");
        bookmarkIndicator.className = "card-bookmark-indicator";
        bookmarkIndicator.innerHTML = '<img src="/icon/star.svg" class="icon-svg" alt="">';

        coverWrapper.appendChild(img);
        coverWrapper.appendChild(placeholder);
        coverWrapper.appendChild(bookmarkIndicator);
    } else {
        // --- 無封面：顯示新增封面提示 ---
        const noCoverPlaceholder = document.createElement("div");
        noCoverPlaceholder.className = "card-placeholder no-cover-placeholder";
        noCoverPlaceholder.innerHTML =
            '<span class="no-cover-icon"><img src="/icon/file-question-mark.svg" style="width:2.5rem;height:2.5rem;opacity:0.6" alt=""></span>' +
            '<span class="no-cover-text">' + _tt("card.click_add_cover", null, "點擊新增封面") + '</span>';
        // 顯示為可見（不加 hidden 類別）
        noCoverPlaceholder.style.opacity = "1";

        // 書籤指示器（無封面漫畫也可以加書籤）
        const bookmarkIndicator = document.createElement("span");
        bookmarkIndicator.className = "card-bookmark-indicator";
        bookmarkIndicator.innerHTML = '<img src="/icon/star.svg" class="icon-svg" alt="">';

        // 自訂封面標籤
        const noCoverBadge = document.createElement("span");
        noCoverBadge.className = "card-no-cover-badge";
        noCoverBadge.textContent = _tt("card.no_cover", null, "無封面");

        coverWrapper.appendChild(noCoverPlaceholder);
        coverWrapper.appendChild(bookmarkIndicator);
        coverWrapper.appendChild(noCoverBadge);
    }

    // 卡片資訊區
    const cardInfo = document.createElement("div");
    cardInfo.className = "card-info";

    const title = document.createElement("div");
    title.className = "card-title";
    title.textContent = manga.name;
    title.title = manga.name;

    const meta = document.createElement("div");
    meta.className = "card-meta";

    const fileCount = document.createElement("span");
    fileCount.className = "card-file-count";

    // 壓縮檔顯示 📦 圖示，PDF 顯示 📄，資料夾顯示 🖼
    if (manga.type === "archive") {
        fileCount.innerHTML = '<img src="/icon/package.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);
        // 壓縮檔徽章
        const archiveBadge = document.createElement("span");
        archiveBadge.className = "card-archive-badge";
        archiveBadge.textContent = manga.relative_path
            ? manga.relative_path.split(".").pop().toUpperCase()
            : "ARCHIVE";
        meta.appendChild(archiveBadge);
    } else if (manga.type === "pdf") {
        fileCount.innerHTML = '<img src="/icon/file-text.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);
        // PDF 徽章
        const pdfBadge = document.createElement("span");
        pdfBadge.className = "card-archive-badge";
        pdfBadge.textContent = _tt("card.pdf", null, "PDF");
        meta.appendChild(pdfBadge);
    } else {
        fileCount.innerHTML = '<img src="/icon/image.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);
    }

    meta.appendChild(fileCount);
    cardInfo.appendChild(title);
    cardInfo.appendChild(meta);

    card.appendChild(coverWrapper);
    card.appendChild(cardInfo);

    // 點擊事件：有封面→燈箱預覽，無封面→封面新增對話框
    card.addEventListener("click", () => {
        if (manga.has_cover) {
            openLightbox(manga);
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
    if (Number.isNaN(val) || val < 1) {
        DOM.pageCurrent.value = state.page;
        return;
    }
    goToPage(val);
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
        await loadManga();
    }, SEARCH_DEBOUNCE_MS);
}

/** 清除搜尋內容 */
function clearSearch() {
    DOM.searchInput.value = "";
    DOM.searchClear.classList.remove("visible");
    state.searchQuery = "";
    state.page = 1;
    // 若之前有未觸發的搜尋計時器則清除
    if (state.searchTimer) {
        clearTimeout(state.searchTimer);
    }
    loadManga();
}

// ==================================================================
// 書籤過濾 (Bookmark Filter)
// ==================================================================

/** 切換書籤過濾模式 */
async function toggleBookmarkFilter() {
    state.bookmarkFilter = !state.bookmarkFilter;
    state.page = 1;

    // 更新按鈕樣式
    if (state.bookmarkFilter) {
        DOM.btnBookmarkFilter.classList.add("active");
        DOM.bookmarkFilterIcon.classList.remove("icon-star-inactive");
    } else {
        DOM.btnBookmarkFilter.classList.remove("active");
        DOM.bookmarkFilterIcon.classList.add("icon-star-inactive");
    }

    await loadManga();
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
            // 若在燈箱中，同步更新燈箱按鈕
            if (state.lightboxManga && state.lightboxManga.id === mangaId) {
                state.lightboxManga.bookmarked = result.bookmarked;
                updateLightboxBookmarkButton();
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
// 燈箱 (Lightbox) — 封面預覽
// ==================================================================

/**
 * 開啟燈箱，顯示漫畫封面大圖與詳細資訊
 * @param {object} manga - 漫畫中繼資料
 */
function openLightbox(manga) {
    state.lightboxManga = manga;

    // 顯示載入覆蓋層，等待圖片載入
    Loading.showLightbox();

    DOM.lightboxImage.src = `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}`;
    DOM.lightboxImage.onload = function () { Loading.hideLightbox(); };
    DOM.lightboxImage.onerror = function () { Loading.hideLightbox(); };
    DOM.lightboxTitle.textContent = manga.name;

    // 根據類型顯示不同圖示與資訊
    const isArchive = manga.type === "archive";
    const isPdf = manga.type === "pdf";
    var typeIconHtml = isArchive
        ? '<img src="/icon/package.svg" class="icon-svg-sm" alt="">'
        : isPdf
            ? '<img src="/icon/file-text.svg" class="icon-svg-sm" alt="">'
            : '<img src="/icon/folder.svg" class="icon-svg-sm" alt="">';
    const typeLabel = (manga.relative_path || manga.name);
    DOM.lightboxDetails.innerHTML = typeIconHtml + " " + typeLabel + _tt("label.separator", null, " ｜ ") + '<img src="/icon/image.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);

    // 更新「開啟」按鈕文字
    DOM.lightboxOpenFolder.innerHTML = isArchive
        ? '<img src="/icon/package.svg" class="icon-svg" alt=""> ' + _tt("lightbox.open_archive", null, "開啟壓縮檔")
        : isPdf
            ? '<img src="/icon/file-text.svg" class="icon-svg" alt=""> ' + _tt("lightbox.open_pdf", null, "開啟 PDF")
            : '<img src="/icon/folder.svg" class="icon-svg" alt=""> ' + _tt("lightbox.open_folder", null, "開啟資料夾");

    updateLightboxBookmarkButton();

    // 下一話推薦（v0.6.1）
    if (window.NextEpisode) {
        NextEpisode.check(manga);
    }

    DOM.lightbox.style.display = "flex";
    document.body.style.overflow = "hidden"; // 防止背景捲動
}

/** 關閉燈箱 */
function closeLightbox() {
    DOM.lightbox.style.display = "none";
    DOM.lightboxImage.src = ""; // 釋放圖片資源
    Loading.hideLightbox();
    state.lightboxManga = null;
    document.body.style.overflow = "";
}

/** 更新燈箱中的書籤按鈕文字 */
function updateLightboxBookmarkButton() {
    if (!state.lightboxManga) return;
    const isBookmarked = state.lightboxManga.bookmarked;
    DOM.lightboxBookmark.innerHTML = isBookmarked
        ? '<img src="/icon/star.svg" class="icon-svg" alt=""> ' + _tt("lightbox.unbookmark", null, "取消書籤")
        : '<img src="/icon/star.svg" class="icon-svg icon-star-inactive" alt=""> ' + _tt("lightbox.bookmark", null, "加入書籤");
}

// ==================================================================
// 漫畫預覽頁 (Manga Preview) — 封面、資訊與頁面縮圖總覽
// ==================================================================

/**
 * 開啟漫畫預覽頁
 * 顯示封面、資訊與頁面縮圖網格，供使用者選擇閱讀模式或跳轉指定頁面
 * @param {object} manga - 漫畫資料
 */
async function openMangaPreview(manga) {
    // 儲存漫畫資料
    state.previewManga = manga;
    state.previewThumbPage = 0;

    // 設定封面與資訊
    DOM.previewCover.src = `${API_BASE}/thumbnail/${encodeURIComponent(manga.id)}`;
    DOM.previewTitle.textContent = manga.name;

    const isArchive = manga.type === "archive";
    const isPdf = manga.type === "pdf";
    var typeIconHtml = isArchive
        ? '<img src="/icon/package.svg" class="icon-svg-sm" alt="">'
        : isPdf
            ? '<img src="/icon/file-text.svg" class="icon-svg-sm" alt="">'
            : '<img src="/icon/folder.svg" class="icon-svg-sm" alt="">';
    const typeLabel = isArchive
        ? (manga.relative_path || manga.name) + _tt("label.archive", null, "（壓縮檔）")
        : isPdf
            ? (manga.relative_path || manga.name) + _tt("label.pdf", null, "（PDF）")
            : (manga.relative_path || manga.name);
    DOM.previewDetails.innerHTML = typeIconHtml + " " + typeLabel + _tt("label.separator", null, " ｜ ") + '<img src="/icon/image.svg" class="icon-svg-sm" alt=""> ' + (manga.file_count || 0);

    // 顯示預覽頁（先顯示資訊區，縮圖區顯示 loading）
    DOM.preview.style.display = "flex";
    document.body.style.overflow = "hidden";
    Loading.showPreview();

    // 載入頁面列表
    try {
        const pagesData = await apiCall(`/manga/${encodeURIComponent(manga.id)}/pages`);
        state.previewPages = pagesData ? pagesData.pages : [];
    } catch {
        state.previewPages = [];
    }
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

/** 關閉漫畫預覽頁 */
function closeMangaPreview() {
    DOM.preview.style.display = "none";
    DOM.previewCover.src = "";
    state.previewManga = null;
    state.previewPages = [];
    state.previewThumbPage = 0;
    window._previewMangaId = null;
    if (DOM.previewTagsList) DOM.previewTagsList.innerHTML = "";
    document.body.style.overflow = "";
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
            }, 150);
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
// 設定對話框 (Settings Modal)
// ==================================================================

/**
 * 開啟設定對話框
 * 載入標籤管理面板、快取統計資訊並顯示設定介面
 */
function openSettingsModal() {
    DOM.settingsModal.style.display = "flex";
    document.body.style.overflow = "hidden";

    // 同步每頁數量下拉選單（直接取 DOM 元素，避免任何參考問題）
    const perPageEl = document.getElementById("per-page-select");
    if (perPageEl) {
        perPageEl.value = String(state.perPage);
    }

    // 載入快取統計
    loadCacheStats();

    // 初始化標籤管理面板（v1.5）
    if (window.Tags) {
        window.Tags.initSettingsPanel();
    }
}

/** 關閉設定對話框 */
function closeSettingsModal() {
    DOM.settingsModal.style.display = "none";
    document.body.style.overflow = "";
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
    const statsEl = document.getElementById("cache-stats-text");
    if (!statsEl) return;

    try {
        const response = await fetch(`${API_BASE}/cache/stats`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const stats = await response.json();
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
    document.body.style.overflow = "hidden";
}

function closeCacheClearModal() {
    DOM.cacheClearModal.style.display = "none";
    document.body.style.overflow = "";
}

async function handleCacheClearConfirm() {
    DOM.cacheClearConfirmBtn.disabled = true;
    DOM.cacheClearStatus.style.display = "block";
    DOM.cacheClearStatus.textContent = _tt("modal.clearing", null, "⏳ 正在清除…");
    DOM.cacheClearStatus.className = "cover-upload-status loading";

    try {
        const result = await apiCall("/cache/clear", { method: "POST" });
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
    document.querySelector(".modal-description").textContent = isReplace
        ? _tt("modal.cover_change_desc", null, "選擇一張新圖片來取代目前的封面。")
        : _tt("modal.cover_add_desc", null, "此漫畫資料夾內尚無封面圖片。請選擇一張圖片作為封面。");
    document.querySelector(".modal-icon").innerHTML = isReplace
        ? '<img src="/icon/refresh-cw.svg" class="icon-hero" alt="">'
        : '<img src="/icon/image.svg" class="icon-hero" alt="">';

    DOM.coverFileInput.value = "";
    DOM.coverPreviewArea.style.display = "none";
    DOM.coverPreviewImage.src = "";
    DOM.coverUploadSelectBtn.style.display = "inline-block";
    DOM.coverUploadConfirmBtn.style.display = "none";
    DOM.coverUploadStatus.style.display = "none";
    DOM.coverUploadStatus.textContent = "";
    DOM.coverUploadStatus.className = "cover-upload-status";

    // 顯示對話框
    DOM.coverUploadModal.style.display = "flex";
    document.body.style.overflow = "hidden";
}

/** 關閉封面新增對話框 */
function closeCoverUploadModal() {
    DOM.coverUploadModal.style.display = "none";
    state.coverUploadManga = null;
    state.coverUploadFile = null;
    state.coverUploadPath = null;
    document.body.style.overflow = "";
}

/**
 * 觸發檔案選擇對話框
 * 無封面漫畫 → 原生對話框（初始目錄為該漫畫的資料夾），選取後直接套用；
 * 更換封面 → 原生對話框（初始目錄為該漫畫的資料夾）+ 預覽 → 確認套用
 */
async function triggerFileSelect() {
    const manga = state.coverUploadManga;
    if (!manga) return;
    const title = _tt("modal.cover_pick_title", null, "請選擇封面圖片");

    if (manga.has_cover === false) {
        // 無封面：原生對話框選取後直接套用
        try {
            const result = await apiCall(
                `/pick-cover/${encodeURIComponent(manga.id)}?title=${encodeURIComponent(title)}`,
                { method: "POST" }
            );
            if (!result || result.cancelled) return;
            handleCoverApplySuccess(manga, result);
        } catch (error) {
            console.error("[封面] 選擇失敗：", error);
        }
        return;
    }

    // 更換封面：原生對話框選取 → 顯示預覽 → 確認後套用
    try {
        const result = await apiCall(
            `/pick-cover-file/${encodeURIComponent(manga.id)}?title=${encodeURIComponent(title)}`,
            { method: "POST" }
        );
        if (!result || result.cancelled) return;

        state.coverUploadFile = null;
        state.coverUploadPath = result.path;
        DOM.coverPreviewImage.src = result.data_url;
        DOM.coverPreviewArea.style.display = "block";
        DOM.coverUploadSelectBtn.style.display = "none";
        DOM.coverUploadConfirmBtn.style.display = "inline-block";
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

    state.coverUploadFile = file;
    state.coverUploadPath = null;

    // 顯示圖片預覽
    const reader = new FileReader();
    reader.onload = (e) => {
        DOM.coverPreviewImage.src = e.target.result;
        DOM.coverPreviewArea.style.display = "block";
        DOM.coverUploadSelectBtn.style.display = "none";
        DOM.coverUploadConfirmBtn.style.display = "inline-block";
        DOM.coverUploadStatus.style.display = "none";
    };
    reader.readAsDataURL(file);
}

/**
 * 封面套用成功後的共用處理：更新漫畫資料 → 顯示成功訊息 → 關閉對話框並重渲染網格
 * @param {object} manga - 漫畫資料（會被原地更新）
 * @param {object} result - 後端回應（含 cover_path）
 */
function handleCoverApplySuccess(manga, result) {
    // 記錄是否為更換封面（更新前已有封面）
    const wasReplace = manga.has_cover === true;

    // 更新記憶體中的漫畫資料
    manga.has_cover = true;
    manga.is_custom_cover = true;
    manga.cover_path = result.cover_path;

    // 顯示成功訊息
    DOM.coverUploadStatus.textContent = _tt("modal.cover_success", null, "✅ 封面設定成功！");
    DOM.coverUploadStatus.className = "cover-upload-status success";

    // 短暫顯示成功訊息後關閉對話框
    setTimeout(() => {
        closeCoverUploadModal();
        // 重新渲染網格（該漫畫現在會顯示新的封面圖片）
        renderGrid();
        const msg = wasReplace
            ? _tt("toast.cover_replaced", {name: manga.name}, "🔄 「" + manga.name + "」的封面已更換")
            : _tt("toast.cover_set_done", {name: manga.name}, "✅ 「" + manga.name + "」的封面已設定完成");
        showToast(msg, "success");
    }, 800);
}

/**
 * 確認並套用封面圖片到後端
 * 原生對話框流程 → apply-cover（傳遞路徑）；HTML 檔案選擇流程 → set-cover（FormData 上傳）
 */
async function confirmCoverUpload() {
    if (!state.coverUploadManga || (!state.coverUploadFile && !state.coverUploadPath)) return;

    const manga = state.coverUploadManga;

    // 顯示上傳中狀態
    DOM.coverUploadConfirmBtn.disabled = true;
    DOM.coverUploadStatus.style.display = "block";
    DOM.coverUploadStatus.textContent = _tt("modal.uploading", null, "⏳ 正在上傳並處理封面…");
    DOM.coverUploadStatus.className = "cover-upload-status loading";

    try {
        let result;
        if (state.coverUploadPath) {
            // 原生對話框流程：後端直接套用已選取的圖片路徑
            result = await apiCall(`/apply-cover/${encodeURIComponent(manga.id)}`, {
                method: "POST",
                body: JSON.stringify({ path: state.coverUploadPath }),
            });
        } else {
            // HTML 檔案選擇流程：使用 FormData 上傳檔案
            const formData = new FormData();
            formData.append("file", state.coverUploadFile);

            const response = await fetch(
                `${API_BASE}/set-cover/${encodeURIComponent(manga.id)}`,
                { method: "POST", body: formData }
            );

            if (!response.ok) {
                const errorData = await response.json().catch(() => ({}));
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
    state.renameManga = manga;
    DOM.renameTitle.textContent = _tt("modal.rename_title_inline", null, "修改標題");
    DOM.renameDesc.textContent = _tt("modal.rename_current", {name: manga.name}, "當前名稱：" + manga.name);
    DOM.renameInput.value = manga.name;
    DOM.renameStatus.style.display = "none";
    DOM.renameModal.style.display = "flex";
    document.body.style.overflow = "hidden";
    DOM.renameInput.focus();
    DOM.renameInput.select();
}

function closeRenameModal() {
    DOM.renameModal.style.display = "none";
    DOM.renameInput.value = "";
    state.renameManga = null;
    document.body.style.overflow = "";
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

    DOM.renameConfirmBtn.disabled = true;
    DOM.renameStatus.style.display = "block";
    DOM.renameStatus.textContent = _tt("modal.renaming", null, "⏳ 正在重新命名…");
    DOM.renameStatus.className = "cover-upload-status loading";

    try {
        var data = await apiCall("/manga/" + encodeURIComponent(state.renameManga.id) + "/rename", {
            method: "PUT",
            body: JSON.stringify({ new_name: newName }),
        });
        if (data && data.ok) {
            closeRenameModal();
            showToast(_tt("toast.rename_done", {name: newName}, "✅ 已重新命名為「" + newName + "」"), "success");
            await loadManga(1);
            if (window.Tags) window.Tags.refreshAfterFolderScan();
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
    document.body.style.overflow = "hidden";
}

function closeDeleteModal() {
    DOM.deleteModal.style.display = "none";
    state.deleteManga = null;
    document.body.style.overflow = "";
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
            showToast(_tt("toast.delete_done", {name: name}, "🗑 已刪除「" + name + "」"), "success");
            await loadManga(1);
            if (window.Tags) window.Tags.refreshAfterFolderScan();
        }
    } catch (err) {
        DOM.deleteStatus.textContent = _tt("toast.delete_failed", {msg: (err.message || "未知錯誤")}, "❌ 刪除失敗：" + (err.message || "未知錯誤"));
        DOM.deleteStatus.className = "cover-upload-status error";
        DOM.deleteConfirmBtn.disabled = false;
    }
}

function handleDeleteManga(mangaId, mangaName) {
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
        const manga = state.lightboxManga || null;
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
/**
 * 開啟漫畫閱讀器
 * @param {object} manga - 漫畫資料
 * @param {object} [options] - 可選參數
 * @param {string} [options.mode="page"] - 閱讀模式："page" = 翻頁式，"scroll" = 長條式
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

        // 儲存閱讀器狀態
        state.readerManga = manga;
        state.readerPages = pagesData.pages;
        state.readerMode = mode;
        state.readerPageIndex = Math.max(0, Math.min(pageIndex, pagesData.total_pages - 1));

        // 更新標題
        DOM.readerTitle.textContent = manga.name;

        // 顯示閱讀器
        DOM.reader.style.display = "flex";
        document.body.style.overflow = "hidden";

        // 根據目前模式初始化
        applyReaderMode();

    } catch {
        showToast(_tt("toast.cannot_load_pages", null, "❌ 無法載入漫畫頁面"), "error");
    }
}

/**
 * 關閉漫畫閱讀器
 */
function closeReader() {
    const sourceManga = state.readerSourceManga;

    // 下一話推薦橫幅清理（v0.6.1）
    if (window.NextEpisode) {
        NextEpisode.hideReaderBanner();
    }

    DOM.reader.style.display = "none";
    // 長條模式清理（Observer 必須一併釋放，否則關閉閱讀器後仍留著觀察器）
    if (stripObserver) {
        stripObserver.disconnect();
        stripObserver = null;
    }
    DOM.readerStrip.innerHTML = "";
    DOM.readerStrip.style.display = "none";
    DOM.readerStrip.style.cursor = "";
    DOM.readerViewport.classList.remove("scroll-mode");
    // 翻頁模式清理：先清除 onerror 再設定空 src，避免觸發錯誤提示
    DOM.readerImage.onerror = null;
    DOM.readerImage.src = "";
    Loading.hideReader();
    DOM.readerImage.style.display = "";
    DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
    // 狀態重設
    state.readerManga = null;
    state.readerSourceManga = null;
    state.readerPages = [];
    state.readerPageIndex = 0;
    state.readerZoom = 1.0;
    state.readerPanX = 0;
    state.readerPanY = 0;
    state.readerDragging = false;
    DOM.readerZoomBadge.style.display = "none";
    DOM.readerScrollIndicator.style.display = "none";

    if (sourceManga) {
        // 從預覽頁進入的閱讀器：返回預覽頁，而非主頁
        setTimeout(() => openMangaPreview(sourceManga), 50);
    } else {
        document.body.style.overflow = "";
    }
}

/**
 * 載入閱讀器的指定頁面
 * @param {number} index - 頁面索引（從 0 開始）
 */
function loadReaderPage(index) {
    if (!state.readerManga || state.readerPages.length === 0) return;

    const total = state.readerPages.length;
    if (index < 0 || index >= total) return;

    state.readerPageIndex = index;
    const page = state.readerPages[index];

    // 重設縮放與平移
    state.readerZoom = 1.0;
    state.readerPanX = 0;
    state.readerPanY = 0;
    DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
    DOM.readerZoomBadge.style.display = "none";
    applyReaderTransform();

    // 顯示載入覆蓋層
    Loading.showReader();

    // 設定圖片來源
    const url = `${API_BASE}/manga/${encodeURIComponent(state.readerManga.id)}/page/${index}`;
    DOM.readerImage.src = url;
    DOM.readerImage.alt = _tt("reader.page_alt", {page: index+1, file: page.filename}, "第 " + (index+1) + " 頁 - " + page.filename);

    // 圖片載入完成後移除載入效果
    DOM.readerImage.onload = function () {
        Loading.hideReader();
    };
    DOM.readerImage.onerror = function () {
        Loading.hideReader();
        showToast(_tt("toast.image_load_failed", null, "❌ 圖片載入失敗"), "error");
    };

    // 更新 UI
    updateReaderUI();
}

/**
 * 更新閱讀器的 UI 控制項（頁碼、按鈕狀態、檔名）
 */
function updateReaderUI() {
    const total = state.readerPages.length;
    const current = state.readerPageIndex;
    const page = state.readerPages[current];

    // 頁碼計數器（輸入框 + 總頁數）
    DOM.readerPageInput.value = current + 1;
    DOM.readerPageTotal.textContent = total;

    // 頁面檔名資訊
    if (page) {
        DOM.readerPageInfo.textContent = page.filename;
    }

    // 第一頁 / 最後一頁按鈕狀態
    DOM.readerPageFirst.disabled = current <= 0;
    DOM.readerPagePrev.disabled = current <= 0;
    DOM.readerPageNext.disabled = current >= total - 1;
    DOM.readerPageLast.disabled = current >= total - 1;

    // 懸浮導覽按鈕狀態
    DOM.readerPrevBtn.style.display = current <= 0 ? "none" : "";
    DOM.readerNextBtn.style.display = current >= total - 1 ? "none" : "";

    // 縮放倍率指示器（長條模式顯示任何非 100% 的倍率）
    if (Math.abs(state.readerZoom - 1.0) > 0.01) {
        DOM.readerZoomBadge.style.display = "";
        DOM.readerZoomBadge.textContent = `${Math.round(state.readerZoom * 100)}%`;
    } else {
        DOM.readerZoomBadge.style.display = "none";
    }

    // 下一話推薦橫幅（v0.6.1）：最後一頁時顯示，其他頁隱藏
    if (window.NextEpisode) {
        NextEpisode.onReaderPageChange(state.readerManga, current, total);
    }
}

/**
 * 閱讀器翻頁
 * @param {number} direction - 翻頁方向：-1 為上一頁，+1 為下一頁
 */
function readerNavigate(direction) {
    const newIndex = state.readerPageIndex + direction;
    if (newIndex >= 0 && newIndex < state.readerPages.length) {
        loadReaderPage(newIndex);
    }
}

/**
 * 閱讀器頁碼輸入框：Enter / 失焦時跳轉到指定頁
 * 輸入無效或超出範圍時夾取，loadReaderPage 完成後 updateReaderUI 會同步顯示值
 */
function handleReaderPageCommit() {
    const val = parseInt(DOM.readerPageInput.value, 10);
    if (Number.isNaN(val) || val < 1) {
        DOM.readerPageInput.value = state.readerPageIndex + 1;
        return;
    }
    const idx = Math.max(0, Math.min(val - 1, state.readerPages.length - 1));
    if (idx !== state.readerPageIndex) {
        loadReaderPage(idx);
    } else {
        DOM.readerPageInput.value = state.readerPageIndex + 1;
    }
}

// ==================================================================
// 閱讀模式切換 (Page ⇄ Scroll)
// ==================================================================

/**
 * 套用目前的閱讀模式（翻頁式或長條式）
 * 在開啟閱讀器與切換模式時呼叫
 */
function applyReaderMode() {
    const isScroll = state.readerMode === "scroll";

    if (isScroll) {
        // --- 長條模式 ---
        DOM.readerViewport.classList.add("scroll-mode");
        DOM.readerImage.style.display = "none";
        DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        DOM.readerStrip.style.display = "";
        DOM.readerPrevZone.style.display = "none";
        DOM.readerNextZone.style.display = "none";
        DOM.readerPrevBtn.style.display = "none";
        DOM.readerNextBtn.style.display = "none";
        DOM.readerPageNav.style.display = "none";
        DOM.readerScrollIndicator.style.display = "";
        DOM.readerModeToggle.innerHTML = '<img src="/icon/scroll-text.svg" class="icon-svg" alt=""> ' + _tt("reader.scroll", null, "長條");
        // 重設縮放狀態
        state.readerZoom = 1.0;
        state.readerPanX = 0;
        state.readerPanY = 0;
        DOM.readerZoomBadge.style.display = "none";

        // 建構長條內容，然後強制回到頂端
        buildScrollStrip();
        DOM.readerViewport.scrollTop = 0;
    } else {
        // --- 翻頁模式 ---
        DOM.readerViewport.classList.remove("scroll-mode");
        DOM.readerStrip.innerHTML = "";
        DOM.readerStrip.style.display = "none";
        DOM.readerImage.style.display = "";
        DOM.readerPrevZone.style.display = "";
        DOM.readerNextZone.style.display = "";
        DOM.readerPrevBtn.style.display = "";
        DOM.readerNextBtn.style.display = "";
        DOM.readerPageNav.style.display = "";
        DOM.readerScrollIndicator.style.display = "none";
        DOM.readerModeToggle.innerHTML = '<img src="/icon/book-open.svg" class="icon-svg" alt=""> ' + _tt("reader.page", null, "翻頁");

        // 重設縮放狀態
        state.readerZoom = 1.0;
        state.readerPanX = 0;
        state.readerPanY = 0;
        DOM.readerImage.classList.remove("zoomed", "dragging", "no-transition");
        DOM.readerZoomBadge.style.display = "none";
        DOM.readerImage.style.transform = "";

        // 載入目前頁面
        loadReaderPage(state.readerPageIndex);
    }
}

/**
 * 切換閱讀模式（翻頁式 ⇄ 長條式）
 */
function toggleReaderMode() {
    if (!state.readerManga) return;

    state.readerMode = state.readerMode === "page" ? "scroll" : "page";
    applyReaderMode();

    const modeName = state.readerMode === "scroll" ? _tt("reader.scroll_mode", null, "長條式") : _tt("reader.page_mode", null, "翻頁式");
    showToast("\u{1F4D6} " + _tt("toast.mode_changed", {mode: modeName}, "已切換為" + modeName + "閱讀"), "info");
}

/**
 * 建構長條模式的圖片內容
 * 使用 Intersection Observer 延遲載入圖片以節省記憶體
 */
function buildScrollStrip() {
    const strip = DOM.readerStrip;

    // 重建前先斷開舊 Observer，否則每次重建都留下一份未釋放的觀察器（J3）
    if (stripObserver) {
        stripObserver.disconnect();
        stripObserver = null;
    }

    strip.innerHTML = "";
    strip.style.alignItems = "center";  // 預設置中，縮放時由 applyScrollZoom 動態調整

    if (state.readerPages.length === 0) return;

    const total = state.readerPages.length;

    // 建立每頁的容器（wrapper 包住 placeholder + img）
    // wrapper 提供 aspect-ratio 佔位高度，確保 IntersectionObserver 能正確偵測
    const pageWrappers = [];
    state.readerPages.forEach((page, i) => {
        const wrapper = document.createElement("div");
        wrapper.className = "reader-strip-wrapper";
        wrapper.setAttribute("data-page-index", i);

        // 佔位圖示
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
            placeholder.style.display = "none";
            img.style.display = "block";
            // 圖片載入後移除 aspect-ratio，讓容器自然貼合圖片高度
            wrapper.style.aspectRatio = "";
            wrapper.style.background = "none";
            // 若目前處於縮放狀態，將縮放套用到新載入的 wrapper + 圖片
            if (Math.abs(state.readerZoom - 1.0) >= 0.01 && state.readerMode === "scroll") {
                const zoomedW = Math.round(DOM.readerViewport.clientWidth * state.readerZoom);
                wrapper.style.width = `${zoomedW}px`;
                img.style.width = "100%";
                img.style.maxWidth = "none";
            }
        };
        img.onerror = () => {
            placeholder.innerHTML = '<img src="/icon/circle-x.svg" class="icon-hero" alt="">';
        };

        wrapper.appendChild(placeholder);
        wrapper.appendChild(img);
        strip.appendChild(wrapper);
        pageWrappers.push(wrapper);
    });

    // 前 5 頁立即載入（不依賴 IntersectionObserver），確保第一頁一定出現
    const EAGER_COUNT = Math.min(5, pageWrappers.length);
    for (let i = 0; i < EAGER_COUNT; i++) {
        const img = pageWrappers[i].querySelector("img[data-src]");
        if (img) {
            img.src = img.getAttribute("data-src");
            img.removeAttribute("data-src");
        }
    }

    // Intersection Observer 延遲載入剩餘頁面
    const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
            if (!entry.isIntersecting) return;
            const wrapper = entry.target;
            const img = wrapper.querySelector("img[data-src]");
            if (!img) return;

            const src = img.getAttribute("data-src");
            if (!src) return;

            img.src = src;
            img.removeAttribute("data-src");
            observer.unobserve(wrapper);
        });
    }, {
        root: DOM.readerViewport,
        rootMargin: "800px",  // 提前 800px 預載，捲動更流暢
        threshold: 0.01,
    });
    stripObserver = observer;

    // 只觀察第 6 頁以後的 wrapper（前 5 頁已 eager-load）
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
    const wrappers = DOM.readerViewport.querySelectorAll(".reader-strip-wrapper[data-page-index]");
    if (wrappers.length === 0) return 0;
    // +1px 容差：頁面頂部恰好與捲動位置壓線時視為進入該頁
    const scrollTop = DOM.readerViewport.scrollTop + 1;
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
 * 將目前的縮放/平移設定套用到圖片元素
 * 使用 CSS transform 實現高效縮放與平移
 */
function applyReaderTransform() {
    const zoom = state.readerZoom;
    const px = state.readerPanX;
    const py = state.readerPanY;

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
 * 處理閱讀器中的滑鼠滾輪事件 — 縮放
 * 上滑放大、下滑縮小，最小為 1.0（原始適合螢幕尺寸）
 */
function handleReaderWheel(e) {
    if (DOM.reader.style.display === "none") return;

    // 取得滑鼠在 viewport 內的座標（用於滑鼠指向式縮放）
    const vpRect = DOM.readerViewport.getBoundingClientRect();
    const mx = e.clientX - vpRect.left;
    const my = e.clientY - vpRect.top;
    const cx = vpRect.width / 2;
    const cy = vpRect.height / 2;

    // 長條模式：滾輪自然捲動，Alt+滾輪縮放圖片
    if (state.readerMode === "scroll") {
        if (e.altKey) {
            e.preventDefault();
            let newZoom = state.readerZoom;
            if (e.deltaY < 0) {
                newZoom = Math.min(5.0, state.readerZoom + 0.15);
            } else {
                newZoom = Math.max(0.3, state.readerZoom - 0.15);
            }
            if (Math.abs(newZoom - 1.0) < 0.01) {
                newZoom = 1.0;
            }
            // 縮到 100% 以下時以畫面中央為錨點，避免圖片偏離視窗中心
            const ax = newZoom < 1.0 ? DOM.readerViewport.clientWidth / 2 : mx;
            const ay = newZoom < 1.0 ? DOM.readerViewport.clientHeight / 2 : my;
            applyScrollZoom(newZoom, ax, ay);
            updateReaderUI();
        }
        // 無 Alt：不攔截，讓瀏覽器自然捲動
        return;
    }

    // 翻頁模式：滾輪縮放（滑鼠指向式）
    e.preventDefault();

    const oldZoom = state.readerZoom;

    // 上滑 (deltaY < 0) → 放大，下滑 → 縮小（每次 15%，細膩平滑）
    if (e.deltaY < 0) {
        state.readerZoom = Math.min(5.0, state.readerZoom + 0.15);
    } else {
        state.readerZoom = Math.max(1.0, state.readerZoom - 0.15);
    }

    // 若回到正常尺寸，重設平移
    if (state.readerZoom <= 1.01) {
        state.readerZoom = 1.0;
        state.readerPanX = 0;
        state.readerPanY = 0;
    } else if (oldZoom > 1.0) {
        // 滑鼠指向式縮放：以 viewport 中心為參考點，保持滑鼠處內容不動
        const scale = state.readerZoom / oldZoom;
        const rx = mx - cx;  // 滑鼠相對於 viewport 中心
        const ry = my - cy;
        state.readerPanX = rx + (state.readerPanX - rx) * scale;
        state.readerPanY = ry + (state.readerPanY - ry) * scale;
    }

    applyReaderTransform();
    updateReaderUI();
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

    // 翻頁模式拖曳（僅在放大時）
    if (state.readerZoom <= 1.01) return;
    e.preventDefault();
    state.readerDragging = true;
    state.readerDragStartX = e.clientX;
    state.readerDragStartY = e.clientY;
    state.readerPanStartX = state.readerPanX;
    state.readerPanStartY = state.readerPanY;
    DOM.readerImage.classList.add("dragging", "no-transition");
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

    // 翻頁模式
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
        DOM.readerStrip.style.cursor = Math.abs(state.readerZoom - 1.0) >= 0.01 ? "grab" : "";
        return;
    }

    DOM.readerImage.classList.remove("dragging", "no-transition");
}

/**
 * 在長條模式中套用縮放 — 使用圖片實際寬度控制（非 CSS transform）
 * 讓瀏覽器原生的 overflow 捲動機制處理所有拖曳與捲動，完全避免
 * transform:scale() 造成的佈局與視覺不一致問題。
 *
 * @param {number}  newZoom  - 新縮放倍率
 * @param {number} [anchorX] - 水平錨點（viewport 座標），用於滑鼠指向式縮放
 * @param {number} [anchorY] - 垂直錨點（viewport 座標）
 */
function applyScrollZoom(newZoom, anchorX, anchorY) {
    const vp = DOM.readerViewport;
    const oldZoom = state.readerZoom;
    const oldScrollLeft = vp.scrollLeft;
    const oldScrollTop = vp.scrollTop;

    // 預設錨點：viewport 中心
    if (anchorX === undefined) anchorX = vp.clientWidth / 2;
    if (anchorY === undefined) anchorY = vp.clientHeight / 2;

    state.readerZoom = newZoom;
    const zoomed = Math.abs(newZoom - 1.0) >= 0.01;

    // 設定 wrapper 寬度來控制縮放 — wrapper 控制佈局，圖片填滿 wrapper
    const wrappers = vp.querySelectorAll(".reader-strip-wrapper");
    const images   = vp.querySelectorAll(".reader-strip-img");

    if (zoomed) {
        const scaledW = Math.round(vp.clientWidth * newZoom);
        wrappers.forEach(w => { w.style.width = `${scaledW}px`; });
        images.forEach(img => {
            img.style.width = "100%";
            img.style.maxWidth = "none";
        });
        // 放大時靠左（scrollLeft=0=圖片左緣），縮小時置中（畫面平衡）
        DOM.readerStrip.style.alignItems = newZoom > 1.0 ? "flex-start" : "center";
        DOM.readerStrip.style.cursor = "grab";

        // 強制瀏覽器重新計算佈局，確保 scrollWidth 反映新寬度
        void vp.offsetWidth;

        // 滑鼠指向式縮放：調整捲動位置，使錨點處的內容保持不動
        if (oldZoom > 0 && Math.abs(newZoom - oldZoom) > 0.001) {
            const ratio = newZoom / oldZoom;
            vp.scrollLeft = (oldScrollLeft + anchorX) * ratio - anchorX;
            vp.scrollTop  = (oldScrollTop  + anchorY) * ratio - anchorY;
        }
    } else {
        wrappers.forEach(w => { w.style.width = ""; });
        images.forEach(img => {
            img.style.width = "";
            img.style.maxWidth = "";
        });
        DOM.readerStrip.style.alignItems = "";
        DOM.readerStrip.style.cursor = "";
        vp.scrollLeft = 0;
        vp.scrollTop  = 0;
    }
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
    stopRestorePolling();
    DOM.loadingIndicator.style.display = "flex";
    DOM.mangaGrid.style.display = "none";
    DOM.emptyState.style.display = "none";
    DOM.appFooter.style.display = "none";

    try {
        const data = await apiCall("/rescan", { method: "POST" });
        if (data) {
            state.page = 1;
            state.mangaItems = data.manga_list || [];
            state.total = data.total || 0;
            state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
            await loadManga(1);
            showToast(_tt("toast.rescan_complete", {count: state.total}, "🔄 掃描完成，共 " + state.total + " 部漫畫"), "success");
            if (window.Tags) window.Tags.refreshAfterFolderScan();
        }
    } catch {
        // apiCall 已顯示錯誤提示
    } finally {
        DOM.loadingIndicator.style.display = "none";
    }
}

// ==================================================================
// 操作：選擇漫畫資料夾 (Select Folder)
// ==================================================================

/** 開啟資料夾選擇對話框並進行初始掃描 */
async function selectAndScanFolder() {
    stopRestorePolling();
    Loading.hideRestore();
    DOM.loadingIndicator.style.display = "flex";
    DOM.mangaGrid.style.display = "none";
    DOM.emptyState.style.display = "none";
    DOM.appFooter.style.display = "none";

    try {
        const data = await apiCall("/select-folder", { method: "POST" });

        if (data && !data.cancelled) {
            state.page = 1;
            state.total = data.total || 0;
            state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
            // 從設定載入上次的排序與主題偏好
            await loadSettings();
            await loadManga(1);
            showToast(_tt("toast.scan_complete", {count: state.total}, "✅ 掃描完成，共 " + state.total + " 部漫畫"), "success");
            if (window.Tags) window.Tags.refreshAfterFolderScan();
        } else {
            // 使用者取消選擇或 data 為 null，恢復先前狀態
            if (state.total > 0) {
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
    }
}

// ==================================================================
// 操作：隨機選擇 (Random Manga)
// ==================================================================

/** 從後端取得隨機漫畫並在燈箱中顯示 */
async function showRandomManga() {
    try {
        const manga = await apiCall("/random");
        if (manga) {
            // 更新書籤狀態
            manga.bookmarked = manga.bookmarked || false;
            openLightbox(manga);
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
 * @param {string} themeName - 主題名稱：dark, light, sepia, midnight, forest, mono
 */
function applyTheme(themeName) {
    // 移除所有主題類別
    document.body.classList.remove(
        "theme-dark", "theme-light", "theme-sepia", "theme-midnight", "theme-forest", "theme-mono"
    );
    // 套用新主題
    document.body.classList.add(`theme-${themeName}`);
    state.theme = themeName;
    DOM.themeSelect.value = themeName;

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
async function loadSettings() {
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

        // 若已設定根目錄，自動檢查狀態
        if (settings.root_folder) {
            checkExistingScan();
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
                state.total = status.manga_count;
                state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
                await loadManga(state.page);
                updateHeaderCount();
                return;
            }

            // 背景恢復中（v1.5.4）
            if (status && status.scan_state === "restoring") {
                Loading.showRestore();
                DOM.emptyState.style.display = "none";
                DOM.mangaGrid.style.display = "none";
                DOM.appFooter.style.display = "none";
                startRestorePolling();
                return;
            }

            if (status && !status.ready) {
                if (status.root_folder) {
                    console.log("[啟動] 後端未就緒，嘗試觸發重新掃描...");
                    try {
                        const rescanData = await apiCall("/rescan", { method: "POST" });
                        if (rescanData && rescanData.total > 0) {
                            state.total = rescanData.total;
                            state.totalPages = Math.max(1, Math.ceil(state.total / state.perPage));
                            state.page = 1;
                            await loadManga(1);
                            updateHeaderCount();
                            return;
                        }
                    } catch (rescanErr) {
                        console.warn("[啟動] 自動重新掃描失敗：", rescanErr);
                    }
                }
                if (attempt < maxRetries) {
                    await new Promise((r) => setTimeout(r, 800));
                    continue;
                }
                DOM.emptyState.style.display = "flex";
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

/** 更新頁首的漫畫數量顯示 */
function updateHeaderCount() {
    if (state.total > 0) {
    DOM.headerCount.textContent = _tt("header.manga_count", {count: state.total}, "共 " + state.total + " 部漫畫");
    } else if (state.total === 0 && state.searchQuery) {
        DOM.headerCount.textContent = _tt("header.no_results", null, "無搜尋結果");
    } else {
        DOM.headerCount.textContent = _tt("header.no_folder", null, "尚未選擇目錄");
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

    // 3 秒後自動移除
    setTimeout(() => {
        if (toast.parentNode) {
            toast.remove();
        }
    }, 3000);
}

// ==================================================================
// 事件監聽綁定 (Event Listeners)
// ==================================================================

/**
 * 初始化所有事件監聽器
 * 將 DOM 事件與對應處理函式綁定
 */
function bindEvents() {
    // --- 搜尋 ---
    DOM.searchInput.addEventListener("input", handleSearchInput);
    DOM.searchClear.addEventListener("click", clearSearch);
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
    DOM.btnChangeFolder.addEventListener("click", selectAndScanFolder);
    DOM.btnSettings.addEventListener("click", openSettingsModal);

    // --- 標籤過濾（v1.5）— popup 多選機制，由 tags.js 管理 ---
    window._onTagFilterChanged = async () => {
        state.tagFilter = window.Tags ? window.Tags.getSelectedTagIds() : [];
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

    // --- 選擇資料夾 ---
    DOM.btnSelectFolderEmpty.addEventListener("click", selectAndScanFolder);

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

    // --- 燈箱 ---
    DOM.lightboxClose.addEventListener("click", closeLightbox);
    DOM.lightboxBackdrop.addEventListener("click", closeLightbox);
    // 下一話推薦（v0.6.1，獨立模組）
    if (window.NextEpisode) {
        NextEpisode.init({
            apiCall: apiCall,
            tt: _tt,
            closeLightbox: closeLightbox,
            openMangaPreview: openMangaPreview,
            closeReader: closeReader,
        });
    }
    DOM.lightboxRead.addEventListener("click", () => {
        if (state.lightboxManga) {
            const manga = state.lightboxManga;
            closeLightbox();
            setTimeout(() => {
                openMangaPreview(manga);
            }, 150);
        }
    });
    DOM.lightboxOpenFolder.addEventListener("click", () => {
        if (state.lightboxManga) {
            openMangaFolder(state.lightboxManga.id);
        }
    });
    DOM.lightboxBookmark.addEventListener("click", async () => {
        if (state.lightboxManga) {
            const isNowBookmarked = await toggleBookmark(state.lightboxManga.id);
            // 同步更新當前頁面的漫畫資料
            const mangaInList = state.mangaItems.find(
                (m) => m.id === state.lightboxManga.id
            );
            if (mangaInList) {
                mangaInList.bookmarked = isNowBookmarked;
            }
        }
    });
    DOM.lightboxChangeCover.addEventListener("click", () => {
        if (state.lightboxManga) {
            const manga = state.lightboxManga;
            closeLightbox();
            setTimeout(() => {
                openCoverUploadModal(manga);
            }, 150);
        }
    });

    // 燈箱：修改標題（v1.5.3）
    DOM.lightboxRename.addEventListener("click", () => {
        if (state.lightboxManga) {
            const manga = state.lightboxManga;
            closeLightbox();
            setTimeout(() => {
                openRenameModal(manga);
            }, 150);
        }
    });

    // 燈箱：刪除漫畫（v1.5.3）
    DOM.lightboxDelete.addEventListener("click", () => {
        if (state.lightboxManga) {
            const manga = state.lightboxManga;
            closeLightbox();
            handleDeleteManga(manga.id, manga.name);
        }
    });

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
    DOM.readerPrevBtn.addEventListener("click", () => readerNavigate(-1));
    DOM.readerNextBtn.addEventListener("click", () => readerNavigate(1));
    DOM.readerPrevZone.addEventListener("click", (e) => {
        if (state.readerZoom <= 1.01) readerNavigate(-1);
    });
    DOM.readerNextZone.addEventListener("click", (e) => {
        if (state.readerZoom <= 1.01) readerNavigate(1);
    });
    DOM.readerPageFirst.addEventListener("click", () => loadReaderPage(0));
    DOM.readerPagePrev.addEventListener("click", () => readerNavigate(-1));
    DOM.readerPageNext.addEventListener("click", () => readerNavigate(1));
    DOM.readerPageLast.addEventListener("click", () => {
        loadReaderPage(state.readerPages.length - 1);
    });
    // 頁碼輸入跳轉（Enter 提交並失焦；失焦變更也提交）
    DOM.readerPageInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
            e.preventDefault();
            DOM.readerPageInput.blur();
        }
    });
    DOM.readerPageInput.addEventListener("change", handleReaderPageCommit);

    // 放大/縮小（滑鼠滾輪）
    DOM.readerViewport.addEventListener("wheel", handleReaderWheel, { passive: false });

    // 拖曳平移（放大後）
    DOM.readerImage.addEventListener("mousedown", readerDragStart);
    DOM.readerStrip.addEventListener("mousedown", readerDragStart);
    DOM.readerViewport.addEventListener("mousemove", readerDragMove);
    DOM.readerViewport.addEventListener("mouseup", readerDragEnd);
    DOM.readerViewport.addEventListener("mouseleave", readerDragEnd);

    // 模式切換
    DOM.readerModeToggle.addEventListener("click", toggleReaderMode);

    // 長條模式 — 捲動進度更新
    DOM.readerViewport.addEventListener("scroll", () => {
        if (state.readerMode === "scroll") {
            updateScrollIndicator();
        }
    });

    // 雙擊重設縮放（翻頁模式）
    DOM.readerImage.addEventListener("dblclick", () => {
        if (state.readerMode === "page" && state.readerZoom > 1.01) {
            state.readerZoom = 1.0;
            state.readerPanX = 0;
            state.readerPanY = 0;
            applyReaderTransform();
            updateReaderUI();
        }
    });

    // 雙擊重設縮放（長條模式）
    DOM.readerStrip.addEventListener("dblclick", () => {
        if (state.readerMode === "scroll" && Math.abs(state.readerZoom - 1.0) > 0.01) {
            applyScrollZoom(1.0);
            updateReaderUI();
        }
    });

    // --- 漫畫預覽頁 ---
    DOM.previewClose.addEventListener("click", closeMangaPreview);
    DOM.previewBackdrop.addEventListener("click", closeMangaPreview);

    // 閱讀模式按鈕
    DOM.previewReadPage.addEventListener("click", () => {
        if (!state.previewManga) return;
        const manga = state.previewManga;
        closeMangaPreview();
        setTimeout(() => openReader(manga, { mode: "page", pageIndex: 0 }), 150);
    });
    DOM.previewReadScroll.addEventListener("click", () => {
        if (!state.previewManga) return;
        const manga = state.previewManga;
        closeMangaPreview();
        setTimeout(() => openReader(manga, { mode: "scroll", pageIndex: 0 }), 150);
    });

    // 縮圖分頁按鈕
    DOM.previewThumbFirst.addEventListener("click", () => navigatePreviewThumbs("first"));
    DOM.previewThumbPrev.addEventListener("click", () => navigatePreviewThumbs("prev"));
    DOM.previewThumbNext.addEventListener("click", () => navigatePreviewThumbs("next"));
    DOM.previewThumbLast.addEventListener("click", () => navigatePreviewThumbs("last"));

    // --- 封面新增對話框 ---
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

    // 語言選單
    const langEl = document.getElementById("lang-select");
    if (langEl) {
        langEl.addEventListener("change", async function () {
            var newLang = langEl.value;
            state.lang = newLang;
            await I18n.load(newLang);
            apiCall("/settings", {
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

    // --- 鍵盤快捷鍵 ---
    document.addEventListener("keydown", handleKeyboardShortcuts);

    // 右鍵動作視為 ESC 鍵：依優先順序關閉閱讀器 → 預覽頁 → 燈箱 → 封面模態框 → 重新命名 → 刪除確認 → 設定 → 右鍵選單
    document.addEventListener("contextmenu", (e) => {
        if (DOM.reader.style.display !== "none") {
            e.preventDefault();
            closeReader();
            return;
        }
        if (DOM.preview.style.display !== "none") {
            e.preventDefault();
            closeMangaPreview();
            return;
        }
        if (DOM.lightbox.style.display !== "none") {
            e.preventDefault();
            closeLightbox();
        }
        if (DOM.coverUploadModal.style.display !== "none") {
            e.preventDefault();
            closeCoverUploadModal();
        }
        if (DOM.renameModal.style.display !== "none") {
            e.preventDefault();
            closeRenameModal();
        }
        if (DOM.deleteModal.style.display !== "none") {
            e.preventDefault();
            closeDeleteModal();
        }
        if (DOM.cacheClearModal.style.display !== "none") {
            e.preventDefault();
            closeCacheClearModal();
        }
        if (DOM.settingsModal.style.display !== "none") {
            e.preventDefault();
            closeSettingsModal();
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
        stopRestorePolling();
        apiCall("/settings", {
            method: "PUT",
            body: JSON.stringify({
                last_page: state.page,
                theme: state.theme,
                sort: state.sort,
                order: state.order,
                per_page: state.perPage,
                lang: state.lang,
            }),
        }).catch(() => {});
    });
}

/**
 * 全域鍵盤快捷鍵處理
 * @param {KeyboardEvent} e
 */
function handleKeyboardShortcuts(e) {
    // 若焦點在輸入框中，不觸發快捷鍵（ESC 除外）
    const tag = document.activeElement ? document.activeElement.tagName : "";
    const isInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

    switch (e.key) {
        case "Escape":
            // ESC：依優先順序關閉閱讀器、預覽頁、燈箱、封面新增對話框、設定對話框
            if (DOM.reader.style.display !== "none") {
                e.preventDefault();
                closeReader();
                break;
            }
            if (DOM.preview.style.display !== "none") {
                e.preventDefault();
                closeMangaPreview();
                break;
            }
            if (DOM.lightbox.style.display !== "none") {
                closeLightbox();
            }
            if (DOM.coverUploadModal.style.display !== "none") {
                closeCoverUploadModal();
            }
            if (DOM.renameModal.style.display !== "none") {
                closeRenameModal();
            }
            if (DOM.deleteModal.style.display !== "none") {
                closeDeleteModal();
            }
            if (DOM.cacheClearModal.style.display !== "none") {
                closeCacheClearModal();
            }
            if (DOM.settingsModal.style.display !== "none") {
                closeSettingsModal();
            }
            break;

        case "ArrowLeft":
            // ←：閱讀器（翻頁模式→翻頁；長條模式→上捲），否則切換分頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollBy({ top: -300, behavior: "smooth" });
                } else {
                    readerNavigate(-1);
                }
            } else if (!isInput && state.page > 1) {
                e.preventDefault();
                goToPage(state.page - 1);
            }
            break;

        case "ArrowRight":
            // →：閱讀器（翻頁模式→翻頁；長條模式→下捲），否則切換分頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollBy({ top: 300, behavior: "smooth" });
                } else {
                    readerNavigate(1);
                }
            } else if (!isInput && state.page < state.totalPages) {
                e.preventDefault();
                goToPage(state.page + 1);
            }
            break;

        case "Home":
            // Home：閱讀器（翻頁→第一頁；長條→捲到頂），否則第一頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollTo({ top: 0, behavior: "smooth" });
                } else {
                    loadReaderPage(0);
                }
            } else if (!isInput) {
                e.preventDefault();
                goToPage(1);
            }
            break;

        case "End":
            // End：閱讀器（翻頁→最後一頁；長條→捲到底），否則最後一頁
            // 焦點在頁碼輸入框時不觸發，保留原生游標移動
            if (DOM.reader.style.display !== "none" && !isInput) {
                e.preventDefault();
                if (state.readerMode === "scroll") {
                    DOM.readerViewport.scrollTo({ top: DOM.readerViewport.scrollHeight, behavior: "smooth" });
                } else {
                    loadReaderPage(state.readerPages.length - 1);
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
            // Ctrl+Shift+O：更換漫畫目錄
            if (e.ctrlKey && e.shiftKey && !isInput) {
                e.preventDefault();
                selectAndScanFolder();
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

    // 載入設定（含主題、排序偏好、語言）
    await loadSettings();

    // 初始化語言（須在 loadSettings 之後，確保 state.lang 已設定）
    await I18n.load(state.lang);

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