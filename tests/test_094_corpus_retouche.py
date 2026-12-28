"""Un prix, une ligne, une colonne, une offre, un autre client, un retrait : sur quarante-trois fichiers différents, ce qui est demandé est fait et rien d'autre ne bouge.

Ces gestes ont été corrigés trois fois, chaque fois pour le fichier qui venait de rater, et rataient chez chaque métier neuf. Ici, une mise en page de plus
s'ajoute en une fonction, et chaque écart se lit en clair. Par défaut, une façon de recopier par geste ; `CORPUS=entier` les joue toutes."""
import os
from collections import Counter
from pathlib import Path

import pytest
from app.services.demande_comprise import prendre
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher

from tests.corpus_retouche import (
    fabrique_attaches,
    fabrique_bis,
    fabrique_excel,
    fabrique_ppt,
    fabrique_temoin,
    fabrique_word,
    gestes,
    gestes_attaches,
    gestes_bis,
    gestes_temoin,
    mesure_excel,
    mesure_ppt,
    mesure_word,
    resultats,
)
from tests.corpus_retouche.voix import VOIX, appliquer, contenu

#: Ce que le moteur refuse encore, et rend au modèle plutôt que de deviner.
LIMITES = {
    "W09-ligne-espaces": "« Arrosage  2  2  2 » : rien ne dit quels mois",
    "T02-ligne-espaces": "une pharmacienne, le lundi matin et le mercredi soir : rien ne dit lesquels",
    "Y02-colonne-brut": "un en-tête de cinq titres au-dessus de lignes de quatre cases",
    "V03-ligne2-markdown": "le modèle écrit la ligne ajoutée comme un titre",
}
#: La couleur et la taille passent par un autre chemin, essayé ailleurs.
GESTES = [g for g in [*gestes.GESTES, *gestes_bis.GESTES, *gestes_temoin.GESTES, *gestes_attaches.GESTES] if g.genre not in ("couleur", "gros")]
RANG_DES_OFFRES = {"P01": 2, "P04": 2, "P05": 2, "P06": 2, "P07": 3, "Q01": 2, "Q02": 1, "T07": 1}


def _format(fichier: str) -> str:
    return "xlsx" if fichier.endswith((".xlsx", ".csv")) else fichier.rsplit(".", 1)[1]


def _cas():
    for rang, g in enumerate(GESTES):
        voix = [v for v in VOIX[_format(g.fichier)] if v != "formules" or g.formules]
        for v in voix if os.environ.get("CORPUS") == "entier" else [voix[rang % len(voix)]]:
            nom = f"{g.nom}-{v}"
            yield pytest.param(g, v, id=nom, marks=[pytest.mark.skip(LIMITES[nom])] if nom in LIMITES else [])


@pytest.fixture(scope="module")
def corpus(tmp_path_factory) -> Path:
    dossier = tmp_path_factory.mktemp("corpus")
    for fabrique in (fabrique_word, fabrique_excel, fabrique_ppt, fabrique_bis, fabrique_temoin, fabrique_attaches):
        fabrique.tout(dossier)
    resultats.poser(dossier)
    return dossier


def _lignes(texte: str) -> Counter[str]:
    lues = (" ".join(x.replace("\u202f", " ").replace("’", "'").split()).strip(" |") for x in texte.split("\n"))
    return Counter(x for x in lues if x and not x.startswith(("[En-tête", "[Pied", "--- Dia")))


@pytest.mark.parametrize(("geste", "voix"), _cas())
def test_rien_d_autre_ne_bouge(corpus, tmp_path, geste, voix):
    source, fmt = corpus / geste.fichier, _format(geste.fichier)
    copie, lecture = tmp_path / f"copie{source.suffix}", extract_text(source)
    comprise = prendre(dict(geste.champs))
    bilan = retoucher(fmt, source, contenu(lecture, geste, voix), copie, message=geste.message, comprise=comprise)
    assert bilan.change(), "la copie est identique"
    if fmt == "docx":
        ecarts = mesure_word.comparer(mesure_word.Doc(source), mesure_word.Doc(copie), geste.genre)[0]
    elif source.suffix == ".csv":
        avant, apres = (x.read_bytes().decode("cp1252").split("\r\n") for x in (source, copie))
        ecarts = [x for x in avant if x not in apres][1:]
    elif fmt == "xlsx":
        ecarts = mesure_excel.comparer(source, copie, geste.genre, geste.fichier[:3], None, copie, geste.calcul)[0]
    else:
        rang = RANG_DES_OFFRES.get(geste.fichier[:3]) if geste.genre == "offre" or geste.nom in ("P04-retirer", "T07-retirer") else None
        ecarts = mesure_ppt.comparer(source, copie, geste.genre, rang)[0]
    assert not ecarts, "\n".join(map(str, ecarts))
    if fmt != "xlsx":
        assert _lignes(extract_text(copie)) == _lignes(appliquer(lecture, geste.edits, fmt)), "le texte demandé, et lui seul"
