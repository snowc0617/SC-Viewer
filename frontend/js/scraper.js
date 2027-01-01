/**
 * SC-Viewer 單本漫畫中繼資料刮削對話框模組 (scraper.js)
 * ====================================================
 * 獨立 IIFE 模組（遵守 J1–J8），專責詳情頁單本互動刮削對話框（#scrape-modal）：
 * - 關鍵字搜尋（支援本地檔／DLsite／Bangumi／E-Hentai 來源切換）
 * - 封面雜湊（SHA-1）以圖搜圖
 * - 候選清單與完整簡介／標籤預覽
 * - 套用簡介與標籤（追加合併／覆蓋既有）
 *
 * 設定頁「中繼資料刮削」控制與整庫批次自動刮削已抽離至 scraper-settings.js。
 */
(function () {
    "use strict";

    const PREVIEW_TAGS_LIMIT = 6;
    const MAX_QUERY_LEN = 300;
    const SCRAPER_TIMEOUT_MS = 45000;
    const VALID_SOURCES = ["local", "dlsite", "bangumi", "ehentai"];

    const DOM_ID_MAP = {
        modal: "scrape-modal",
        backdrop: "scrape-backdrop",
        closeBtn: "scrape-close",
        titleSub: "scrape-manga-name",
        queryInput: "scrape-query-input",
        searchBtn: "scrape-search-btn",
        coverHashBtn: "scrape-cover-hash-btn",
        statusEl: "scrape-status",
        loadingEl: "scrape-loading",
        emptyEl: "scrape-empty",
        resultsList: "scrape-results-list",
        detailBox: "scrape-candidate-detail",
        detailTitle: "scrape-detail-title",
        detailSummary: "scrape-detail-summary",
        detailTags: "scrape-detail-tags",
        optSummary: "scrape-apply-summary",
        optTags: "scrape-apply-tags",
        cancelBtn: "scrape-cancel-btn",
        applyBtn: "scrape-apply-btn",
    };

    const SOURCE_NAMES = { dlsite: "DLsite", bangumi: "Bangumi", ehentai: "E-Hentai" };
    const REASON_KEYS = {
        local_file: ["scraper.reason_local", "本地中繼資料"],
        dlsite_code: ["scraper.reason_code", "編號精準命中"],
        cover_hash: ["scraper.reason_hash", "封面雜湊命中"],
    };

    let _deps = null;
    let _dom = null;

    // 單本刮削對話框狀態（遵守 J7）
    let _targetManga = null;
    let _candidates = [];
    let _selectedIdx = -1;
    let _tagMode = "append";
    let _isSearching = false;
    let _isApplying = false;
    let _searchSeq = 0;
    let _searchController = null;

    function _abortPendingSearch() {
        if (_searchController) {
            _searchController.abort();
            _searchController = null;
        }
    }

    const _tt = (k, p, fb) => (_deps && typeof _deps.tt === "function") ? _deps.tt(k, p, fb) : (fb || k);
    const _toast = (m, t) => { if (_deps && typeof _deps.showToast === "function") _deps.showToast(m, t); };
    const _show = (el, v) => { if (el) el.style.display = v; };
    const _on = (el, ev, fn) => { if (el) el.addEventListener(ev, fn); };

    function _el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }

    function _ensureDom() {
        if (_dom) return _dom;
        _dom = {
            sourceChecks: Array.from(document.querySelectorAll("[data-scrape-source]")),
            modeBtns: Array.from(document.querySelectorAll("[data-scrape-tag-mode]")),
        };
        Object.keys(DOM_ID_MAP).forEach((k) => { _dom[k] = document.getElementById(DOM_ID_MAP[k]); });
        return _dom;
    }

    const _sourceLabel = (src) => (src === "local" ? _tt("scraper.source_local", null, "本地檔") : (SOURCE_NAMES[src] || src || ""));
    const _reasonLabel = (r) => (REASON_KEYS[r] ? _tt(REASON_KEYS[r][0], null, REASON_KEYS[r][1]) : _tt("scraper.reason_title", null, "標題匹配"));

    function _setSingleStatus(msg, isError) {
        const el = _ensureDom().statusEl;
        if (!el) return;
        el.textContent = msg || "";
        el.className = msg ? ("cover-upload-status " + (isError ? "error" : "info")) : "cover-upload-status";
        el.style.display = msg ? "block" : "none";
    }

    function _getCheckedSources(list, attr) {
        return list
            .filter((el) => el.checked)
            .map((el) => el.getAttribute(attr))
            .filter((s) => VALID_SOURCES.includes(s));
    }

    function _syncTagModeButtons() {
        _ensureDom().modeBtns.forEach((btn) => {
            const active = btn.getAttribute("data-scrape-tag-mode") === _tagMode;
            btn.classList.toggle("active", active);
            btn.setAttribute("aria-pressed", String(active));
        });
    }

    function _updateApplyButtonState() {
        const dom = _ensureDom();
        if (!dom.applyBtn) return;
        const hasSel = _selectedIdx >= 0 && _selectedIdx < _candidates.length;
        const wantsSummary = dom.optSummary ? dom.optSummary.checked : true;
        const wantsTags = dom.optTags ? dom.optTags.checked : true;
        dom.applyBtn.disabled = _isApplying || !hasSel || (!wantsSummary && !wantsTags);
    }

    function _renderCandidateDetail() {
        const dom = _ensureDom();
        if (!dom.detailBox) return;
        const cand = _candidates[_selectedIdx];
        if (!cand) {
            dom.detailBox.style.display = "none";
            _updateApplyButtonState();
            return;
        }
        dom.detailBox.style.display = "block";
        if (dom.detailTitle) dom.detailTitle.textContent = cand.title || "";
        if (dom.detailSummary) {
            dom.detailSummary.textContent = cand.summary || _tt("scraper.no_summary", null, "此來源未提供簡介內容");
            dom.detailSummary.classList.toggle("is-empty", !cand.summary);
        }
        if (dom.detailTags) {
            dom.detailTags.innerHTML = "";
            const tags = Array.isArray(cand.tags) ? cand.tags : [];
            if (tags.length > 0) {
                const frag = document.createDocumentFragment();
                tags.forEach((t) => frag.appendChild(_el("span", "scrape-tag-chip", t)));
                dom.detailTags.appendChild(frag);
            } else {
                dom.detailTags.appendChild(_el("span", "scrape-detail-empty", _tt("scraper.no_tags", null, "無標籤")));
            }
        }
        // 所選候選無簡介時自動取消勾選「套用簡介」以防誤覆蓋既有簡介
        if (dom.optSummary) dom.optSummary.checked = Boolean(cand.summary);
        if (dom.optTags) dom.optTags.checked = Array.isArray(cand.tags) && cand.tags.length > 0;
        _updateApplyButtonState();
    }

    function _buildCandidateCard(cand, idx) {
        const card = _el("button", "scrape-candidate-card" + (idx === _selectedIdx ? " selected" : ""));
        card.type = "button";
        card.setAttribute("data-cand-idx", String(idx));

        const thumbWrap = _el("div", "scrape-cand-thumb");
        if (cand.thumb_url) {
            const img = _el("img");
            img.src = `/api/scraper/image-proxy?url=${encodeURIComponent(cand.thumb_url)}`;
            img.alt = "";
            img.loading = "lazy";
            img.onerror = () => { img.style.display = "none"; };
            thumbWrap.appendChild(img);
        } else {
            thumbWrap.appendChild(_el("span", "scrape-cand-thumb-ph", _sourceLabel(cand.source)));
        }

        const body = _el("div", "scrape-cand-body");
        const metaRow = _el("div", "scrape-cand-meta");
        metaRow.appendChild(_el("span", "scrape-badge scrape-badge-" + (cand.source || "local"), _sourceLabel(cand.source)));
        metaRow.appendChild(_el("span", "scrape-badge scrape-badge-reason", _reasonLabel(cand.match_reason)));
        body.appendChild(metaRow);
        body.appendChild(_el("div", "scrape-cand-title", cand.title || ""));
        body.appendChild(_el("div", "scrape-cand-snippet", cand.summary ? cand.summary.slice(0, 120) : _tt("scraper.no_summary", null, "此來源未提供簡介內容")));

        const list = Array.isArray(cand.tags) ? cand.tags : [];
        if (list.length > 0) {
            const tagsEl = _el("div", "scrape-cand-tags");
            list.slice(0, PREVIEW_TAGS_LIMIT).forEach((t) => tagsEl.appendChild(_el("span", "scrape-tag-chip", t)));
            if (list.length > PREVIEW_TAGS_LIMIT) tagsEl.appendChild(_el("span", "scrape-tag-more", `+${list.length - PREVIEW_TAGS_LIMIT}`));
            body.appendChild(tagsEl);
        }

        card.appendChild(thumbWrap);
        card.appendChild(body);
        card.addEventListener("click", () => {
            _selectedIdx = idx;
            const listEl = _ensureDom().resultsList;
            if (listEl) {
                listEl.querySelectorAll(".scrape-candidate-card").forEach((el, i) => el.classList.toggle("selected", i === idx));
            }
            _renderCandidateDetail();
        });
        return card;
    }

    function _renderCandidates() {
        const dom = _ensureDom();
        if (!dom.resultsList) return;
        dom.resultsList.innerHTML = "";
        if (!_candidates.length) {
            dom.resultsList.style.display = "none";
            _show(dom.emptyEl, "block");
            _selectedIdx = -1;
            _renderCandidateDetail();
            return;
        }
        _show(dom.emptyEl, "none");
        dom.resultsList.style.display = "flex";
        const frag = document.createDocumentFragment();
        _candidates.forEach((cand, idx) => frag.appendChild(_buildCandidateCard(cand, idx)));
        dom.resultsList.appendChild(frag);
        _renderCandidateDetail();
    }

    function _setSearchBusy(busy) {
        const dom = _ensureDom();
        _isSearching = busy;
        _show(dom.loadingEl, busy ? "flex" : "none");
        if (dom.searchBtn) dom.searchBtn.disabled = busy;
        if (dom.coverHashBtn) dom.coverHashBtn.disabled = busy;
        if (busy) [dom.emptyEl, dom.resultsList, dom.detailBox].forEach((el) => _show(el, "none"));
        else _updateApplyButtonState();
    }

    async function _runSingleSearch(useCoverHash) {
        if (!_targetManga || !_deps || _isSearching) return;
        const dom = _ensureDom();
        _abortPendingSearch();
        const seq = ++_searchSeq;
        const controller = typeof AbortController === "function" ? new AbortController() : null;
        _searchController = controller;
        _setSingleStatus("", false);
        _setSearchBusy(true);

        const customQuery = dom.queryInput ? dom.queryInput.value.trim().slice(0, MAX_QUERY_LEN) : "";
        const picked = _getCheckedSources(dom.sourceChecks, "data-scrape-source");
        const sources = useCoverHash ? ["ehentai"] : (picked.length ? picked : VALID_SOURCES.slice());

        try {
            const res = await _deps.apiCall("/scraper/search", {
                method: "POST",
                timeoutMs: SCRAPER_TIMEOUT_MS,
                signal: controller ? controller.signal : undefined,
                body: JSON.stringify({
                    manga_id: _targetManga.id,
                    query: customQuery || null,
                    sources,
                    use_cover_hash: Boolean(useCoverHash),
                }),
            });
            if (seq !== _searchSeq) return;
            if (res && res.query_used && dom.queryInput && !customQuery) dom.queryInput.value = res.query_used;
            _candidates = (res && Array.isArray(res.candidates)) ? res.candidates : [];
            _selectedIdx = _candidates.length > 0 ? 0 : -1;
            if (res && Array.isArray(res.errors) && res.errors.length > 0) {
                _setSingleStatus(res.errors.map((e) => `${_sourceLabel(e.source)}: ${e.message}`).join(" | "), true);
            }
            _renderCandidates();
        } catch (err) {
            if (seq !== _searchSeq) return;
            _candidates = [];
            _selectedIdx = -1;
            _renderCandidates();
            _setSingleStatus((err && err.message) || _tt("scraper.search_failed", null, "搜尋失敗"), true);
        } finally {
            if (_searchController === controller) {
                _searchController = null;
            }
            if (seq === _searchSeq) _setSearchBusy(false);
        }
    }

    async function _applySelectedCandidate() {
        if (!_targetManga || !_deps || _isApplying) return;
        const cand = _candidates[_selectedIdx];
        if (!cand) return;
        const targetMangaId = _targetManga.id;
        const dom = _ensureDom();
        const applySummary = dom.optSummary ? dom.optSummary.checked : true;
        const applyTags = dom.optTags ? dom.optTags.checked : true;
        if (!applySummary && !applyTags) return;

        _isApplying = true;
        _updateApplyButtonState();
        try {
            const res = await _deps.apiCall(`/scraper/apply/${encodeURIComponent(targetMangaId)}`, {
                method: "POST",
                timeoutMs: SCRAPER_TIMEOUT_MS,
                body: JSON.stringify({
                    summary: cand.summary || "",
                    tags: Array.isArray(cand.tags) ? cand.tags : [],
                    apply_summary: applySummary,
                    apply_tags: applyTags,
                    tag_mode: _tagMode,
                    source: cand.source || "",
                    source_id: cand.source_id || "",
                    source_url: cand.source_url || "",
                }),
            });
            if (res) {
                _toast(_tt("scraper.apply_success", null, "已套用刮削資料"), "success");
                if (typeof _deps.onApplied === "function") _deps.onApplied(targetMangaId, res);
                if (_targetManga && _targetManga.id === targetMangaId) {
                    closeSingleModal();
                }
            }
        } catch {
            // apiCall 已提示錯誤
        } finally {
            _isApplying = false;
            _updateApplyButtonState();
        }
    }

    function openSingleModal(manga) {
        if (!manga || !manga.id || !_deps) return;
        const dom = _ensureDom();
        if (!dom.modal) return;
        if (window.Motion) Motion.abort(dom.modal);
        _abortPendingSearch();
        _searchSeq++;
        _setSearchBusy(false);
        _targetManga = manga;
        _candidates = [];
        _selectedIdx = -1;
        _tagMode = "append";
        _syncTagModeButtons();
        _setSingleStatus("", false);
        if (dom.titleSub) dom.titleSub.textContent = manga.name || "";
        if (dom.queryInput) dom.queryInput.value = "";
        if (dom.resultsList) dom.resultsList.innerHTML = "";
        _show(dom.detailBox, "none");
        _show(dom.emptyEl, "none");
        const saved = (typeof _deps.getScraperSources === "function") ? _deps.getScraperSources() : VALID_SOURCES;
        dom.sourceChecks.forEach((cb) => { cb.checked = saved.includes(cb.getAttribute("data-scrape-source")); });
        dom.modal.style.display = "flex";
        _deps.openOverlay(dom.modal);
        _runSingleSearch(false);
    }

    function closeSingleModal() {
        const dom = _ensureDom();
        if (!dom.modal || !_deps) return;
        _abortPendingSearch();
        _searchSeq++;
        _setSearchBusy(false);
        _deps.closeOverlay(dom.modal, () => {
            dom.modal.style.display = "none";
            _targetManga = null;
            _candidates = [];
            _selectedIdx = -1;
            if (dom.resultsList) dom.resultsList.innerHTML = "";
            _show(dom.detailBox, "none");
            _setSingleStatus("", false);
        });
    }

    const isOpen = () => Boolean(_ensureDom().modal && _ensureDom().modal.style.display !== "none");

    function init(deps) {
        _deps = deps;
        const dom = _ensureDom();
        [
            ["closeBtn", closeSingleModal],
            ["backdrop", closeSingleModal],
            ["cancelBtn", closeSingleModal],
            ["searchBtn", () => _runSingleSearch(false)],
            ["coverHashBtn", () => _runSingleSearch(true)],
            ["applyBtn", _applySelectedCandidate],
        ].forEach(([k, fn]) => _on(dom[k], "click", fn));

        _on(dom.queryInput, "keydown", (e) => {
            if (e.key === "Enter") {
                e.preventDefault();
                _runSingleSearch(false);
            }
        });
        _on(dom.optSummary, "change", _updateApplyButtonState);
        _on(dom.optTags, "change", _updateApplyButtonState);
        dom.modeBtns.forEach((btn) => _on(btn, "click", () => {
            _tagMode = btn.getAttribute("data-scrape-tag-mode") || "append";
            _syncTagModeButtons();
        }));
    }

    window.Scraper = {
        init,
        openSingleModal,
        closeSingleModal,
        isOpen,
    };
})();
