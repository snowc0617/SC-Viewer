"""
本地隨附中繼資料讀取器（零網路、零解壓）
========================================
從漫畫資料夾或壓縮檔（ZIP/CBZ/RAR/CBR）記憶體內讀取常見本地中繼資料檔：
- ComicInfo.xml（ComicRack / Komga / Kavita 標準）
- info.json（gallery-dl / HDoujin Downloader / LANraragi 常見格式）
- galleryinfo.txt（EhViewer / H@H 常見格式）

嚴格遵守不解壓至硬碟原則（AGENTS.md 陷阱 4）。
"""

import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Optional

from ..utils import safe_print as _safe_print
from . import ScrapeCandidate

try:
    import rarfile as _rarfile
    _RARFILE_AVAILABLE = True
except ImportError:
    _rarfile = None  # type: ignore
    _RARFILE_AVAILABLE = False

_MAX_META_FILE_BYTES = 2 * 1024 * 1024  # 2 MB 安全上限（防 XML bomb / 超大檔）

_TARGET_NAMES = ("comicinfo.xml", "info.json", "galleryinfo.txt")


def _split_csv_tags(raw: str) -> list[str]:
    """將逗號／頓號／分號分隔的標籤字串拆解並去重。"""
    if not raw:
        return []
    parts = re.split(r"[,，;；]+", raw)
    result: list[str] = []
    seen: set[str] = set()
    for p in parts:
        cleaned = p.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            result.append(cleaned)
    return result


def _parse_comic_info_xml(raw_bytes: bytes, fallback_title: str) -> Optional[ScrapeCandidate]:
    """解析 ComicInfo.xml 位元組為 ScrapeCandidate。"""
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError:
        return None

    def _find_text(tag_name: str) -> str:
        # 容錯命名空間或大小寫差異
        for child in root:
            local = child.tag.split("}", 1)[-1].lower()
            if local == tag_name.lower() and child.text:
                return child.text.strip()
        return ""

    title = _find_text("Title") or _find_text("Series") or fallback_title
    summary = _find_text("Summary")
    source_url = _find_text("Web")

    tags: list[str] = []
    seen: set[str] = set()
    for field_name in ("Tags", "Genre", "Characters", "Writer", "Penciller"):
        for item in _split_csv_tags(_find_text(field_name)):
            if item.lower() not in seen:
                seen.add(item.lower())
                tags.append(item)

    if not summary and not tags:
        return None

    return ScrapeCandidate(
        source="local",
        source_id="ComicInfo.xml",
        title=title,
        summary=summary,
        tags=tags,
        source_url=source_url,
        confidence="exact",
        match_reason="local_file",
        similarity=1.0,
    )


def _parse_info_json(raw_bytes: bytes, fallback_title: str) -> Optional[ScrapeCandidate]:
    """解析 info.json（支援 gallery-dl / HDoujin / 通用結構）。"""
    try:
        data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None

    # 某些工具會把實際中繼資料包在 manga_info 或 gallery 底下
    inner = data.get("manga_info") if isinstance(data.get("manga_info"), dict) else data

    title = str(
        inner.get("title") or inner.get("title_jpn") or inner.get("name") or fallback_title
    ).strip()
    summary = str(
        inner.get("summary") or inner.get("description") or inner.get("comment") or ""
    ).strip()
    source_url = str(inner.get("url") or inner.get("source_url") or "").strip()

    tags: list[str] = []
    raw_tags: list[str] = []
    seen: set[str] = set()

    def _add_tag(val: str) -> None:
        cleaned = val.strip()
        if not cleaned:
            return
        if ":" in cleaned:
            raw_tags.append(cleaned)
            cleaned = cleaned.split(":", 1)[1].strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            tags.append(cleaned)

    raw_tag_field = inner.get("tags")
    if isinstance(raw_tag_field, list):
        for item in raw_tag_field:
            if isinstance(item, str):
                _add_tag(item)
    elif isinstance(raw_tag_field, dict):
        # gallery-dl / HDoujin 格式：{"female": ["glasses"], "artist": ["..."]}
        for ns, vals in raw_tag_field.items():
            if isinstance(vals, list):
                for v in vals:
                    if isinstance(v, str) and v.strip():
                        _add_tag(f"{ns}:{v.strip()}")
    elif isinstance(raw_tag_field, str):
        for item in _split_csv_tags(raw_tag_field):
            _add_tag(item)

    if not summary and not tags:
        return None

    return ScrapeCandidate(
        source="local",
        source_id="info.json",
        title=title,
        summary=summary,
        tags=tags,
        raw_tags=raw_tags,
        source_url=source_url,
        confidence="exact",
        match_reason="local_file",
        similarity=1.0,
    )


