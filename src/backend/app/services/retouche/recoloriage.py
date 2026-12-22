"""Lire « mets tout en vert », choisir le fichier de la conversation, préparer et écrire sa copie recolorée (0.93)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZipFile

from app.services.retouche.commun import Bilan, NonRetouchable
from app.services.retouche.couleurs import (
    Recoloration,
    empreinte,
    lire_xml,
    local,
    recolorer,
)
from app.services.style_document import (
    _DOCUMENTS,
    _SUITE_DE_COULEURS,
    _UNE_COULEUR_RE,
    _couleur_lue,
    _plat,
    luminance,
    style_dans,
)

#: Les fichiers d'une entreprise, en plus de ceux que `style_document` nomme.
_FICHIERS = (rf"(?:{_DOCUMENTS}|devis|factures?|contrats?|planning|budget|courriers?|lettre|menu|offre|proposition|catalogue|grille|bilan|"
             r"compte[- ]rendu|attestation|affiche|flyer|cv|suivi|tableaux|version|copie|page|fiche|ensemble)")
_TOUT_EN_RE = re.compile(
    rf"\b(?:tout|toute|(?:le|la|les|l'|mon|ma|mes|ce|cette|cet|notre|nos|meme|memes|une?)\s*{_FICHIERS}|le|la|refais|(?:les|ses|mes|nos)\s+couleurs|couleurs?)"
    rf"(?:\s+(?:tout|joint|entier|mais|plutot|exactement|passent?|passees?|soi(?:en)?t))*\s+(?:en|au|a la|vers le)\s+(?P<c>{_SUITE_DE_COULEURS})")
_HEXA_RE = re.compile(r"#([0-9A-Fa-f]{6})\b")
#: « Remplace le bleu par du vert » : la couleur nommée en premier s'en va.
_ANCIENNE_RE = re.compile(rf"\b(?:remplace\w*|change\w*|enleve\w*|retire\w*)\s+(?:le|la|les|l'|tout le)\s+(?P<c>{_SUITE_DE_COULEURS})|\ba la place (?:du|de la|des)\s+(?P<c2>{_SUITE_DE_COULEURS})|\bau lieu (?:du|de la|des)\s+(?P<c3>{_SUITE_DE_COULEURS})")
#: Ce qui demande autre chose que des couleurs, et que le texte proposé porte.
_AUTRE_CHANGEMENT_RE = re.compile(
    r"\d|\b(?:ajout|rajout|supprim|enlev|retir|corrig|modifi|tradui|renomm|raccourc|resum|simplifi|synthetis|developp|detaill|reecri|reformul|complet|calcul|trie|"
    r"mets?\s+a\s+jour|date|prix|montant|adresse|nom\b)\w*")

#: Clé posée quand le fichier ne peut pas être recoloré : la raison, rendue au modèle à la place de la carte.
CLE_REFUS = "_retouche_refusee"
#: La copie recolorée, à refaire à l'identique après l'accord.
CLE_COULEURS = "couleurs"


@dataclass(frozen=True)
class DemandeDeCouleur:
    cibles: tuple[str, ...]
    #: Les mots de la personne : « vert foncé ».
    dites: str
    #: Seulement les titres.
    titres: bool = False
    #: « Remplace le bleu par du vert » : le bleu seulement.
    anciennes: tuple[str, ...] = ()
    remplacee: str = ""
    #: Rien d'autre n'est demandé : le texte que propose le modèle ne compte pas.
    seule: bool = True


#: « Fais-moi un Word en vert avec ces notes » : un document neuf, le fichier joint n'est que sa matière.
_DOCUMENT_NEUF_RE = re.compile(r"\b(?:(?:fais|fait|faire)(?:[- ]moi)?\s+(?:un|une|des)|(?:cree|prepare|redige|genere|ecris|monte|produis)\w*(?:[- ]moi)?\s+(?:un|une|des|le|la))\b"
                               r"(?!\s*(?:meme|copie))")


def _dites(message: str, plates: str) -> str:
    """Les couleurs telles que la personne les a écrites, accents compris."""
    plat = _plat(message)
    rang = plat.find(plates)
    lu = message[rang:rang + len(plates)] if len(plat) == len(message) and rang >= 0 else plates
    return " ".join(lu.split())


def demande_de_couleur(message: str, style: dict[str, Any] | None = None) -> DemandeDeCouleur | None:
    """La couleur demandée pour tout le fichier, ou None : des lignes, un fond ou une police suivent leur propre chemin."""
    siens = style_dans(message) or {}
    if any(siens.get(x) for x in ("mots", "fond", "theme", "police", "grand", "centre")) or re.search(r"-les\b|\bsurlign", message, re.IGNORECASE):
        return None
    plat = _plat(message)
    if _DOCUMENT_NEUF_RE.search(plat):
        return None
    propre = _ANCIENNE_RE.sub(" ", plat)
    hexas = [h.upper() for h in _HEXA_RE.findall(message)]
    titres = bool(siens.get("titres")) and not siens.get("accents")
    trouve = _TOUT_EN_RE.search(propre)
    if not (siens.get("accents") or titres or trouve):
        # « Mets-le aux couleurs de ma charte » : le modèle, qui connaît la charte, les a données.
        cibles = [str(c) for c in (style or {}).get("accents") or []] if re.search(r"\bcouleurs?\b|\bcharte\b", plat) else []
        plates = "à ces couleurs" if cibles else ""
    else:
        lues = [m[0] for m in _UNE_COULEUR_RE.finditer(trouve["c"] if trouve else propre)]
        cibles = hexas or [c for lue in lues if (c := _couleur_lue(lue))] or [str(c) for c in siens.get("accents") or [siens.get("titres")] if c]
        plates = trouve["c"] if trouve else (re.search(_SUITE_DE_COULEURS, propre) or [""])[0]
    # Le blanc est le fond du document, pas la couleur de ses titres.
    vives = tuple(dict.fromkeys(c for c in cibles if luminance(c) < 0.8))
    if not vives:
        return None
    reste = _HEXA_RE.sub(" ", re.sub(_SUITE_DE_COULEURS, " ", plat))
    parties = [m["c"] or m["c2"] or m["c3"] for m in _ANCIENNE_RE.finditer(plat)]
    anciennes = tuple(c for dite in parties for lue in _UNE_COULEUR_RE.finditer(dite) if (c := _couleur_lue(lue[0])))
    return DemandeDeCouleur(vives[:2], _dites(message, plates.strip()) or "cette couleur", titres, anciennes,
                            _dites(message, parties[0]) if parties else "", not _AUTRE_CHANGEMENT_RE.search(reste))


# --- Les titres d'un document sans couleur ------------------------------------------------------


def _runs_des_titres(fmt: str, document: Any) -> list[list[Any]]:
    """Les morceaux de texte de chaque titre écrit dans le fichier."""
    if fmt == "pptx":
        return [[r for p in d.shapes.title.text_frame.paragraphs for r in p.runs] for d in document.slides if d.shapes.title is not None]
    titres = []
    for p in document.paragraphs:
        texte, runs = p.text.strip(), [r for r in p.runs if r.text.strip()]
        nom = (p.style.name or "").casefold() if p.style is not None else ""
        if texte and runs and len(texte) <= 120 and (
                nom.startswith(("heading", "titre", "title", "subtitle", "sous-titre")) or (all(r.bold for r in runs) and not texte.endswith((".", ";", ",")))):
            titres.append(runs)
    return titres


def _colorer_les_titres(fmt: str, source: Path, sortie: Path, couleur: str, *, demandes: bool) -> Recoloration:
    from docx import Document
    from docx.shared import RGBColor as CouleurWord
    from pptx import Presentation
    from pptx.dml.color import RGBColor as CouleurPowerPoint

    document = Document(str(source)) if fmt == "docx" else Presentation(str(source)) if fmt == "pptx" else None
    titres = [runs for runs in _runs_des_titres(fmt, document) if runs] if document is not None else []
    if document is None or not titres:
        raise NonRetouchable("je n'y reconnais pas de titre. Cite les mots à colorer, entre guillemets" if demandes else
                             "il est tout en noir, blanc et gris. Dis quelle ligne, quel mot ou quelle case doit changer de couleur", 1.0)
    for run in (r for runs in titres for r in runs):
        run.font.color.rgb = (CouleurWord if fmt == "docx" else CouleurPowerPoint).from_string(couleur)
    document.save(str(sortie))
    verifier_les_titres(source, sortie)
    return Recoloration(titres=len(titres), images=_a_des_images(source))


def _a_des_images(chemin: Path) -> bool:
    with ZipFile(chemin) as archive:
        return any("/media/" in n for n in archive.namelist())


def verifier_les_titres(source: Path, sortie: Path) -> None:
    """Une couleur ajoutée à un titre est un élément de plus : on l'ôte des deux côtés, et tout le reste doit être le même."""

    def lire(chemin: Path) -> dict[str, Any]:
        rendu: dict[str, Any] = {}
        with ZipFile(chemin) as archive:
            for nom in archive.namelist():
                octets = archive.read(nom)
                if nom.startswith("docProps/") or not nom.endswith((".xml", ".rels")):
                    rendu[nom] = None if nom.startswith("docProps/") else octets
                    continue
                racine = lire_xml(octets)
                if nom.endswith(".rels") or nom == "[Content_Types].xml":
                    # L'ordre des liens et des types n'a pas de sens dans ces deux manifestes.
                    rendu[nom] = sorted(empreinte(racine)[1:])
                    continue
                for element in list(racine.iter()):
                    parent = element.getparent()
                    if parent is not None and local(parent.tag) in ("rPr", "defRPr") and local(element.tag) in ("color", "solidFill"):
                        parent.remove(element)
                for element in list(racine.iter()):
                    if local(element.tag) == "rPr" and len(element) == 0 and not element.attrib:
                        element.getparent().remove(element)
                rendu[nom] = empreinte(racine)
        return rendu

    if lire(source) != lire(sortie):
        raise NonRetouchable("colorer ses titres aurait déplacé autre chose dans le fichier", 1.0)


