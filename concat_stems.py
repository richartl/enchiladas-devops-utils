#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import json
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Tuple


FNAME_RE = re.compile(r"^(?P<base>.+)_(?P<num>\d+)\.(?P<ext>wav)$", re.IGNORECASE)


def run(cmd: List[str]) -> None:
    proc = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    if proc.returncode != 0:
        sys.stderr.write(f"\n[cmd error] {' '.join(shlex.quote(c) for c in cmd)}\n")
        tail = "\n".join(proc.stderr.splitlines()[-60:])
        sys.stderr.write(tail + "\n")
        sys.exit(proc.returncode)


def ffprobe_info(path: Path) -> dict:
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
        str(path),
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
        sys.stderr.write(f"No se encontró stream de audio en: {path}\n")
        sys.exit(1)
    s = streams[0]
    return {
        "codec_name": s.get("codec_name", ""),
        "sample_rate": int(s.get("sample_rate", "48000")),
        "channels": int(s.get("channels", 0)),
    }


def discover_parts(indir: Path, ext: str = "wav") -> Dict[str, List[Tuple[int, Path]]]:
    groups: Dict[str, List[Tuple[int, Path]]] = {}
    for p in sorted(indir.glob(f"*.{ext}")):
        m = FNAME_RE.match(p.name)
        if not m:
            continue
        base = m.group("base")
        num = int(m.group("num"))
        groups.setdefault(base, []).append((num, p))
    # Ordena cada grupo por sufijo numérico
    for base in list(groups.keys()):
        groups[base].sort(key=lambda x: x[0])
    return groups


def write_concat_list(paths: List[Path]) -> Path:
    # Concat demuxer espera líneas: file '/ruta/archivo.wav'
    # Si un path tiene comillas simples, se escapan como '\'' (formato ffmpeg).
    def quote_for_concat(p: Path) -> str:
        s = str(p)
        s = s.replace("'", r"'\''")
        return f"file '{s}'"

    tf = tempfile.NamedTemporaryFile(
        delete=False, suffix=".txt", mode="w", encoding="utf-8"
    )
    with tf as f:
        for p in paths:
            f.write(quote_for_concat(p) + "\n")
    return Path(tf.name)


def concat_group(base: str, parts: List[Path], out_path: Path, overwrite: bool) -> None:
    if out_path.exists() and not overwrite:
        print(f"[skip] Ya existe: {out_path.name}")
        return

    # Validación de formato uniforme
    ref = ffprobe_info(parts[0])
    for p in parts[1:]:
        info = ffprobe_info(p)
        if (info["codec_name"], info["sample_rate"], info["channels"]) != (
            ref["codec_name"],
            ref["sample_rate"],
            ref["channels"],
        ):
            raise SystemExit(
                f"[x] Diferencia de formato en {base}: "
                f"{parts[0].name}={ref} vs {p.name}={info}"
            )

    listfile = write_concat_list(parts)
    try:
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listfile),
            "-c",
            "copy",
            str(out_path),
        ]
        print(f"[+] Concatenando {base}: {len(parts)} partes -> {out_path.name}")
        run(cmd)
    finally:
        try:
            listfile.unlink(missing_ok=True)  # requiere Python 3.8+
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(
        description="Concatena partes *_<n>.wav por canal en un solo WAV sin pérdida (ffmpeg -c copy)."
    )
    ap.add_argument(
        "--indir", default=".", help="Directorio con los WAV de entrada (p.ej. /out)."
    )
    ap.add_argument(
        "--outdir",
        default="",
        help="Directorio de salida (por defecto, mismo que --indir).",
    )
    ap.add_argument(
        "--ext", default="wav", help="Extensión a procesar (por defecto: wav)."
    )
    ap.add_argument(
        "--names",
        default="",
        help="Lista separada por comas de bases a procesar (p.ej. 'Glow,Richard,Mix,IntroOutro').",
    )
    ap.add_argument(
        "--out-suffix",
        default="merged",
        help="Sufijo del archivo de salida (p.ej. 'merged' -> Glow_merged.wav).",
    )
    ap.add_argument(
        "--min-parts",
        type=int,
        default=1,
        help="Mínimo de partes para procesar (por defecto: 1).",
    )
    ap.add_argument(
        "--overwrite",
        action="store_true",
        help="Sobrescribir si el archivo de salida ya existe.",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="Solo listar lo que se haría, sin ejecutar ffmpeg.",
    )
    args = ap.parse_args()

    indir = Path(args.indir).resolve()
    outdir = Path(args.outdir).resolve() if args.outdir else indir
    outdir.mkdir(parents=True, exist_ok=True)

    wanted = (
        set(x.strip() for x in args.names.split(",") if x.strip())
        if args.names
        else set()
    )

    groups = discover_parts(indir, args.ext)
    if not groups:
        print(f"[i] No se encontraron archivos '*_N.{args.ext}' en {indir}")
        return

    total_done = 0
    for base, pairs in groups.items():
        if wanted and base not in wanted:
            continue

        parts = [p for _, p in pairs]
        if len(parts) < args.min_parts:
            print(
                f"[i] {base}: {len(parts)} parte(s) (< min {args.min_parts}), omitiendo."
            )
            continue

        out_path = outdir / f"{base}_{args.out_suffix}.{args.ext}"

        if args.dry_run:
            print(f"[dry-run] {base}: {len(parts)} -> {out_path.name}")
            for p in parts:
                print(f"   - {p.name}")
            continue

        concat_group(base, parts, out_path, overwrite=args.overwrite)
        total_done += 1

    print(f"\n✅ Hecho. Grupos procesados: {total_done}")


if __name__ == "__main__":
    main()
