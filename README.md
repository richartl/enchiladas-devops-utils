Separar pistas RØDECaster Pro (v1) con FFmpeg + Docker

Este proyecto separa automáticamente las pistas de un WAV multicanal grabado con RØDECaster Pro (v1) usando FFmpeg dentro de un contenedor Docker.
Mantiene sample rate y codec/bit depth del archivo original (sin pérdida).

🚀 Requisitos

Docker

En macOS: Docker Desktop o Colima

Docker Compose

v2: el comando es docker compose (sin guion)

Legacy: docker-compose (con guion)

Si NO usas Docker Desktop en macOS
brew install docker colima
colima start

# (opcional) Instalar plugin compose v2 si no viene
mkdir -p ~/.docker/cli-plugins
curl -SL https://github.com/docker/compose/releases/download/v2.23.3/docker-compose-darwin-$(uname -m) \
  -o ~/.docker/cli-plugins/docker-compose
chmod +x ~/.docker/cli-plugins/docker-compose
docker compose version

📁 Estructura sugerida
tu-proyecto/
├─ Dockerfile
├─ docker-compose.yml
├─ split_rodecaster.py        # script principal
├─ audio/
│  └─ POD00005.wav            # tu archivo de entrada
├─ out/                       # se escribe aquí la salida
└─ .dockerignore              # (opcional)


.dockerignore (opcional)

audio/
out/
*.pyc
__pycache__/
.git
.DS_Store

🧠 Mapeo de canales (RØDECaster Pro 1 → índices 0-based)

01 → Mix_L (c0)

02 → Mix_R (c1)

03 → Glow (c2)

04 → Richard (c3)

05 → Invitado1 / --guest1 (c4)

06 → Invitado2 / --guest2 (c5)

13 → IntroOutro_L (c12)

14 → IntroOutro_R (c13)

🧰 Archivos del proyecto

Dockerfile

FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY split_rodecaster.py /app/split_rodecaster.py

ENTRYPOINT ["python", "/app/split_rodecaster.py"]


docker-compose.yml

version: "3.9"
services:
  rodecaster-split:
    build: .
    image: rodecaster-split:latest
    working_dir: /app
    volumes:
      - ./audio:/audio
      - ./out:/out
    # ENTRYPOINT ya llama al script; aquí puedes definir args por defecto:
    command: ["--input", "/audio/POD00005.wav", "--guest1", "Invitado1", "--suffix", "1", "--outdir", "/out"]


💡 Para iterar sin rebuilds, puedes montar el script:

volumes:
  - ./split_rodecaster.py:/app/split_rodecaster.py:ro
  - ./audio:/audio
  - ./out:/out

🔨 Build (una vez o cuando cambie Dockerfile/script)
docker compose build     # Compose v2
# o
docker-compose build     # Legacy

▶️ Ejecución (ejemplos)

Parámetro de entrada

Versión actual del script: --input

Si tu copia anterior usaba --in, puedes usar ese alias en tu entorno (o actualiza a --input).

A) Tu ejemplo (legacy docker-compose) — Mix estéreo + mics + Intro/Outro

Este fue el que te funcionó:

docker-compose run --rm rodecaster-split \
  --in /audio/POD00005.wav \
  --guest1 Alex \
  --suffix 3 \
  --outdir /out \
  --mix-stereo-only


Si tu script ya usa --input, cambia --in por:

--input /audio/POD00005.wav

B) Equivalente con Compose v2
docker compose run rodecaster-split \
  --input /audio/POD00005.wav \
  --guest1 Alex \
  --suffix 3 \
  --outdir /out \
  --mix-stereo-only


ℹ️ En algunas instalaciones de Compose v2, run no soporta --rm.
Si quieres limpiar contenedores detenidos:

docker compose rm -f
# o si levantaste servicios con 'up'
docker compose down

C) Otros casos comunes

1) Caso típico con todo (Mix estéreo + Mix_L/Mix_R mono + mics + Intro/Outro):

docker compose run rodecaster-split \
  --input /audio/podcast_multicanal.wav \
  --guest1 Alex --guest2 Luis \
  --suffix 1 \
  --outdir /out


2) Omitir mezcla estéreo (solo mics + Intro/Outro):

docker compose run rodecaster-split \
  --input /audio/podcast_multicanal.wav \
  --skip-mix \
  --suffix 1 \
  --outdir /out


3) Solo micrófonos (Glow, Richard, Invitados):

docker compose run rodecaster-split \
  --input /audio/podcast_multicanal.wav \
  --only-mics \
  --guest1 Alex --guest2 Luis \
  --suffix 1 \
  --outdir /out


