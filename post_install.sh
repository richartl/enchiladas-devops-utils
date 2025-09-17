#!/bin/sh
set -e

# Instala ffmpeg (solo la primera vez tardará un poco)
apt-get update -qq && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

# Ejecuta tu script Python con los argumentos que reciba el contenedor
exec python /work/split_rodecaster.py "$@"
