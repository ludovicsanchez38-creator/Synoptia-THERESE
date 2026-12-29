"""Lire « mets tout en vert », choisir le fichier de la conversation, préparer et écrire sa copie recolorée (0.93)."""

from __future__ import annotations

import re
import shutil
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZipFile

from app.services.images_word import images_declarees
from app.services.retouche.aspect_classeur import colorer_entetes
from app.services.retouche.aspect_texte import changer_aspect
from app.services.retouche.commun import AVIS_PRESENTATION, Bilan, NonRetouchable
from app.services.retouche.couleurs import (
    Recoloration,
    empreinte,
    lire_xml,
    local,
    ouvrir,
    recolorer,
)
from app.services.retouche.zones_couleur import respecter
from app.services.style_document import (
    _DOCUMENTS,
    _FOND_RE,
    _SUITE_DE_COULEURS,
    _UNE_COULEUR_RE,
    _avec_les_nuances,
    _couleur_lue,
    _plat,
    luminance,
    nuance_relative,
    nuances_accolees,
    style_dans,
)

#: Les fichiers d'une entreprise, en plus de ceux que `style_document` nomme.
_FICHIERS = (rf"(?:{_DOCUMENTS}|devis|factures?|contrats?|planning|budget|courriers?|lettre|menu|offre|proposition|catalogue|grille|bilan|"
             r"compte[- ]rendu|bons?(?: de \w+)?|ordre(?: de \w+)?|releve|rapport|formulaire|inventaire|etiquettes?|attestation|affiche|flyer|cv|suivi|tableaux|version|copie|page|feuilles?|fiche|ensemble|reste|doc|carte|programme|convention|brochure|depliant|guide|notice)")
_TOUT_EN_RE = re.compile(
    rf"\b(?:tout|toute|(?:le|la|les|l'|mon|ma|mes|ce|cette|cet|notre|nos|meme|memes|une?)\s*{_FICHIERS}|le|la|refais|(?:les|ses|mes|nos)\s+couleurs|couleurs?)"
    rf"(?:\s+(?:tout|joint|entier|mais|plutot|exactement|passent?|passees?|soi(?:en)?t))*\s+(?:en|au|a la|vers le|dans (?:les|des|un)(?:\s+(?:tons?|teintes?|nuances?|camaieu)(?:\s+de)?)?)\s+(?P<c>{_SUITE_DE_COULEURS})"
    # « Passe en vert et corrige la date » ; « mets en vert les totaux » vise les totaux.
    rf"|\b(?:passe|repasse|mets|bascule|transforme)\s+en\s+(?P<c3>{_SUITE_DE_COULEURS})(?=\s*(?:$|[,.;:!?]|et\b|puis\b|stp\b|svp\b))"
    rf"|\b(?:version|variante)\s+(?:toute\s+)?(?P<c2>{_SUITE_DE_COULEURS})")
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
    #: « Sauf le rouge » : ces couleurs restent.
    gardees: tuple[str, ...] = ()
    #: « Sauf les titres » : les parties qui gardent leur couleur, même si les styles sont communs.
    exceptes: str = ""
    #: « Le document en vert et le titre en bleu ».
    titres_en: str = ""
    #: « Mets les tableaux en vert » : le reste du Word ou du PowerPoint ne change pas.
    tableaux: bool = False
    #: « Un vert plus clair » : la clarté elle-même est demandée.
    nuance: bool = False
    fond: str = ""
    grand: bool = False


#: Des couleurs que le modèle a comprises et que la phrase ne nomme pas comme le moteur les lit.
SANS_NOM = "à ces couleurs"

#: « Fais-moi un Word en vert avec ces notes » : un document neuf, le fichier joint n'est que sa matière.
_DOCUMENT_NEUF_RE = re.compile(r"\b(?:(?:fais|fait|faire)(?:[- ]moi)?\s+(?:un|une|des)|(?:cree|prepare|redige|genere|ecris|monte|produis)\w*(?:[- ]moi)?\s+(?:un|une|des|le|la))\b"
                               r"(?!\s*(?:meme|copie|version|variante))")
