/**
 * SC-Viewer 閱讀器單頁微景深呼吸切換（Depth Crossfade）動畫模組
 * ===============================================================
 * 在單頁翻頁模式下提供克制且具方向感的微景深呼吸過渡：
 * - 往後翻（下一頁）：舊頁輕微退後失焦淡出，新頁由微前景對焦淡入
 * - 往前翻（上一頁）：方向鏡像對稱，舊頁輕微前景失焦淡出，新頁由微景深對焦淡入
 *
 * 設計原則：
 * - 解碼就緒＋雙 rAF 提交首幀後才啟動 CSS 動畫，杜絕白閃／透明空幀
 * - 支援快速連翻即時收尾（cancelTransition），並自動尊重 prefers-reduced-motion
 * - 純 Vanilla JS、IIFE 封裝，僅暴露 window.ReaderSingle（符合 G1 / J1 / J2 / J3 / J5）
 */

(function () {
    "use strict";

    /** 微景深呼吸切換時長（毫秒；須與 style.css 的 --reader-depth-duration 同值） */
    var TRANSITION_DURATION_MS = 280;

    /** animationend 未觸發時的安全保底寬限（毫秒） */
    var FALLBACK_EXTRA_MS = 160;

    // ==================================================================
    // 純函式：翻頁動畫規劃
    // ==================================================================

    /**
     * 計算單頁微景深呼吸切換計畫
     * @param {string|null} prevUrl
     * @param {string|null} nextUrl
     * @param {number} navDelta - +1 下一頁 / -1 上一頁
     * @returns {{ direction: "forward"|"backward", leavingUrl: string, enteringUrl: string } | null}
     */
    function computeDepthPlan(prevUrl, nextUrl, navDelta) {
        if (!prevUrl || !nextUrl || typeof prevUrl !== "string" || typeof nextUrl !== "string") {
            return null;
        }
        if (prevUrl === nextUrl) return null;
        if (typeof navDelta !== "number" || navDelta === 0) return null;
        return {
            direction: navDelta > 0 ? "forward" : "backward",
            leavingUrl: prevUrl,
            enteringUrl: nextUrl,
        };
    }

    // ==================================================================
    // DOM 狀態與動畫生命週期管理
    // ==================================================================

    var dom = null;
    var transitionTimer = null;
    var transitionRafId = null;
    var animEndTarget = null;
    var animEndHandler = null;
    var pendingCommit = null;
    var transitionSeq = 0;
    var transitioning = false;

    /** 快取單頁動畫疊層與主圖節點（J2） */
    function _ensureDom() {
        if (dom) return dom;
        if (typeof document === "undefined") return null;
        var layer = document.getElementById("reader-single-transition");
        var img = document.getElementById("reader-image");
        if (!layer || !img) return null;
        dom = {
            layer: layer,
            image: img,
        };
        return dom;
    }

    /** 使用者是否於作業系統啟用減少動態效果 */
    function prefersReducedMotion() {
        return !!(
            typeof window !== "undefined" &&
            window.matchMedia &&
            window.matchMedia("(prefers-reduced-motion: reduce)").matches
        );
    }

    /** 是否正在播放微景深切換動畫 */
    function isTransitioning() {
        return transitioning;
    }

    /**
     * 立即結束並清理進行中的微景深切換動畫（J3：釋放計時器、rAF、監聽器與暫時 DOM）
     * @param {boolean} [skipCommit=false] - 關閉閱讀器或切模式重設時可略過補刷靜態圖
     */
    function cancelTransition(skipCommit) {
        transitionSeq += 1;
        if (transitionTimer !== null) {
            clearTimeout(transitionTimer);
            transitionTimer = null;
        }
        if (transitionRafId !== null && typeof cancelAnimationFrame === "function") {
            cancelAnimationFrame(transitionRafId);
            transitionRafId = null;
        }
        if (animEndTarget && animEndHandler) {
            animEndTarget.removeEventListener("animationend", animEndHandler);
            animEndTarget = null;
            animEndHandler = null;
        }
        transitioning = false;

        var commitFn = pendingCommit;
        pendingCommit = null;

        var d = _ensureDom();
        if (!skipCommit && typeof commitFn === "function") {
            commitFn();
        }
        if (!d) return;

        d.layer.classList.remove("is-preparing", "is-active");
        d.layer.innerHTML = "";
        if (!skipCommit && d.image.getAttribute("src")) {
            d.image.style.visibility = "";
        }
    }

    /**
     * 播放單頁微景深呼吸切換動畫（Depth Crossfade）
     * @param {object} opts
     * @param {string} opts.prevUrl - 退場舊頁 URL
     * @param {string} opts.nextUrl - 進場新頁 URL
     * @param {number} opts.navDelta - +1 下一頁 / -1 上一頁
     * @param {boolean} [opts.animEnabled=true] - 設定開關是否啟用動畫
     * @param {function(): void} opts.onCommitStatic - 更新底層靜態 #reader-image 的回呼
     * @returns {boolean} 是否實際啟動動畫（false 代表已直接同步提交靜態圖）
     */
    function playTransition(opts) {
        if (!opts || typeof opts.onCommitStatic !== "function") return false;

        var d = _ensureDom();
        var plan = computeDepthPlan(opts.prevUrl, opts.nextUrl, opts.navDelta);
        var shouldAnimate = Boolean(
            d &&
            plan &&
            opts.animEnabled !== false &&
            !prefersReducedMotion()
        );

        if (!shouldAnimate) {
            cancelTransition(true);
            opts.onCommitStatic();
            if (d && d.image) d.image.style.visibility = "";
            return false;
        }

        // 快速連翻：先收尾前段動畫（不顯示過時中間幀），再播新段
        if (transitioning) {
            cancelTransition(true);
        }

        var scene = document.createElement("div");
        scene.className = "reader-depth-scene depth-" + plan.direction;

        var leavingImg = document.createElement("img");
        leavingImg.className = "reader-depth-img is-leaving";
        leavingImg.decoding = "sync";
        leavingImg.alt = "";
        leavingImg.src = plan.leavingUrl;

        var enteringImg = document.createElement("img");
        enteringImg.className = "reader-depth-img is-entering";
        enteringImg.decoding = "sync";
        enteringImg.alt = "";
        enteringImg.src = plan.enteringUrl;

        scene.appendChild(leavingImg);
        scene.appendChild(enteringImg);

        var seq = ++transitionSeq;
        transitioning = true;
        pendingCommit = opts.onCommitStatic;

        d.layer.innerHTML = "";
        d.layer.appendChild(scene);
        d.layer.classList.remove("is-active");
        d.layer.classList.add("is-preparing");

        function launchCssAnim() {
            transitionRafId = null;
            if (seq !== transitionSeq) return;
            animEndTarget = enteringImg;
            animEndHandler = function (e) {
                if ((e && e.target !== enteringImg) || seq !== transitionSeq) return;
                cancelTransition(false);
            };
            enteringImg.addEventListener("animationend", animEndHandler);
            scene.classList.add("is-playing");
            transitionTimer = setTimeout(function () {
                if (seq !== transitionSeq) return;
                cancelTransition(false);
            }, TRANSITION_DURATION_MS + FALLBACK_EXTRA_MS);
        }

        function startPlayback() {
            if (seq !== transitionSeq) return;
            var commitFn = pendingCommit;
            pendingCommit = null;
            if (typeof commitFn === "function") {
                commitFn();
            }
            d.image.style.visibility = "hidden";
            d.layer.classList.remove("is-preparing");
            d.layer.classList.add("is-active");

            if (typeof requestAnimationFrame === "function") {
                // 雙 rAF 確保 0% 起始幀與解碼紋理已提交光柵化後再開播，避免跳幀或閃黑
                transitionRafId = requestAnimationFrame(function () {
                    if (seq !== transitionSeq) return;
                    transitionRafId = requestAnimationFrame(launchCssAnim);
                });
            } else {
                launchCssAnim();
            }
        }

        if (typeof window !== "undefined" && window.ReaderPreloader && window.ReaderPreloader.decodeImages) {
            window.ReaderPreloader.decodeImages([leavingImg, enteringImg], startPlayback);
        } else {
            startPlayback();
        }

        return true;
    }

    /** 重設單頁動畫狀態（關閉閱讀器或切換閱讀模式時呼叫） */
    function reset() {
        cancelTransition(true);
    }

    // ==================================================================
    // 公開 API
    // ==================================================================
    var api = {
        TRANSITION_DURATION_MS: TRANSITION_DURATION_MS,
        computeDepthPlan: computeDepthPlan,
        prefersReducedMotion: prefersReducedMotion,
        isTransitioning: isTransitioning,
        playTransition: playTransition,
        cancelTransition: cancelTransition,
        reset: reset,
    };

    if (typeof window !== "undefined") {
        window.ReaderSingle = api;
    }
    if (typeof module !== "undefined" && module.exports) {
        module.exports = api;
    }
})();
