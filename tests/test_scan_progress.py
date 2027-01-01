"""掃描進度回報測試（backend/main.py _ScanState 與 scanner progress_callback）"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import backend.main as main_mod
from backend.scanner import MangaScanner


class _FakeThumbnailManager:
    """只實作掃描流程會用到的 clean_orphans"""

    def clean_orphans(self, valid_ids):
        pass


class _FakeCoverManager:
    """掃描流程在無自訂封面時的查詢介面"""

    def get_cover_path(self, manga_id):
        return None

    def has_custom_cover(self, manga_id):
        return False


class _FakeTagManager:
    """掃描流程在無自動標籤時的查詢介面"""

    _definitions = []

    def ensure_auto_definition(self, name):
        return None

    def get_manga_tags(self, manga_id):
        return []

    def batch_set_manga_tags(self, manga_id, tag_ids):
        pass

    def save_mappings(self):
        return True


def _make_lib(tmp_path: Path) -> Path:
    root = tmp_path / "lib"
    root.mkdir()
    (a := root / "A").mkdir()
    (a / "001.jpg").write_bytes(b"fake-jpg")
    (b := root / "B").mkdir()
    (b / "001.jpg").write_bytes(b"fake-jpg")
    # 空資料夾應被忽略，不計入進度總數
    (root / "EmptyDir").mkdir()
    return root


def _make_scanner(root: Path, monkeypatch) -> MangaScanner:
    scanner = MangaScanner(
        str(root),
        _FakeThumbnailManager(),
        cover_manager=_FakeCoverManager(),
        tag_manager=_FakeTagManager(),
    )
    # 隔離檔案 IO：只驗證 scan() 何時、用什麼名稱回報進度
    monkeypatch.setattr(
        MangaScanner, "_scan_single_folder", lambda self, folder, valid_ids: None
    )
    return scanner


def test_scan_state_snapshot_and_reset():
    st = main_mod._ScanState()
    assert st.snapshot() == {"current": 0, "total": 0, "percent": 0, "name": "", "phase": ""}

    st.value = st.SCANNING
    st.begin("rescan")
    st.update(3, 10, "漫畫C")

    snap = st.snapshot()
    assert snap["current"] == 3
    assert snap["total"] == 10
    assert snap["percent"] == 30
    assert snap["name"] == "漫畫C"
    assert snap["phase"] == "rescan"

    # 回到 idle 時必須清空進度，避免下一輪顯示上一輪的殘留值
    st.value = st.IDLE
    assert st.snapshot() == {"current": 0, "total": 0, "percent": 0, "name": "", "phase": ""}


def test_scan_state_percent_is_clamped():
    st = main_mod._ScanState()
    st.value = st.SCANNING
    st.update(15, 10, "")
    assert st.snapshot()["percent"] == 100
    st.update(-5, 10, "")
    assert st.snapshot()["percent"] == 0


def test_scan_reports_current_manga_name(tmp_path, monkeypatch):
    root = _make_lib(tmp_path)
    scanner = _make_scanner(root, monkeypatch)

    events = []
    scanner.scan(progress_callback=lambda current, total, name: events.append((current, total, name)))

    # 開始前先報總數，之後每個項目開始前回報「已完成數 + 正在掃描的名稱」，最後 100%
    assert events == [
        (0, 2, ""),
        (0, 2, "A"),
        (1, 2, "B"),
        (2, 2, ""),
    ]


def test_scan_incremental_reports_only_new_items(tmp_path, monkeypatch):
    root = _make_lib(tmp_path)
    scanner = _make_scanner(root, monkeypatch)

    events = []
    scanner.scan_incremental(
        previous=[],
        previous_top_level=[],
        progress_callback=lambda current, total, name: events.append((current, total, name)),
    )

    assert events == [
        (0, 2, ""),
        (0, 2, "A"),
        (1, 2, "B"),
        (2, 2, ""),
    ]
