"""
SC-Viewer P3（Linux NAS / Docker 強化）單元測試
================================================
涵蓋：
1. P3-1：POST /api/rescan 非同步 202 回應、預設增量掃描 vs full、併發防重入、scan_generation
2. P3-2：SCVIEWER_AUTO_SCAN_INTERVAL_MIN 解析、無變更零動作跳過、外部新增自動增量同步
3. P3-3：GET /api/manga/{id}/page/{idx} 圖片壓縮檔位、WebP/JPEG 協商、動態 GIF 旁路、
         ZIP 與 PDF 轉檔快取、LRU 淘汰與孤兒清理、reader_image_quality 設定驗證
4. P3-5：docker-entrypoint.sh（LF 換行與非 root 降權防呆）、Dockerfile 與 docker-compose.yml
"""

import io
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import backend.main as main_mod
from backend import paths as paths_mod
from backend.pdf import _PDF_AVAILABLE
from backend.scan_cache import ScanCacheManager
from backend.scanner import MangaScanner
from backend.thumbnail import ThumbnailManager, supports_webp


def _save_test_image(path: Path, size=(2400, 1600), color=(40, 120, 200), fmt="PNG") -> None:
    """建立測試用純色／漸層高解析度圖片，避免壓縮比過小看不出差異。"""
    img = Image.new("RGB", size, color)
    # 畫上條紋讓 PNG 體積大於 150KB（避免觸發小檔旁路）
    px = img.load()
    for y in range(0, size[1], 4):
        for x in range(0, size[0], 4):
            px[x, y] = ((x * 7) % 256, (y * 11) % 256, ((x + y) * 3) % 256)
    img.save(path, fmt)


def _make_animated_gif(path: Path) -> None:
    """建立 2 幀動態 GIF 以驗證智慧旁路不破壞動畫。"""
    f1 = Image.new("RGB", (600, 400), (255, 0, 0))
    f2 = Image.new("RGB", (600, 400), (0, 0, 255))
    f1.save(path, format="GIF", save_all=True, append_images=[f2], duration=100, loop=0)


def _make_test_pdf(path: Path) -> None:
    """以 Pillow 建立單頁 PDF 檔案供 PDF 轉檔端點測試。"""
    img = Image.new("RGB", (1800, 2400), (230, 220, 200))
    img.save(path, "PDF", resolution=100.0)


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """隔離漫畫根目錄、縮圖快取、掃描快取與設定狀態。"""
    manga_root = tmp_path / "manga"
    manga_root.mkdir()
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    scan_cache_file = tmp_path / "scan_cache.json"

    thumb_mgr = ThumbnailManager(cache_dir=cache_dir)
    scan_cache = ScanCacheManager(cache_file=scan_cache_file)

    monkeypatch.setattr(main_mod, "thumbnail_mgr", thumb_mgr)
    monkeypatch.setattr(main_mod, "scan_cache_mgr", scan_cache)
    monkeypatch.setattr(main_mod, "_current_root", str(manga_root.resolve()))
    monkeypatch.setattr(main_mod, "_manga_list", [])
    monkeypatch.setattr(main_mod, "_scan_state", main_mod._ScanState())
    main_mod.page_cache_mgr.clear()

    # 測試不觸發啟動背景掃描（避免干擾各測試案例的初始狀態）
    async def _noop_startup():
        return None

    monkeypatch.setattr(main_mod, "_background_startup_scan", _noop_startup)
    return manga_root, thumb_mgr, scan_cache


def _wait_scan_idle(client: TestClient, timeout: float = 5.0) -> dict:
    """等待背景掃描結束並回傳最終 /api/status。"""
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        resp = client.get("/api/status")
        assert resp.status_code == 200
        last = resp.json()
        if last["scan_state"] == "idle":
            return last
        time.sleep(0.05)
    raise AssertionError(f"背景掃描未於 {timeout}s 內完成：{last}")


