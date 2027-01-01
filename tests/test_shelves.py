"""
書架管理模組（backend/shelves.py）與書架 API 整合測試
=====================================================
驗證：
- 子資料夾結構（資料庫/ABC/漫畫1、資料庫/DEF/漫畫1）自動產生預設書架 ABC、DEF
- 多層巢狀與混合資料夾自動歸類、扁平結構不產生預設書架
- 自訂書架 CRUD（建立、重複名 409、空名 400、重命名、刪除、自動書架保護）
- 漫畫加入／移出書架（同時支援自訂書架與對自動書架手動追加／排除）
- GET /api/manga?shelf_id=... 與搜尋／標籤／書籤組合過濾，以及 GET /api/random?shelf_id=...
- 漫畫改名遷移、刪除清理、全域 reset 與 P3 寫盤失敗回滾
"""

import builtins
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.main as main_mod
import backend.shelves as shelves_mod
from backend.shelves import ShelfManager, derive_auto_shelves, make_auto_shelf_id


def _failing_open(target_file: Path):
    real_open = builtins.open
    target_path = str(target_file)
    tmp_prefix = f".{target_file.name}."

    def _open(file, *args, **kwargs):
        file_str = str(file)
        if file_str == target_path or (
            tmp_prefix in file_str and file_str.endswith(".tmp")
        ):
            raise OSError("simulated disk full")
        return real_open(file, *args, **kwargs)

    return _open


def _make_manga(manga_id: str, name: str, rel_path: str) -> dict:
    return {
        "id": manga_id,
        "name": name,
        "relative_path": rel_path,
        "full_path": f"/mock/{rel_path}",
        "has_cover": True,
        "is_custom_cover": False,
        "file_count": 24,
        "date_modified": "2026-12-31T00:00:00+00:00",
        "type": "folder",
    }