# --- Préparer, puis écrire --------------------------------------------------------------------------


def ecrire(
    fmt: str, source: Path, sortie: Path, demande: DemandeDeCouleur, retoucher: Callable[..., Bilan],
    *, contenu: str = "", titre: str | None = None, message: str = "",
) -> tuple[Recoloration, Bilan | None]:
    """La copie recolorée dans `sortie`. Avec `contenu`, les autres changements demandés d'abord, sur la même copie."""
    with TemporaryDirectory(prefix="therese-couleurs-") as dossier:
        depart, bilan = source, None
        if contenu:
            etape = Path(dossier) / f"texte{source.suffix.lower()}"
            bilan = retoucher(fmt, source, contenu, etape, titre=titre, message=message)
            depart = etape
        if not demande.titres and (rendu := recolorer(fmt, depart, sortie, demande.cibles, demande.anciennes)) is not None:
            return rendu, bilan
        if demande.anciennes:
            raise NonRetouchable("je n'y trouve pas la couleur à remplacer", 1.0)
        if demande.titres and fmt == "xlsx":
            raise NonRetouchable("dans un Excel, je change toutes les couleurs à la fois, pas encore les seuls en-têtes", 1.0)
        return _colorer_les_titres(fmt, depart, sortie, demande.cibles[0], demandes=demande.titres), bilan


