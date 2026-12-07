"""Post-traitement harmonique : détection de tonalité et recalage en gamme."""

from __future__ import annotations

from pathlib import Path

import pretty_midi
from music21 import converter, key as m21key


def detect_key(midi_path: Path) -> str:
    """Analyse la tonalité d'un MIDI transcrit (ex. 'a', 'C#', 'Eb')."""
    score = converter.parse(str(Path(midi_path)))
    analyzed = score.analyze("key")
    return analyzed.tonicPitchNameWithCase


def _scale_pitch_classes(tonic_name: str) -> set[int]:
    return {p.pitchClass for p in m21key.Key(tonic_name).pitches}


def _snap_pitch(pitch: int, scale_pcs: set[int]) -> int:
    pitch_class = pitch % 12
    if pitch_class in scale_pcs:
        return pitch
    best_shift: int | None = None
    for shift in range(-3, 4):
        if (pitch_class + shift) % 12 in scale_pcs:
            if best_shift is None or abs(shift) < abs(best_shift):
                best_shift = shift
    return pitch + (best_shift or 0)


def snap_to_scale(midi_path: Path, tonic_name: str | None = None) -> str:
    """Recale les notes hors gamme sur la note de gamme la plus proche, en place.

    Retourne la tonalité utilisée. Ne modifie ni le rythme ni les hauteurs
    déjà en gamme.
    """
    midi_path = Path(midi_path)
    if tonic_name is None:
        tonic_name = detect_key(midi_path)
    scale_pcs = _scale_pitch_classes(tonic_name)

    midi = pretty_midi.PrettyMIDI(str(midi_path))
    snapped = 0
    total = 0
    for instrument in midi.instruments:
        for note in instrument.notes:
            total += 1
            new_pitch = _snap_pitch(note.pitch, scale_pcs)
            if new_pitch != note.pitch:
                note.pitch = new_pitch
                snapped += 1
    midi.write(str(midi_path))
    return tonic_name