#: Le nom des fichiers joints, que l'écran écrit sous la demande : « rose-des-vents.docx » n'est pas une couleur demandée.
_JOINTS_RE = re.compile(r"\s*\[Fichiers joints: ([^\]]*)\]\s*$")
#: « C'est trop marron », « le bleu est triste », « j'aime pas le rose » : la couleur dont la personne ne veut plus.
_BOUDEE_RE = re.compile(rf"\b(?:trop|pas|plus|marre)\s+(?:de\s+|du\s+|le\s+|la\s+)?(?:{_SUITE_DE_COULEURS})|\b(?:le|la|ce|tout ce)\s+(?P<c>{_SUITE_DE_COULEURS})\s*,?\s*(?:est|fait|c'est|ne|me)\b[^,.;:!?]*")
_SANS_COULEUR_RE = re.compile(r"\b(?:enleve\w*|retire\w*|supprime\w*|vire\w*|sans)\s+(?:moi\s+)?(?:(?:toutes?|les|la|ses|aucune)\s+)*couleurs?\b(?!\s+(?:d|sur|dans))")
#: Les mots qui demandent une couleur sans rien montrer du doigt dans le fichier. Quand il ne reste qu'eux, c'est tout le fichier :
#: « tu peux me le mettre en vert ? », « je le voudrais plutôt en vert stp ». Un seul mot de plus, « les prix », vise autre chose.
_SANS_CIBLE = frozenset(
    ["mets", "met", "mettre", "mettez", "metre", "passe", "passer", "passez", "passes", "change", "changer", "changez", "changes", "fais", "fait", "faire", "faites", "refais", "refaire", "colore", "colorer", "colorie", "colorier", "repeins", "repeindre", "peins", "peindre", "rends", "rendre", "transforme", "transformer", "bascule", "basculer", "remets", "remettre", "donne", "donner", "utilise", "utiliser", "choisis", "prends", "adapte", "adapter", "decline", "decliner", "habille", "peux", "peut", "pourrais", "pourrait", "pourriez", "pouvez", "veux", "veut", "voudrais", "voudrait", "aimerais", "aimerait", "prefere", "prefererais", "souhaite", "souhaiterais", "faudrait", "faut", "tu", "vous", "je", "j", "on", "il", "elle", "me", "m", "moi", "nous", "le", "la", "l", "lui", "en", "y", "de", "du", "d", "dans", "au", "aux", "a", "par", "pour", "avec", "sur", "un", "une", "et", "mais", "que", "qu", "ce", "c", "ca", "cela", "cette", "cet", "son", "sa", "ses", "mon", "ma", "mes", "notre", "nos", "ton", "est", "soit", "serait", "sera", "etre", "etait", "bien", "mieux", "plutot", "juste", "simplement", "seulement", "maintenant", "finalement", "alors", "donc", "aussi", "stp", "svp", "s", "te", "t", "vous", "plait", "merci", "bonjour", "ok", "oui", "non", "les", "des", "tout", "toute", "tous", "toutes", "entier", "entiere", "entierement", "completement", "partout", "meme", "pareil", "pareille", "chose", "autre", "autres", "joint", "jointe", "ci", "dessus", "couleur", "couleurs", "ton", "tons", "teinte", "teintes", "nuance", "nuances", "gamme", "style", "version", "variante", "copie", "deux", "trois", "dominante", "verrais", "verrait", "essaie", "essaye", "essayer", "voir", "part", "partons", "montre", "montrer", "donnerait", "si"])