@pytest.fixture()
def shelf_mgr(tmp_path, monkeypatch):
    monkeypatch.setattr(shelves_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(shelves_mod, "SHELVES_FILE", tmp_path / "shelves.json")
    return ShelfManager()


@pytest.fixture()
def api_env(tmp_path, monkeypatch):
    monkeypatch.setattr(shelves_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(shelves_mod, "SHELVES_FILE", tmp_path / "shelves.json")
    mgr = ShelfManager()
    monkeypatch.setattr(main_mod, "shelf_mgr", mgr)
    monkeypatch.setattr(main_mod._scan_state, "_value", main_mod._ScanState.IDLE)
    return mgr, TestClient(main_mod.app)


# ------------------------------------------------------------------
# 1. 預設資料夾書架推導（純邏輯）
# ------------------------------------------------------------------
def test_derive_auto_shelves_from_subfolders():
    manga_list = [
        _make_manga("a1", "漫畫1", "ABC/漫畫1"),
        _make_manga("a2", "漫畫2", "ABC/漫畫2"),
        _make_manga("d1", "漫畫1", "DEF/漫畫1"),
        _make_manga("d2", "漫畫2", "DEF/漫畫2"),
    ]
    auto = derive_auto_shelves(manga_list)
    assert [s["name"] for s in auto] == ["ABC", "DEF"]
    assert all(s["is_auto"] is True for s in auto)
    assert auto[0]["id"] == make_auto_shelf_id("ABC")
    assert auto[0]["auto_member_ids"] == {"a1", "a2"}
    assert auto[1]["auto_member_ids"] == {"d1", "d2"}


def test_derive_auto_shelves_flat_library_is_empty():
    manga_list = [
        _make_manga("m1", "漫畫1", "漫畫1"),
        _make_manga("m2", "漫畫2", "漫畫2.cbz"),
    ]
    assert derive_auto_shelves(manga_list) == []


def test_derive_auto_shelves_nested_and_hybrid_folders():
    manga_list = [
        _make_manga("h0", "ABC", "ABC"),                      # 混合資料夾本體
        _make_manga("h1", "番外篇", "ABC/子分類/番外篇"),       # 多層子分類
        _make_manga("root1", "單行本", "單行本"),              # 根目錄獨立漫畫
    ]
    auto = derive_auto_shelves(manga_list)
    assert len(auto) == 1
    assert auto[0]["name"] == "ABC"
    assert auto[0]["auto_member_ids"] == {"h0", "h1"}


# ------------------------------------------------------------------
# 2. ShelfManager 自訂書架 CRUD、成員調整與回滾（P3）
# ------------------------------------------------------------------
def test_custom_shelf_crud_and_persistence(tmp_path, monkeypatch):
    monkeypatch.setattr(shelves_mod, "USER_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(shelves_mod, "SHELVES_FILE", tmp_path / "shelves.json")

    manga_list = [
        _make_manga("m1", "漫畫1", "漫畫1"),
        _make_manga("m2", "漫畫2", "漫畫2"),
    ]
    mgr = ShelfManager()
    assert mgr.list_shelves(manga_list) == []

    # 建立自訂書架
    created = mgr.create_shelf("  最愛收藏  ", manga_list)
    assert created is not None
    assert created["name"] == "最愛收藏"
    assert created["is_auto"] is False
    assert created["count"] == 0

    # 重複名稱（不分大小寫）拒絕
    with pytest.raises(FileExistsError):
        mgr.create_shelf("最愛收藏", manga_list)

    # 加入漫畫並驗證持久化
    assert mgr.add_manga_to_shelf(created["id"], "m1", manga_list) is True
    assert mgr.get_shelf_manga_ids(created["id"], manga_list) == {"m1"}
    assert mgr.get_manga_shelf_ids("m1", manga_list) == [created["id"]]

    reloaded = ShelfManager()
    shelves = reloaded.list_shelves(manga_list)
    assert len(shelves) == 1
    assert shelves[0]["name"] == "最愛收藏"
    assert shelves[0]["count"] == 1

    # 重新命名
    renamed = reloaded.rename_shelf(created["id"], "必看清單", manga_list)
    assert renamed is not None
    assert renamed["name"] == "必看清單"
    assert renamed["count"] == 1

    # 刪除自訂書架
    assert reloaded.delete_shelf(created["id"], manga_list) is True
    assert reloaded.list_shelves(manga_list) == []


def test_auto_shelf_manual_add_and_exclude(shelf_mgr):
    manga_list = [
        _make_manga("a1", "漫畫1", "ABC/漫畫1"),
        _make_manga("r1", "根目錄漫畫", "根目錄漫畫"),
    ]
    abc_id = make_auto_shelf_id("ABC")

    # 預設僅含 a1
    assert shelf_mgr.get_shelf_manga_ids(abc_id, manga_list) == {"a1"}

    # 手動將根目錄漫畫 r1 加入自動書架 ABC
    assert shelf_mgr.add_manga_to_shelf(abc_id, "r1", manga_list) is True
    assert shelf_mgr.get_shelf_manga_ids(abc_id, manga_list) == {"a1", "r1"}

    # 手動將 a1 移出自動書架 ABC（不影響磁碟，寫入 excluded_members）
    assert shelf_mgr.remove_manga_from_shelf(abc_id, "a1", manga_list) is True
    assert shelf_mgr.get_shelf_manga_ids(abc_id, manga_list) == {"r1"}

    # 重新加回 a1（自動移除 excluded 標記）
    assert shelf_mgr.add_manga_to_shelf(abc_id, "a1", manga_list) is True
    assert shelf_mgr.get_shelf_manga_ids(abc_id, manga_list) == {"a1", "r1"}

    # 自動書架不可改名或刪除，亦不可建立同名自訂書架
    with pytest.raises(PermissionError):
        shelf_mgr.rename_shelf(abc_id, "新名字", manga_list)
    with pytest.raises(PermissionError):
        shelf_mgr.delete_shelf(abc_id, manga_list)
    with pytest.raises(FileExistsError):
        shelf_mgr.create_shelf("abc", manga_list)


def test_write_failure_rolls_back_state(shelf_mgr, monkeypatch):
    manga_list = [_make_manga("m1", "漫畫1", "漫畫1")]
    created = shelf_mgr.create_shelf("原始書架", manga_list)
    assert created is not None
    sid = created["id"]

    monkeypatch.setattr(builtins, "open", _failing_open(shelves_mod.SHELVES_FILE))

    # 建立、改名、加入、刪除、重置失敗皆須回滾
    assert shelf_mgr.create_shelf("失敗書架", manga_list) is None
    assert len(shelf_mgr.list_shelves(manga_list)) == 1

    assert shelf_mgr.rename_shelf(sid, "失敗名稱", manga_list) is None
    assert shelf_mgr.list_shelves(manga_list)[0]["name"] == "原始書架"

    assert shelf_mgr.add_manga_to_shelf(sid, "m1", manga_list) is False
    assert shelf_mgr.get_shelf_manga_ids(sid, manga_list) == set()

    assert shelf_mgr.delete_shelf(sid, manga_list) is False
    assert len(shelf_mgr.list_shelves(manga_list)) == 1

    assert shelf_mgr.reset() is False
    assert len(shelf_mgr.list_shelves(manga_list)) == 1


def test_migrate_remove_and_reset(shelf_mgr):
    manga_list = [
        _make_manga("old1", "舊標題", "舊標題"),
        _make_manga("new1", "新標題", "新標題"),
    ]
    shelf = shelf_mgr.create_shelf("收藏", manga_list)
    sid = shelf["id"]
    assert shelf_mgr.add_manga_to_shelf(sid, "old1", manga_list) is True

    # 改名遷移
    assert shelf_mgr.migrate_manga("old1", "new1") is True
    assert shelf_mgr.get_shelf_manga_ids(sid, manga_list) == {"new1"}

    # 刪除漫畫清理
    assert shelf_mgr.remove_manga("new1") is True
    assert shelf_mgr.get_shelf_manga_ids(sid, manga_list) == set()

    # 全域重置
    assert shelf_mgr.reset() is True
    assert shelf_mgr.list_shelves(manga_list) == []


# ------------------------------------------------------------------
# 3. REST API 整合測試
# ------------------------------------------------------------------
def test_api_auto_shelves_and_filtering(api_env, monkeypatch):
    _, client = api_env
    manga_list = [
        _make_manga("a1", "火影第1卷", "ABC/火影第1卷"),
        _make_manga("a2", "火影第2卷", "ABC/火影第2卷"),
        _make_manga("d1", "海賊第1卷", "DEF/海賊第1卷"),
        _make_manga("d2", "海賊第2卷", "DEF/海賊第2卷"),
    ]
    monkeypatch.setattr(main_mod, "_manga_list", manga_list)

    # GET /api/shelves 自動列出 ABC、DEF
    resp = client.get("/api/shelves")
    assert resp.status_code == 200
    body = resp.json()
    assert body["has_shelves"] is True
    assert body["total_manga"] == 4
    assert [s["name"] for s in body["shelves"]] == ["ABC", "DEF"]
    abc_id = body["shelves"][0]["id"]
    def_id = body["shelves"][1]["id"]

    # 依書架過濾 GET /api/manga?shelf_id=...
    r_abc = client.get(f"/api/manga?shelf_id={abc_id}")
    assert r_abc.status_code == 200
    assert r_abc.json()["total"] == 2
    assert {m["id"] for m in r_abc.json()["items"]} == {"a1", "a2"}

    # 書架 + 搜尋關鍵字組合過濾
    r_search = client.get(f"/api/manga?shelf_id={abc_id}&search=第2卷")
    assert r_search.status_code == 200
    assert [m["id"] for m in r_search.json()["items"]] == ["a2"]

    # GET /api/random?shelf_id=... 僅從指定書架抽選
    for _ in range(8):
        r_rand = client.get(f"/api/random?shelf_id={def_id}")
        assert r_rand.status_code == 200
        assert r_rand.json()["id"] in {"d1", "d2"}

    # 未知書架 ID 回傳空清單
    r_unknown = client.get("/api/manga?shelf_id=nonexistent")
    assert r_unknown.status_code == 200
    assert r_unknown.json()["total"] == 0


def test_api_flat_library_create_and_assign_flow(api_env, monkeypatch):
    _, client = api_env
    manga_list = [
        _make_manga("m1", "漫畫一", "漫畫一"),
        _make_manga("m2", "漫畫二", "漫畫二"),
    ]
    monkeypatch.setattr(main_mod, "_manga_list", manga_list)

    # 無子資料夾 → 無書架
    r0 = client.get("/api/shelves")
    assert r0.status_code == 200
    assert r0.json()["has_shelves"] is False
    assert r0.json()["shelves"] == []

    # 空白名稱 → 400
    assert client.post("/api/shelves", json={"name": "   "}).status_code == 400

    # 建立書架「我的精選」
    r_create = client.post("/api/shelves", json={"name": "我的精選"})
    assert r_create.status_code == 200
    sid = r_create.json()["shelf"]["id"]

    # 重複名稱 → 409
    assert client.post("/api/shelves", json={"name": "我的精選"}).status_code == 409

    # 將 m1 加入書架
    r_add = client.post(f"/api/shelves/{sid}/manga/m1")
    assert r_add.status_code == 200
    assert r_add.json()["shelf_ids"] == [sid]

    # 查詢漫畫所屬書架
    r_ms = client.get("/api/manga/m1/shelves")
    assert r_ms.status_code == 200
    assert r_ms.json()["shelf_ids"] == [sid]

    # 依書架過濾僅得 m1
    r_list = client.get(f"/api/manga?shelf_id={sid}")
    assert r_list.status_code == 200
    assert [m["id"] for m in r_list.json()["items"]] == ["m1"]

    # 重命名書架
    r_ren = client.put(f"/api/shelves/{sid}", json={"name": "常看漫畫"})
    assert r_ren.status_code == 200
    assert r_ren.json()["shelf"]["name"] == "常看漫畫"

    # 移出 m1
    r_rem = client.delete(f"/api/shelves/{sid}/manga/m1")
    assert r_rem.status_code == 200
    assert r_rem.json()["shelf_ids"] == []
    assert client.get(f"/api/manga?shelf_id={sid}").json()["total"] == 0

    # 刪除書架
    r_del = client.delete(f"/api/shelves/{sid}")
    assert r_del.status_code == 200
    assert client.get("/api/shelves").json()["has_shelves"] is False
