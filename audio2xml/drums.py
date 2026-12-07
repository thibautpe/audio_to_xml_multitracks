"""Transcription de batterie : détection d'attaques par bandes de fréquences.

Moteur heuristique (v1) : les attaques sont détectées dans la bande
spectrale de chaque élément du kit, puis les détections quasi simultanées
sont attribuées à la bande où elles sont les plus fortes (une frappe ne
peut appartenir qu'à un seul élément). Un backend à modèle entraîné
(type ADT) pourra remplacer cette fonction plus tard, l'interface restant
identique.
"""

from __future__ import annotations

from pathlib import Path

import librosa
import numpy as np
import pretty_midi

SR = 22050
MIN_GAP_S = 0.035
MERGE_WINDOW_S = 0.06

GM_DRUM_NOTES = {"kick": 36, "snare": 38, "hihat": 42}

BANDS = {
    "kick": (20.0, 120.0),
    "snare": (150.0, 500.0),
    "hihat": (5000.0, 10000.0),
}


def _band_candidates(
    y: np.ndarray, sr: int, fmin: float, fmax: float
) -> list[tuple[float, float]]:
    envelope = librosa.onset.onset_strength(
        y=y, sr=sr, fmin=fmin, fmax=fmax, n_fft=4096, n_mels=16
    )
    peaks = librosa.util.peak_pick(
        envelope, pre_max=3, post_max=3, pre_avg=5, post_avg=5, delta=0.4, wait=4
    )
    times = librosa.frames_to_time(peaks, sr=sr)
    return [(float(t), float(envelope[p])) for t, p in zip(times, peaks)]


def transcribe_drums(audio_path: Path) -> dict[str, list[float]]:
    """Retourne {élément du kit: [temps d'attaque en secondes]}."""
    y, sr = librosa.load(str(audio_path), mono=True, sr=SR)

    candidates: list[tuple[float, str, float]] = []
    for name, (fmin, fmax) in BANDS.items():
        for t, strength in _band_candidates(y, sr, fmin, fmax):
            candidates.append((t, name, strength))
    candidates.sort(key=lambda c: c[0])

    result: dict[str, list[float]] = {name: [] for name in BANDS}

    def flush(cluster: list[tuple[float, str, float]]) -> None:
        best = max(cluster, key=lambda c: c[2])
        result[best[1]].append(round(best[0], 4))

    cluster: list[tuple[float, str, float]] = []
    for candidate in candidates:
        if cluster and candidate[0] - cluster[-1][0] > MERGE_WINDOW_S:
            flush(cluster)
            cluster = []
        cluster.append(candidate)
    flush(cluster)

    for name in result:
        cleaned: list[float] = []
        for t in sorted(result[name]):
            if not cleaned or t - cleaned[-1] > MIN_GAP_S:
                cleaned.append(t)
        result[name] = cleaned
    return result


def drum_hits_to_midi(hits: dict[str, list[float]], out_midi: Path, bpm: float = 120.0) -> None:
    """Écrit un MIDI percussif (canal 10, notes GM standard) à partir des frappes."""
    midi = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    instrument = pretty_midi.Instrument(program=0, is_drum=True, name="Drums")
    for name, times in hits.items():
        pitch = GM_DRUM_NOTES[name]
        for t in times:
            instrument.notes.append(
                pretty_midi.Note(velocity=100, pitch=pitch, start=t, end=t + 0.1)
            )
    midi.instruments.append(instrument)
    midi.instruments[0].notes.sort(key=lambda n: n.start)
    out_midi = Path(out_midi)
    out_midi.parent.mkdir(parents=True, exist_ok=True)
    midi.write(str(out_midi))
