"""Séparation de sources audio avec Demucs (modèle 6 pistes)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

STEM_ORDER = ("vocals", "drums", "bass", "other", "guitar", "piano")
DEFAULT_MODEL = "htdemucs_6s"


def separate(
    audio_path: Path,
    output_dir: Path,
    model: str = DEFAULT_MODEL,
    device: str | None = None,
    shifts: int = 0,
) -> dict[str, Path]:
    """Sépare un fichier audio en pistes et retourne {stem: chemin du wav}.

    `shifts > 0` moyennne plusieurs passes décalées : plus lent, plus propre.
    Réutilise les stems déjà présents si Demucs a déjà tourné sur ce fichier.
    """
    audio_path = Path(audio_path)
    output_dir = Path(output_dir)
    track_dir = output_dir / model / audio_path.stem

    stems: dict[str, Path] = {}
    if track_dir.is_dir():
        for stem in STEM_ORDER:
            candidate = track_dir / f"{stem}.wav"
            if candidate.exists():
                stems[stem] = candidate
        if len(stems) == len(STEM_ORDER):
            return stems

    track_dir.mkdir(parents=True, exist_ok=True)

    cmd = [sys.executable, "-m", "demucs.separate", "-n", model, "-o", str(output_dir)]
    if device:
        cmd += ["-d", device]
    if shifts:
        cmd += ["--shifts", str(shifts)]
    cmd += [str(audio_path)]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Demucs a échoué :\n{result.stderr[-2000:]}")

    for stem in STEM_ORDER:
        candidate = track_dir / f"{stem}.wav"
        if candidate.exists():
            stems[stem] = candidate
    return stems