# ==================================================================
# P3-1：非同步 /api/rescan（202）+ 增量／完整雙模式
# ==================================================================
def test_rescan_async_202_incremental_and_full(isolated_env):
    manga_root, _, _ = isolated_env
    book1 = manga_root / "MangaA"
    book1.mkdir()
    _save_test_image(book1 / "001.png", size=(400, 600))

    with TestClient(main_mod.app) as client:
        # 第一次增量重掃（尚無快取會自動完整建立）
        r1 = client.post("/api/rescan")
        assert r1.status_code == 202
        body1 = r1.json()
        assert body1["accepted"] is True
        assert body1["already_running"] is False
        assert body1["mode"] == "incremental"

        st1 = _wait_scan_idle(client)
        assert st1["manga_count"] == 1
        assert st1["scan_generation"] >= 1
        assert st1["last_scan_error"] is None
        assert st1["last_scan_mode"] == "incremental"
        gen1 = st1["scan_generation"]

        # 外部新增第二部漫畫，再次呼叫預設增量重掃
        book2 = manga_root / "MangaB"
        book2.mkdir()
        _save_test_image(book2 / "001.png", size=(400, 600))

        r2 = client.post("/api/rescan?mode=incremental")
        assert r2.status_code == 202
        st2 = _wait_scan_idle(client)
        assert st2["manga_count"] == 2
        assert st2["scan_generation"] == gen1 + 1

        # 明確觸發完整重掃
        r3 = client.post("/api/rescan?mode=full")
        assert r3.status_code == 202
        assert r3.json()["mode"] == "full"
        st3 = _wait_scan_idle(client)
        assert st3["manga_count"] == 2
        assert st3["last_scan_mode"] == "full"
        assert st3["scan_generation"] == gen1 + 2

        # 非法 mode 應回 400
        r_bad = client.post("/api/rescan?mode=invalid")
        assert r_bad.status_code == 400


def test_rescan_already_running_and_no_root(isolated_env, monkeypatch: pytest.MonkeyPatch):
    manga_root, _, _ = isolated_env
    with TestClient(main_mod.app) as client:
        # 模擬掃描進行中：重複呼叫 /api/rescan 回 202 + already_running=True
        assert main_mod._scan_state.try_begin(main_mod._ScanState.SCANNING, phase="rescan", mode="full")
        r = client.post("/api/rescan")
        assert r.status_code == 202
        assert r.json()["already_running"] is True

        # 掃描進行中切換目錄應回 409 Conflict（防止併發競態覆寫 _scan_state）
        monkeypatch.setenv("SCVIEWER_HEADLESS", "1")
        monkeypatch.setattr(paths_mod, "is_manga_dir_locked", lambda: False)
        monkeypatch.setattr(paths_mod, "get_manga_dir", lambda: None)
        r_sel = client.post("/api/select-folder-path", json={"path": str(manga_root)})
        assert r_sel.status_code == 409
        main_mod._scan_state.finish(bump_generation=False)

        # 未選擇漫畫根目錄應回 400
        monkeypatch.setattr(main_mod, "_current_root", None)
        r_empty = client.post("/api/rescan")
        assert r_empty.status_code == 400


