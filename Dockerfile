# =====================================================================
#  VHS-Streamer для NVIDIA Jetson (ARM64)
# =====================================================================
#  Базовый образ: L4T (Linux for Tegra) r32.7.x — JetPack 4.6.x.
#  Python 3.6, Ubuntu 18.04. Образ уже содержит CUDA, драйверы
#  и мультимедиа-библиотеки.
# =====================================================================
FROM nvcr.io/nvidia/l4t-ml:r32.7.1-py3

# Jetson-узлы работают только с IP-камерами, без локального аналогового захвата.
ENV VHS_ANALOG_SUPPORT=0

# ---------- Системные зависимости ----------
RUN apt-get update && apt-get install -y --no-install-recommends \
    # FFmpeg (с поддержкой Jetson-энкодеров через GStreamer/V4L2)
    ffmpeg \
    # Инструменты для сборки Python-пакетов
    build-essential \
    python3-dev \
    python3-pip \
    python3-venv \
    # Утилиты
    curl \
    wget \
    unzip \
    # Базовые библиотеки
    libc6 \
    # GStreamer для альтернативного аппаратного кодирования (nvv4l2)
    gstreamer1.0-tools \
    gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad \
    gstreamer1.0-plugins-ugly \
    gstreamer1.0-libav \
    # Библиотеки для OpenCV
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender-dev \
    libgomp1 \
    # OpenCV и NumPy из системных репозиториев (для aarch64 wheels нет)
    python3-opencv \
    python3-numpy \
    # Pillow — для favicon
    python3-pil \
    && rm -rf /var/lib/apt/lists/*

# ---------- Рабочая папка ----------
WORKDIR /app

# ---------- Python-зависимости ----------
# Копируем requirements.txt отдельно, чтобы кэшировать слой
COPY requirements.txt .

# Обновляем pip и setuptools
RUN pip3 install --upgrade "pip<24" "setuptools<60" wheel

# Устанавливаем зависимости из requirements.txt.
# OpenCV и NumPy уже поставлены через apt — их в requirements нет.
RUN pip3 install --no-cache-dir -r requirements.txt

# ---------- Копируем проект ----------
COPY VHS-Streamer/ /app/

# ---------- Скачиваем MediaMTX для ARM64 ----------
RUN mkdir -p /app/bin && \
    cd /app/bin && \
    wget -q https://github.com/bluenviron/mediamtx/releases/download/v1.13.0/mediamtx_v1.13.0_linux_arm64v8.tar.gz && \
    tar -xzf mediamtx_v1.13.0_linux_arm64v8.tar.gz && \
    rm mediamtx_v1.13.0_linux_arm64v8.tar.gz && \
    chmod +x mediamtx && \
    ls -la

# ---------- Порты ----------
# 8000 — Flask (веб-интерфейс)
# 8554 — RTSP (MediaMTX)
# 8889 — WebRTC (MediaMTX)
# 9997 — API MediaMTX (только локально, но пробросим для отладки)
EXPOSE 8000 8554 8889 9997

# ---------- Точка входа ----------
COPY entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh

ENTRYPOINT ["/app/entrypoint.sh"]