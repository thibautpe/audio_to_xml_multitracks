"""Export Guitar Pro (.gp5) à partir des MIDI transcrits.

Guitare et basse sont exportées en tablature (accordage standard), le
clavier en portée piano. La batterie n'est pas exportée en .gp5 : le
format natif Guitar Pro encode la batterie via une table d'articulations
non documentée ; elle reste livrée en MusicXML/MIDI (importables tels
quels dans Guitar Pro).
"""

from __future__ import annotations

from pathlib import Path

import guitarpro
from music21 import chord as m21chord
from music21 import converter, note as m21note

TICKS_PER_QUARTER = 960
GRID_STEPS = 4  # 16e de note : 4 pas par noire
MEASURE_QUARTERS = 4  # 4/4
TICKS_PER_MEASURE = TICKS_PER_QUARTER * MEASURE_QUARTERS
REPRESENTABLE_STEPS = [1, 2, 3, 4, 6, 8, 12, 16]

TRACK_SETTINGS = {
    "guitar": {
        "name": "Guitare",
        "instrument": 27,  # overdriven guitar
        "strings": [64, 59, 55, 50, 45, 40],  # E4 B3 G3 D3 A2 E2
        "fret_count": 24,
    },
    "bass": {
        "name": "Basse",
        "instrument": 33,  # electric bass (finger)
        "strings": [43, 38, 33, 28],  # G2 D2 A1 E1
        "fret_count": 24,
    },
    "piano": {
        "name": "Clavier",
        "instrument": 1,  # acoustic grand piano
        "strings": [23, 35, 47, 59, 71, 83],  # couvre B0..B7, frets <= 12
        "fret_count": 24,
    },
}


def _snap_steps(quarter_length: float) -> int:
    return max(1, round(quarter_length * GRID_STEPS))


def _steps_of(duration: guitarpro.Duration) -> int:
    steps = 16 // duration.value
    return int(steps * 1.5) if duration.isDotted else steps


def _duration_for_steps(steps: int) -> guitarpro.Duration:
    steps = max(1, min(steps, 16))
    while steps not in REPRESENTABLE_STEPS:
        steps -= 1
    table = {
        1: (16, False),
        2: (8, False),
        3: (8, True),
        4: (4, False),
        6: (4, True),
        8: (2, False),
        12: (2, True),
        16: (1, False),
    }
    value, dotted = table[steps]
    return guitarpro.Duration(value=value, isDotted=dotted)


def _extract_notes(midi_path: Path) -> list[tuple[int, int, int]]:
    """(début en pas de 16e, durée en pas, hauteur MIDI), triés par début."""
    score = converter.parse(str(midi_path))
    result = []
    for element in score.flatten().notesAndRests:
        if isinstance(element, m21chord.Chord):
            pitches = [p.midi for p in element.pitches]
        elif isinstance(element, m21note.Note):
            pitches = [element.pitch.midi]
        else:
            continue
        dur_steps = _snap_steps(element.duration.quarterLength)
        for pitch in pitches:
            result.append((int(round(element.offset * GRID_STEPS)), dur_steps, pitch))
    result.sort(key=lambda n: n[0])
    return result


