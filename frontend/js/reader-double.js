/**
 * SC-Viewer 閱讀器雙頁顯示與 3D 翻頁動畫模組
 * 支援首頁半邊／雙邊、RTL／LTR 閱讀方向、相鄰跨頁預載與 GPU 合成器 3D 翻頁動畫。
 * 純 Vanilla JS、IIFE 封裝，僅暴露 window.ReaderDouble（符合 G1 / J1 / J3 / J5）。
 */

(function () {
    "use strict";

    /** 3D 翻頁動畫時長（毫秒；須與 style.css 的 --reader-flip-duration 同值） */
    var FLIP_DURATION_MS = 420;
    /** animationend 未觸發時的安全保底寬限（毫秒） */
    var FLIP_FALLBACK_EXTRA_MS = 180;
    /** 圖片尺寸尚未可得時的預設漫畫寬高比（約 B5/A5 比例） */
    var DEFAULT_ASPECT_RATIO = 0.707;
    /** 雙頁模式相鄰預載跨頁偏移（優先向後兩組、向前一組） */
    var PRELOAD_SPREAD_OFFSETS = [1, 2, -1];

    // ==================================================================
    // 純函式：雙頁配對、槽位分配與翻頁規劃
    // ==================================================================

    /** 依總頁數與首頁單雙設定建立跨頁清單 */
    function buildSpreads(totalPages, firstPageSingle) {
        if (typeof totalPages !== "number" || totalPages <= 0) return [];
        var spreads = [];
        var startIdx = 0;
        if (firstPageSingle) {
            spreads.push({ pages: [0] });
            startIdx = 1;
        }
        for (var i = startIdx; i < totalPages; i += 2) {
            spreads.push({ pages: i + 1 < totalPages ? [i, i + 1] : [i] });
        }
        return spreads;
    }

    /** 根據 0-based 頁碼索引反查所屬跨頁索引 */
    function findSpreadIndexForPage(pageIndex, totalPages, firstPageSingle) {
        if (typeof totalPages !== "number" || totalPages <= 0) return 0;
        var clamped = Math.max(0, Math.min(Math.floor(pageIndex || 0), totalPages - 1));
        if (firstPageSingle) {
            return clamped === 0 ? 0 : Math.floor((clamped + 1) / 2);
        }
        return Math.floor(clamped / 2);
    }

    /**
     * 決定指定跨頁在畫面左／右半邊要顯示的頁碼索引：
     * - 雙頁跨頁：RTL 為 [後頁 | 先頁]；LTR 為 [先頁 | 後頁]
     * - 首頁半邊單頁（封面）：RTL 置於書脊左側（翻向左→右開書）；LTR 置於書脊右側
     * - 尾頁落單單頁：RTL 置於右側；LTR 置於左側
     */
    function getSpreadSlots(spread, direction, firstPageSingle) {
        if (!spread || !Array.isArray(spread.pages) || spread.pages.length === 0) {
            return { left: null, right: null };
        }
        var isRtl = direction !== "ltr";
        if (spread.pages.length >= 2) {
            return isRtl
                ? { left: spread.pages[1], right: spread.pages[0] }
                : { left: spread.pages[0], right: spread.pages[1] };
        }
        var singleIdx = spread.pages[0];
        var isCoverHalf = Boolean(firstPageSingle) && singleIdx === 0;
        if (isCoverHalf) {
            return isRtl ? { left: singleIdx, right: null } : { left: null, right: singleIdx };
        }
        return isRtl ? { left: null, right: singleIdx } : { left: singleIdx, right: null };
    }

    /** 計算左右鍵／左右點擊區在指定閱讀方向下的跨頁步進值（+1 下一組 / -1 上一組） */
    function getDirectionalStep(side, direction) {
        var isRtl = direction !== "ltr";
        return side === "left" ? (isRtl ? 1 : -1) : (isRtl ? -1 : 1);
    }

    /** 規劃 3D 翻頁動畫的四張面圖分配（底層左／右、翻動書頁正面／背面） */
    function computeFlipPlan(oldSlots, newSlots, navDelta, direction) {
        var isRtl = direction !== "ltr";
        if ((isRtl && navDelta > 0) || (!isRtl && navDelta < 0)) {
            return { flipDirection: "left-to-right", underLeft: newSlots.left, underRight: oldSlots.right, leafFront: oldSlots.left, leafBack: newSlots.right };
        }
        return { flipDirection: "right-to-left", underLeft: oldSlots.left, underRight: newSlots.right, leafFront: oldSlots.right, leafBack: newSlots.left };
    }

    /** 計算圖片在單側半槽內的精確 contain 顯示像素尺寸 */
    function computeContainedSize(natW, natH, slotW, slotH) {
        if (!(slotW > 0) || !(slotH > 0)) return { width: 0, height: 0 };
        var ar = (natW > 0 && natH > 0) ? (natW / natH) : DEFAULT_ASPECT_RATIO;
        return {
            width: Math.max(1, Math.round(Math.min(slotW, slotH * ar))),
            height: Math.max(1, Math.round(Math.min(slotH, slotW / ar))),
        };
    }

    /** 取得目前跨頁周圍欲背景預載的頁面索引清單（去重保序） */
    function getSpreadPreloadIndices(spreads, spreadIdx) {
        if (!Array.isArray(spreads) || spreads.length <= 1) return [];
        var indices = [];
        for (var i = 0; i < PRELOAD_SPREAD_OFFSETS.length; i += 1) {
            var target = spreadIdx + PRELOAD_SPREAD_OFFSETS[i];
            if (target < 0 || target >= spreads.length) continue;
            var pages = spreads[target].pages;
            for (var j = 0; j < pages.length; j += 1) {
                if (indices.indexOf(pages[j]) === -1) indices.push(pages[j]);
            }
        }
        return indices;
    }

    // ==================================================================
    // DOM 狀態與動畫生命週期管理
    // ==================================================================

    var dom = null;
    var currentSlots = { left: null, right: null };
    var currentSlotMeta = { left: null, right: null };
    var flipTimer = null;
    var flipRafId = null;
    var flipEndTarget = null;
    var flipEndHandler = null;
    var flipPendingMeta = null;
    var flipSeq = 0;
    var flipping = false;

    /** 快取雙頁模式 DOM 節點（J2） */
    function _ensureDom() {
        if (dom) return dom;
        if (typeof document === "undefined") return null;
        var spreadEl = document.getElementById("reader-spread");
        if (!spreadEl) return null;
        dom = {
            spread: spreadEl,
            stage: document.getElementById("reader-spread-stage"),
            base: spreadEl.querySelector(".reader-spread-base"),
            leftHalf: document.getElementById("reader-spread-left"),
            leftBox: document.getElementById("reader-spread-left-box"),
            leftImg: document.getElementById("reader-spread-left-img"),
            rightHalf: document.getElementById("reader-spread-right"),
            rightBox: document.getElementById("reader-spread-right-box"),
            rightImg: document.getElementById("reader-spread-right-img"),
            flipLayer: document.getElementById("reader-flip-layer"),
        };
        return dom;
    }

    /** 使用者是否於作業系統啟用減少動態效果 */
    function prefersReducedMotion() {
        return !!(typeof window !== "undefined" && window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    }

    /** 立即結束並清理進行中的 3D 翻頁動畫（J3：釋放計時器、rAF、監聽器與暫時 DOM） */
    function cancelFlip() {
        flipSeq += 1;
        if (flipTimer !== null) { clearTimeout(flipTimer); flipTimer = null; }
        if (flipRafId !== null && typeof cancelAnimationFrame === "function") {
            cancelAnimationFrame(flipRafId);
            flipRafId = null;
        }
        if (flipEndTarget && flipEndHandler) {
            flipEndTarget.removeEventListener("animationend", flipEndHandler);
            flipEndTarget = null;
            flipEndHandler = null;
        }
        flipping = false;
        var pending = flipPendingMeta;
        flipPendingMeta = null;
        var d = _ensureDom();
        if (!d) return;
        if (pending) _paintStaticSpread(pending);
        if (d.flipLayer) {
            d.flipLayer.classList.remove("is-preparing", "is-active");
            d.flipLayer.innerHTML = "";
        }
        if (d.base) d.base.style.visibility = "";
    }

    function isFlipping() { return flipping; }

    /** 將單側靜態頁面套用到 DOM（null 代表留空半邊） */
    function _applyStaticHalf(boxEl, imgEl, meta) {
        if (!boxEl || !imgEl) return;
        if (!meta || !meta.url) {
            boxEl.style.display = "none";
            boxEl.style.removeProperty("--page-ar");
            imgEl.removeAttribute("src");
            imgEl.alt = "";
            return;
        }
        var ar = (meta.natW > 0 && meta.natH > 0) ? (meta.natW / meta.natH) : DEFAULT_ASPECT_RATIO;
        boxEl.style.setProperty("--page-ar", String(ar));
        boxEl.style.display = "";
        imgEl.decoding = "sync";
        imgEl.alt = meta.alt || "";
        imgEl.src = meta.url;
    }

    function _paintStaticSpread(metaPair) {
        var d = _ensureDom();
        if (!d) return;
        _applyStaticHalf(d.leftBox, d.leftImg, metaPair.left);
        _applyStaticHalf(d.rightBox, d.rightImg, metaPair.right);
    }

    /** 建立 3D 翻頁動畫內單一頁面槽位容器（含圖片、書脊陰影與光影層，共用輔助符合 G5） */
    function _buildFlipSlot(slotClass, meta, slotW, slotH, spineSide, shadeClass, imgs) {
        var container = document.createElement("div");
        container.className = slotClass;
        if (!meta || !meta.url) return container;

        var box = document.createElement("div");
        box.className = "reader-flip-page-box";
        var size = computeContainedSize(meta.natW, meta.natH, slotW, slotH);
        box.style.width = size.width + "px";
        box.style.height = size.height + "px";

        var img = document.createElement("img");
        img.className = "reader-spread-img";
        img.decoding = "sync";
        img.src = meta.url;
        img.alt = "";
        if (imgs) imgs.push(img);
        box.appendChild(img);

        var spine = document.createElement("span");
        spine.className = "reader-spine-shadow reader-spine-shadow-" + spineSide;
        box.appendChild(spine);

        if (shadeClass) {
            var shade = document.createElement("span");
            shade.className = shadeClass;
            box.appendChild(shade);
        }
        container.appendChild(box);
        return container;
    }

    function _findMetaByIndex(pageIndex, prevMeta, newMeta) {
        if (pageIndex === null || pageIndex === undefined) return null;
        if (newMeta.left && newMeta.left.index === pageIndex) return newMeta.left;
        if (newMeta.right && newMeta.right.index === pageIndex) return newMeta.right;
        if (prevMeta.left && prevMeta.left.index === pageIndex) return prevMeta.left;
        if (prevMeta.right && prevMeta.right.index === pageIndex) return prevMeta.right;
        return null;
    }

    /** 播放 3D 翻頁動畫：先等待 4 張翻頁圖解碼並提交 0° 首幀，再啟動動畫並以 animationend 收尾 */
    function _playFlipAnimation(plan, prevMeta, newMeta) {
        var d = _ensureDom();
        if (!d || !d.flipLayer || !d.leftHalf || !d.base) {
            _paintStaticSpread(newMeta);
            return;
        }
        var slotW = d.leftHalf.clientWidth;
        var slotH = d.leftHalf.clientHeight;
        if (!(slotW > 0) || !(slotH > 0)) {
            _paintStaticSpread(newMeta);
            return;
        }

        var ulMeta = _findMetaByIndex(plan.underLeft, prevMeta, newMeta);
        var urMeta = _findMetaByIndex(plan.underRight, prevMeta, newMeta);
        var frontMeta = _findMetaByIndex(plan.leafFront, prevMeta, newMeta);
        var backMeta = _findMetaByIndex(plan.leafBack, prevMeta, newMeta);
        if (!frontMeta && !backMeta) {
            _paintStaticSpread(newMeta);
            return;
        }

        var isL2R = plan.flipDirection === "left-to-right";
        var scene = document.createElement("div");
        scene.className = "reader-flip-scene " + (isL2R ? "flip-l2r" : "flip-r2l");
        var flipImgs = [];

        scene.appendChild(_buildFlipSlot(
            "reader-flip-under reader-flip-under-left", ulMeta, slotW, slotH, "left",
            isL2R ? "reader-flip-cast-shadow cast-reveal-left" : "reader-flip-cast-shadow cast-cover-left",
            flipImgs
        ));
        scene.appendChild(_buildFlipSlot(
            "reader-flip-under reader-flip-under-right", urMeta, slotW, slotH, "right",
            isL2R ? "reader-flip-cast-shadow cast-cover-right" : "reader-flip-cast-shadow cast-reveal-right",
            flipImgs
        ));

        var leafEl = document.createElement("div");
        leafEl.className = "reader-flip-leaf";
        leafEl.appendChild(_buildFlipSlot(
            "reader-flip-face reader-flip-face-front", frontMeta, slotW, slotH,
            isL2R ? "left" : "right", "reader-flip-leaf-shade shade-front", flipImgs
        ));
        leafEl.appendChild(_buildFlipSlot(
            "reader-flip-face reader-flip-face-back", backMeta, slotW, slotH,
            isL2R ? "right" : "left", "reader-flip-leaf-shade shade-back", flipImgs
        ));
        scene.appendChild(leafEl);

        var seq = ++flipSeq;
        flipping = true;
        flipPendingMeta = newMeta;
        d.flipLayer.innerHTML = "";
        d.flipLayer.appendChild(scene);
        d.flipLayer.classList.remove("is-active");
        d.flipLayer.classList.add("is-preparing");

        function launchCssAnim() {
            flipRafId = null;
            if (seq !== flipSeq) return;
            flipEndTarget = leafEl;
            flipEndHandler = function (e) {
                if ((e && e.target !== leafEl) || seq !== flipSeq) return;
                cancelFlip();
            };
            leafEl.addEventListener("animationend", flipEndHandler);
            scene.classList.add("is-playing");
            flipTimer = setTimeout(cancelFlip, FLIP_DURATION_MS + FLIP_FALLBACK_EXTRA_MS);
        }

        function startPlayback() {
            if (seq !== flipSeq) return;
            _paintStaticSpread(newMeta);
            flipPendingMeta = null;
            d.base.style.visibility = "hidden";
            d.flipLayer.classList.remove("is-preparing");
            d.flipLayer.classList.add("is-active");
            if (typeof requestAnimationFrame === "function") {
                // 雙 rAF 確保 0° 起始幀與解碼紋理已提交光柵化後再開轉，杜絕透明遮罩空翻
                flipRafId = requestAnimationFrame(function () {
                    if (seq !== flipSeq) return;
                    flipRafId = requestAnimationFrame(launchCssAnim);
                });
            } else {
                launchCssAnim();
            }
        }

        if (typeof window !== "undefined" && window.ReaderPreloader && window.ReaderPreloader.decodeImages) {
            window.ReaderPreloader.decodeImages(flipImgs, startPlayback);
        } else {
            startPlayback();
        }
    }

    /** 建立單側圖片中繼資料（供靜態渲染與翻頁動畫計算尺寸） */
    function _makeSlotMeta(pageIdx, url, imgObj, opts) {
        if (pageIdx === null || !url || !imgObj) return null;
        return {
            index: pageIdx,
            url: url,
            natW: imgObj.naturalWidth || 0,
            natH: imgObj.naturalHeight || 0,
            alt: opts.buildAlt ? opts.buildAlt(pageIdx, opts.pages[pageIdx]) : "",
        };
    }

    /** 載入並渲染指定跨頁（整合 ReaderPreloader 離屏解碼與 3D 翻頁動畫） */
    function renderSpread(opts) {
        if (!opts || !Array.isArray(opts.pages) || opts.pages.length === 0) return null;
        var d = _ensureDom();
        if (!d) return null;

        if (flipping) cancelFlip();

        var spreads = buildSpreads(opts.pages.length, Boolean(opts.firstPageSingle));
        if (spreads.length === 0) return null;

        var safeIdx = Math.max(0, Math.min(opts.spreadIndex || 0, spreads.length - 1));
        var spread = spreads[safeIdx];
        var direction = opts.direction === "ltr" ? "ltr" : "rtl";
        var newSlots = getSpreadSlots(spread, direction, Boolean(opts.firstPageSingle));

        var prevSlots = { left: currentSlots.left, right: currentSlots.right };
        var prevMeta = { left: currentSlotMeta.left, right: currentSlotMeta.right };
        var hasPrev = prevSlots.left !== null || prevSlots.right !== null;
        var changed = prevSlots.left !== newSlots.left || prevSlots.right !== newSlots.right;
        var navDelta = typeof opts.navDelta === "number" ? opts.navDelta : 0;
        var shouldAnimate = Boolean(
            opts.animate && opts.animEnabled !== false && navDelta !== 0 && hasPrev && changed && !prefersReducedMotion()
        );

        var leftUrl = newSlots.left !== null ? opts.buildPageUrl(newSlots.left) : null;
        var rightUrl = newSlots.right !== null ? opts.buildPageUrl(newSlots.right) : null;
        var urlsToLoad = [];
        if (leftUrl) urlsToLoad.push(leftUrl);
        if (rightUrl) urlsToLoad.push(rightUrl);

        if (typeof opts.onBeforeLoad === "function") opts.onBeforeLoad();

        function commitLoaded(imageMap, failedUrls) {
            var newMeta = {
                left: _makeSlotMeta(newSlots.left, leftUrl, leftUrl ? imageMap[leftUrl] : null, opts),
                right: _makeSlotMeta(newSlots.right, rightUrl, rightUrl ? imageMap[rightUrl] : null, opts),
            };
            currentSlots = { left: newSlots.left, right: newSlots.right };
            currentSlotMeta = newMeta;

            if (shouldAnimate) {
                _playFlipAnimation(computeFlipPlan(prevSlots, newSlots, navDelta, direction), prevMeta, newMeta);
            } else {
                _paintStaticSpread(newMeta);
            }

            if (typeof window !== "undefined" && window.ReaderPreloader && window.ReaderPreloader.preloadUrls) {
                var preloadUrls = getSpreadPreloadIndices(spreads, safeIdx).map(opts.buildPageUrl);
                window.ReaderPreloader.preloadUrls(preloadUrls);
            }
            if (typeof opts.onLoaded === "function") {
                opts.onLoaded({ spread: spread, spreadIndex: safeIdx, totalSpreads: spreads.length, slots: newSlots, failedUrls: failedUrls || [] });
            }
        }

        if (typeof window !== "undefined" && window.ReaderPreloader && window.ReaderPreloader.loadPages) {
            window.ReaderPreloader.loadPages(urlsToLoad, {
                onReady: function (imageMap, _wasInstant, failedUrls) { commitLoaded(imageMap, failedUrls); },
                onError: function () { if (typeof opts.onError === "function") opts.onError(); },
            });
        } else {
            var fallbackMap = {};
            if (leftUrl) fallbackMap[leftUrl] = { naturalWidth: 0, naturalHeight: 0 };
            if (rightUrl) fallbackMap[rightUrl] = { naturalWidth: 0, naturalHeight: 0 };
            commitLoaded(fallbackMap, []);
        }

        return { spread: spread, spreadIndex: safeIdx, totalSpreads: spreads.length, slots: newSlots };
    }

    /** 套用雙頁舞台縮放與平移 transform */
    function applyTransform(zoom, panX, panY) {
        var d = _ensureDom();
        if (!d || !d.stage) return;
        if (zoom <= 1.01 && Math.abs(panX) < 1 && Math.abs(panY) < 1) {
            d.stage.style.transform = "";
            d.stage.classList.remove("zoomed", "dragging", "no-transition");
        } else {
            d.stage.style.transform = "scale(" + zoom + ") translate(" + (panX / zoom) + "px, " + (panY / zoom) + "px)";
            d.stage.classList.add("zoomed");
        }
    }

    /** 切換拖曳平移時的即時樣式類別 */
    function setDragging(dragging) {
        var d = _ensureDom();
        if (!d || !d.stage) return;
        d.stage.classList.toggle("dragging", Boolean(dragging));
        d.stage.classList.toggle("no-transition", Boolean(dragging));
    }

    /** 清除雙頁模式畫面與內部狀態（關閉閱讀器或切離雙頁模式時呼叫） */
    function reset() {
        flipPendingMeta = null;
        cancelFlip();
        currentSlots = { left: null, right: null };
        currentSlotMeta = { left: null, right: null };
        var d = _ensureDom();
        if (!d) return;
        _applyStaticHalf(d.leftBox, d.leftImg, null);
        _applyStaticHalf(d.rightBox, d.rightImg, null);
        if (d.stage) {
            d.stage.style.transform = "";
            d.stage.classList.remove("zoomed", "dragging", "no-transition");
        }
    }

    var api = {
        FLIP_DURATION_MS: FLIP_DURATION_MS,
        buildSpreads: buildSpreads,
        findSpreadIndexForPage: findSpreadIndexForPage,
        getSpreadSlots: getSpreadSlots,
        getDirectionalStep: getDirectionalStep,
        computeFlipPlan: computeFlipPlan,
        computeContainedSize: computeContainedSize,
        getSpreadPreloadIndices: getSpreadPreloadIndices,
        prefersReducedMotion: prefersReducedMotion,
        isFlipping: isFlipping,
        cancelFlip: cancelFlip,
        renderSpread: renderSpread,
        applyTransform: applyTransform,
        setDragging: setDragging,
        reset: reset,
    };

    if (typeof window !== "undefined") window.ReaderDouble = api;
    if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
