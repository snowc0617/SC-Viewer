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

    def set_cover(self, manga_id: str, source_path: Path) -> Optional[Path]:
        """
        為漫畫設定自訂封面
        將圖片複製到 custom_covers 目錄並記錄對應關係
        :param manga_id: 漫畫 ID
        :param source_path: 使用者選擇的圖片路徑
        :return: 儲存後的自訂封面路徑；對應表寫入失敗時回滾並回傳 None
        """
        # 確保目標目錄存在
        CUSTOM_COVERS_DIR.mkdir(parents=True, exist_ok=True)

        # 目標檔案：以 manga_id 為檔名，保留原始副檔名
        ext = source_path.suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"):
            ext = ".jpg"  # 預設使用 jpg

        dest_path = CUSTOM_COVERS_DIR / f"{manga_id}{ext}"
        tmp_path = dest_path.with_name(dest_path.name + ".tmp")

        # 先複製到暫存檔，等對應表寫入成功才以 os.replace 原子替換，
        # 這樣儲存失敗時不會破壞使用者原有的封面圖。
        shutil.copy2(source_path, tmp_path)

        # 記錄對應關係
        previous = self._covers.get(manga_id)
        self._covers[manga_id] = str(dest_path)
        if not self.save():
            # 回滾：還原對應關係並移除暫存檔，避免留下孤兒圖片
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
        _safe_print(f"[cover] saved: {source_path} -> {dest_path}")

        return dest_path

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