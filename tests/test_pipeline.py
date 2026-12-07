"""Tests : détection d'attaques batterie et conversions MIDI/MusicXML.

Les tests construisent des signaux et des MIDI synthétiques : aucun modèle
ni téléchargement n'est nécessaire.
"""

from pathlib import Path

import numpy as np
import pretty_midi
import pytest
import soundfile as sf
from scipy.signal import butter, sosfiltfilt

from audio2xml.drums import GM_DRUM_NOTES, drum_hits_to_midi, transcribe_drums
from audio2xml.notation import drums_to_musicxml, midi_to_musicxml

SR = 22050


def _bandpass(y: np.ndarray, lo: float, hi: float) -> np.ndarray:
    sos = butter(4, [lo, hi], btype="bandpass", fs=SR, output="sos")
    return sosfiltfilt(sos, y)


def _write_click(path: Path, hits: dict[str, list[float]]) -> None:
    duration = 4.0
    y = np.zeros(int(SR * duration), dtype=np.float64)
    rng = np.random.default_rng(0)
    for name, times in hits.items():
        for t in times:
            n = int(SR * 0.15)
            start = int(t * SR)
            segment = y[start : start + n]
            idx = np.arange(len(segment))
            if name == "kick":
                envelope = np.exp(-np.linspace(0, 40, len(segment)))
                segment[:] += 0.9 * envelope * np.sin(2 * np.pi * 70.0 * idx / SR)
            elif name == "hihat":
                noise = rng.standard_normal(len(segment))
                noise = _bandpass(noise, 7000.0, 10500.0)
                envelope = np.exp(-np.linspace(0, 60, len(segment)))
                segment[:] += 2.0 * envelope * noise
            else:
                envelope = np.exp(-np.linspace(0, 45, len(segment)))
                tone = np.sin(2 * np.pi * 220.0 * idx / SR)
                noise = _bandpass(rng.standard_normal(len(segment)), 200.0, 450.0)
                segment[:] += 0.9 * envelope * (0.6 * tone + 0.6 * noise)
    sf.write(str(path), y.astype(np.float32), SR)


def test_transcribe_drums_detects_hits(tmp_path: Path) -> None:
    audio = tmp_path / "drums.wav"
    expected = {
        "kick": [0.5, 1.5, 2.5, 3.5],
        "snare": [1.0, 3.0],
        "hihat": [0.25, 0.75, 1.25, 1.75],
    }
    _write_click(audio, expected)

    hits = transcribe_drums(audio)
    assert len(hits["kick"]) >= 3, f"kick: {hits['kick']}"
    assert len(hits["hihat"]) >= 3, f"hihat: {hits['hihat']}"
    for detected in hits["kick"]:
        assert any(abs(detected - e) < 0.08 for e in expected["kick"]), hits["kick"]


def test_drum_midi_uses_gm_mapping(tmp_path: Path) -> None:
    hits = {"kick": [0.0, 1.0], "snare": [0.5], "hihat": [0.25]}
    midi_path = tmp_path / "drums.mid"
    drum_hits_to_midi(hits, midi_path)

    parsed = pretty_midi.PrettyMIDI(str(midi_path))
    assert parsed.instruments[0].is_drum
    pitches = {n.pitch for n in parsed.instruments[0].notes}
    assert pitches == set(GM_DRUM_NOTES.values())


def test_midi_to_musicxml_guitar(tmp_path: Path) -> None:
    midi = pretty_midi.PrettyMIDI(initial_tempo=90.0)
    instr = pretty_midi.Instrument(program=25)
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=64, start=1.0, end=2.0))
    midi.instruments.append(instr)
    midi_path = tmp_path / "g.mid"
    midi.write(str(midi_path))

    out = midi_to_musicxml(midi_path, tmp_path / "g.musicxml", "guitar", "Test")
    content = out.read_text(encoding="utf-8")
    assert "score-partwise" in content
    assert "Guitare" in content


def test_midi_to_musicxml_honors_tempo(tmp_path: Path) -> None:
    midi = pretty_midi.PrettyMIDI(initial_tempo=90.0)
    instr = pretty_midi.Instrument(program=25)
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=60, start=1.0, end=2.0))
    midi.instruments.append(instr)
    midi_path = tmp_path / "t.mid"
    midi.write(str(midi_path))

    from music21 import converter

    score = converter.parse(str(midi_path))
    note = next(score.flatten().notes)
    assert abs(note.offset - 1.5) < 0.1  # 1 s à 90 bpm = 1,5 noires


