import os
import random
from . import config

# w przypadku braku TEXTS_FILE
DEFAULT_TEXTS = [
    "Programowanie to sztuka rozwiazywania problemow za pomoca jasnych i logicznych instrukcji.",
    "Kazdego ranka slonce wstaje nad miastem, a ludzie spiesza sie do swoich codziennych zajec.",
    "Nauka pisania na klawiaturze bez patrzenia wymaga cierpliwosci oraz regularnych cwiczen.",
    "Maly kot siedzial na cieplym parapecie i obserwowal ptaki latajace po blekitnym niebie.",
    "Dobra ksiazka potrafi przeniesc czytelnika do zupelnie innego, fascynujacego swiata wyobrazni.",
    "Woda w gorskim potoku byla tak zimna i czysta, ze widac bylo kazdy kamien na samym dnie.",
]

def _read_paragraphs(path):
    # każdy tekst oddziela pusta linia
    if not path.exists():
        return []
    texts = []
    akapit = []                           # linie biezacego akapitu
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()           # usuwa spacje i znak konca linii (tez \\r z Windows)
            if line:                      # linia z trescia -> dokleja do akapitu
                akapit.append(line)
            elif akapit:                  # pusta linia konczy akapit
                texts.append(" ".join(akapit))
                akapit = []
    if akapit:                            # ostatni akapit (gdy plik nie konczy sie pusta linia)
        texts.append(" ".join(akapit))
    return texts


def load_texts(paths=config.TEXT_FILES):
    texts = [t for p in paths for t in _read_paragraphs(p)]
    return texts or DEFAULT_TEXTS


def length_of(text):
    if len(text) <= config.SHORT_MAX:
        return "short"
    if len(text) <= config.MEDIUM_MAX:
        return "medium"
    return "long"


TEXTS = load_texts()


def random_text(length=None, exclude=None):
    """Losowy tekst z kategorii; `exclude` zapobiega wylosowaniu tego samego drugi raz z rzędu."""
    pool = [t for t in TEXTS if length is None or length_of(t) == length] or TEXTS
    return random.choice([t for t in pool if t != exclude] or pool)