#: « Sauf les titres », « garde le rouge » : ce que la personne veut garder.
_SAUF_RE = re.compile(r"\b(?:sauf|hormis|excepte|a part|gard(?:e|ant)\w*|laisse\w*|conserve\w*|ne touche pas|sans toucher)\s+(?P<x>[^,.;:!?]+?)(?=\s*(?:[,.;:!?]|$)|\s+(?:et|mais)\s+(?:mets|passe|change|le reste|tout))")
#: Ce qui ne bouge jamais quand on recolore : le promettre n'est pas une réserve.
_JAMAIS_TOUCHE_RE = re.compile(r"\b(?:logos?|images?|photos?|textes?|contenus?|reste|mise en (?:page|forme)|polices?|chiffres?|formules?|mots?|tout|meme|noir|blanc)\b")


#: « Mets les tableaux en vert », « le fond du tableau en bleu » : les tableaux d'un Word ou d'un PowerPoint, pas le reste.
_LES_TABLEAUX_RE = re.compile(rf"\b(?:les?|mes|mon|ces?|du|des|chaque)\s+(?:(?:deux|trois|\d)\s+)?tableaux?\s+(?:(?:soi(?:en)?t|passent?|tout|tous|entiers?|aussi)\s+)*en\s+(?P<c>{_SUITE_DE_COULEURS})")


#: « Le tableau est tout en rouge, on perd de l'argent » : l'état des choses, pas une demande.
_ETAT_DES_CHOSES_RE = re.compile(r"\b(?:est|sont|était|étaient|etait)\s+(?:(?:tout|toute|tous|toutes|déjà|deja|encore|toujours|trop|actuellement)\s+)*"
                                 r"(?:en|dans\s+le|au)\s+(?P<c>\w+(?:\s+(?:foncé|clair|marine|nuit))?)\b(?!\s+que\b)", re.IGNORECASE)


def _sans_les_constats(message: str) -> str:
    """« Le bon est en bleu, je le voudrais en vert » : il ne reste que le vert."""
    def ote(m: re.Match[str]) -> str:
        mots = m["c"].split()
        return " " if any(_couleur_lue(_plat(" ".join(mots[:n]))) for n in (len(mots), 1)) else m[0]
    return _ETAT_DES_CHOSES_RE.sub(ote, message)


def _sans_cible(plat: str, fichiers: Sequence[str]) -> bool:
    """La phrase ne contient que la couleur, de quoi la demander, et au plus le nom du document."""
    noms = {m for f in fichiers for m in re.findall(r"[a-z0-9]+", _plat(f))} - {"les"}
    documents = re.compile(rf"\b(?:(?:le|la|les|l'|mon|ma|mes|ce|cette|cet|notre|nos|ces|deux)\s*)?{_FICHIERS}s?\b")
    reste = documents.sub(" ", re.sub(_SUITE_DE_COULEURS, " ", _HEXA_RE.sub(" ", plat)))
    return all(m in _SANS_CIBLE or m in noms for m in re.findall(r"[a-z0-9]+", reste) )


def _dites(message: str, plates: str) -> str:
    """Les couleurs telles que la personne les a écrites, accents compris."""
    plat = _plat(message)
    rang = plat.find(plates)
    lu = message[rang:rang + len(plates)] if len(plat) == len(message) and rang >= 0 else plates
    # « Une version bleue », « dans les tons verts » : la carte dit « en bleu », « en vert ».
    return re.sub(r"(?<=\bbleu)es?\b|(?<=\bvert)(?:es?|s)\b|(?<=\bnoir)(?:es?|s)\b|(?<=\bgris)es?\b", "", " ".join(lu.split()))