def test_midi_to_gp5_roundtrip(tmp_path: Path) -> None:
    import guitarpro

    from audio2xml.guitarpro import midi_to_gp5

    midi = pretty_midi.PrettyMIDI(initial_tempo=120.0)
    instr = pretty_midi.Instrument(program=27)
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=64, start=0.0, end=0.5))
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=67, start=1.0, end=1.5))
    midi.instruments.append(instr)
    midi_path = tmp_path / "g.mid"
    midi.write(str(midi_path))

    out = midi_to_gp5({"guitar": midi_path}, tmp_path / "g.gp5", "Test", 120.0)
    song = guitarpro.parse(str(out))
    assert song.title == "Test"
    assert song.tempo == 120
    assert len(song.tracks) == 1
    notes = [n for m in song.tracks[0].measures for v in m.voices for b in v.beats for n in b.notes]
    assert len(notes) == 2
    assert [n.value for n in notes] == [0, 3]  # E4 à vide puis G4, corde 1


def test_snap_to_scale_reduces_dissonance(tmp_path: Path) -> None:
    import pretty_midi as pm

    from audio2xml.harmony import detect_key, snap_to_scale

    midi = pm.PrettyMIDI(initial_tempo=120.0)
    instr = pm.Instrument(program=27)
    for i, pitch in enumerate([57, 60, 64, 61, 62, 64]):  # La mineur + notes étrangères
        instr.notes.append(pm.Note(velocity=90, pitch=pitch, start=i * 0.5, end=i * 0.5 + 0.45))
    midi.instruments.append(instr)
    midi_path = tmp_path / "k.mid"
    midi.write(str(midi_path))

    tonic = detect_key(midi_path)
    assert tonic.lower() == "a"

    result = snap_to_scale(midi_path, tonic_name="a")
    assert result == "a"
    parsed = pm.PrettyMIDI(str(midi_path))
    scale_pcs = {9, 11, 0, 2, 4, 5, 7}  # La mineur naturel : A B C D E F G
    for note in parsed.instruments[0].notes:
        assert note.pitch % 12 in scale_pcs


def test_gp5_chords_on_distinct_strings(tmp_path: Path) -> None:
    import guitarpro

    from audio2xml.guitarpro import midi_to_gp5

    midi = pretty_midi.PrettyMIDI(initial_tempo=120.0)
    instr = pretty_midi.Instrument(program=27)
    for pitch in (64, 67, 71):  # E4 + G4 + B4 simultanés
        instr.notes.append(pretty_midi.Note(velocity=90, pitch=pitch, start=0.0, end=1.0))
    midi.instruments.append(instr)
    midi_path = tmp_path / "chord.mid"
    midi.write(str(midi_path))

    out = midi_to_gp5({"guitar": midi_path}, tmp_path / "chord.gp5", "Chords", 120.0)
    song = guitarpro.parse(str(out))
    beats = [b for m in song.tracks[0].measures for v in m.voices for b in v.beats]
    chord_beats = [b for b in beats if len(b.notes) == 3]
    assert len(chord_beats) == 1
    strings = {n.string for n in chord_beats[0].notes}
    assert len(strings) == 3


def test_notes_filter_removes_artifacts(tmp_path: Path) -> None:
    from audio2xml.notes import _clean_notes

    midi = pretty_midi.PrettyMIDI(initial_tempo=120.0)
    instr = pretty_midi.Instrument(program=27)
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=30, start=0.0, end=1.0))  # sous E2
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=64, start=0.0, end=0.05))  # trop courte
    instr.notes.append(pretty_midi.Note(velocity=90, pitch=67, start=0.0, end=1.0))  # OK
    midi.instruments.append(instr)

    cleaned = _clean_notes(midi, (40, 88))
    kept = [n.pitch for n in cleaned.instruments[0].notes]
    assert kept == [67]


def test_drums_to_musicxml(tmp_path: Path) -> None:
    hits = {"kick": [0.0, 1.0, 2.0, 3.0], "snare": [0.5, 1.5], "hihat": [0.25, 0.75]}
    midi_path = tmp_path / "d.mid"
    drum_hits_to_midi(hits, midi_path)

    out = drums_to_musicxml(midi_path, tmp_path / "d.musicxml", "Test")
    content = out.read_text(encoding="utf-8")
    assert "score-partwise" in content
    assert "Batterie" in content


@pytest.mark.parametrize("name", ["guitar", "piano", "bass"])
def test_instrument_clefs(tmp_path: Path, name: str) -> None:
    from audio2xml.notation import CLEF_BY_INSTRUMENT

    if name == "bass":
        assert CLEF_BY_INSTRUMENT[name].__name__ == "BassClef"
    else:
        assert CLEF_BY_INSTRUMENT[name].__name__ == "TrebleClef"
