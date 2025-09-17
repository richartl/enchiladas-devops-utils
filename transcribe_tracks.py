#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Any


def hhmmss(sec: float) -> str:
    s = max(sec, 0.0)
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    ss = s % 60
    return f"{h:02d}:{m:02d}:{ss:06.3f}"


def srt_ts(t: float) -> str:
    s = max(t, 0.0)
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:06.3f}".replace(".", ",")


def vtt_ts(t: float) -> str:
    s = max(t, 0.0)
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:06.3f}"


def infer_speaker(fname: str) -> str:
    base = Path(fname).stem
    parts = re.split(r"[ _-]+", base, maxsplit=1)
    return parts[0] if parts else base


def parse_map(maps: List[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for m in maps or []:
        if "=" in m:
            k, v = m.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def load_model(prefer: str, device: str, compute_type: str):
    if prefer == "auto":
        try:
            from faster_whisper import WhisperModel

            return "faster", WhisperModel(
                "small", device=device, compute_type=compute_type
            )
        except Exception as e:
            print(
                f"[warn] faster-whisper no disponible ({e}). Probando openai-whisper...",
                file=sys.stderr,
            )
            import whisper

            return "whisper", whisper.load_model("small")
    elif prefer == "faster":
        from faster_whisper import WhisperModel

        return "faster", WhisperModel("small", device=device, compute_type=compute_type)
    else:
        import whisper

        return "whisper", whisper.load_model("small")


def transcribe_faster(
    model, wav: str, lang: str | None, vad: bool
) -> List[Dict[str, Any]]:
    segments, _info = model.transcribe(wav, language=lang, vad_filter=vad)
    out: List[Dict[str, Any]] = []
    for seg in segments:
        out.append(
            {
                "start": float(seg.start),
                "end": float(seg.end),
                "text": (seg.text or "").strip(),
            }
        )
    return out


def transcribe_whisper(model, wav: str, lang: str | None) -> List[Dict[str, Any]]:
    result = model.transcribe(wav, language=lang)
    out: List[Dict[str, Any]] = []
    for seg in result.get("segments", []):
        out.append(
            {
                "start": float(seg.get("start", 0.0)),
                "end": float(seg.get("end", 0.0)),
                "text": (seg.get("text") or "").strip(),
            }
        )
    return out


def merge_adjacent(segments: List[Dict[str, Any]], gap: float) -> List[Dict[str, Any]]:
    if not segments:
        return segments
    merged: List[Dict[str, Any]] = [segments[0].copy()]
    for s in segments[1:]:
        last = merged[-1]
        if (s["speaker"] == last["speaker"]) and (s["start"] - last["end"] <= gap):
            last["end"] = max(last["end"], s["end"])
            last["text"] = (last["text"] + " " + s["text"]).strip()
        else:
            merged.append(s.copy())
    return merged


def write_txt(path: Path, segs: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for s in segs:
            f.write(
                f"[{hhmmss(s['start'])} --> {hhmmss(s['end'])}] {s['speaker']}: {s['text']}\n"
            )


def write_srt(path: Path, segs: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for i, s in enumerate(segs, 1):
            f.write(f"{i}\n")
            f.write(f"{srt_ts(s['start'])} --> {srt_ts(s['end'])}\n")
            f.write(f"{s['speaker']}: {s['text']}\n\n")


def write_vtt(path: Path, segs: List[Dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for s in segs:
            f.write(f"{vtt_ts(s['start'])} --> {vtt_ts(s['end'])}\n")
            f.write(f"{s['speaker']}: {s['text']}\n\n")


def main():
    ap = argparse.ArgumentParser(
        description="Transcribe múltiples pistas (una por interlocutor) y genera TXT/SRT/VTT con tiempos y nombres."
    )
    ap.add_argument(
        "--files",
        nargs="+",
        default=[],
        help="Lista de WAVs (ej. Glow_full.wav Richard_full.wav Alex_full.wav).",
    )
    ap.add_argument("--indir", default=".", help="Directorio base para --glob.")
    ap.add_argument(
        "--glob",
        default="*.wav",
        help="Patrón para encontrar archivos (p.ej. '*_full.wav').",
    )
    ap.add_argument("--language", default="es", help="Idioma ('es', 'en' o 'auto').")
    ap.add_argument(
        "--model-backend",
        choices=["auto", "faster", "whisper"],
        default="auto",
        help="Preferencia de backend.",
    )
    ap.add_argument("--device", default="cpu", help="cpu | cuda.")
    ap.add_argument(
        "--compute-type",
        default="int8",
        help="Para faster-whisper: int8 / int8_float16 / float16 / float32.",
    )
    ap.add_argument(
        "--map",
        action="append",
        default=[],
        help="Remapeo speaker: 'Glow=Ricardo'. Repetir para varios.",
    )
    ap.add_argument(
        "--merge-gap",
        type=float,
        default=0.35,
        help="Segundos para unir segmentos contiguos del mismo speaker.",
    )
    ap.add_argument(
        "--formats",
        default="txt",
        help="Formatos de salida separados por coma: txt,srt,vtt.",
    )
    ap.add_argument(
        "--outfile",
        default="transcript",
        help="Ruta base de salida. Con varios formatos genera .txt/.srt/.vtt.",
    )
    ap.add_argument(
        "--vad",
        action="store_true",
        help="(faster-whisper) Activar VAD para filtrar silencios.",
    )
    args = ap.parse_args()

    # Descubrir archivos
    files = (
        [Path(f) for f in args.files]
        if args.files
        else sorted(Path(args.indir).glob(args.glob))
    )
    files = [f for f in files if f.is_file()]
    if not files:
        print(
            f"[x] No se encontraron WAVs. Usa --files o --indir + --glob.",
            file=sys.stderr,
        )
        sys.exit(2)

    # Cargar modelo
    backend, model = load_model(args.model_backend, args.device, args.compute_type)

    # Idioma
    lang = None if args.language in ("auto", "detect", "none") else args.language

    # Mapeo de nombres
    name_map = parse_map(args.map)

    # Transcribir por archivo
    all_segments: List[Dict[str, Any]] = []
    for wav in files:
        spk_guess = infer_speaker(wav.name)
        speaker = name_map.get(spk_guess, spk_guess)
        print(f"[i] Transcribiendo: {wav.name}  -> speaker='{speaker}'")
        if backend == "faster":
            segs = transcribe_faster(model, str(wav), lang, vad=args.vad)
        else:
            segs = transcribe_whisper(model, str(wav), lang)
        for s in segs:
            t = (s.get("text") or "").strip()
            if not t:
                continue
            all_segments.append(
                {
                    "speaker": speaker,
                    "start": float(s["start"]),
                    "end": float(s["end"]),
                    "text": t,
                }
            )

    if not all_segments:
        print("[x] No se generaron segmentos. Revisa WAVs/idioma.", file=sys.stderr)
        sys.exit(3)

    # Orden y merge
    all_segments.sort(key=lambda x: (x["start"], x["end"]))
    all_segments = merge_adjacent(all_segments, args.merge_gap)

    # Escritura
    base = Path(args.outfile)
    base.parent.mkdir(parents=True, exist_ok=True)
    formats = [x.strip().lower() for x in args.formats.split(",") if x.strip()]

    wrote_any = False
    for fmt in formats:
        outpath = (
            base
            if (len(formats) == 1 and base.suffix.lstrip(".").lower() == fmt)
            else base.with_suffix(f".{fmt}")
        )
        if fmt == "txt":
            write_txt(outpath, all_segments)
        elif fmt == "srt":
            write_srt(outpath, all_segments)
        elif fmt == "vtt":
            write_vtt(outpath, all_segments)
        else:
            print(f"[warn] Formato no soportado: {fmt}", file=sys.stderr)
            continue
        print(f"✅ Escrito: {outpath}")
        wrote_any = True

    if not wrote_any:
        print("[x] Ningún formato válido solicitado.", file=sys.stderr)
        sys.exit(4)


if __name__ == "__main__":
    main()
