/**
 * SC-Viewer 漫畫簡介與中繼資料模組 (metadata.js)
 * ==============================================
 * 獨立 IIFE 模組（遵守 J1），負責詳情頁「簡介」區塊的：
 * - 非同步載入與請求序號競態隔離
 * - 長文自動折疊與展開／收合切換
 * - 內聯手動編輯與儲存（Ctrl+Enter 儲存、ESC 退出編輯）
 * - 來源標示（DLsite / Bangumi / E-Hentai / 本地檔）顯示
 */
(function () {
    "use strict";

    const SUMMARY_MAX_LEN = 10000;
    const METADATA_TIMEOUT_MS = 15000;

    let _deps = null;
    let _dom = null;
    let _currentMangaId = null;
    let _currentMeta = null;
    let _isEditing = false;
    let _isExpanded = false;
    let _isSaving = false;
    let _loadSeq = 0;
    let _loadController = null;

    function _abortPendingLoad() {
        if (_loadController) {
            _loadController.abort();
            _loadController = null;
        }
    }

    function _tt(key, params, fallback) {
        if (_deps && typeof _deps.tt === "function") {
            return _deps.tt(key, params, fallback);
        }
        return fallback || key;
    }

    function _toast(msg, type) {
        if (_deps && typeof _deps.showToast === "function") {
            _deps.showToast(msg, type);
        }
    }

    function _ensureDom() {
        if (_dom) return _dom;
        _dom = {
            section: document.getElementById("preview-summary-section"),
            sourceBadge: document.getElementById("preview-summary-source"),
            editBtn: document.getElementById("preview-summary-edit-btn"),
            viewBox: document.getElementById("preview-summary-view"),
            textEl: document.getElementById("preview-summary-text"),
            emptyEl: document.getElementById("preview-summary-empty"),
            toggleBtn: document.getElementById("preview-summary-toggle"),
            editorBox: document.getElementById("preview-summary-editor"),
            textarea: document.getElementById("preview-summary-textarea"),
            cancelBtn: document.getElementById("preview-summary-cancel"),
            saveBtn: document.getElementById("preview-summary-save"),
        };
        return _dom;
    }

    function _sourceLabel(source) {
        switch (source) {
            case "dlsite": return "DLsite";
            case "bangumi": return "Bangumi";
            case "ehentai": return "E-Hentai";
            case "local": return _tt("scraper.source_local", null, "本地檔");
            case "manual": return _tt("metadata.source_manual", null, "手動編輯");
            default: return "";
        }
    }

    function _updateCollapseToggle() {
        const dom = _ensureDom();
        if (!dom.textEl || !dom.toggleBtn) return;

        const hasText = Boolean(_currentMeta && _currentMeta.summary);
        if (!hasText) {
            dom.toggleBtn.style.display = "none";
            dom.textEl.classList.remove("is-collapsed");
            return;
        }

        // 先套用折疊類別量測是否真的溢位
        dom.textEl.classList.add("is-collapsed");
        const needsCollapse = dom.textEl.scrollHeight > dom.textEl.clientHeight + 2;
        if (!needsCollapse) {
            dom.textEl.classList.remove("is-collapsed");
            dom.toggleBtn.style.display = "none";
            return;
        }

        dom.textEl.classList.toggle("is-collapsed", !_isExpanded);
        dom.toggleBtn.style.display = "inline-flex";
        dom.toggleBtn.textContent = _isExpanded
            ? _tt("metadata.collapse", null, "收合")
            : _tt("metadata.expand", null, "展開全文");
    }

    function _renderView() {
        const dom = _ensureDom();
        if (!dom.section) return;

        const summary = (_currentMeta && _currentMeta.summary) ? _currentMeta.summary : "";
        const source = (_currentMeta && _currentMeta.source) ? _currentMeta.source : "";
        const sourceUrl = (_currentMeta && _currentMeta.source_url) ? _currentMeta.source_url : "";

        if (dom.sourceBadge) {
            const label = _sourceLabel(source);
            if (label && source !== "manual") {
                dom.sourceBadge.textContent = label;
                dom.sourceBadge.title = sourceUrl || label;
                dom.sourceBadge.style.display = "inline-flex";
            } else {
                dom.sourceBadge.style.display = "none";
                dom.sourceBadge.textContent = "";
            }
        }

        if (dom.viewBox) dom.viewBox.style.display = _isEditing ? "none" : "block";
        if (dom.editorBox) dom.editorBox.style.display = _isEditing ? "block" : "none";
        if (dom.editBtn) dom.editBtn.style.display = _isEditing ? "none" : "";

        if (!_isEditing) {
            if (summary) {
                if (dom.textEl) {
                    dom.textEl.textContent = summary;
                    dom.textEl.style.display = "block";
                }
                if (dom.emptyEl) dom.emptyEl.style.display = "none";
                // 待瀏覽器完成佈局後量測是否需顯示「展開全文」
                requestAnimationFrame(_updateCollapseToggle);
            } else {
                if (dom.textEl) {
                    dom.textEl.textContent = "";
                    dom.textEl.style.display = "none";
                }
                if (dom.emptyEl) dom.emptyEl.style.display = "block";
                if (dom.toggleBtn) dom.toggleBtn.style.display = "none";
            }
        }
    }

    function _enterEdit() {
        if (!_currentMangaId) return;
        const dom = _ensureDom();
        _isEditing = true;
        _renderView();
        if (dom.textarea) {
            dom.textarea.value = (_currentMeta && _currentMeta.summary) ? _currentMeta.summary : "";
            dom.textarea.focus();
            dom.textarea.setSelectionRange(dom.textarea.value.length, dom.textarea.value.length);
        }
    }

    function _exitEdit() {
        if (!_isEditing) return;
        _isEditing = false;
        _renderView();
    }

    async function _saveEdit() {
        if (!_currentMangaId || _isSaving || !_deps) return;
        const targetMangaId = _currentMangaId;
        const dom = _ensureDom();
        const text = dom.textarea ? dom.textarea.value.slice(0, SUMMARY_MAX_LEN) : "";

        _isSaving = true;
        if (dom.saveBtn) dom.saveBtn.disabled = true;
        try {
            const res = await _deps.apiCall(
                `/manga/${encodeURIComponent(targetMangaId)}/metadata`,
                {
                    method: "PUT",
                    body: JSON.stringify({ summary: text }),
                    timeoutMs: METADATA_TIMEOUT_MS,
                }
            );
            if (res && res.metadata) {
                if (_currentMangaId === targetMangaId) {
                    _currentMeta = res.metadata;
                    _isEditing = false;
                    _isExpanded = false;
                    _renderView();
                }
                _toast(_tt("metadata.save_success", null, "已儲存簡介"), "success");
            }
        } catch {
            // apiCall 已統一顯示錯誤 Toast
        } finally {
            _isSaving = false;
            if (dom.saveBtn) dom.saveBtn.disabled = false;
        }
    }

    function init(deps) {
        _deps = deps;
        const dom = _ensureDom();
        if (!dom.section) return;

        if (dom.editBtn) {
            dom.editBtn.addEventListener("click", _enterEdit);
        }
        if (dom.cancelBtn) {
            dom.cancelBtn.addEventListener("click", _exitEdit);
        }
        if (dom.saveBtn) {
            dom.saveBtn.addEventListener("click", _saveEdit);
        }
        if (dom.toggleBtn) {
            dom.toggleBtn.addEventListener("click", () => {
                _isExpanded = !_isExpanded;
                _updateCollapseToggle();
            });
        }
        if (dom.textarea) {
            dom.textarea.addEventListener("keydown", (e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                    e.preventDefault();
                    _saveEdit();
                } else if (e.key === "Escape") {
                    e.preventDefault();
                    e.stopPropagation();
                    _exitEdit();
                }
            });
        }
    }

    async function load(mangaId) {
        if (!mangaId || !_deps) return;
        _abortPendingLoad();
        _currentMangaId = mangaId;
        _currentMeta = null;
        _isEditing = false;
        _isExpanded = false;
        const seq = ++_loadSeq;
        const controller = typeof AbortController === "function" ? new AbortController() : null;
        _loadController = controller;
        _renderView();

        try {
            const res = await _deps.apiCall(`/manga/${encodeURIComponent(mangaId)}/metadata`, {
                signal: controller ? controller.signal : undefined,
                timeoutMs: METADATA_TIMEOUT_MS,
            });
            if (seq !== _loadSeq || _currentMangaId !== mangaId) return;
            _currentMeta = (res && res.metadata) ? res.metadata : null;
            _renderView();
        } catch {
            if (seq !== _loadSeq || _currentMangaId !== mangaId) return;
            _currentMeta = null;
            _renderView();
        } finally {
            if (_loadController === controller) {
                _loadController = null;
            }
        }
    }

    function render(meta, mangaId) {
        if (mangaId && _currentMangaId && mangaId !== _currentMangaId) return;
        _currentMeta = meta || null;
        _isEditing = false;
        _isExpanded = false;
        _renderView();
    }

    function clear() {
        _abortPendingLoad();
        _loadSeq++;
        _currentMangaId = null;
        _currentMeta = null;
        _isEditing = false;
        _isExpanded = false;
        const dom = _ensureDom();
        if (dom.textEl) dom.textEl.textContent = "";
        if (dom.textarea) dom.textarea.value = "";
        if (dom.viewBox) dom.viewBox.style.display = "block";
        if (dom.editorBox) dom.editorBox.style.display = "none";
        if (dom.editBtn) dom.editBtn.style.display = "";
        if (dom.sourceBadge) dom.sourceBadge.style.display = "none";
        if (dom.toggleBtn) dom.toggleBtn.style.display = "none";
    }

    function isEditing() {
        return _isEditing;
    }

    function cancelEdit() {
        _exitEdit();
    }

    window.Metadata = {
        init: init,
        load: load,
        render: render,
        clear: clear,
        isEditing: isEditing,
        cancelEdit: cancelEdit,
    };
})();
