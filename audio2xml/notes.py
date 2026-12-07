"""Transcription mélodique (guitare, piano, basse) avec Basic Pitch."""

from __future__ import annotations

from pathlib import Path

import librosa
import numpy as np
import pretty_midi
from basic_pitch.inference import predict

DEFAULT_BPM = 120.0
MIN_BPM = 50.0
MAX_BPM = 220.0

MIN_NOTE_S = 0.08  # en dessous : artefact

# Hauteurs MIDI jouables réellement (filtre des notes fantômes)
PITCH_RANGES = {
    "guitar": (40, 88),  # E2 .. E6
    "bass": (28, 67),  # E1 .. G3
    "piano": (21, 108),  # A0 .. C8
}

# Seuils de confiance Basic Pitch (plus stricts que les défauts : moins de
# notes fantômes sur les stems chargés de résidus)
ONSET_THRESHOLD = 0.6
FRAME_THRESHOLD = 0.35
MIN_NOTE_LENGTH_MS = 100.0


def estimate_tempo(audio_path: Path) -> float:
    """Estime le tempo d'un extrait audio, avec correction d'erreurs d'octave."""
    y, sr = librosa.load(str(audio_path), mono=True, sr=22050, duration=180)
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    tempo = np.atleast_1d(librosa.beat.beat_track(onset_envelope=onset_env, sr=sr)[0])[0]
    tempo = float(tempo)
    if np.isnan(tempo) or tempo <= 0:
        return DEFAULT_BPM
    while tempo < MIN_BPM:
        tempo *= 2.0
    while tempo > MAX_BPM:
        tempo /= 2.0
    return round(tempo, 2)


def _clean_notes(
    midi_data: pretty_midi.PrettyMIDI, pitch_range: tuple[int, int]
) -> pretty_midi.PrettyMIDI:
    lo, hi = pitch_range
    retimed = pretty_midi.PrettyMIDI(initial_tempo=midi_data.get_tempo_changes()[1][0])
    for instrument in midi_data.instruments:
        new_instr = pretty_midi.Instrument(
            program=instrument.program, is_drum=instrument.is_drum, name=instrument.name
        )
        last_end_by_pitch: dict[int, float] = {}
        for note in sorted(instrument.notes, key=lambda n: (n.start, n.pitch)):
            if note.end - note.start < MIN_NOTE_S:
                continue
            if not lo <= note.pitch <= hi:
                continue
            previous_end = last_end_by_pitch.get(note.pitch)
            if previous_end is not None and note.start < previous_end - 0.01:
                # doublon simultané quasi identique : on garde le premier
                continue
            last_end_by_pitch[note.pitch] = note.end
            new_instr.notes.append(
                pretty_midi.Note(
                    velocity=note.velocity, pitch=note.pitch, start=note.start, end=note.end
                )
            )
        retimed.instruments.append(new_instr)
    return retimed


def transcribe_to_midi(
    audio_path: Path,
    out_midi: Path,
    instrument_name: str = "piano",
    bpm: float | None = None,
) -> float:
    """Transcrit un stem audio en MIDI polyphonique via Basic Pitch.

    Le tempo estimé est inscrit dans le MIDI pour que la quantification
    rythmique du MusicXML reflète le morceau. Retourne le BPM utilisé.
    """
    audio_path = Path(audio_path)
    out_midi = Path(out_midi)
    out_midi.parent.mkdir(parents=True, exist_ok=True)

    if bpm is None:
        bpm = estimate_tempo(audio_path)

    _, midi_data, _ = predict(
        str(audio_path),
        onset_threshold=ONSET_THRESHOLD,
        frame_threshold=FRAME_THRESHOLD,
        minimum_note_length=MIN_NOTE_LENGTH_MS,
    )
    cleaned = _clean_notes(midi_data, PITCH_RANGES.get(instrument_name, (21, 108)))
    retimed = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    for instrument in cleaned.instruments:
        new_instr = pretty_midi.Instrument(
            program=instrument.program, is_drum=instrument.is_drum, name=instrument.name
        )
        for note in instrument.notes:
            new_instr.notes.append(
                pretty_midi.Note(
                    velocity=note.velocity, pitch=note.pitch, start=note.start, end=note.end
                )
            )
        retimed.instruments.append(new_instr)
    retimed.write(str(out_midi))
    return bpm
