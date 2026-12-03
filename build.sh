#!/bin/bash
# =====================================================================
#  Сборка Docker-образа VHS-Streamer для Jetson
# =====================================================================
set -e

IMAGE_NAME="vhs-streamer-jetson"
IMAGE_TAG="latest"

echo "=============================================="
echo "  Сборка Docker-образа"
echo "  Имя: $IMAGE_NAME:$IMAGE_TAG"
echo "=============================================="
echo ""

# Проверка, что мы в правильной директории
if [ ! -f "Dockerfile" ]; then
    echo "[!] Dockerfile не найден. Запустите скрипт из папки VHS-Streamer-Jetson."
    exit 1
fi

# Проверка, что папка с проектом на месте
if [ ! -d "VHS-Streamer" ]; then
    echo "[!] Папка VHS-Streamer не найдена."
    echo "    Скопируйте туда файлы вашего проекта."
    exit 1
fi

echo "[*] Начинаю сборку..."
echo "    (Это может занять 10-20 минут при первой сборке)"
echo ""

docker build -t "$IMAGE_NAME:$IMAGE_TAG" .

echo ""
echo "=============================================="
echo "  Сборка завершена успешно!"
echo "=============================================="
echo ""
echo "Образ: $IMAGE_NAME:$IMAGE_TAG"
echo ""
echo "Для запуска используйте: ./run.sh"
echo ""