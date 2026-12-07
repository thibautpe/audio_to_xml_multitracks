"""Conversion MIDI -> MusicXML (partition) via music21."""

from __future__ import annotations

from pathlib import Path

from music21 import clef, converter, instrument, metadata, note, stream

CLEF_BY_INSTRUMENT = {
    "guitar": clef.TrebleClef,
    "piano": clef.TrebleClef,
    "bass": clef.BassClef,
}

INSTRUMENT_CLASSES = {
    "guitar": instrument.Guitar,
    "piano": instrument.Piano,
    "bass": instrument.ElectricBass,
}

FRENCH_NAMES = {
    "guitar": "Guitare",
    "piano": "Clavier",
    "bass": "Basse",
    "drums": "Batterie",
}


def _main_part(score: stream.Score) -> stream.Part:
    parts = list(score.parts)
    if not parts:
        flat = stream.Part()
        flat.append(score.flatten())
        return flat
    return max(parts, key=lambda p: p.duration.quarterLength)


def midi_to_musicxml(
    midi_path: Path,
    out_path: Path,
    instrument_name: str,
    title: str,
) -> Path:
    """Convertit un MIDI mono-instrument en MusicXML, avec instrument et clé adaptés."""
    midi_path = Path(midi_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    score = converter.parse(str(midi_path))
    part = _main_part(score)
    part.quantize(inPlace=True)

    part.insert(0, INSTRUMENT_CLASSES[instrument_name]())
    part.insert(0, CLEF_BY_INSTRUMENT[instrument_name]())

    export = stream.Score()
    export.insert(0, metadata.Metadata())
    export.metadata.title = f"{title} — {FRENCH_NAMES.get(instrument_name, instrument_name)}"
    export.insert(0, part)
    export.write("musicxml", fp=str(out_path))
    return out_path


def drums_to_musicxml(
    midi_path: Path,
    out_path: Path,
    title: str,
) -> Path:
    """Convertit un MIDI percussif en MusicXML de notation percussive."""
    midi_path = Path(midi_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    score = converter.parse(str(midi_path))
    part = _main_part(score)
    part.quantize(inPlace=True)

    for unpitched in part.recurse().getElementsByClass(note.Unpitched):
        unpitched.storedInstrument = None
    part.insert(0, instrument.Percussion())
    part.insert(0, clef.PercussionClef())

    export = stream.Score()
    export.insert(0, metadata.Metadata())
    export.metadata.title = f"{title} — {FRENCH_NAMES['drums']}"
    export.insert(0, part)
    export.write("musicxml", fp=str(out_path))
    return out_path