def en_clair(demande: DemandeDeCouleur, rendu: Recoloration, bilan: Bilan | None) -> str:
    """« ses couleurs passées en vert » ; suit « avec » sur la carte et sur le reçu."""
    suite = f" et {bilan.en_clair()}" if bilan is not None and bilan.change() else ""
    en = demande.dites if demande.dites.startswith("à ") else f"en {demande.dites}"
    if rendu.titres:
        return f"{rendu.titres} titre{'s' if rendu.titres > 1 else ''} {en}{suite}"
    if demande.remplacee:
        return f"{'l’' if _plat(demande.remplacee)[0] in 'aeiou' else 'le '}{demande.remplacee} passé {en}{suite}"
    return f"ses couleurs passées {en}{suite}"


def reserves(rendu: Recoloration, fmt: str) -> list[str]:
    """Ce qui garde sa couleur, à dire pour que la personne ne le découvre pas."""
    dites = []
    if rendu.images:
        dites.append("Les images et les logos gardent leurs couleurs.")
    if rendu.nommees_gardees:
        noms = " et ".join(f"l'{n}" if n == "orange" else f"le {n}" for n in rendu.nommees_gardees)
        dites.append(f"{noms[0].upper()}{noms[1:]} {'reste' if len(rendu.nommees_gardees) == 1 else 'restent'}, parce que le texte du fichier en parle.")
    if rendu.etats_gardes:
        dites.append("Les rouges, oranges et verts qui marquent un état n'ont pas changé." if fmt == "xlsx"
                     else "Le rouge, qui alerte, n'a pas changé.")
    if rendu.regles_gardees:
        dites.append("Les règles de couleur du classeur non plus." if rendu.etats_gardes else "Les règles de couleur du classeur n'ont pas changé.")
    return dites


