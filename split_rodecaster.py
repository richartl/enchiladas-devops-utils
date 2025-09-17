#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

# Mapeo RØDECaster Pro (v1) -> índices 0-based de FFmpeg
# 01 → Mix_L (0)
# 02 → Mix_R (1)
# 03 → Glow (2)
# 04 → Richard (3)
# 05 → Invitado1 (4)
# 06 → Invitado2 (5)
# 13 → IntroOutro_L (12)
# 14 → IntroOutro_R (13)
CHAN = {
    "Mix_L": 0,
    "Mix_R": 1,
    "Glow": 2,
    "Richard": 3,
    "Guest1": 4,
    "Guest2": 5,
    "IntroOutro_L": 12,
    "IntroOutro_R": 13,
}


def run(cmd: list[str]) -> None:
    """Ejecuta un comando y falla con mensaje claro si hay error."""
    proc = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    if proc.returncode != 0:
        sys.stderr.write(
            f"\n[ffmpeg] ERROR ({proc.returncode})\n{' '.join(shlex.quote(c) for c in cmd)}\n"
        )
        tail = "\n".join(proc.stderr.splitlines()[-60:])
        sys.stderr.write(tail + "\n")
        sys.exit(proc.returncode)


def ffprobe_info(input_path: str) -> dict:
    """Obtiene codec, sample_rate y channels del primer stream de audio."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_name,sample_rate,channels",
        "-of",
        "json",
        input_path,
    ]
    proc = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr + "\n")
        sys.exit(proc.returncode)
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    if not streams:
        sys.stderr.write("No se encontró stream de audio en el archivo.\n")
        sys.exit(1)
    s = streams[0]
    return {
        "codec_name": s.get("codec_name", ""),
        "sample_rate": int(s.get("sample_rate", "48000")),
        "channels": int(s.get("channels", 0)),
    }


def safe_name(name: str) -> str:
    """Convierte un nombre en algo seguro para nombre de archivo."""
    n = re.sub(r"\s+", "_", (name or "").strip())
    n = re.sub(r"[^A-Za-z0-9_\-\.ÁÉÍÓÚáéíóúÑñ]", "", n)
    return n or "untitled"


def extract_mono(
    input_path: str, out_path: str, ch_index: int, codec: str, sr: int
) -> None:
    """Extrae un canal mono usando pan etiquetado."""
    pan_expr = f"[0:a]pan=1c|c0=c{ch_index}[outa]"
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        input_path,
        "-filter_complex",
        pan_expr,
        "-map",
        "[outa]",
        "-c:a",
        codec,
        "-ar",
        str(sr),
        out_path,
    ]
    run(cmd)


def extract_stereo_from_pair(
    input_path: str, out_path: str, left_idx: int, right_idx: int, codec: str, sr: int
) -> None:
    """Crea un archivo estéreo a partir de dos canales mono del multicanal."""
    pan_expr = f"[0:a]pan=stereo|c0=c{left_idx}|c1=c{right_idx}[outa]"
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        input_path,
        "-filter_complex",
        pan_expr,
        "-map",
        "[outa]",
        "-c:a",
        codec,
        "-ar",
        str(sr),
        out_path,
    ]
    run(cmd)


def main():
    parser = argparse.ArgumentParser(
        description="Separa pistas de un WAV multicanal de RØDECaster Pro (v1) usando FFmpeg (pan etiquetado)."
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Ruta del WAV multicanal (ej. /audio/podcast.wav).",
    )
    parser.add_argument(
        "--guest1",
        default="Invitado1",
        help="Nombre para canal 5 (por defecto: Invitado1).",
    )
    parser.add_argument(
        "--guest2",
        default="Invitado2",
        help="Nombre para canal 6 (por defecto: Invitado2).",
    )
    parser.add_argument(
        "--suffix", default="1", help="Sufijo para archivos de salida (por defecto: 1)."
    )
    parser.add_argument(
        "--outdir",
        default="",
        help="Directorio de salida. Por defecto, junto al input.",
    )
    parser.add_argument(
        "--skip-mix", action="store_true", help="No extraer Mix_L/Mix_R."
    )
    parser.add_argument(
        "--only-mics",
        action="store_true",
        help="Extraer solo micrófonos (incompatible con --skip-mix).",
    )
    parser.add_argument(
        "--mix-stereo-only",
        action="store_true",
        help="Genera solo Mix estéreo, sin Mix_L/Mix_R mono.",
    )

    args = parser.parse_args()

    if args.skip_mix and args.only_mics:
        sys.stderr.write(
            "Las opciones --skip-mix y --only-mics son incompatibles. Usa solo una.\n"
        )
        sys.exit(2)

    in_path = Path(args.input)
    if not in_path.exists():
        sys.stderr.write(f"Input no encontrado: {in_path}\n")
        sys.exit(1)

    outdir = Path(args.outdir) if args.outdir else in_path.parent
    outdir.mkdir(parents=True, exist_ok=True)

    info = ffprobe_info(str(in_path))
    codec_in = info["codec_name"]
    sr = info["sample_rate"]
    total_ch = info["channels"]

    # Determina codec de salida: preserva PCM si el source ya es PCM; si no, usa pcm_s24le (sin pérdida).
    codec_out = codec_in if codec_in.startswith("pcm_") else "pcm_s24le"

    # Validaciones mínimas de canales por si el WAV no es el esperado.
    required = [CHAN["Glow"], CHAN["Richard"], CHAN["Guest1"], CHAN["Guest2"]]
    if not args.only_mics:
        required.extend([CHAN["IntroOutro_L"], CHAN["IntroOutro_R"]])
        if not args.skip_mix:
            required.extend([CHAN["Mix_L"], CHAN["Mix_R"]])

    if total_ch <= max(required):
        sys.stderr.write(
            f"El archivo tiene {total_ch} canales, pero se requiere al menos {max(required)+1} "
            f"para el mapeo esperado de RØDECaster Pro.\n"
        )
        sys.exit(1)

    # Nombres de salida
    guest1_name = safe_name(args.guest1 or "Invitado1")
    guest2_name = safe_name(args.guest2 or "Invitado2")
    suffix = safe_name(args.suffix)

    tasks: list[tuple[str, object, str]] = []

    # MIX: si no es only-mics y no se pidió skip-mix
    if not args.only_mics and not args.skip_mix:
        # WAV estéreo del mix (L=c0, R=c1)
        tasks.append(("Mix", (CHAN["Mix_L"], CHAN["Mix_R"]), "stereo"))
        # Opcionalmente, también los monos
        if not args.mix_stereo_only:
            tasks.append(("Mix_L", CHAN["Mix_L"], "mono"))
            tasks.append(("Mix_R", CHAN["Mix_R"], "mono"))

    # Micrófonos (Glow, Richard, Guest1, Guest2)
    mic_names = [
        ("Glow", CHAN["Glow"]),
        ("Richard", CHAN["Richard"]),
        (guest1_name, CHAN["Guest1"]),
        (guest2_name, CHAN["Guest2"]),
    ]
    for name, ch in mic_names:
        tasks.append((name, ch, "mono"))

    # Intro/Outro estéreo salvo que estemos en only-mics
    if not args.only_mics:
        tasks.append(
            ("IntroOutro", (CHAN["IntroOutro_L"], CHAN["IntroOutro_R"]), "stereo")
        )

    # Ejecuta
    print(f"[info] Input: {in_path}")
    print(f"[info] Codec entrada: {codec_in}  |  SR: {sr} Hz  |  Canales: {total_ch}")
    print(f"[info] Codec salida:  {codec_out}")
    print(f"[info] Carpeta salida: {outdir}")

    for entry in tasks:
        name, ch, mode = entry
        if mode == "mono":
            out_file = outdir / f"{name}_{suffix}.wav"
            print(f"[+] MONO: {name} (c{ch}) -> {out_file.name}")
            extract_mono(str(in_path), str(out_file), int(ch), codec_out, sr)
        elif mode == "stereo":
            left, right = ch  # type: ignore
            out_file = outdir / f"{name}_{suffix}.wav"
            print(f"[+] ESTÉREO: {name} (L=c{left}, R=c{right}) -> {out_file.name}")
            extract_stereo_from_pair(
                str(in_path), str(out_file), int(left), int(right), codec_out, sr
            )
        else:
            sys.stderr.write(f"Modo desconocido: {mode}\n")
            sys.exit(3)

    print(
        "\n✅ Listo. Verifica con ffprobe alguno de los archivos resultantes si deseas:"
    )
    example = outdir / f"{mic_names[0][0]}_{suffix}.wav"
    print(
        'ffprobe -v error -show_entries stream=codec_name,sample_rate,channels -of compact=p=0:nk=1 "{}"'.format(
            example
        )
    )


if __name__ == "__main__":
    main()