def _measure_count(notes: list[tuple[int, int, int]]) -> int:
    last = max((start + dur for start, dur, _ in notes), default=0)
    steps_per_measure = MEASURE_QUARTERS * GRID_STEPS
    return max(1, int(-(-last // steps_per_measure)))


def _pick_string_fret(
    pitch: int, strings: list[int], fret_count: int, used_strings: set[int] | None = None
) -> tuple[int, int] | None:
    used_strings = used_strings or set()
    best: tuple[int, int] | None = None
    for string_number, open_pitch in enumerate(strings, start=1):
        if string_number in used_strings:
            continue
        fret = pitch - open_pitch
        if 0 <= fret <= fret_count:
            if best is None or fret < best[0]:
                best = (fret, string_number)
    return best


def _place_chord(
    pitches: list[int], strings: list[int], fret_count: int
) -> list[tuple[int, int]]:
    """Répartit les notes d'un accord sur des cordes distinctes.

    De la note la plus haute (corde aiguë) vers la plus grave, en minimisant
    la case. Une note hors manche est transposée d'octave pour tenir.
    """
    placements: list[tuple[int, int]] = []
    used_strings: set[int] = set()
    for pitch in sorted(pitches, reverse=True):
        working = pitch
        for _ in range(4):  # jusqu'à 2 octaves de transposition de secours
            placement = _pick_string_fret(working, strings, fret_count, used_strings)
            if placement is not None:
                placements.append(placement)
                used_strings.add(placement[1])
                break
            working += 12
    return placements


def _fill_measure(
    measure: guitarpro.Measure,
    note_specs: list[tuple[int, int, tuple[int, int] | None]],
    settings: dict,
) -> None:
    """Place les beats d'une mesure : (offset_pas, durée_pas, positions corde/case)."""
    steps_per_measure = MEASURE_QUARTERS * GRID_STEPS
    voice = measure.voices[0]

    for offset, steps, placements in note_specs:
        steps = max(1, min(steps, steps_per_measure - offset))
        tick = measure.header.start + offset * TICKS_PER_QUARTER // GRID_STEPS
        beat = guitarpro.Beat(voice, start=tick, duration=_duration_for_steps(steps))
        if placements:
            beat.status = guitarpro.BeatStatus.normal
            for fret, string in placements:
                beat.notes.append(guitarpro.Note(beat, value=fret, string=string))
        else:
            beat.status = guitarpro.BeatStatus.rest
        voice.beats.append(beat)

    filled = sum(_steps_of(beat.duration) for beat in voice.beats)
    offset = filled
    while offset < steps_per_measure:
        steps = min(steps_per_measure - offset, 16)
        tick = measure.header.start + offset * TICKS_PER_QUARTER // GRID_STEPS
        beat = guitarpro.Beat(voice, start=tick, duration=_duration_for_steps(steps))
        beat.status = guitarpro.BeatStatus.rest
        voice.beats.append(beat)
        offset += steps


def _build_track(
    song: guitarpro.Song,
    midi_path: Path,
    settings: dict,
    channel_index: int,
) -> None:
    notes = _extract_notes(midi_path)
    steps_per_measure = MEASURE_QUARTERS * GRID_STEPS
    measure_count = len(song.measureHeaders)

    track = guitarpro.Track(song, number=len(song.tracks) + 1, name=settings["name"])
    track.fretCount = settings["fret_count"]
    track.strings = [
        guitarpro.GuitarString(number=i, value=pitch)
        for i, pitch in enumerate(settings["strings"], start=1)
    ]
    track.channel = guitarpro.MidiChannel(
        channel=channel_index, effectChannel=channel_index, instrument=settings["instrument"]
    )
    song.tracks.append(track)

    raw_by_measure: dict[int, dict[int, list[tuple[int, int]]]] = {}
    for start, dur, pitch in notes:
        index = min(start // steps_per_measure, measure_count - 1)
        offset = start - index * steps_per_measure
        raw_by_measure.setdefault(index, {}).setdefault(offset, []).append((dur, pitch))

    by_measure: dict[int, list[tuple[int, int, list[tuple[int, int]] | None]]] = {}
    for index, offsets in raw_by_measure.items():
        specs = []
        for offset in sorted(offsets):
            entries = offsets[offset]
            dur = max(d for d, _ in entries)
            pitches = [p for _, p in entries]
            placements = _place_chord(pitches, settings["strings"], settings["fret_count"])
            specs.append((offset, dur, placements or None))
        by_measure[index] = specs

    for index in range(measure_count):
        _fill_measure(track.measures[index], by_measure.get(index, []), settings)


def midi_to_gp5(
    tracks: dict[str, Path],
    out_path: Path,
    title: str,
    bpm: float,
) -> Path:
    """Construit un fichier .gp5 multi-pistes.

    `tracks` associe un nom d'instrument (guitar, bass, piano) au MIDI
    transcrit correspondant.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    song = guitarpro.Song()
    song.tracks = []
    song.measureHeaders = []
    song.title = title
    song.tempo = int(round(bpm))
    song.tempoName = f"{song.tempo} bpm"

    available = {
        name: Path(path)
        for name, path in tracks.items()
        if name in TRACK_SETTINGS and path and Path(path).exists()
    }
    if not available:
        raise SystemExit("Aucune piste mélodique (guitar, bass, piano) à exporter en .gp5")

    first = next(iter(available.values()))
    measure_count = _measure_count(_extract_notes(first))
    for number in range(1, measure_count + 1):
        header = guitarpro.MeasureHeader(
            number=number,
            start=TICKS_PER_MEASURE * (number - 1) + TICKS_PER_QUARTER,
        )
        header.timeSignature = guitarpro.TimeSignature(
            numerator=MEASURE_QUARTERS, denominator=guitarpro.Duration(value=4)
        )
        song.addMeasureHeader(header)

    for channel_index, (name, midi_path) in enumerate(available.items()):
        _build_track(song, midi_path, TRACK_SETTINGS[name], channel_index)

    guitarpro.write(song, str(out_path))
    return out_path