def pour_l_ecran(nom: str, demande: DemandeDeCouleur, rendu: Recoloration, bilan: Bilan | None, fmt: str) -> dict[str, Any]:
    return {
        "nom": nom, "bilan": en_clair(demande, rendu, bilan),
        "changements": [[a[:200], b[:200]] for a, b in bilan.modifies[:8]] if bilan else [],
        "ajouts": [x[:200] for x in bilan.ajoutes[:8]] if bilan else [], "retires": [x[:200] for x in bilan.retires[:8]] if bilan else [],
        "couleurs": [list(c) for c in rendu.couples[:6]], "gardees": reserves(rendu, fmt),
    }


def recu_des_couleurs(nom: str, demande: DemandeDeCouleur, rendu: Recoloration, bilan: Bilan | None, fmt: str) -> str:
    return " ".join([f"c'est ton fichier « {nom} », avec {en_clair(demande, rendu, bilan)}. Le reste n'a pas bougé et l'original est intact.",
                     *reserves(rendu, fmt)])


def a_poser(demande: DemandeDeCouleur, *, texte: bool) -> dict[str, Any]:
    return {**asdict(demande), "cibles": list(demande.cibles), "anciennes": list(demande.anciennes), "texte": texte}


def relire(pose: dict[str, Any]) -> DemandeDeCouleur:
    return DemandeDeCouleur(tuple(str(c) for c in pose.get("cibles") or ()), str(pose.get("dites") or ""), bool(pose.get("titres")),
                            tuple(str(c) for c in pose.get("anciennes") or ()), str(pose.get("remplacee") or ""), bool(pose.get("seule")))


def refus(nom: str, demande: DemandeDeCouleur, motif: str) -> str:
    """Pour le modèle, à la place de la carte : aucun document refait à la place du fichier de la personne."""
    return (f"DOCUMENT NON CRÉÉ : les couleurs de « {nom} » ne peuvent pas passer en {demande.dites}, parce que {motif}. "
            "Dis-le à l'utilisateur avec cette raison, en une ou deux phrases. Ne prépare aucun autre document à la place : son fichier "
            "doit rester le sien.")


def choisir(sources: Sequence[Any], contenu: str, meme_document: Callable[[Path, str], bool], *, seule: bool) -> Any | None:
    """Le fichier dont parle la demande : celui dont le texte est repris, sinon le dernier de la conversation."""
    for source in sources:
        if meme_document(source.chemin, contenu):
            return source
    return sources[0] if sources and seule else None