def demande_d_aspect(message: str, fichiers: Sequence[str]) -> DemandeDeCouleur | None:
    """« Écris plus gros », « un fond bleu nuit » sur une pièce du fil.
    Une ligne désignée ou la création d'un autre document garde son propre chemin.
    """
    message = _JOINTS_RE.sub("", message)
    plat = _plat(message)
    style = style_dans(message) or {}
    fond, grand = str(style.get("fond") or ""), bool(style.get("grand"))
    if not (fond or grand) or _DOCUMENT_NEUF_RE.search(plat):
        return None
    if style.get("mots") or re.search(r"\b(?:ligne|case|cellule|colonne|diapo|page)\s+(?:n°\s*)?\d+|\bsurlign", plat):
        return None
    if any(style.get(cle) for cle in ("police", "centre", "titres", "accents")):
        return None
    nom = _FOND_RE.search(plat)
    dite = _dites(message, nom["c"]) if fond and nom else f"#{fond}" if fond else ""
    reste = _FOND_RE.sub(" ", plat)
    for fichier in fichiers:
        reste = reste.replace(_plat(Path(fichier).stem), " ")
    return DemandeDeCouleur((), dite, seule=not _AUTRE_CHANGEMENT_RE.search(reste), fond=fond, grand=grand)


def demande_de_couleur(message: str, style: dict[str, Any] | None = None, fichiers: Sequence[str] = ()) -> DemandeDeCouleur | None:
    """La couleur demandée pour tout le fichier, ou None : des lignes, un fond ou une police suivent leur propre chemin."""
    message = nuances_accolees(_sans_les_constats(_JOINTS_RE.sub("", message)))
    message = re.sub(r"\ben t[eê]tes?\b", lambda m: m[0].replace(" ", "-"), message, flags=re.IGNORECASE)
    siens = style_dans(message) or {}
    inverse = re.search(rf"\ben (?P<c>{_SUITE_DE_COULEURS})\s+(?:(?:juste|uniquement|seulement) )?(?:les |mes |ces |l')?(?:en-tetes?|titres?)\b", _plat(message))
    # « Seulement les en-têtes » peut aussi être lu comme une citation.
    # Écarter cette lecture seulement si elle n'a désigné aucun autre mot.
    if siens.get("titres") and all(re.fullmatch(
            r"(?:(?:seuls?|seulement|juste|uniquement|les?|mes|ces) )*(?:en-tetes?|titres?)(?: du (?:classeur|tableau|fichier)| de (?:la feuille|l'excel))?",
            _plat(mot["texte"])) for mot in siens.get("mots", [])):
        siens.pop("mots", None)
    if inverse and not _TOUT_EN_RE.search(_plat(message)):
        siens = {"titres": _couleur_lue(inverse["c"])}
    if (tableaux := _LES_TABLEAUX_RE.search(_plat(message))) and not any(siens.get(x) for x in ("fond", "theme", "police", "grand", "centre", "titres")):
        siens = {"accents": [c for m in _UNE_COULEUR_RE.finditer(tableaux["c"]) if (c := _couleur_lue(m[0]))]}
    if any(siens.get(x) for x in ("mots", "fond", "theme", "police", "grand", "centre")) or re.search(r"-les\b|\bles\s+(?:tous\s+|toutes\s+)?en\s|\bsurlign", message, re.IGNORECASE):
        return None
    plat = _plat(message)
    if _DOCUMENT_NEUF_RE.search(plat):
        return None
    hexas = [h.upper() for h in _HEXA_RE.findall(message)]
    laisses = [x.strip() for m in _SAUF_RE.finditer(plat) for x in re.split(r",|\bet\b", m["x"]) if x.strip()]
    # Ce qu'il faut garder ou remplacer n'est pas la couleur demandée.
    propre = _BOUDEE_RE.sub(" ", _ANCIENNE_RE.sub(" ", _SAUF_RE.sub(" ", plat)))
    trouve = _TOUT_EN_RE.search(propre)
    dite = (trouve["c"] or trouve["c2"] or trouve["c3"]) if trouve else ""
    # « La carte en vert et les titres en bleu » : deux couleurs, le fichier et ses titres.
    pour_tout = bool(siens.get("accents")) or bool(dite and next((c for m in _UNE_COULEUR_RE.finditer(dite) if (c := _couleur_lue(m[0]))), None) != siens.get("titres"))
    titres = bool(siens.get("titres")) and not pour_tout
    if not dite and not titres and _sans_cible(propre, fichiers):
        dite = next((m[0] for m in reversed(list(re.finditer(_SUITE_DE_COULEURS, propre)))), "")
    if _SANS_COULEUR_RE.search(propre) and not (dite or titres or siens.get("accents")):
        cibles, plates = ["111111"], "noir et blanc"
    elif not (siens.get("accents") or titres or dite):
        # « Mets-le aux couleurs de ma charte » : le modèle, qui connaît la charte, les a données.
        cibles = [str(c) for c in (style or {}).get("accents") or []] if re.search(r"\bcouleurs?\b|\bcharte\b", plat) else []
        plates = SANS_NOM if cibles else ""
    else:
        lues = [m[0] for m in _UNE_COULEUR_RE.finditer(dite or propre)]
        cibles = hexas or [c for lue in lues if (c := _couleur_lue(lue))] or [str(c) for c in siens.get("accents") or [siens.get("titres")] if c]
        plates = dite or (re.search(_SUITE_DE_COULEURS, propre) or [""])[0]
    # Le blanc est le fond du document, pas la couleur de ses titres.
    vives = tuple(dict.fromkeys(c for c in cibles if luminance(c) < 0.8))
    if not vives:
        return None
    reste = _HEXA_RE.sub(" ", re.sub(_SUITE_DE_COULEURS, " ", _SANS_COULEUR_RE.sub(" ", _SAUF_RE.sub(" ", plat))))
    for nom in fichiers:
        # « Tarifs 2027 en vert » : l'année est dans le nom du fichier, pas dans un changement demandé.
        for mot in re.findall(r"[a-z0-9]+", _plat(Path(nom).stem)):
            reste = re.sub(rf"\b{mot}\b", " ", reste)
    parties = [m["c"] or m["c2"] or m["c3"] for m in _ANCIENNE_RE.finditer(plat)] or [m["c"] for m in _BOUDEE_RE.finditer(plat) if m["c"]]
    anciennes = _nommees(parties)
    exceptes = " et ".join(_dites(message, x) for x in laisses if not _UNE_COULEUR_RE.search(x) and not _JAMAIS_TOUCHE_RE.search(x)
                           and not re.fullmatch(r"(?:a )?(?:la |sa )?(?:presentation|disposition)", x))
    return DemandeDeCouleur(vives[:2], _dites(message, plates.strip()) or "cette couleur", titres, anciennes,
                            _dites(message, parties[0]) if parties else "", not _AUTRE_CHANGEMENT_RE.search(reste),
                            _nommees(laisses), exceptes,
                            str(siens["titres"]) if siens.get("titres") and not titres and siens["titres"] not in vives else "", bool(tableaux))


