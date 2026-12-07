"""Point d'entrée CLI : audio2xml."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import ALL_INSTRUMENTS, __version__
from .drums import drum_hits_to_midi, transcribe_drums
from .guitarpro import midi_to_gp5
from .harmony import detect_key, snap_to_scale
from .notation import drums_to_musicxml, midi_to_musicxml
from .notes import estimate_tempo, transcribe_to_midi
from .separation import DEFAULT_MODEL, separate


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="audio2xml",
        description="Isole les pistes d'un morceau (guitare, clavier, basse, batterie) "
        "et transcrit chacune en partition MusicXML (+ MIDI).",
    )
    parser.add_argument("audio", type=Path, help="Fichier audio d'entrée (mp3, wav, flac...)")
    parser.add_argument(
        "-o", "--output-dir", type=Path, default=Path("output"), help="Dossier de sortie"
    )
    parser.add_argument(
        "-i",
        "--instruments",
        type=str,
        default="all",
        help="Pistes à transcrire, séparées par des virgules "
        "(guitar,piano,bass,drums) ou 'all' (défaut)",
    )
    parser.add_argument("--stems-only", action="store_true", help="Séparer sans transcrire")
    parser.add_argument("--midi-only", action="store_true", help="Ne pas générer les MusicXML")
    parser.add_argument(
        "--no-gp5", action="store_true", help="Ne pas générer le fichier Guitar Pro (.gp5)"
    )
    parser.add_argument(
        "--no-key-filter",
        action="store_true",
        help="Désactiver le recalage des notes hors gamme (réduit la dissonance)",
    )
    parser.add_argument(
        "-d", "--device", default=None, help="Device Demucs (cpu, cuda...), auto par défaut"
    )
    parser.add_argument(
        "--shifts",
        type=int,
        default=0,
        help="Passes décalées de Demucs (0-10) : plus lent, séparation plus propre",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Modèle Demucs")
    parser.add_argument("--version", action="version", version=__version__)
    return parser.parse_args(argv)


def resolve_instruments(raw: str) -> list[str]:
    raw = raw.strip().lower()
    if raw in ("all", "*", ""):
        return list(ALL_INSTRUMENTS)
    chosen = [item.strip() for item in raw.split(",") if item.strip()]
    unknown = [c for c in chosen if c not in ALL_INSTRUMENTS]
    if unknown:
        raise SystemExit(
            f"Instruments inconnus : {', '.join(unknown)}. "
            f"Choix possibles : {', '.join(ALL_INSTRUMENTS)} (ou 'all')"
        )
    return chosen


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    audio_path = args.audio
    if not audio_path.exists():
        raise SystemExit(f"Fichier introuvable : {audio_path}")

    instruments = resolve_instruments(args.instruments)
    out_dir = args.output_dir
    stems_dir = out_dir / "stems"
    transcribed_dir = out_dir / "sheets"
    title = audio_path.stem

    print(f"Séparation des pistes de « {audio_path.name} » (modèle {args.model})...")
    stems = separate(
        audio_path, stems_dir, model=args.model, device=args.device, shifts=args.shifts
    )
    print(f"Pistes isolées : {', '.join(sorted(stems))} → {stems_dir}")

    if args.stems_only:
        return 0

    bpm = estimate_tempo(audio_path)
    print(f"Tempo estimé du morceau : {bpm} bpm")

    melodic_midis: dict[str, Path] = {}

    for name in instruments:
        stem = stems.get(name)
        if stem is None:
            print(f"[!] Piste « {name} » absente de la séparation, ignorée.")
            continue
        print(f"Transcription : {name}...")
        midi_path = transcribed_dir / f"{title}_{name}.mid"
        if name == "drums":
            hits = transcribe_drums(stem)
            drum_hits_to_midi(hits, midi_path, bpm=bpm)
            counts = ", ".join(f"{k}: {len(v)}" for k, v in hits.items() if v)
            print(f"  batterie @ {bpm} bpm ({counts or 'aucune frappe détectée'})")
        else:
            transcribe_to_midi(stem, midi_path, instrument_name=name, bpm=bpm)
            melodic_midis[name] = midi_path
            print(f"  {bpm} bpm")

    tonic: str | None = None
    if not args.no_key_filter and melodic_midis:
        richest = max(melodic_midis.values(), key=lambda p: p.stat().st_size)
        tonic = detect_key(richest)
        for midi_path in melodic_midis.values():
            snap_to_scale(midi_path, tonic_name=tonic)
        print(f"Tonalité du morceau : {tonic} (notes hors gamme recalées)")

    for name in instruments:
        midi_path = transcribed_dir / f"{title}_{name}.mid"
        if not midi_path.exists():
            continue
        if not args.midi_only:
            xml_path = transcribed_dir / f"{title}_{name}.musicxml"
            if name == "drums":
                drums_to_musicxml(midi_path, xml_path, title)
            else:
                midi_to_musicxml(midi_path, xml_path, name, title)
        print(f"  → {midi_path}" + ("" if args.midi_only else f" + {xml_path}"))

    if not args.midi_only and not args.no_gp5:
        melodic = {
            name: midi_path for name, midi_path in melodic_midis.items() if midi_path.exists()
        }
        if melodic:
            gp5_path = transcribed_dir / f"{title}.gp5"
            midi_to_gp5(melodic, gp5_path, title, bpm)
            print(f"Guitar Pro : {gp5_path} (pistes : {', '.join(melodic)})")

    print(f"Terminé. Résultats dans {transcribed_dir.resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
