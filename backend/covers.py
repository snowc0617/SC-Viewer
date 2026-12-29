"""
SC-Viewer 自訂封面管理模組
===========================
管理使用者為「無封面漫畫」手動新增的自訂封面圖片。
自訂封面圖片儲存在 user_config/custom_covers/（或 SCVIEWER_CONFIG_DIR/custom_covers/）
持久化目錄中，避免清除縮圖快取時誤刪；對應關係記錄於 custom_covers.json，
新寫入一律保存相對檔名，並自動相容與單向遷移舊版位於 .thumb_cache/custom_covers/
的絕對路徑紀錄。

與掃描器的整合：
- 掃描時若資料夾內無圖片，會檢查此處是否有自訂封面
- 若有自訂封面，則使用該封面並生成縮圖
- 使用者可隨時更換或移除自訂封面
"""

import json
import os
import shutil
import threading
import uuid
from pathlib import Path
from typing import Optional

from .paths import CONFIG_DIR
from .utils import atomic_write_json, safe_print as _safe_print

USER_CONFIG_DIR = CONFIG_DIR
COVERS_FILE = USER_CONFIG_DIR / "custom_covers.json"
CUSTOM_COVERS_DIR = USER_CONFIG_DIR / "custom_covers"


class CoverManager:
    """管理使用者自訂的漫畫封面圖片（執行緒安全 + 原子寫入）"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._covers: dict[str, str] = {}  # manga_id → 自訂封面檔名（相容舊版絕對路徑）
        USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        self.load()

    def get_covers_dir(self) -> Path:
        """回傳目前的自訂封面持久化目錄"""
        return CUSTOM_COVERS_DIR

    # ------------------------------------------------------------------
    # 路徑解析與舊版遷移
    # ------------------------------------------------------------------
    def _resolve_cover_path(self, raw: str) -> Optional[Path]:
        """
        解析對應表中的封面紀錄為實際存在的檔案路徑。
        - 相對檔名：優先在 CUSTOM_COVERS_DIR 下尋找，再相容既有相對工作路徑
        - 絕對路徑（舊版格式或跨機搬遷）：優先檢查 CUSTOM_COVERS_DIR / name，再回退原路徑
        """
        if not raw:
            return None
        p = Path(raw)
        if not p.is_absolute():
            candidate = CUSTOM_COVERS_DIR / p
            if candidate.is_file():
                return candidate
            if p.is_file():
                return p
            return None

        migrated = CUSTOM_COVERS_DIR / p.name
        if migrated.is_file():
            return migrated
        if p.is_file():
            return p
        return None

    def _migrate_legacy_covers(self) -> None:
        """
        針對對應表中既有的舊版路徑紀錄（絕對路徑或指向非 CUSTOM_COVERS_DIR 的現存檔案），
        安全複製到 CUSTOM_COVERS_DIR 並改存相對檔名；僅在對應表 save() 成功後才清理舊檔。
        複製或寫盤失敗時保留原紀錄不動，確保零資料遺失。
        """
        if not self._covers:
            return

        target_dir_resolved = CUSTOM_COVERS_DIR.resolve()
        updates: dict[str, str] = {}
        old_files_to_clean: list[Path] = []

        for manga_id, raw in list(self._covers.items()):
            if not raw or not isinstance(raw, str):
                continue
            p = Path(raw)
            # 已是純相對檔名且位於目標目錄則略過
            if not p.is_absolute() and raw == p.name and (CUSTOM_COVERS_DIR / p.name).is_file():
                continue

            src = p if p.is_file() else (CUSTOM_COVERS_DIR / p.name if (CUSTOM_COVERS_DIR / p.name).is_file() else None)
            if src is None:
                continue

            try:
                src_resolved = src.resolve()
            except OSError:
                continue

            dest = CUSTOM_COVERS_DIR / src.name
            try:
                if src_resolved.parent != target_dir_resolved:
                    CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
                    if not dest.exists():
                        shutil.copy2(src_resolved, dest)
                    if dest.is_file():
                        old_files_to_clean.append(src_resolved)
                updates[manga_id] = src.name
            except OSError as e:
                _safe_print(f"[cover] legacy migrate failed ({manga_id}): {e}")

        if not updates:
            return

        previous = self._covers.copy()
        self._covers.update(updates)
        if not self.save():
            self._covers = previous
            _safe_print("[cover] legacy migrate aborted: failed to save custom_covers.json")
            return

        for old_file in old_files_to_clean:
            try:
                if old_file.exists() and old_file.resolve().parent != target_dir_resolved:
                    old_file.unlink()
            except OSError as e:
                _safe_print(f"[cover] legacy cleanup skipped ({old_file}): {e}")

        _safe_print(f"[cover] migrated {len(updates)} custom cover record(s) to relative paths")

    # ------------------------------------------------------------------
    # 讀取 / 寫入 custom_covers.json
    # ------------------------------------------------------------------
    def load(self) -> dict[str, str]:
        """從 custom_covers.json 載入自訂封面對應表，並自動遷移舊版路徑紀錄"""
        with self._lock:
            if COVERS_FILE.exists():
                try:
                    with open(COVERS_FILE, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self._covers = data.get("covers", {})
                    if not isinstance(self._covers, dict):
                        self._covers = {}
                except (json.JSONDecodeError, OSError, TypeError):
                    self._covers = {}
            else:
                self._covers = {}

            self._migrate_legacy_covers()
            return self._covers

    def save(self) -> bool:
        """將自訂封面對應表原子寫回 custom_covers.json；寫入失敗回傳 False（呼叫方必須檢查）"""
        with self._lock:
            try:
                atomic_write_json(COVERS_FILE, {"covers": self._covers})
                return True
            except OSError as e:
                _safe_print(f"[cover] write failed: {e}")
                return False

    # ------------------------------------------------------------------
    # 封面操作
    # ------------------------------------------------------------------
    def has_custom_cover(self, manga_id: str) -> bool:
        """檢查指定漫畫是否有自訂封面"""
        with self._lock:
            if manga_id not in self._covers:
                return False
            return self._resolve_cover_path(self._covers[manga_id]) is not None

    def get_cover_path(self, manga_id: str) -> Optional[Path]:
        """
        取得自訂封面的圖片路徑
        :param manga_id: 漫畫 ID
        :return: 圖片路徑，若不存在則回傳 None
        """
        with self._lock:
            if manga_id not in self._covers:
                return None
            return self._resolve_cover_path(self._covers[manga_id])

    def _normalize_ext(self, ext: str) -> str:
        """正規化封面副檔名，不支援時回退為 .jpg"""
        lower = (ext or "").lower()
        if lower not in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"):
            return ".jpg"
        return lower

    def _to_stored_value(self, dest_path: Path) -> str:
        """將目標封面路徑轉換為對應表儲存值（預設只存相對檔名，利於跨機遷移）"""
        try:
            if dest_path.parent.resolve() == CUSTOM_COVERS_DIR.resolve():
                return dest_path.name
        except OSError:
            pass
        return str(dest_path)

    @staticmethod
    def _make_tmp_path(dest_path: Path) -> Path:
        """建立同目錄唯一暫存檔路徑，防止多執行緒併發更換同漫畫封面時互相覆寫。"""
        return dest_path.with_name(
            f".{dest_path.name}.{threading.get_ident()}.{uuid.uuid4().hex[:6]}.tmp"
        )

    def _commit_cover_tmp(
        self, manga_id: str, dest_path: Path, tmp_path: Path
    ) -> Optional[Path]:
        """
        共用原子提交（P1/P3）：寫入對應表成功後才原子替換檔案並清理舊副檔名；
        寫入或替換失敗時回滾記憶體與對應表狀態並刪除暫存檔。
        """
        with self._lock:
            previous = self._covers.get(manga_id)
            self._covers[manga_id] = self._to_stored_value(dest_path)
            if not self.save():
                if previous is None:
                    self._covers.pop(manga_id, None)
                else:
                    self._covers[manga_id] = previous
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return None

            try:
                os.replace(tmp_path, dest_path)
            except OSError as e:
                _safe_print(f"[cover] replace failed: {e}")
                if previous is None:
                    self._covers.pop(manga_id, None)
                else:
                    self._covers[manga_id] = previous
                self.save()
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                return None

            # 若先前自訂封面是不同副檔名（例如 .png 改 .jpg），順手清掉舊檔
            if previous:
                old_path = self._resolve_cover_path(previous)
                if old_path is not None and old_path != dest_path:
                    try:
                        old_path.unlink(missing_ok=True)
                    except OSError:
                        pass

            return dest_path

    def set_cover(self, manga_id: str, source_path: Path) -> Optional[Path]:
        """
        為漫畫設定自訂封面
        將圖片複製到 custom_covers 目錄並記錄相對檔名
        :param manga_id: 漫畫 ID
        :param source_path: 使用者選擇的圖片路徑
        :return: 儲存後的自訂封面路徑；對應表寫入或替換失敗時回滾並回傳 None
        """
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        ext = self._normalize_ext(source_path.suffix)
        dest_path = CUSTOM_COVERS_DIR / f"{manga_id}{ext}"
        tmp_path = self._make_tmp_path(dest_path)

        try:
            shutil.copy2(source_path, tmp_path)
        except OSError:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        committed = self._commit_cover_tmp(manga_id, dest_path, tmp_path)
        if committed is not None:
            _safe_print(f"[cover] saved: {source_path} -> {dest_path}")
        return committed

    def set_cover_bytes(
        self, manga_id: str, image_bytes: bytes, ext: str = ".jpg"
    ) -> Optional[Path]:
        """
        直接從記憶體圖片位元組設定自訂封面（供壓縮檔／PDF 內頁選取使用，不解壓到硬碟）。
        :param manga_id: 漫畫 ID
        :param image_bytes: 原始圖片位元組
        :param ext: 圖片副檔名（如 ".jpg" / ".png"）
        :return: 儲存後的自訂封面路徑；對應表寫入或替換失敗時回滾並回傳 None
        """
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        norm_ext = self._normalize_ext(ext)
        dest_path = CUSTOM_COVERS_DIR / f"{manga_id}{norm_ext}"
        tmp_path = self._make_tmp_path(dest_path)

        try:
            tmp_path.write_bytes(image_bytes)
        except OSError:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        committed = self._commit_cover_tmp(manga_id, dest_path, tmp_path)
        if committed is not None:
            _safe_print(f"[cover] saved from bytes ({len(image_bytes)}B) -> {dest_path}")
        return committed

    def remove_cover(self, manga_id: str) -> bool:
        """
        移除漫畫的自訂封面
        :param manga_id: 漫畫 ID
        :return: 是否成功；對應表寫入失敗時回滾並回傳 False 並保留記錄與圖片檔
        """
        with self._lock:
            if manga_id not in self._covers:
                return True

            # 先更新對應表，寫入成功後才刪檔 —— 反向操作會在失敗時留下
            # 「記錄還在、檔案已消失」的不一致狀態。
            removed_raw = self._covers.pop(manga_id)
            if not self.save():
                self._covers[manga_id] = removed_raw
                return False

            cover_path = self._resolve_cover_path(removed_raw)
            if cover_path is not None and cover_path.exists():
                try:
                    cover_path.unlink()
                    _safe_print(f"[cover] deleted image: {cover_path}")
                except OSError as e:
                    # 對應表已清除，殘留檔案僅浪費空間，下次覆寫時會被取代
                    _safe_print(f"[cover] delete failed（對應表已清除）: {e}")

            _safe_print(f"[cover] removed: {manga_id}")
            return True

    def reset(self) -> bool:
        """
        清空所有自訂封面對應表並刪除 custom_covers 目錄內的圖片檔。
        對應表寫入失敗時回滾記憶體狀態並保留原圖，回傳 False。
        """
        with self._lock:
            previous = self._covers.copy()
            self._covers = {}
            if not self.save():
                self._covers = previous
                return False

            if CUSTOM_COVERS_DIR.is_dir():
                for item in CUSTOM_COVERS_DIR.iterdir():
                    try:
                        if item.is_file():
                            item.unlink()
                        elif item.is_dir():
                            shutil.rmtree(item)
                    except OSError as e:
                        _safe_print(f"[cover] reset delete failed {item}: {e}")

            _safe_print("[cover] reset all custom covers")
            return True