def suite_de_couleur(message: str, precedents: Sequence[str], fichiers: Sequence[str] = ()) -> DemandeDeCouleur | None:
    """« Un vert plus foncé », « c'est trop flashy », « plus clair » : la couleur demandée plus haut, dans une autre nuance.
    `precedents` : ce que la personne a écrit avant, le plus récent d'abord."""
    nuance = nuance_relative(_JOINTS_RE.sub("", message))
    if nuance is None:
        return None
    avant = next((d for k, m in enumerate(precedents)
                  if (d := demande_de_couleur(m, None, fichiers) or suite_de_couleur(m, precedents[k + 1:], fichiers))), None)
    if avant is None and not nuance.couleur:
        return None
    if avant is None:
        cibles, famille = _avec_les_nuances([str(nuance.couleur)], [nuance]), nuance.nom
    else:
        cibles = _avec_les_nuances(avant.cibles, [nuance])
        famille = nuance.nom or re.sub(r"\s+(?:encore\s+)?(?:plus\s+)?(?:foncé|sombre|clair|pâle|doux|vif|profond)e?s?$", "", avant.dites)
    base = avant or DemandeDeCouleur((), "")
    return DemandeDeCouleur(tuple(cibles[:2]), f"{famille} {nuance.dite}", base.titres, tuple(base.cibles) if base.anciennes else (),
                            base.dites if base.anciennes else "", True, base.gardees, base.exceptes, base.titres_en, base.tableaux, True)