def _parse_galleryinfo_txt(raw_bytes: bytes, fallback_title: str) -> Optional[ScrapeCandidate]:
    """解析 EhViewer / H@H 產生的 galleryinfo.txt。"""
    text = raw_bytes.decode("utf-8", errors="replace")
    title = fallback_title
    raw_tags: list[str] = []
    tags: list[str] = []
    summary_lines: list[str] = []
    in_comments = False

    for line in text.splitlines():
        if in_comments:
            summary_lines.append(line)
            continue
        low = line.lower()
        if low.startswith("title:"):
            val = line.split(":", 1)[1].strip()
            if val:
                title = val
        elif low.startswith("tags:"):
            val = line.split(":", 1)[1].strip()
            for item in _split_csv_tags(val):
                if ":" in item:
                    raw_tags.append(item)
                    tag_val = item.split(":", 1)[1].strip()
                else:
                    tag_val = item
                if tag_val and tag_val not in tags:
                    tags.append(tag_val)
        elif low.startswith("uploader's comments:"):
            in_comments = True
            first = line.split(":", 1)[1].strip()
            if first:
                summary_lines.append(first)

    summary = "\n".join(summary_lines).strip()
    if not summary and not tags:
        return None

    return ScrapeCandidate(
        source="local",
        source_id="galleryinfo.txt",
        title=title,
        summary=summary,
        tags=tags,
        raw_tags=raw_tags,
        confidence="exact",
        match_reason="local_file",
        similarity=1.0,
    )


def _read_folder_meta_file(folder: Path) -> Optional[tuple[str, bytes]]:
    """在實體資料夾頂層尋找第一個符合的本地中繼資料檔。"""
    if not folder.is_dir():
        return None
    try:
        entries = {p.name.lower(): p for p in folder.iterdir() if p.is_file()}
    except OSError:
        return None

    for target in _TARGET_NAMES:
        fp = entries.get(target)
        if fp is None:
            continue
        try:
            if fp.stat().st_size > _MAX_META_FILE_BYTES:
                continue
            return target, fp.read_bytes()
        except OSError:
            continue
    return None


def _read_archive_meta_file(archive_path: Path) -> Optional[tuple[str, bytes]]:
    """於記憶體內從 ZIP/CBZ/RAR/CBR 讀取中繼資料檔（絕不解壓到硬碟）。"""
    if not archive_path.is_file():
        return None
    ext = archive_path.suffix.lower()

    if ext in (".zip", ".cbz"):
        try:
            with zipfile.ZipFile(archive_path, "r") as zf:
                by_base: dict[str, zipfile.ZipInfo] = {}
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    base = Path(info.filename).name.lower()
                    if base in _TARGET_NAMES and base not in by_base:
                        by_base[base] = info
                for target in _TARGET_NAMES:
                    info = by_base.get(target)
                    if info is not None and info.file_size <= _MAX_META_FILE_BYTES:
                        with zf.open(info, "r") as fp:
                            data = fp.read(_MAX_META_FILE_BYTES + 1)
                        if len(data) <= _MAX_META_FILE_BYTES:
                            return target, data
        except (zipfile.BadZipFile, OSError, RuntimeError) as e:
            _safe_print(f"[scraper:local] zip read skipped ({archive_path.name}): {e}")
        return None

    if ext in (".rar", ".cbr") and _RARFILE_AVAILABLE and _rarfile is not None:
        try:
            with _rarfile.RarFile(archive_path, "r") as rf:
                by_base_rar: dict[str, object] = {}
                for info in rf.infolist():
                    if info.is_dir():
                        continue
                    base = Path(info.filename).name.lower()
                    if base in _TARGET_NAMES and base not in by_base_rar:
                        by_base_rar[base] = info
                for target in _TARGET_NAMES:
                    info = by_base_rar.get(target)
                    if info is not None and getattr(info, "file_size", 0) <= _MAX_META_FILE_BYTES:
                        with rf.open(info.filename, "r") as fp:
                            data = fp.read(_MAX_META_FILE_BYTES + 1)
                        if len(data) <= _MAX_META_FILE_BYTES:
                            return target, data
        except Exception as e:
            _safe_print(f"[scraper:local] rar read skipped ({archive_path.name}): {e}")
    return None


class LocalMetadataScraper:
    """讀取漫畫本地隨附的 ComicInfo.xml / info.json / galleryinfo.txt"""

    def read_for_manga(self, manga: dict) -> Optional[ScrapeCandidate]:
        """嘗試從漫畫資料夾或壓縮檔讀取本地中繼資料，未找到回傳 None。"""
        full_path_str = manga.get("full_path")
        if not full_path_str:
            return None
        path = Path(full_path_str)
        manga_type = manga.get("type", "folder")
        fallback_title = manga.get("name", "")

        found: Optional[tuple[str, bytes]] = None
        if manga_type == "archive":
            found = _read_archive_meta_file(path)
        elif manga_type == "folder":
            found = _read_folder_meta_file(path)
        else:
            return None

        if found is None:
            return None

        filename, raw_bytes = found
        if filename == "comicinfo.xml":
            return _parse_comic_info_xml(raw_bytes, fallback_title)
        if filename == "info.json":
            return _parse_info_json(raw_bytes, fallback_title)
        if filename == "galleryinfo.txt":
            return _parse_galleryinfo_txt(raw_bytes, fallback_title)
        return None
