# Imagen base ligera con Python
FROM python:3.11-slim

# Evita prompts interactivos de apt
ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Instala FFmpeg y utilidades mínimas
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Crea carpeta de la app
WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copia solo el script (mejor caché de build)
COPY split_rodecaster.py /app/split_rodecaster.py
COPY concat_stems.py /app/concat_stems.py
COPY transcribe_tracks.py /app/transcribe_tracks.py

# Entrada por defecto: ejecutar el script y aceptar args desde 'command' de compose
ENTRYPOINT ["python", "/app/split_rodecaster.py"]
