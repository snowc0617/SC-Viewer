#!/bin/sh
# SC-Viewer Docker 非 root 權限降權啟動腳本（支援 PUID / PGID）
# ============================================================
# - 未設定 PUID / PGID 或已以非 root 啟動時，維持原本行為直接 exec "$@"
# - 對 /config 精準修正擁有者不符之檔案（相容從舊版 root 升級為 PUID/PGID）
# - 對 /cache 先檢查頂層擁有者，相符時僅快速檢查深度 2 內子目錄，避免萬張縮圖拖慢重啟
# - 絕對不修改漫畫原始目錄（/manga）權限

set -e

# 若使用者已透過 Docker --user / compose user: 以非 root 啟動，直接執行
if [ "$(id -u)" -ne 0 ]; then
    exec "$@"
fi

# 未設定 PUID 與 PGID 時維持原本 root 行為（100% 向後相容）
if [ -z "${PUID:-}" ] && [ -z "${PGID:-}" ]; then
    exec "$@"
fi

TARGET_UID="${PUID:-1000}"
TARGET_GID="${PGID:-1000}"

# 驗證 UID / GID 必須為非負整數
case "$TARGET_UID" in
    ''|*[!0-9]*)
        echo "[entrypoint] 錯誤：PUID 必須為非負整數，收到：${TARGET_UID}" >&2
        exit 1
        ;;
esac
case "$TARGET_GID" in
    ''|*[!0-9]*)
        echo "[entrypoint] 錯誤：PGID 必須為非負整數，收到：${TARGET_GID}" >&2
        exit 1
        ;;
esac

CONFIG_DIR="${SCVIEWER_CONFIG_DIR:-/config}"
CACHE_DIR="${SCVIEWER_CACHE_DIR:-/cache}"

# /config 檔案數少：精準修正所有擁有者不符的目錄與子檔案（避免舊版 root 檔案卡權限）
mkdir -p "$CONFIG_DIR"
find "$CONFIG_DIR" \( ! -uid "$TARGET_UID" -o ! -gid "$TARGET_GID" \) -exec chown "${TARGET_UID}:${TARGET_GID}" {} +

# /cache 可能累積大量縮圖：頂層不符才遞迴 chown，否則僅快速修正深度 2 內子目錄與直屬檔
mkdir -p "$CACHE_DIR"
CACHE_OWNER="$(stat -c '%u:%g' "$CACHE_DIR" 2>/dev/null || echo '')"
if [ "$CACHE_OWNER" != "${TARGET_UID}:${TARGET_GID}" ]; then
    chown -R "${TARGET_UID}:${TARGET_GID}" "$CACHE_DIR"
else
    find "$CACHE_DIR" -maxdepth 2 \( ! -uid "$TARGET_UID" -o ! -gid "$TARGET_GID" \) -exec chown "${TARGET_UID}:${TARGET_GID}" {} +
fi

# 指向可寫家目錄，避免非 root 無法存取 /root
export HOME="$CONFIG_DIR"

exec gosu "${TARGET_UID}:${TARGET_GID}" "$@"