def _nommees(passages: Sequence[str]) -> tuple[str, ...]:
    return tuple(c for passage in passages for lue in _UNE_COULEUR_RE.finditer(passage) if (c := _couleur_lue(lue[0])))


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
        # Avant tout changement de texte, qui pourrait faire disparaître une signature.
        with ouvrir(source) as archive:
            if fmt == "docx" and not contenu and (corrige := images_declarees(archive)):
                source = Path(dossier) / "images.docx"
                source.write_bytes(corrige.getvalue())
        depart, bilan = source, None
        if contenu:
            etape = Path(dossier) / f"texte{source.suffix.lower()}"
            bilan = retoucher(fmt, source, contenu, etape, titre=titre, message=message)
            depart = etape
        if demande.fond or demande.grand:
            return changer_aspect(fmt, depart, sortie, demande.fond, demande.grand), bilan
        teinte = Path(dossier) / f"teinte{source.suffix.lower()}" if demande.exceptes else sortie
        if not demande.titres and (rendu := recolorer(fmt, depart, teinte, demande.cibles, demande.anciennes, demande.gardees,
                                                           tableaux=demande.tableaux and fmt != "xlsx", nuance=demande.nuance)) is not None:
            if demande.exceptes:
                visibles = respecter(fmt, depart, teinte, sortie, demande.exceptes)
                rendu.couples = [couple for couple in rendu.couples if couple in visibles]
                rendu.avis.append(f"Couleurs gardées pour {demande.exceptes}.")
            if demande.titres_en:
                _titres_a_part(fmt, sortie, Path(dossier) / f"titres{source.suffix.lower()}", demande.titres_en, rendu)
            return rendu, bilan
        if demande.exceptes:
            raise NonRetouchable("je ne trouve pas de couleur à changer en gardant cette partie à part", 1.0)
        if demande.anciennes:
            raise NonRetouchable("je n'y trouve pas la couleur à remplacer", 1.0)
        if fmt == "xlsx":
            return colorer_entetes(depart, sortie, demande.cibles[0], demandes=demande.titres), bilan
        return _colorer_les_titres(fmt, depart, sortie, demande.cibles[0], demandes=demande.titres), bilan


def _titres_a_part(fmt: str, sortie: Path, etape: Path, couleur: str, rendu: Recoloration) -> None:
    """« Et le titre en bleu » : la seconde couleur, posée sur les titres de la copie déjà recolorée."""
    try:
        if fmt == "xlsx":
            colorer_entetes(sortie, etape, couleur, demandes=True)
        else:
            _colorer_les_titres(fmt, sortie, etape, couleur, demandes=True)
    except NonRetouchable:
        rendu.avis.append("Attention : je ne sais pas y colorer les titres à part, ils suivent le reste du fichier.")
        return
    shutil.copyfile(etape, sortie)
    rendu.avis.append("Les titres ont la couleur que tu as demandée pour eux.")