def test_background_rescan_discards_stale_result_when_root_changes(
    isolated_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """背景掃描進行中若根目錄被切換，完成後不應以舊目錄結果覆蓋新清單。"""
    import asyncio

    old_root, _, _ = isolated_env
    other_root = tmp_path / "other_manga"
    other_root.mkdir()
    sentinel = [{"id": "keep_new", "name": "NewLibraryBook"}]

    def _fake_scan_that_switches_root(root: str):
        # 模擬掃描途中根目錄被切換且新目錄清單已就緒
        main_mod._current_root = str(other_root.resolve())
        main_mod._manga_list = list(sentinel)
        return [{"id": "stale_old", "name": "OldLibraryBook"}]

    monkeypatch.setattr(main_mod, "_restore_manga_list_for_root", _fake_scan_that_switches_root)
    assert main_mod._scan_state.try_begin(main_mod._ScanState.SCANNING, phase="rescan", mode="incremental")
    asyncio.run(main_mod._run_background_rescan(str(old_root.resolve()), "incremental"))

    # 舊目錄結果應被丟棄，維持新目錄的 sentinel 清單
    assert main_mod._manga_list == sentinel
    assert main_mod._scan_state.value == main_mod._ScanState.IDLE


def test_transcode_respects_exif_orientation(tmp_path: Path):
    """含 EXIF Orientation=6（順時針 90°）之 JPEG 轉檔後應自動轉正方向。"""
    thumb_mgr = ThumbnailManager(cache_dir=tmp_path / "cache")
    src = tmp_path / "rotated.jpg"

    # 原始像素為寬 2000 × 高 1000（橫圖），加上 EXIF Orientation=6（順時針 90° → 實際為直圖 1000×2000）
    img = Image.new("RGB", (2000, 1000), (80, 160, 220))
    exif = img.getexif()
    exif[274] = 6
    img.save(src, "JPEG", exif=exif, quality=95)

    saved, passthrough = thumb_mgr.transcode_page(src, "exif00112233", 0, "saver", "jpeg")
    assert passthrough is False
    assert saved is not None and saved.is_file()
    with Image.open(saved) as out:
        # 轉正後應為直圖（高 > 寬），且寬度縮至 saver 上限 960
        assert out.height > out.width
        assert out.width == 960


# ==================================================================
# P3-2：背景定時增量掃描
# ==================================================================
def test_auto_scan_interval_env_parsing(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SCVIEWER_AUTO_SCAN_INTERVAL_MIN", raising=False)
    assert paths_mod.get_auto_scan_interval_min() == 0

    monkeypatch.setenv("SCVIEWER_AUTO_SCAN_INTERVAL_MIN", "30")
    assert paths_mod.get_auto_scan_interval_min() == 30

    monkeypatch.setenv("SCVIEWER_AUTO_SCAN_INTERVAL_MIN", "0")
    assert paths_mod.get_auto_scan_interval_min() == 0

    monkeypatch.setenv("SCVIEWER_AUTO_SCAN_INTERVAL_MIN", "-5")
    assert paths_mod.get_auto_scan_interval_min() == 0

    monkeypatch.setenv("SCVIEWER_AUTO_SCAN_INTERVAL_MIN", "abc")
    assert paths_mod.get_auto_scan_interval_min() == 0


def test_auto_scan_skips_when_unchanged_and_syncs_new_manga(isolated_env):
    manga_root, _, _ = isolated_env
    book1 = manga_root / "Book1"
    book1.mkdir()
    _save_test_image(book1 / "01.png", size=(300, 400))

    # 首次定時掃描（尚無快取）→ 應偵測並載入 1 部漫畫
    assert main_mod._run_auto_scan_once_sync() is True
    assert len(main_mod._manga_list) == 1
    gen_after_first = main_mod._scan_state.meta_snapshot()["scan_generation"]

    # 無變更時再跑一次 → 應靜默跳過且不遞增 generation
    assert main_mod._run_auto_scan_once_sync() is False
    assert main_mod._scan_state.meta_snapshot()["scan_generation"] == gen_after_first

    # 外部新增第二部漫畫 → 下次定時掃描應增量同步進來
    book2 = manga_root / "Book2"
    book2.mkdir()
    _save_test_image(book2 / "01.png", size=(300, 400))

    assert main_mod._run_auto_scan_once_sync() is True
    assert len(main_mod._manga_list) == 2
    assert main_mod._scan_state.meta_snapshot()["scan_generation"] == gen_after_first + 1

    # 掃描進行中時應靜默略過
    assert main_mod._scan_state.try_begin(main_mod._ScanState.SCANNING, phase="rescan", mode="full")
    assert main_mod._run_auto_scan_once_sync() is False
    main_mod._scan_state.finish(bump_generation=False)


# ==================================================================
# P3-3：閱讀器頁面壓縮傳輸 + PDF WebP/JPEG + 快取與設定驗證
# ==================================================================
def test_page_transcode_folder_archive_gif_and_pdf(isolated_env):
    manga_root, thumb_mgr, _ = isolated_env

    # 1. 資料夾漫畫：高解析度 PNG + 動態 GIF
    folder_manga = manga_root / "FolderManga"
    folder_manga.mkdir()
    _save_test_image(folder_manga / "01_big.png", size=(2400, 1600), fmt="PNG")
    _make_animated_gif(folder_manga / "02_anim.gif")

    # 2. ZIP 壓縮檔漫畫
    zip_path = manga_root / "ArchiveManga.cbz"
    buf = io.BytesIO()
    big_img = Image.new("RGB", (2200, 1500), (120, 80, 160))
    big_img.save(buf, "PNG")
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("01.png", buf.getvalue())

    # 3. PDF 漫畫（若有 pypdfium2）
    pdf_path = manga_root / "PdfManga.pdf"
    if _PDF_AVAILABLE:
        _make_test_pdf(pdf_path)

    scanner = MangaScanner(str(manga_root), thumb_mgr)
    main_mod._manga_list = scanner.scan()
    by_name = {m["name"]: m for m in main_mod._manga_list}

    expected_mime = "image/webp" if supports_webp() else "image/jpeg"

    with TestClient(main_mod.app) as client:
        folder_id = by_name["FolderManga"]["id"]

        # 原圖檔位：零重壓原樣回 PNG
        r_orig = client.get(f"/api/manga/{folder_id}/page/0?quality=original")
        assert r_orig.status_code == 200
        assert r_orig.headers["content-type"].startswith("image/png")
        assert r_orig.headers["x-page-quality"] == "original"

        # 平衡檔位（1280px）：自動輸出 WebP（或 JPEG）且體積遠小於原圖、寬度縮至 1280
        r_bal = client.get(
            f"/api/manga/{folder_id}/page/0?quality=balanced",
            headers={"Accept": "image/webp,image/*,*/*;q=0.8"},
        )
        assert r_bal.status_code == 200
        assert r_bal.headers["content-type"].startswith(expected_mime)
        assert r_bal.headers["x-page-quality"] == "balanced"
        assert "Accept" in r_bal.headers.get("vary", "")
        with Image.open(io.BytesIO(r_bal.content)) as out_img:
            assert out_img.width == 1280
        assert len(r_bal.content) < len(r_orig.content)

        # 指定 fmt=jpeg：強制輸出 JPEG
        r_jpg = client.get(f"/api/manga/{folder_id}/page/0?quality=saver&fmt=jpeg")
        assert r_jpg.status_code == 200
        assert r_jpg.headers["content-type"].startswith("image/jpeg")
        with Image.open(io.BytesIO(r_jpg.content)) as out_img:
            assert out_img.width == 960

        # 動態 GIF：即使要求 saver 亦智慧旁路透傳原 GIF 保留動畫
        r_gif = client.get(f"/api/manga/{folder_id}/page/1?quality=saver")
        assert r_gif.status_code == 200
        assert r_gif.headers["content-type"].startswith("image/gif")
        assert r_gif.headers["x-page-quality"] == "original"
        with Image.open(io.BytesIO(r_gif.content)) as gif_img:
            assert getattr(gif_img, "is_animated", False) is True

        # ZIP 壓縮檔：省流模式正確縮至 960px 並寫入 page_transcode 快取
        zip_id = by_name["ArchiveManga"]["id"]
        r_zip = client.get(
            f"/api/manga/{zip_id}/page/0?quality=saver",
            headers={"Accept": "image/webp"},
        )
        assert r_zip.status_code == 200
        assert r_zip.headers["content-type"].startswith(expected_mime)
        with Image.open(io.BytesIO(r_zip.content)) as zip_img:
            assert zip_img.width == 960

        # PDF 漫畫：預設 original 亦直接輸出高效率 WebP/JPEG（非 PNG）
        if _PDF_AVAILABLE and "PdfManga" in by_name:
            pdf_id = by_name["PdfManga"]["id"]
            r_pdf = client.get(
                f"/api/manga/{pdf_id}/page/0",
                headers={"Accept": "image/webp"},
            )
            assert r_pdf.status_code == 200
            assert r_pdf.headers["content-type"].startswith(expected_mime)
            assert r_pdf.headers["x-page-quality"] == "original"

        # 非法 quality / fmt 應回 400
        assert client.get(f"/api/manga/{folder_id}/page/0?quality=ultra").status_code == 400
        assert client.get(f"/api/manga/{folder_id}/page/0?fmt=bmp").status_code == 400

    # 驗證 page_transcode 目錄確實生成快取檔，且 LRU 淘汰與孤兒清理會納入處理
    transcode_dir = thumb_mgr.cache_dir / "page_transcode"
    assert transcode_dir.is_dir()
    cached_files = list(transcode_dir.iterdir())
    assert len(cached_files) >= 3

    # clean_orphans(set()) 應清掉所有孤兒轉檔檔
    removed_orphans = thumb_mgr.clean_orphans(set())
    assert removed_orphans >= len(cached_files)
    assert list(transcode_dir.iterdir()) == []


def test_prune_includes_page_transcode_lru(tmp_path: Path):
    thumb_mgr = ThumbnailManager(cache_dir=tmp_path / "cache")
    transcode_dir = thumb_mgr.cache_dir / "page_transcode"
    transcode_dir.mkdir(parents=True, exist_ok=True)

    # 寫入 3 個各 10KB 的快取檔（不同 mtime），驗證超過 20KB 水位會淘汰最舊檔案至 12KB 以下
    files = []
    for idx in range(3):
        p = transcode_dir / f"abcdef012345_{idx}_balanced.webp"
        p.write_bytes(b"x" * 10_000)
        ts = time.time() - (300 - idx * 100)
        p.touch()
        import os
        os.utime(p, (ts, ts))
        files.append(p)

    removed, freed = thumb_mgr.prune_page_thumbs(max_bytes=20_000, target_bytes=12_000)
    assert removed == 2
    assert freed == 20_000
    assert not files[0].exists()
    assert not files[1].exists()
    assert files[2].exists()


def test_settings_reader_image_quality_validation(isolated_env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import backend.settings as settings_mod

    monkeypatch.setattr(settings_mod, "USER_CONFIG_DIR", tmp_path / "cfg")
    monkeypatch.setattr(settings_mod, "SETTINGS_FILE", tmp_path / "cfg" / "settings.json")
    mgr = settings_mod.SettingsManager()
    monkeypatch.setattr(main_mod, "settings_mgr", mgr)

    with TestClient(main_mod.app) as client:
        assert client.get("/api/settings").json()["reader_image_quality"] == "original"

        r_ok = client.put("/api/settings", json={"reader_image_quality": "balanced"})
        assert r_ok.status_code == 200
        assert r_ok.json()["reader_image_quality"] == "balanced"

        r_bad = client.put("/api/settings", json={"reader_image_quality": "4k"})
        assert r_bad.status_code == 400


# ==================================================================
# P3-5（方案 B）：Docker PUID/PGID 非 root 降權配置檢查
# ==================================================================
def test_docker_puid_pgid_files():
    repo_root = Path(__file__).resolve().parent.parent
    entrypoint = repo_root / "docker-entrypoint.sh"
    dockerfile = repo_root / "Dockerfile"
    compose = repo_root / "docker-compose.yml"

    assert entrypoint.is_file()
    raw = entrypoint.read_bytes()
    assert b"\r\n" not in raw, "docker-entrypoint.sh 必須為 LF 換行以避免 Linux 容器執行失敗"
    text = raw.decode("utf-8")
    assert text.startswith("#!/bin/sh\n")
    assert "gosu" in text
    assert "PUID" in text and "PGID" in text
    code_lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    code_body = "\n".join(code_lines)
    assert "chown -R" in code_body
    assert "find \"$CONFIG_DIR\"" in code_body
    assert "! -uid" in code_body and "! -gid" in code_body
    assert "/manga" not in code_body, "實際執行腳本不應觸碰 /manga 目錄"

    df_text = dockerfile.read_text(encoding="utf-8")
    assert "gosu" in df_text
    assert 'ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]' in df_text

    compose_text = compose.read_text(encoding="utf-8")
    assert "PUID:" in compose_text
    assert "PGID:" in compose_text
    assert "SCVIEWER_AUTO_SCAN_INTERVAL_MIN:" in compose_text
