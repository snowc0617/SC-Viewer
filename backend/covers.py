"""
SC-Viewer 自訂封面管理模組
===========================
管理使用者為「無封面漫畫」手動新增的自訂封面圖片。
自訂封面圖片儲存在 .thumb_cache/custom_covers/ 目錄中，
對應關係則記錄在 custom_covers.json。

與掃描器的整合：
- 掃描時若資料夾內無圖片，會檢查此處是否有自訂封面
- 若有自訂封面，則使用該封面並生成縮圖
- 使用者可隨時更換或移除自訂封面
"""

import json
import os
import shutil
from pathlib import Path
from typing import Optional

from .paths import BASE_DIR
from .utils import safe_print as _safe_print

USER_CONFIG_DIR = BASE_DIR / "user_config"
COVERS_FILE = USER_CONFIG_DIR / "custom_covers.json"
CUSTOM_COVERS_DIR = BASE_DIR / ".thumb_cache" / "custom_covers"


class CoverManager:
    """管理使用者自訂的漫畫封面圖片"""

    def __init__(self) -> None:
        self._covers: dict[str, str] = {}  # manga_id → 自訂封面圖片路徑
        USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        self.load()

    # ------------------------------------------------------------------
    # 讀取 / 寫入 custom_covers.json
    # ------------------------------------------------------------------
    def load(self) -> dict[str, str]:
        """從 custom_covers.json 載入自訂封面對應表"""
        if COVERS_FILE.exists():
            try:
                with open(COVERS_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._covers = data.get("covers", {})
            except (json.JSONDecodeError, OSError, TypeError):
                self._covers = {}
        else:
            self._covers = {}
        return self._covers

    def save(self) -> bool:
        """將自訂封面對應表寫回 custom_covers.json；寫入失敗回傳 False（呼叫方必須檢查）"""
        try:
            USER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            with open(COVERS_FILE, "w", encoding="utf-8") as f:
                json.dump({"covers": self._covers}, f, ensure_ascii=False, indent=2)
            return True
        except OSError as e:
            _safe_print(f"[cover] write failed: {e}")
            return False

    # ------------------------------------------------------------------
    # 封面操作
    # ------------------------------------------------------------------
    def has_custom_cover(self, manga_id: str) -> bool:
        """檢查指定漫畫是否有自訂封面"""
        if manga_id not in self._covers:
            return False
        cover_path = Path(self._covers[manga_id])
        return cover_path.exists()

    def get_cover_path(self, manga_id: str) -> Optional[Path]:
        """
        取得自訂封面的圖片路徑
        :param manga_id: 漫畫 ID
        :return: 圖片路徑，若不存在則回傳 None
        """
        if not self.has_custom_cover(manga_id):
            return None
        return Path(self._covers[manga_id])

    def _normalize_ext(self, ext: str) -> str:
        """正規化封面副檔名，不支援時回退為 .jpg"""
        lower = (ext or "").lower()
        if lower not in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"):
            return ".jpg"
        return lower

    def _commit_cover_tmp(
        self, manga_id: str, dest_path: Path, tmp_path: Path
    ) -> Optional[Path]:
        """
        共用原子提交（P1/P3）：寫入對應表成功後才原子替換檔案並清理舊副檔名；
        寫入失敗時回滾記憶體狀態並刪除暫存檔。
        """
        previous = self._covers.get(manga_id)
        self._covers[manga_id] = str(dest_path)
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

        # 若先前自訂封面是不同副檔名（例如 .png 改 .jpg），順手清掉舊檔
        if previous and Path(previous) != dest_path:
            try:
                Path(previous).unlink(missing_ok=True)
            except OSError:
                pass

        return dest_path

    def set_cover(self, manga_id: str, source_path: Path) -> Optional[Path]:
        """
        為漫畫設定自訂封面
        將圖片複製到 custom_covers 目錄並記錄對應關係
        :param manga_id: 漫畫 ID
        :param source_path: 使用者選擇的圖片路徑
        :return: 儲存後的自訂封面路徑；對應表寫入失敗時回滾並回傳 None
        """
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        ext = self._normalize_ext(source_path.suffix)
        dest_path = CUSTOM_COVERS_DIR / f"{manga_id}{ext}"
        tmp_path = dest_path.with_name(dest_path.name + ".tmp")

        shutil.copy2(source_path, tmp_path)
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
        :return: 儲存後的自訂封面路徑；對應表寫入失敗時回滾並回傳 None
        """
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)
        norm_ext = self._normalize_ext(ext)
        dest_path = CUSTOM_COVERS_DIR / f"{manga_id}{norm_ext}"
        tmp_path = dest_path.with_name(dest_path.name + ".tmp")

        tmp_path.write_bytes(image_bytes)
        committed = self._commit_cover_tmp(manga_id, dest_path, tmp_path)
        if committed is not None:
            _safe_print(f"[cover] saved from bytes ({len(image_bytes)}B) -> {dest_path}")
        return committed

    def remove_cover(self, manga_id: str) -> bool:
        """
        移除漫畫的自訂封面
        :param manga_id: 漫畫 ID
        :return: 是否成功；對應表寫入失敗時回傳 False 並保留記錄與圖片檔
        """
        if manga_id not in self._covers:
            return True

        # 先更新對應表，寫入成功後才刪檔 —— 反向操作會在失敗時留下
        # 「記錄還在、檔案已消失」的不一致狀態。
        removed_path = self._covers.pop(manga_id)
        if not self.save():
            self._covers[manga_id] = removed_path
            return False

        cover_path = Path(removed_path)
        if cover_path.exists():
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