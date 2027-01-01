# SC-Viewer Docker 映像檔（無頭 Web 伺服器模式 / Linux NAS）
# ==========================================================
# 建置：docker build -t sc-viewer:local .
# 啟動：docker compose up -d --build

FROM python:3.11-slim

# 基本執行環境設定
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SCVIEWER_HOST=0.0.0.0 \
    SCVIEWER_PORT=8765 \
    SCVIEWER_HEADLESS=1 \
    SCVIEWER_CONFIG_DIR=/config \
    SCVIEWER_CACHE_DIR=/cache \
    SCVIEWER_MANGA_DIR=/manga

WORKDIR /app

# 安裝可選系統相依：
# - unar：供 rarfile 讀取 RAR/CBR（Debian main 套件，支援 RAR4/RAR5）
# - gosu：供 docker-entrypoint.sh 依 PUID/PGID 降權為非 root 執行
RUN apt-get update \
    && apt-get install -y --no-install-recommends unar gosu \
    && rm -rf /var/lib/apt/lists/*

# 先安裝 Python 依賴以善用 Docker 層快取
COPY requirements-server.txt /app/requirements-server.txt
RUN pip install --no-cache-dir -r /app/requirements-server.txt

# 複製執行期所需的程式碼與靜態資源
COPY server.py /app/server.py
COPY backend /app/backend
COPY frontend /app/frontend
COPY icon /app/icon
COPY logo /app/logo

# 複製非 root 降權入口腳本並強制 LF 換行（避免 Windows 簽出帶入 CRLF）
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/docker-entrypoint.sh \
    && chmod +x /usr/local/bin/docker-entrypoint.sh

# 建立預設掛載目錄
RUN mkdir -p /manga /config /cache

VOLUME ["/manga", "/config", "/cache"]
EXPOSE 8765

# 健康檢查：打公開白名單端點（啟用登入認證時仍回傳 200）
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('SCVIEWER_PORT', '8765'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/auth/status', timeout=3)" || exit 1

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "server.py"]