4) Solo Mix estéreo (sin Mix_L/Mix_R mono):

docker compose run rodecaster-split \
  --input /audio/podcast_multicanal.wav \
  --mix-stereo-only \
  --suffix 1 \
  --outdir /out

⚙️ Parámetros del script

--input (obligatorio): ruta del WAV multicanal dentro del contenedor (ej. /audio/mi.wav).
(En copias antiguas puede aparecer como --in)

--guest1 (opcional): nombre para canal 5 (por defecto Invitado1).

--guest2 (opcional): nombre para canal 6 (por defecto Invitado2).

--suffix (opcional): sufijo para archivos (por defecto 1).

Ej.: Glow_1.wav, Richard_1.wav, Alex_1.wav…

--outdir (opcional): carpeta de salida (por defecto, junto al input; en este setup usa /out).

--skip-mix (opcional): no extrae Mix_L/Mix_R.

--only-mics (opcional): extrae solo micrófonos (incompatible con --skip-mix).

--mix-stereo-only (opcional): genera solo Mix en estéreo (L=c0, R=c1), sin Mix_L/Mix_R mono.

✅ Verificación de calidad

El script preserva codec PCM y sample rate del archivo original.
Para verificar un archivo resultante:

ffprobe -v error -show_entries stream=codec_name,sample_rate,channels \
  -of compact=p=0:nk=1 out/Mix_3.wav
# Ejemplo: codec_name=pcm_s24le|sample_rate=48000|channels=2

🧩 Problemas comunes (y soluciones)

No veo archivos en out/

Verifica que ./out existe y está montado: - ./out:/out

Asegúrate de pasar --outdir /out

Si actualizaste el script, ejecuta docker compose build o docker-compose build

zsh: command not found: docker-compose

Usa docker compose (sin guion) o instala el plugin según arriba.

Compose v2: unknown flag: --rm

Algunas instalaciones no soportan --rm en run. Usa:

docker compose rm -f
# o
docker compose down


FFmpeg: Cannot find a matching stream for unlabeled input pad pan:default

Ya resuelto en el script: se etiqueta entrada/salida del filtro ([0:a] … [outa]) y se mapea con -map [outa].

📝 Notas

Si actualizas split_rodecaster.py, vuelve a construir la imagen:

docker compose build


Intro/Outro se exporta en un solo WAV estéreo combinando c12 y c13.
¿Quieres también L y R en archivos mono separados? Se puede añadir un flag --intro-split.

🆕 Novedades recientes

Arreglo robusto del filtro pan con etiquetas ([0:a] … [outa]).

Nuevo Mix estéreo (Mix_*.wav: L=c0, R=c1).

Flag --mix-stereo-only para omitir Mix_L/Mix_R mono.


split_rodecaster.py — Separar stems sin pérdida

Qué hace
Toma un WAV multicanal de RØDECaster Pro (v1) y exporta stems: Mix estéreo, micrófonos (Glow, Richard, Invitados) e Intro/Outro, preservando codec y sample rate.

Requisitos
Docker + Docker Compose. (La imagen ya incluye FFmpeg.)

Ejecutar (rápido)
Coloca tu archivo en ./audio/ y corre:

docker-compose run --rm rodecaster-split \
  --input /audio/POD00005.wav \
  --guest1 Alex \
  --suffix 3 \
  --outdir /out \
  --mix-stereo-only


Salida en ./out/ (montado como /out): Mix_3.wav, Glow_3.wav, Richard_3.wav, Invitado1_3.wav, Invitado2_3.wav, IntroOutro_3.wav.

concat_stems.py — Unir partes por canal sin recomprimir

Qué hace
Une archivos por canal con patrón Base_#.wav (p. ej. Glow_1.wav, Glow_2.wav) en un solo WAV por canal sin pérdida (ffmpeg -c copy).

Requisitos
Docker + Docker Compose. (Usa la misma imagen.)

Ejecutar (rápido)
Asumiendo que tus stems están en ./out/ y quieres resultados en ./merged/:

docker-compose run --rm stems-concat \
  --indir /in \
  --outdir /out \
  --out-suffix full \
  --names IntroOutro,Glow,Richard,Mix \
  --overwrite


Entradas: ./out/ (montado como /in).
Salidas: ./merged/ (montado como /out), p. ej. Glow_full.wav, Richard_full.wav, Mix_full.wav, IntroOutro_full.wav.
Agrega --dry-run para validar sin escribir archivos.
