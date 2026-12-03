#!/bin/bash
# =====================================================================
#  Запуск контейнера VHS-Streamer на Jetson
# =====================================================================
set -e

IMAGE_NAME="vhs-streamer-jetson"
IMAGE_TAG="latest"
CONTAINER_NAME="vhs-streamer"

echo "=============================================="
echo "  Запуск VHS-Streamer"
echo "=============================================="
echo ""

# Остановка и удаление старого контейнера (если есть)
if [ "$(docker ps -aq -f name=$CONTAINER_NAME)" ]; then
    echo "[*] Останавливаю старый контейнер..."
    docker stop "$CONTAINER_NAME" 2>/dev/null || true
    docker rm "$CONTAINER_NAME" 2>/dev/null || true
fi

# Проверка, что образ существует
if ! docker image inspect "$IMAGE_NAME:$IMAGE_TAG" >/dev/null 2>&1; then
    echo "[!] Образ $IMAGE_NAME:$IMAGE_TAG не найден."
    echo "    Сначала запустите: ./build.sh"
    exit 1
fi

echo "[*] Запускаю контейнер..."
echo ""
echo "    Web-интерфейс: http://<IP-устройства>:8000"
echo "    RTSP:          rtsp://<IP-устройства>:8554/<путь>"
echo "    WebRTC:        http://<IP-устройства>:8889/<путь>/"
echo ""
echo "    Для остановки нажмите Ctrl+C"
echo ""

# Запуск с пробросом портов и доступом к GPU
# --runtime nvidia — использует NVIDIA Container Runtime для доступа к GPU
# --gpus all — альтернативный синтаксис (зависит от версии Docker)
# -v — монтируем папку с конфигом и архивом, чтобы данные сохранялись
# --privileged — может понадобиться для доступа к устройствам Jetson (NVENC)
docker run --rm -it \
    --runtime nvidia \
    --privileged \
    --network host \
    -e VHS_ANALOG_SUPPORT=0 \
    -v "$(pwd)/VHS-Streamer/config.yaml:/app/config.yaml" \
    -v "$(pwd)/VHS-Streamer/mediamtx.yml:/app/mediamtx.yml" \
    -v "$(pwd)/VHS-Streamer/archive:/app/archive" \
    -v "$(pwd)/VHS-Streamer/logs:/app/logs" \
    --name "$CONTAINER_NAME" \
    "$IMAGE_NAME:$IMAGE_TAG"