def en_clair(demande: DemandeDeCouleur, rendu: Recoloration, bilan: Bilan | None, fmt: str = "") -> str:
    """« ses couleurs passées en vert » ; suit « avec » sur la carte et sur le reçu."""
    suite = f" et {bilan.en_clair()}" if bilan is not None and bilan.change() else ""
    if demande.fond or demande.grand:
        changements = [f"un fond {demande.dites}"] if demande.fond else []
        if demande.grand:
            changements.append("le texte agrandi")
        return " et ".join(changements) + suite
    if demande.dites == SANS_NOM:
        return f"les couleurs demandées{suite}"
    en = f"en {demande.dites}"
    if rendu.titres and fmt == "xlsx":
        return f"{rendu.titres} en-tête{'s' if rendu.titres > 1 else ''} {en}{suite}"
    if rendu.titres:
        return f"{rendu.titres} titre{'s' if rendu.titres > 1 else ''} {en}{suite}"
    if demande.tableaux and fmt != "xlsx":
        return f"ses tableaux passés {en}{suite}"
    if demande.remplacee:
        return f"{'l’' if _plat(demande.remplacee)[0] in 'aeiou' else 'le '}{demande.remplacee} passé {en}{suite}"
    return f"ses couleurs passées {en}{suite}"


def reserves(rendu: Recoloration, fmt: str) -> list[str]:
    """Ce qui garde sa couleur, à dire pour que la personne ne le découvre pas."""
    dites = [*rendu.avis]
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
        "nom": nom, "bilan": en_clair(demande, rendu, bilan, fmt),
        "changements": [[a[:200], b[:200]] for a, b in bilan.modifies[:8]] if bilan else [],
        "ajouts": [x[:200] for x in bilan.ajoutes[:8]] if bilan else [], "retires": [x[:200] for x in bilan.retires[:8]] if bilan else [],
        "couleurs": [list(c) for c in rendu.couples[:6]], "gardees": reserves(rendu, fmt),
    }


def recu_des_couleurs(nom: str, demande: DemandeDeCouleur, rendu: Recoloration, bilan: Bilan | None, fmt: str) -> str:
    suite = "L'original est intact." if demande.grand else "Le reste n'a pas bougé et l'original est intact."
    if fmt == "pptx":
        suite = " ".join(["L’original est intact.", *(bilan.avis if bilan else []), AVIS_PRESENTATION])
    return " ".join([f"c'est ton fichier « {nom} », avec {en_clair(demande, rendu, bilan, fmt)}. {suite}",
                     *reserves(rendu, fmt)])


def a_poser(demande: DemandeDeCouleur, *, texte: bool) -> dict[str, Any]:
    return {**asdict(demande), "cibles": list(demande.cibles), "anciennes": list(demande.anciennes), "gardees": list(demande.gardees), "texte": texte}


def relire(pose: dict[str, Any]) -> DemandeDeCouleur:
    return DemandeDeCouleur(tuple(str(c) for c in pose.get("cibles") or ()), str(pose.get("dites") or ""), bool(pose.get("titres")),
                            tuple(str(c) for c in pose.get("anciennes") or ()), str(pose.get("remplacee") or ""), bool(pose.get("seule")),
                            tuple(str(c) for c in pose.get("gardees") or ()), str(pose.get("exceptes") or ""), str(pose.get("titres_en") or ""),
                            bool(pose.get("tableaux")), bool(pose.get("nuance")), str(pose.get("fond") or ""), bool(pose.get("grand")))


def refus(nom: str, demande: DemandeDeCouleur, motif: str) -> str:
    """Pour le modèle, à la place de la carte : aucun document refait à la place du fichier de la personne."""
    action = (f"je ne peux pas modifier l’aspect de « {nom} »" if demande.grand or demande.fond else
              f"les couleurs de « {nom} » ne peuvent pas passer en {demande.dites}")
    return (f"DOCUMENT NON CRÉÉ : {action}, parce que {motif}. "
            "Dis-le à l'utilisateur avec cette raison, en une ou deux phrases. Ne prépare aucun autre document à la place : son fichier "
            "doit rester le sien.")


def choisir(sources: Sequence[Any], contenu: str, meme_document: Callable[[Path, str], bool], *, seule: bool) -> Any | None:
    """Le fichier dont parle la demande : celui dont le texte est repris, sinon le dernier de la conversation."""
    for source in sources:
        if meme_document(source.chemin, contenu):
            return source
    return sources[0] if sources and seule else None


