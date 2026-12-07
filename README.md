# audio2xml — audio → pistes isolées → partitions

Programme Python qui, à partir d'un fichier audio (mp3, wav, flac…) :

1. **isole chaque piste** du morceau avec [Demucs](https://github.com/adefossez/demucs) (modèle `htdemucs_6s` : voix, batterie, basse, guitare, piano, autres) ;
2. **transcrit** les pistes retenues en notes :
   - guitare, clavier/piano, basse → [Basic Pitch](https://github.com/spotify/basic-pitch) (Spotify),
   - batterie → moteur maison de détection d'attaques par bandes de fréquences (kick / caisse claire / charley) ;
3. **génère les partitions** : un fichier **Guitar Pro `.gp5`** multi-pistes (guitare et basse en tablature, clavier en portée piano), un `.musicxml` par piste (dont la batterie, ouvrable dans Guitar Pro, MuseScore, Finale…) et un `.mid` par piste.

## Installation

```bash
python -m venv .venv && source .venv/bin/activate   # recommandé
pip install -r requirements.txt
pip install --no-deps basic-pitch==0.4.0
```

> Sur Python 3.10/3.11, `pip install "basic-pitch[onnx]>=0.4.0"` suffit à la place de la
> commande `--no-deps`. La variante ONNX évite d'installer TensorFlow (non disponible
> tel quel sur Python 3.12).

> Premier lancement : Demucs télécharge le modèle `htdemucs_6s` (~300 Mo) une seule fois.
> Sur macOS/Windows, `ffmpeg` doit être installé pour lire les mp3.

## Utilisation

```bash
# Toutes les pistes transcrivables (guitare, clavier, basse, batterie)
audio2xml mon_morceau.mp3 -o sortie/

# Cibler des pistes précises
audio2xml mon_morceau.mp3 -i guitar,drums

# Séparer sans transcrire
audio2xml mon_morceau.mp3 --stems-only

# MIDI sans partitions
audio2xml mon_morceau.mp3 --midi-only
```

Équivalent sans installation du package : `python -m audio2xml mon_morceau.mp3`.

Résultats :

```
sortie/
├── stems/htdemucs_6s/mon_morceau/     # wav isolés : guitar.wav, piano.wav, drums.wav…
└── sheets/
    ├── mon_morceau.gp5                # Guitar Pro : guitare (tab) + basse (tab) + clavier
    ├── mon_morceau_guitar.musicxml    # partition guitare
    ├── mon_morceau_guitar.mid
    ├── mon_morceau_piano.musicxml     # partition clavier
    ├── mon_morceau_bass.musicxml      # partition basse (clé de fa)
    └── mon_morceau_drums.musicxml     # partition batterie (notation percussive)
```

> La batterie n'est pas incluse dans le `.gp5` : le format natif Guitar Pro encode la
> batterie via une table d'articulations non documentée. Elle est livrée en MusicXML,
> importable tel quel dans Guitar Pro (`Fichier > Importer`).

## Qualité attendue et limites

| Piste | Moteur | Qualité |
|---|---|---|
| Clavier/piano | Basic Pitch | Très bon sur piano clair ; nappes de synthé et accords très denses moins précis |
| Guitare | Basic Pitch | Bon en clean/solo ; accords saturés : notes globalement justes, tablification approximative |
| Basse | Basic Pitch | Bon (ligne monophonique) |
| Batterie | Détection d'attaques par bandes | Kick/caisse claire/charley corrects sur des battements nets ; fills denses approximatifs |

La transcription de batterie est une heuristique v1 sans modèle entraîné ; elle est conçue
pour être remplacée par un backend à modèle (type ADT) sans changer l'interface
(`audio2xml/drums.py`).

## Tests

```bash
pytest
```

Les tests couvrent la détection d'attaques sur des signaux synthétiques et la conversion
MIDI → MusicXML ; ils n'exigent ni modèle ni réseau.
