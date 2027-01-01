/**
 * SC-Viewer 設定頁中繼資料刮削控制模組 (scraper-settings.js)
 * =========================================================
 * 獨立 IIFE 模組（遵守 J1–J8），負責設定頁「中繼資料刮削」三層分組：
 * 1. 整庫批次自動刮削啟動、安全中止與串列 setTimeout 進度輪詢（遵守 J3）。
 * 2. 啟用資料來源勾選即時自動儲存（至少保留一個來源，失敗自動回滾）。
 * 3. EhTagTranslation 中文標籤字典狀態顯示與手動更新、既有自訂標籤一鍵中文化。
 * 4. 可折疊進階連線設定（批次請求間隔秒數與選填 HTTP 代理伺服器）儲存。
 */
(function () {
    "use strict";

    const BATCH_POLL_INTERVAL_MS = 800;
    const FAST_API_TIMEOUT_MS = 10000;
    const LONG_API_TIMEOUT_MS = 45000;
    const DEFAULT_DELAY_SEC = 3.0;
    const VALID_SOURCES = ["local", "dlsite", "bangumi", "ehentai"];

    const DOM_ID_MAP = {
        cfgDelay: "scraper-delay-input",
        cfgProxy: "scraper-proxy-input",
        cfgSaveBtn: "btn-scraper-save-cfg",
        dictStatusEl: "ehtag-dict-status",
        dictUpdateBtn: "btn-ehtag-dict-update",
        localizeTagsBtn: "btn-localize-tags",
        batchForce: "batch-scrape-force",
        batchStartBtn: "btn-batch-scrape-start",
        batchCancelBtn: "btn-batch-scrape-cancel",
        batchProgressBox: "batch-scrape-progress",
        batchProgressFill: "batch-scrape-fill",
        batchProgressText: "batch-scrape-text",
        batchProgressStats: "batch-scrape-stats",
    };

    let _deps = null;
    let _dom = null;

    // 輪詢、請求序號與按鈕狀態集中管理（遵守 J3 / J7）
    let _pollTimer = null;
    let _pollActive = false;
    let _wasRunning = false;
    let _isLocalizing = false;
    let _isStarting = false;
    let _isCancelling = false;
    let _sourcesSaveSeq = 0;
    let _savedSources = VALID_SOURCES.slice();
    let _lastDictInfo = null;
    let _lastBatchStatus = null;

    const _tt = (k, p, fb) => (_deps && typeof _deps.tt === "function") ? _deps.tt(k, p, fb) : (fb || k);
    const _toast = (m, t) => { if (_deps && typeof _deps.showToast === "function") _deps.showToast(m, t); };
    const _show = (el, v) => { if (el) el.style.display = v; };
    const _on = (el, ev, fn) => { if (el) el.addEventListener(ev, fn); };

    function _ensureDom() {
        if (_dom) return _dom;
        _dom = {
            cfgSources: Array.from(document.querySelectorAll("[data-cfg-scraper-source]")),
        };
        Object.keys(DOM_ID_MAP).forEach((k) => { _dom[k] = document.getElementById(DOM_ID_MAP[k]); });
        return _dom;
    }

    function _getCheckedSources(list, attr) {
        return list
            .filter((el) => el.checked)
            .map((el) => el.getAttribute(attr))
            .filter((s) => VALID_SOURCES.includes(s));
    }

    function _syncSourceChipStates(dom) {
        dom.cfgSources.forEach((cb) => {
            const chip = cb.closest(".scraper-check-chip");
            if (chip) chip.classList.toggle("is-checked", Boolean(cb.checked));
        });
    }

    function _applySourcesToCheckboxes(dom, sources) {
        const list = Array.isArray(sources) && sources.length ? sources : VALID_SOURCES;
        dom.cfgSources.forEach((cb) => {
            cb.checked = list.includes(cb.getAttribute("data-cfg-scraper-source"));
        });
        _syncSourceChipStates(dom);
    }

    function _setButtonLabel(btn, text) {
        if (!btn) return;
        const label = btn.querySelector("span");
        if (label) label.textContent = text;
        else btn.textContent = text;
    }

    function _renderDictStatus(info) {
        _lastDictInfo = info || null;
        const el = _ensureDom().dictStatusEl;
        if (!el) return;

        const count = Number(info && info.entry_count) || 0;
        const builtin = Number(info && info.builtin_count) || 0;

        if (info && info.installed) {
            el.textContent = _tt(
                "scraper.dict_installed",
                { count, builtin },
                `已安裝（線上 ${count} 條＋內建備援 ${builtin} 條）`
            );
            return;
        }
        if (builtin > 0) {
            el.textContent = _tt(
                "scraper.dict_builtin_only",
                { builtin },
                `僅啟用內建高頻離線字典（${builtin} 條）；首次刮削將自動下載完整字典`
            );
            return;
        }
        el.textContent = _tt("scraper.dict_not_installed", null, "尚未下載（將顯示英文原標籤）");
    }

    async function _loadSettingsPanelState() {
        if (!_deps) return;
        const dom = _ensureDom();
        try {
            const [settings, dictInfo, batchInfo] = await Promise.all([
                _deps.apiCall("/settings", { timeoutMs: FAST_API_TIMEOUT_MS }),
                _deps.apiCall("/scraper/ehtag-dict/status", { timeoutMs: FAST_API_TIMEOUT_MS }),
                _deps.apiCall("/scraper/batch/status", { timeoutMs: FAST_API_TIMEOUT_MS }),
            ]);
            if (settings) {
                const srcs = Array.isArray(settings.scraper_sources) && settings.scraper_sources.length
                    ? settings.scraper_sources
                    : VALID_SOURCES;
                _savedSources = srcs.slice();
                _applySourcesToCheckboxes(dom, _savedSources);
                if (dom.cfgDelay) dom.cfgDelay.value = String(settings.scraper_delay_sec || DEFAULT_DELAY_SEC);
                if (dom.cfgProxy) dom.cfgProxy.value = settings.scraper_proxy || "";
            }
            _renderDictStatus(dictInfo);
            if (batchInfo) {
                _renderBatchStatus(batchInfo);
                if (batchInfo.status === "running" || batchInfo.status === "stopping") {
                    _wasRunning = true;
                    _startBatchPolling();
                }
            }
        } catch {
            // 載入失敗不影響其他設定區塊
        }
    }

    async function _onSourceCheckboxChange(event) {
        if (!_deps) return;
        const dom = _ensureDom();
        const sources = _getCheckedSources(dom.cfgSources, "data-cfg-scraper-source");
        if (!sources.length) {
            if (event && event.target) event.target.checked = true;
            _syncSourceChipStates(dom);
            _toast(_tt("scraper.need_one_source", null, "請至少勾選一個刮削來源"), "error");
            return;
        }
        _syncSourceChipStates(dom);
        const seq = ++_sourcesSaveSeq;
        try {
            const updated = await _deps.apiCall("/settings", {
                method: "PUT",
                body: JSON.stringify({ scraper_sources: sources }),
                timeoutMs: FAST_API_TIMEOUT_MS,
            });
            if (seq !== _sourcesSaveSeq) return;
            _savedSources = sources.slice();
            if (updated && typeof _deps.onSettingsUpdated === "function") _deps.onSettingsUpdated(updated);
            _toast(_tt("scraper.settings_saved", null, "已儲存刮削設定"), "success");
        } catch {
            if (seq === _sourcesSaveSeq) _applySourcesToCheckboxes(dom, _savedSources);
        }
    }

    async function _saveScraperSettings(options) {
        if (!_deps) return false;
        const opts = options && typeof options === "object" ? options : {};
        const dom = _ensureDom();
        const sources = _getCheckedSources(dom.cfgSources, "data-cfg-scraper-source");
        if (!sources.length) {
            _toast(_tt("scraper.need_one_source", null, "請至少勾選一個刮削來源"), "error");
            return false;
        }
        const delayVal = dom.cfgDelay ? parseFloat(dom.cfgDelay.value) : DEFAULT_DELAY_SEC;
        const proxyVal = dom.cfgProxy ? dom.cfgProxy.value.trim() : "";
        if (dom.cfgSaveBtn) dom.cfgSaveBtn.disabled = true;
        try {
            const updated = await _deps.apiCall("/settings", {
                method: "PUT",
                body: JSON.stringify({
                    scraper_sources: sources,
                    scraper_delay_sec: Number.isNaN(delayVal) ? DEFAULT_DELAY_SEC : delayVal,
                    scraper_proxy: proxyVal,
                }),
                timeoutMs: FAST_API_TIMEOUT_MS,
            });
            _savedSources = sources.slice();
            if (updated && typeof _deps.onSettingsUpdated === "function") _deps.onSettingsUpdated(updated);
            if (!opts.silent) _toast(_tt("scraper.settings_saved", null, "已儲存刮削設定"), "success");
            return true;
        } catch {
            // apiCall 會提示驗證錯誤（例如代理 URL 格式錯誤）
            return false;
        } finally {
            if (dom.cfgSaveBtn) dom.cfgSaveBtn.disabled = false;
        }
    }

    async function _updateEhTagDict() {
        if (!_deps) return;
        const dom = _ensureDom();
        if (dom.dictUpdateBtn) dom.dictUpdateBtn.disabled = true;
        if (dom.dictStatusEl) dom.dictStatusEl.textContent = _tt("scraper.dict_updating", null, "正在下載翻譯字典…");
        try {
            const info = await _deps.apiCall("/scraper/ehtag-dict/update", {
                method: "POST",
                timeoutMs: LONG_API_TIMEOUT_MS,
            });
            _renderDictStatus(info);
            _toast(_tt("scraper.dict_updated", null, "翻譯字典更新完成"), "success");
        } catch {
            const fallback = await _deps.apiCall("/scraper/ehtag-dict/status", {
                timeoutMs: FAST_API_TIMEOUT_MS,
            }).catch(() => _lastDictInfo);
            _renderDictStatus(fallback);
        } finally {
            if (dom.dictUpdateBtn) dom.dictUpdateBtn.disabled = false;
        }
    }

    async function _localizeExistingTags() {
        if (!_deps || _isLocalizing) return;
        const dom = _ensureDom();
        _isLocalizing = true;
        if (dom.localizeTagsBtn) {
            dom.localizeTagsBtn.disabled = true;
            _setButtonLabel(dom.localizeTagsBtn, _tt("scraper.localize_tags_running", null, "轉換中…"));
        }
        try {
            const res = await _deps.apiCall("/scraper/localize-tags", {
                method: "POST",
                timeoutMs: LONG_API_TIMEOUT_MS,
            });
            if (res) {
                if (res.dict_status) _renderDictStatus(res.dict_status);
                const renamed = Number(res.renamed) || 0;
                const merged = Number(res.merged) || 0;
                if (renamed + merged > 0) {
                    if (typeof _deps.onTagsLocalized === "function") _deps.onTagsLocalized(res);
                    _toast(
                        _tt(
                            "scraper.localize_tags_done",
                            { renamed, merged },
                            `已完成標籤中文化：更新 ${renamed} 個、合併 ${merged} 個重複標籤`
                        ),
                        "success"
                    );
                } else {
                    _toast(_tt("scraper.localize_tags_noop", null, "目前沒有需要中文化或合併的自訂標籤"), "info");
                }
            }
        } catch {
            // apiCall 已提示錯誤
        } finally {
            _isLocalizing = false;
            if (dom.localizeTagsBtn) {
                dom.localizeTagsBtn.disabled = false;
                _setButtonLabel(dom.localizeTagsBtn, _tt("scraper.localize_tags_btn", null, "立即轉換"));
            }
        }
    }

    function _renderBatchStatus(st) {
        _lastBatchStatus = st || null;
        const dom = _ensureDom();
        if (!st || !dom.batchProgressBox) return;
        const running = st.status === "running" || st.status === "stopping";
        _show(dom.batchStartBtn, running ? "none" : "");
        _show(dom.batchCancelBtn, running ? "" : "none");
        if (dom.batchCancelBtn) dom.batchCancelBtn.disabled = st.status === "stopping" || _isCancelling;
        if (st.status === "idle") { dom.batchProgressBox.style.display = "none"; return; }

        dom.batchProgressBox.style.display = "block";
        const total = Math.max(0, Number(st.total) || 0);
        const current = Math.min(total, Math.max(0, Number(st.current) || 0));
        if (dom.batchProgressFill) dom.batchProgressFill.style.width = `${total > 0 ? Math.round((current / total) * 100) : 0}%`;

        if (dom.batchProgressText) {
            const textMap = {
                running: _tt("scraper.batch_running", { current, total, name: st.current_name || "" }, `刮削中 ${current} / ${total}：${st.current_name || ""}`),
                stopping: _tt("scraper.batch_stopping", null, "正在中止並儲存已完成資料…"),
                completed: _tt("scraper.batch_completed", null, "整庫批次刮削已完成"),
                cancelled: _tt("scraper.batch_cancelled", null, "已中止批次刮削（已完成項目已保留）"),
                error: st.last_error || _tt("scraper.batch_error", null, "批次刮削因錯誤中止"),
            };
            dom.batchProgressText.textContent = textMap[st.status] || "";
        }
        if (dom.batchProgressStats) {
            dom.batchProgressStats.textContent = _tt(
                "scraper.batch_stats",
                { ok: st.succeeded || 0, skip: st.skipped || 0, fail: st.failed || 0 },
                `成功 ${st.succeeded || 0} ・ 略過 ${st.skipped || 0} ・ 失敗 ${st.failed || 0}`
            );
        }
    }

    function stopPolling() {
        _pollActive = false;
        if (_pollTimer !== null) {
            clearTimeout(_pollTimer);
            _pollTimer = null;
        }
    }

    const _scheduleNextPoll = () => { if (_pollActive) _pollTimer = setTimeout(_pollBatchOnce, BATCH_POLL_INTERVAL_MS); };
    const _startBatchPolling = () => { stopPolling(); _pollActive = true; _scheduleNextPoll(); };

    async function _pollBatchOnce() {
        _pollTimer = null;
        if (!_pollActive || !_deps) return;
        try {
            const st = await _deps.apiCall("/scraper/batch/status", { timeoutMs: FAST_API_TIMEOUT_MS });
            if (!_pollActive) return;
            if (st) {
                _renderBatchStatus(st);
                if (st.status === "running" || st.status === "stopping") {
                    _wasRunning = true;
                    _scheduleNextPoll();
                    return;
                }
                if (_wasRunning) {
                    _wasRunning = false;
                    if (typeof _deps.onBatchFinished === "function") _deps.onBatchFinished(st);
                }
            }
        } catch (err) {
            if (err && err.authRequired) {
                stopPolling();
                return;
            }
            if (_pollActive) _scheduleNextPoll();
            return;
        }
        stopPolling();
    }

    async function _startBatchScrape() {
        if (!_deps || _isStarting) return;
        const dom = _ensureDom();
        _isStarting = true;
        if (dom.batchStartBtn) dom.batchStartBtn.disabled = true;
        try {
            const saved = await _saveScraperSettings({ silent: true });
            if (!saved) return;
            const force = Boolean(dom.batchForce && dom.batchForce.checked);
            const st = await _deps.apiCall("/scraper/batch/start", {
                method: "POST",
                body: JSON.stringify({ force }),
                timeoutMs: FAST_API_TIMEOUT_MS,
            });
            if (st) {
                _wasRunning = true;
                _renderBatchStatus(st);
                _startBatchPolling();
            }
        } catch {
            // apiCall 會提示錯誤（如無漫畫或正在掃描）
        } finally {
            _isStarting = false;
            if (dom.batchStartBtn) dom.batchStartBtn.disabled = false;
        }
    }

    async function _cancelBatchScrape() {
        if (!_deps || _isCancelling) return;
        const dom = _ensureDom();
        _isCancelling = true;
        if (dom.batchCancelBtn) dom.batchCancelBtn.disabled = true;
        let recovered = false;
        try {
            const st = await _deps.apiCall("/scraper/batch/cancel", {
                method: "POST",
                timeoutMs: FAST_API_TIMEOUT_MS,
            });
            if (st) {
                _isCancelling = false;
                _renderBatchStatus(st);
                if (st.status === "stopping" && !_pollActive) _startBatchPolling();
                recovered = true;
            }
        } catch {
            // 中止請求失敗時於 finally 恢復按鈕可點擊，避免永久卡死
        } finally {
            _isCancelling = false;
            if (!recovered && dom.batchCancelBtn) {
                dom.batchCancelBtn.disabled = false;
            }
        }
    }

    function refreshLocale() {
        if (_lastDictInfo) _renderDictStatus(_lastDictInfo);
        if (_lastBatchStatus) _renderBatchStatus(_lastBatchStatus);
        const dom = _ensureDom();
        if (dom.localizeTagsBtn && !_isLocalizing) {
            _setButtonLabel(dom.localizeTagsBtn, _tt("scraper.localize_tags_btn", null, "立即轉換"));
        }
    }

    function init(deps) {
        _deps = deps;
        const dom = _ensureDom();
        _syncSourceChipStates(dom);
        dom.cfgSources.forEach((cb) => _on(cb, "change", _onSourceCheckboxChange));
        [
            ["cfgSaveBtn", () => _saveScraperSettings()],
            ["dictUpdateBtn", _updateEhTagDict],
            ["localizeTagsBtn", _localizeExistingTags],
            ["batchStartBtn", _startBatchScrape],
            ["batchCancelBtn", _cancelBatchScrape],
        ].forEach(([k, fn]) => _on(dom[k], "click", fn));
    }

    window.ScraperSettings = {
        init,
        onSettingsOpen: _loadSettingsPanelState,
        onSettingsClose: stopPolling,
        stopPolling,
        refreshLocale,
    };
})();
