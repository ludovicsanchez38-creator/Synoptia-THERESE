"""Quel fichier de la conversation cette demande retouche, et le geste lui-même."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any
from zipfile import BadZipFile, ZipFile

from app.models.entities import Message
from app.services.demande_comprise import (
    AFFICHE,
    CLE_COMPRISE,
    REFAIRE,
    couleur_demandee,
    retour_demande,
)
from app.services.retouche.commun import (
    AVIS_PRESENTATION,
    Bilan,
    NonRetouchable,
    blocs,
    cle,
    demande_un_retrait,
    permis,
    sans_marques,
)
from app.services.retouche.coquilles import rendre_les_mots_du_fichier
from app.services.retouche.couleurs import couleur_principale, meme_teinte
from app.services.retouche.presentation_neuve import (
    a_recopier,
    cartes_en_colonnes,
    ce_qui_manque,
    couleurs_a_garder,
    manque_en_clair,
    rhabiller,
    se_rhabille,
)
from app.services.retouche.recoloriage import (
    CLE_COULEURS,
    CLE_REFUS,
    DemandeDeCouleur,
    a_poser,
    choisir,
    demande_d_aspect,
    demande_de_couleur,
    en_clair,
    pour_l_ecran,
    recu_des_couleurs,
    refus,
    relire,
    reserves,
    suite_de_couleur,
)
from app.services.retouche.recoloriage import ecrire as ecrire_les_couleurs
from app.services.style_document import nuance_relative, retour_aux_couleurs, style_dans
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

if TYPE_CHECKING:
    from app.services.skills.base import SkillExecuteRequest, SkillExecuteResponse
    from app.services.skills.registry import SkillsRegistry

logger = logging.getLogger(__name__)

#: Clé posée par le moteur sur la carte : le fichier repris et ce qui y change.
CLE_RETOUCHE = "_retouche"
#: La même chose pour l'écran, sans le chemin du fichier.
CLE_ECRAN = "_retouche_ecran"
#: La formule du modèle contredit sa réponse, ou rien ne change : le motif, à lui rendre une fois à la place de la carte.
CLE_A_REVOIR = "_retouche_a_revoir"
#: « Remets les couleurs d'avant » : ce que le reçu en dit.
CLE_D_AVANT = "couleurs_d_avant"
FORMATS = frozenset({"docx", "xlsx", "pptx"})
#: Un classeur à macros reste un classeur à macros : son bouton continue de marcher.
_SUFFIXES = {"docx": (".docx",), "xlsx": (".xlsx", ".xlsm", ".csv", ".tsv"), "pptx": (".pptx",), "pdf": (".pdf",)}
_MIMES = {".xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12", ".csv": "text/csv", ".tsv": "text/tab-separated-values"}
#: « Fais-en un Excel » : le .csv n'est alors que la matière d'un classeur neuf.
_EN_CLASSEUR_RE = re.compile(r"\b(?:excel|xlsx|classeur|graphi\w+|formule\w*|feuille\w*|onglet\w*|couleur\w*)\b", re.IGNORECASE)
#: Au-delà, le fichier se relit trop lentement pour préparer une carte.
TAILLE_MAXIMALE = 25 * 1024 * 1024
#: Sous cette part commune, la demande porte sur un autre document : rien à dire.
_PART_COMMUNE = 0.3
#: Un aspect demandé pour tout le document : le gabarit le porte, pas la copie.
_ASPECT_DU_DOCUMENT = ("fond", "accents", "titres", "theme", "police", "grand", "centre")

#: « Mets-les en rouge », « surligne ceux qui sont en retard » : des lignes, pas tout le document.
_DES_LIGNES_RE = re.compile(r"-les\b|\bles\s+(?:tous\s+|toutes\s+)?en\s|\b(?:ceux|celles|lignes?|surlign\w*)\b", re.IGNORECASE)

#: « Remets-le en forme », « plus joli » : la personne veut une autre présentation, pas la sienne.
_AUTRE_PRESENTATION_RE = re.compile(
    r"\bre?mets?[-\s\w]{0,20}\b(?:en forme|au propre)\b|\bmettre\b[^.;\n]{0,30}\b(?:en forme|au propre)\b|\b(?:améliore|refais|revois|change|soigne)\w*\b"
    r"[^.;\n]{0,25}\b(?:mise en (?:page|forme)|présentation|look|design|style)\b|\bplus\s+(?:joli|beau|belle|présentable|pro(?:fessionnel)?)\w*\b"
    r"|\brelook\w*", re.IGNORECASE)
_GARDER_RE = re.compile(r"\b(?:gard|conserv|même\s|sans\s+(?:toucher|changer|modifier))", re.IGNORECASE)

REFAIT = (
    "« {nom} » est refait avec la mise en page de THÉRÈSE : ses couleurs, ses polices, son en-tête et son pied de page "
    "ne sont pas repris.")
REFAIT_EN_CLASSEUR = "« {nom} » est rendu en classeur Excel, pas dans son format d'origine."
CALCULS_PERDUS = " Ses formules ne sont pas toutes reprises : des calculs deviennent de simples nombres, qui ne changeront plus tout seuls."
_COPIE_IDENTIQUE = "La copie est identique à l’original. Aucune correction n’a été appliquée."


def _refait(nom: str, chemin: Path, contenu: str) -> str:
    """Ce que perd un document refait au gabarit. Un classeur y laisse ses calculs, et personne ne le voyait."""
    if chemin.suffix.lower() in (".csv", ".tsv"):
        return REFAIT_EN_CLASSEUR.format(nom=nom)
    try:
        with ZipFile(chemin) as archive:
            formules = sum(len(re.findall(rb"<f[ >/]", archive.read(n))) for n in archive.namelist() if n.startswith("xl/worksheets/"))
    except (OSError, BadZipFile):
        formules = 0
    ecrites = len(re.findall(r"(?:^|\|)\s*=[^|\n]+", contenu, re.MULTILINE))
    return REFAIT.format(nom=nom) + (CALCULS_PERDUS if formules > ecrites else "")


@dataclass(frozen=True)
class _Source:
    chemin: Path
    nom: str
    #: Un fichier du gabarit : sa nouvelle version se refait au gabarit.
    du_gabarit: bool = False
    #: Rendu par THÉRÈSE dans ce fil, et non joint par la personne.
    produit: bool = False
    contenu: str = ""


def retoucher(fmt: str, chemin: Path, contenu: str, sortie: Path, *, titre: str | None = None, message: str = "",
             passages: Sequence[dict[str, Any]] = (), comprise: dict[str, Any] | None = None) -> Bilan:
    """Écrit dans `sortie` une copie de `chemin` où seules les différences sont reportées."""
    from app.services.file_parser import extract_text
    from app.services.retouche.controle import verifier

    avant = extract_text(chemin) or ""
    droits = replace(permis(message, passages, comprise), lignes=tuple(x for x in avant.split("\n") if x.strip()))
    contenu = rendre_les_mots_du_fichier(avant, contenu, droits)
    if fmt == "docx":
        from app.services.retouche.word import retoucher_word

        bilan = retoucher_word(chemin, contenu, sortie, titre=titre, permis=droits)
    elif fmt == "xlsx" and chemin.suffix.lower() in (".csv", ".tsv"):
        from app.services.retouche.texte_csv import retoucher_csv

        bilan = retoucher_csv(chemin, contenu, sortie, permis=droits)
    elif fmt == "xlsx":
        from app.services.retouche.classeur import retoucher_classeur

        bilan = retoucher_classeur(chemin, contenu, sortie, permis=droits)
    elif fmt == "pptx":
        from app.services.retouche.presentation import retoucher_presentation

        bilan = retoucher_presentation(chemin, contenu, sortie, permis=droits)
    else:
        raise NonRetouchable(f"format {fmt}")
    # « Total HT », que le modèle a seulement changé de case, n'est pas « gardé, faute de demande de retrait » (passe 9).
    ecrit = " ".join(cle(sans_marques(contenu)).casefold().split())
    bilan.gardes = [g for g in bilan.gardes if len(lu := " ".join(cle(g).casefold().split())) < 4 or lu not in ecrit]
    verifier(fmt, avant, contenu, sortie, bilan, droits, chemin)
    if fmt == "xlsx" and (comprise or {}).get("reprise") == REFAIRE and se_rhabille(sortie):
        rhabiller(sortie, bilan, (comprise or {}).get("habit"))
    if bilan.nombres_seuls:
        from app.services.retouche.une_page import resserrement_demande

        if not (comprise or {}).get("une_page") or not resserrement_demande(chemin, message):
            return bilan
    if fmt == "docx" and (comprise or {}).get("paysage"):
        from app.services.retouche.une_page import coucher

        coucher(sortie, bilan)
    if (comprise or {}).get("une_page"):
        from app.services.retouche.une_page import tenir

        tenir(fmt, sortie, bilan)
    if fmt == "xlsx" and bilan.avis and not bilan.change():
        # Si les listes ne se séparent pas, le bilan de la copie porte le même avertissement que la carte.
        bilan.avis.append(_COPIE_IDENTIQUE)
    return bilan


async def fichiers_du_fil(session: AsyncSession, conversation_id: str, fmt: str) -> list[_Source]:
    """Les fichiers de ce format, joints ou produits ici, du plus récent au plus ancien."""
    from app.services.path_security import validate_file_path
    from app.services.recu_du_document import CLE_CONTENU
    from app.services.skills import get_skills_registry

    bruts = (await session.execute(
        select(Message.extra_data).where(Message.conversation_id == conversation_id, col(Message.extra_data).is_not(None))
        .order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(40)
    )).scalars().all()
    sources: list[_Source] = []
    vus: set[str] = set()
    for brut in bruts:
        try:
            donnees = json.loads(brut or "{}")
        except ValueError:
            continue
        if not isinstance(donnees, dict):
            continue
        for fichier in reversed(donnees.get("skill_files") or []):
            nom = str((fichier or {}).get("file_name") or "") if isinstance(fichier, dict) else ""
            chemin = Path(get_skills_registry().output_dir) / Path(nom).name
            if nom and chemin.suffix.lower() in _SUFFIXES[fmt] and str(chemin) not in vus and chemin.is_file():
                vus.add(str(chemin))
                contenu = donnees.get(CLE_CONTENU)
                sources.append(_Source(chemin, str(fichier.get("retouche_de") or nom), not fichier.get("retouche_de"), True,
                                       contenu if isinstance(contenu, str) else ""))
        for piece in donnees.get("attachments") or []:
            brute = str((piece or {}).get("path") or "") if isinstance(piece, dict) else ""
            if not brute.lower().endswith(_SUFFIXES[fmt]) or brute in vus:
                continue
            vus.add(brute)
            try:
                chemin = validate_file_path(brute)
                if chemin.is_file() and chemin.stat().st_size <= TAILLE_MAXIMALE:
                    sources.append(_Source(chemin, chemin.name))
            except (OSError, RuntimeError, ValueError):
                continue
    return sources[:6]


async def _couleur_en_attente(session: AsyncSession, conversation_id: str, message: str, fichiers: list[str]) -> DemandeDeCouleur | None:
    """« Tu peux me le mettre en vert ? », « Quelle partie ? », « Tout le classeur » : la couleur est deux messages plus haut.
    Un document rendu depuis l'a déjà reçue : elle ne se demande plus."""
    lignes = (await session.execute(
        select(Message.role, Message.content, Message.extra_data).where(Message.conversation_id == conversation_id)
        .order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(6)
    )).all()
    for role, texte, extra in lignes:
        if role != "user" and '"skill_files"' in (extra or ""):
            return None
        if role == "user" and (dite := demande_de_couleur(texte or "", None, fichiers)) is not None and dite.seule:
            if len(message.split()) > 8:
                return None  # Une vraie phrase est une autre demande.
            partie = re.sub(r"^\s*(?:uniquement|seulement|juste|que)\s+", "", message, flags=re.IGNORECASE).strip(" .!")
            return demande_de_couleur(f"Mets {partie} en {dite.dites}", None, fichiers) or (
                dite if re.match(r"\s*(?:oui|ok|d'accord|vas-y|c'est ça|voilà|exact)", message, re.IGNORECASE) else None)
    return None


async def _suite_des_couleurs(session: AsyncSession, conversation_id: str, message: str, fichiers: list[str]) -> DemandeDeCouleur | None:
    """« Mets tout en vert », puis « un vert plus foncé » : la copie sortait sans aucun changement."""
    if nuance_relative(message) is None:
        return None
    dits = (await session.execute(
        select(Message.content).where(Message.conversation_id == conversation_id, Message.role == "user")
        .order_by(col(Message.created_at).desc(), col(Message.id).desc()).limit(20)
    )).scalars().all()
    precedents = [d or "" for d in dits]
    if precedents and precedents[0].strip().startswith(message.strip()[:80]):
        precedents = precedents[1:]
    return suite_de_couleur(message, precedents, fichiers)


def _note_presentation(carte: dict[str, Any]) -> str:
    """Dire les changements lus sur la carte, sans garantir le placement de chaque élément."""
    avis = carte.setdefault("avis", [])
    avis.append(AVIS_PRESENTATION)
    reserves = " ".join([*carte.get("gardees", []), *avis])
    return (f" Le fichier « {carte['nom']} » est repris en copie avec {carte['bilan']}. L’original est intact. "
            f"Dis aussi « {reserves} »")


async def _couleurs_d_avant(
    arguments: dict[str, Any], session: AsyncSession, conversation_id: str, message: str, fmt: str, contenu: str, retour: str,
) -> str | None:
    """« Remets les couleurs d'avant » : la version qui les portait, avec le texte d'aujourd'hui."""
    from app.services.retouche.couleurs import palette
    from app.services.skills.demande_de_document import ASPECT_INCHANGE

    sources = [s for s in await fichiers_du_fil(session, conversation_id, fmt) if s.chemin.suffix.lower() not in (".csv", ".tsv")]
    if not sources or sources[0].du_gabarit:
        return None
    meme = [s for s in sources if s.nom == sources[0].nom]
    siennes = await asyncio.to_thread(palette, fmt, meme[0].chemin)
    autres = [s for s in meme[1:] if await asyncio.to_thread(palette, fmt, s.chemin) != siennes]
    source = next((s for s in reversed(meme) if not s.produit), None) if retour == "origine" else next(iter(autres), None)
    titre = arguments.get("title") if isinstance(arguments.get("title"), str) else None
    if source is None or source is meme[0]:
        try:
            if (await asyncio.to_thread(_essayer, fmt, meme[0], contenu, titre, message, [])).change():
                return None  # « … et passe la batterie à 125 € » : les couleurs sont déjà les siennes, le reste se fait.
        except Exception:  # noqa: BLE001 - rien à reporter : la question se pose
            logger.info("Couleurs d'avant : aucune autre version, et rien d'autre à changer")
        arguments[CLE_REFUS] = (f"DOCUMENT NON CRÉÉ : je n'ai pas d'autre version de « {meme[0].nom} » dans cette conversation, avec d'autres couleurs. "
                                "Dis-le en une phrase, et demande quelle couleur mettre. Ne prépare aucun autre document à la place.")
        return ""
    # Ce qui a été demandé depuis cette version vaut toujours, retraits compris.
    dits = (await session.execute(
        select(Message.content).where(Message.conversation_id == conversation_id, Message.role == "user").order_by(col(Message.created_at), col(Message.id))
    )).scalars().all()
    depuis = "\n".join([*(d or "" for d in dits[-12:]), message])[-4000:]
    bilan: Bilan | None = None
    try:
        # « Raté, remets mon vert » : les mêmes mots que sa feuille, rien à y reporter.
        bilan = Bilan() if await asyncio.to_thread(_memes_mots, source.chemin, contenu) else await asyncio.to_thread(
            _essayer, fmt, source, contenu, titre, depuis, [])
    except Exception:  # noqa: BLE001 - le texte d'aujourd'hui ne s'y reporte pas : la version d'avant, telle quelle, et c'est dit
        logger.info("Couleurs d'avant : la version est rendue sans report de texte")
    perdu = bilan is None and not await asyncio.to_thread(_meme_texte, source.chemin, meme[0].chemin)
    avis = "Attention : ce qui a changé dans le texte depuis n'a pas pu y être reporté, il est à refaire." if perdu else ""
    dites = "ses couleurs d'origine" if retour == "origine" or not source.produit else "ses couleurs d'avant"
    change = bilan is not None and bilan.change()
    arguments[CLE_RETOUCHE] = {"chemin": str(source.chemin), "nom": source.nom, "message": depuis, "contenu": contenu if change else "",
                               "passages": [], CLE_D_AVANT: dites, **({"avis": avis} if avis else {})}
    arguments[CLE_ECRAN] = {
        "nom": source.nom, "bilan": f"{dites}{' et ' + bilan.en_clair() if bilan is not None and change else ''}",
        "changements": [[a[:200], b[:200]] for a, b in bilan.modifies[:8]] if bilan else [],
        "ajouts": [x[:200] for x in bilan.ajoutes[:8]] if bilan else [], "retires": [x[:200] for x in bilan.retires[:8]] if bilan else [],
        **({"avis": [avis]} if avis else {}),
    }
    arguments.pop(ASPECT_INCHANGE, None)
    if fmt == "pptx":
        return _note_presentation(arguments[CLE_ECRAN])
    return (f" Le fichier « {source.nom} » de l'utilisateur est rendu avec {arguments[CLE_ECRAN]['bilan']}. Sa mise en page est gardée. N'annonce que cela."
            + (f" À dire à l'utilisateur : {avis}" if avis else ""))


#: « Remets mon vert » : sa couleur à elle, même loin du vert du catalogue. Un vert olive passait pour une autre couleur.
_LA_SIENNE_RE = re.compile(r"\b(?:mon|ma|mes|notre|nos)\s+(?:(?:beau|joli|petit|vieux|bon)\s+)?(?:couleurs?|teintes?|verts?|bleus?|rouges?|oranges?|jaunes?|violets?|roses?|marrons?|bruns?|bordeaux|turquoise)\b",
                           re.IGNORECASE)


async def _redemande_sa_couleur(siens: Sequence[_Source], demande: DemandeDeCouleur, fmt: str, message: str = "") -> bool:
    """« Oh là non, remets mon vert », après un essai en orange : sa couleur à elle, pas un vert de catalogue posé sur l'orange (passe 11). Le fichier d'origine
    le dit : sa couleur dominante est de cette teinte, celle de la copie n'en est plus."""
    precise = demande.exceptes or demande.titres or demande.titres_en or demande.tableaux or demande.nuance or demande.anciennes or len(demande.cibles) != 1
    if not siens or not siens[0].produit or precise:
        return False
    origine = next((s for s in reversed(siens) if s.nom == siens[0].nom and not s.produit), None)
    if origine is None:
        return False
    sienne, actuelle = [await asyncio.to_thread(couleur_principale, fmt, s.chemin) for s in (origine, siens[0])]
    admis = 0.2 if _LA_SIENNE_RE.search(message) else 0.1
    return bool(sienne and actuelle and meme_teinte(sienne, demande.cibles[0], admis=admis) and not meme_teinte(actuelle, demande.cibles[0]))


def _meme_texte(a: Path, b: Path) -> bool:
    from app.services.file_parser import extract_text

    return " ".join((extract_text(a) or "").split()) == " ".join((extract_text(b) or "").split())


def _memes_mots(source: Path, contenu: str) -> bool:
    """Le texte proposé a exactement les mots et les nombres du fichier : seules ses couleurs sont en cause."""
    from app.services.file_parser import extract_text

    def lus(texte: str) -> list[str]:
        # « Renault Clio<br>HK-418-RB » : le retour à la ligne d'une case n'est pas un mot que le modèle aurait oublié.
        return sorted(re.findall(r"\w+", re.sub(r"(?i)<br\s*/?>", " ", sans_marques(texte)).casefold()))

    return lus(extract_text(source) or "") == lus(contenu)


def _tableaux_a_plat(source: Path, contenu: str) -> bool:
    """Le fichier a des tableaux, et le texte proposé n'en écrit aucun en Markdown."""
    from app.services.file_parser import extract_text

    return "\t" in (extract_text(source) or "") and re.search(r"(?m)^\s*\|?\s*:?-{2,}:?\s*\|", contenu) is None


def _meme_document(source: Path, contenu: str) -> bool:
    """Le texte proposé reprend l'essentiel de ce fichier, même quand la retouche n'y arrive pas."""
    from app.services.file_parser import extract_text

    mots = set(re.findall(r"[^\W_]{4,}|\d{2,}", (extract_text(source) or "").casefold()))
    communs = mots & set(re.findall(r"[^\W_]{4,}|\d{2,}", contenu.casefold()))
    return len(mots) >= 5 and len(communs) >= 0.5 * len(mots)


async def poser_la_demande_du_fil(arguments: dict[str, Any], messages: Sequence[str], session: Any, conversation_id: str | None) -> None:
    """`poser_la_demande`, en sachant ce que ce fil a déjà donné : le nombre de diapositives demandé au départ a servi, et une affiche reste une affiche."""
    from app.services.skills.demande_de_document import poser_la_demande

    fmt = str(arguments.get("format") or "").strip().lower()
    rendu: Path | None = None
    precedent = ""
    if fmt in _SUFFIXES and conversation_id and isinstance(session, AsyncSession):
        sources = await fichiers_du_fil(session, conversation_id, fmt)
        rendu = next((s.chemin for s in sources if s.produit), None)
        if sources and sources[0].du_gabarit:
            precedent = sources[0].contenu
    poser_la_demande(arguments, messages, deja_rendu=rendu is not None, contenu_precedent=precedent)
    if rendu is not None and fmt == "docx":
        affiche, taille = await asyncio.to_thread(_affiche_reprise, rendu, str(arguments.get("content") or ""))
        if affiche:
            arguments["_affiche"] = True
            # La taille peut venir d'un tour précédent. Comparer seulement si la personne la redemande.
            phrase = messages[0] if messages else ""
            agrandir = (arguments.get(CLE_COMPRISE) or {}).get("texte_plus_grand") or (style_dans(phrase) or {}).get("grand")
            bref = r"\s*(?:(?:fais|mets|rends)[- ]la\s+)?(?:(?:bien|encore|beaucoup)\s+)?plus (?:gros(?:se)?|grande?)\s*[.!?]*\s*"
            if taille and (agrandir or re.fullmatch(bref, phrase, re.I)):
                arguments["_titre_affiche_avant"] = taille
                arguments["_style_demande"] = {**(arguments.get("_style_demande") or {}), "grand": True, "agrandir_affiche": True}
                arguments["_avis_affiche"] = await asyncio.to_thread(_mesurer_affiche, rendu, arguments, phrase)


def _ponctuation_affiche(avant: list[tuple[str, float]], contenu: str, message: str) -> str:
    """Retrouver les fins de ligne de l’affiche si seuls les signes ont changé en la recopiant."""
    lignes = contenu.splitlines(keepends=True)
    utiles = [i for i, ligne in enumerate(lignes) if ligne.strip()]
    if len(avant) != len(utiles):
        return contenu
    for (texte, _), i in zip(avant, utiles, strict=True):
        lu = sans_marques(lignes[i].lstrip("# ").strip())
        if " ".join(lu.rstrip("!?… .").split()) != " ".join(texte.rstrip("!?… .").split()):
            return contenu
        fin = re.search(r"[!?…]+$", texte)
        propose = re.search(r"[!?…]+(?=[*_\s]*$)", lignes[i])
        if fin and propose and fin[0] != propose[0] and lu.casefold() not in message.casefold():
            lignes[i] = lignes[i][:propose.start()] + fin[0] + lignes[i][propose.end():]
    return "".join(lignes)


def _mesurer_affiche(rendu: Path, arguments: dict[str, Any], message: str) -> str:
    """Relire chaque ligne de l’affiche précédente et de la mise en page proposée."""
    from app.services.skills.base import SkillParams
    from app.services.skills.docx_generator import DocxSkill
    from app.services.skills.une_page import _taille, mot_trop_large
    from docx import Document

    def lignes(doc: Any) -> list[tuple[str, float]]:
        return [(p.text.strip(), max((_taille(r, p) for r in p.runs if r.text.strip()), default=0.0))
                for p in doc.paragraphs if p.text.strip()]

    try:
        avant = lignes(Document(str(rendu)))
        arguments["content"] = _ponctuation_affiche(avant, str(arguments.get("content") or ""), message)
        params = SkillParams(title=str(arguments.get("title") or ""), content=str(arguments.get("content") or ""),
                             metadata={"_affiche": True, "_style_demande": arguments["_style_demande"]})
        copie, avis = DocxSkill(rendu.parent).composer(params)
        apres = lignes(copie)
        gain = ""
        if not avis and avant and len(avant) == len(apres):
            tailles = [(a, b, texte) for (_, a), (texte, b) in zip(avant, apres, strict=True)]
            if all(b > a > 0 for a, b, _ in tailles):
                depart, arrivee, ligne = min(tailles, key=lambda paire: paire[1] / paire[0])
                if arrivee >= depart * 1.25:
                    return "Toutes les lignes peuvent gagner au moins un quart sur une page."
                points = f"de {depart:g} pt à {arrivee:g} pt".replace(".", ",")
                gain = f"Toutes les lignes grandissent. « {ligne[:90]} » passe {points}. "
                if mot_trop_large(copie, ligne, depart * 1.25):
                    return gain + "Un mot long limite l’agrandissement de cette ligne."
        extrait = max(apres[1:] or apres, key=lambda ligne: len(ligne[0]))[0]
        return gain + f"La feuille est pleine. Pour gagner un quart sur chaque ligne, raccourcis la ligne « {extrait[:90]} »."
    except Exception:  # noqa: BLE001 - une mesure indisponible ne doit pas interdire la copie
        return "Je n’ai pas pu vérifier avant la copie si tout pouvait être agrandi sur une page."


def _affiche_reprise(rendu: Path, contenu: str) -> tuple[bool, str | None]:
    """« Plus gros, et la date en rouge » : le modèle ne redit pas toujours que c'est une affiche ; le fichier précédent, lui, le porte."""
    from app.services.skills.une_page import taille_du_titre
    from docx import Document

    try:
        document = Document(str(rendu))
        if document.core_properties.category == AFFICHE and _meme_document(rendu, contenu):
            return True, taille_du_titre(document)
    except Exception:  # noqa: BLE001 - un fichier illisible ne dit rien
        pass
    return False, None


async def _deja_retouche(session: AsyncSession, conversation_id: str, fmt: str) -> bool:
    """Le dernier fichier du fil est une copie retouchée : l'aspect demandé avant elle, elle le porte déjà."""
    fichiers = await fichiers_du_fil(session, conversation_id, fmt)
    return bool(fichiers) and not fichiers[0].du_gabarit and fichiers[0].produit


def _essayer(fmt: str, source: _Source, contenu: str, titre: str | None, message: str, passages: list[dict[str, Any]],
             comprise: dict[str, Any] | None = None) -> Bilan:
    with TemporaryDirectory(prefix="therese-retouche-") as dossier:
        return retoucher(fmt, source.chemin, contenu, Path(dossier) / f"essai{source.chemin.suffix.lower()}", titre=titre, message=message, passages=passages,
                         comprise=comprise)


def _lignes_designees(arguments: dict[str, Any], message: str, contenu: str) -> list[dict[str, Any]]:
    """« Mets-les en rouge » : la personne dit la couleur, le modèle nomme les lignes. Le reste du fichier ne change pas."""
    couleur = next(iter((arguments.get("_style_demande") or {}).get("accents") or []), None)
    dit, siens = str(arguments.get("style") or ""), style_dans(message) or {}
    if not couleur or any(siens.get(x) for x in _ASPECT_DU_DOCUMENT if x != "accents") or not _DES_LIGNES_RE.search(message):
        return []
    # Une ligne citée en entier (« | C-04 | École | En cours | ») se nomme par sa première case, pas par les autres.
    dit = re.sub(r"«\s*\|?\s*([^|«»]+)\|[^«»]*»", r" \1 ", dit)
    noms = {n for b in blocs(contenu) for ligne in b.lignes[1:] if len(n := sans_marques(next((x for x in ligne if x.strip()), "")).strip()) >= 3}
    return [{"texte": n, "couleur": couleur} for n in sorted(noms) if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", dit)]


async def _poser_les_couleurs(
    arguments: dict[str, Any], session: AsyncSession, conversation_id: str, message: str, fmt: str, contenu: str, demande: DemandeDeCouleur,
    annonce: str = "",
) -> str | None:
    """« Mets tout en vert » sur un fichier joint : une copie où seules les couleurs changent, ou la raison qui l'empêche.
    None : la demande ne vise pas un fichier de la personne, elle suit le chemin ordinaire."""
    from app.services.retouche.annonce import a_revoir, avis_des_montants, montants_absents
    from app.services.skills.demande_de_document import ASPECT_INCHANGE

    sources = [s for s in await fichiers_du_fil(session, conversation_id, fmt) if s.chemin.suffix.lower() not in (".csv", ".tsv")]
    source = await asyncio.to_thread(choisir, sources, contenu, _meme_document, seule=demande.seule)
    if source is None or source.du_gabarit:
        return None  # Un document de THÉRÈSE se refait au gabarit, avec ses nouvelles couleurs.
    titre = arguments.get("title") if isinstance(arguments.get("title"), str) else None
    comprise: dict[str, Any] = arguments.get(CLE_COMPRISE) or {}

    if not demande.seule:
        from app.services.retouche.couleurs import ouvrir

        try:
            with await asyncio.to_thread(ouvrir, source.chemin):
                pass  # Une copie de travail aurait déjà perdu la signature.
        except NonRetouchable as motif:
            arguments[CLE_REFUS] = refus(source.nom, demande, str(motif))
            return ""
    if not demande.seule and await asyncio.to_thread(_memes_mots, source.chemin, contenu):
        demande = replace(demande, seule=True)
    texte = False
    if not demande.seule:
        try:
            texte = (await asyncio.to_thread(_essayer, fmt, source, contenu, titre, message, [], comprise)).change()
        except Exception:  # noqa: BLE001 - « résume-le en cinq pages, en vert » : un autre document, pas une copie recolorée
            return None

    def essayer() -> tuple[Any, Bilan | None]:
        with TemporaryDirectory(prefix="therese-retouche-") as dossier:
            rendu, bilan = ecrire_les_couleurs(fmt, source.chemin, Path(dossier) / f"essai{source.chemin.suffix.lower()}", demande,
                                               partial(retoucher, comprise=comprise),
                                               contenu=contenu if texte else "", titre=titre, message=message)
        return rendu, bilan

    try:
        rendu, bilan = await asyncio.to_thread(essayer)
    except NonRetouchable as motif:
        logger.info("Couleurs inchangées pour ce fichier : %s", motif)
        if texte:
            # « … et ajoute un café » : ce qui se peut se fait, les couleurs seules sont refusées.
            arguments[CLE_REFUS] = f"Les couleurs de « {source.nom} » n'ont pas changé : {motif}."
            return None
        arguments[CLE_REFUS] = refus(source.nom, demande, str(motif))
        return ""
    except Exception as exc:  # noqa: BLE001 - un fichier illisible ne se refait pas à la place de la personne
        logger.warning("Couleurs non changées (%s)", type(exc).__name__)
        arguments[CLE_REFUS] = refus(source.nom, demande, "je n'arrive pas à relire ce fichier")
        return ""
    arguments[CLE_RETOUCHE] = {"chemin": str(source.chemin), "nom": source.nom, "message": message[:2000], "contenu": contenu if texte else "",
                               "passages": [], CLE_COMPRISE: comprise, CLE_COULEURS: a_poser(demande, texte=texte)}
    arguments[CLE_ECRAN] = pour_l_ecran(source.nom, demande, rendu, bilan, fmt)
    arguments.pop(ASPECT_INCHANGE, None)
    if bilan is not None:
        # « En vert, et augmente les prix de 4 % » : les montants annoncés se comparent au fichier, comme sans couleur.
        absents = montants_absents(annonce, message, bilan)
        if revoir := a_revoir(absents, bilan, source.nom):
            arguments[CLE_A_REVOIR] = revoir
        if a_lire := [x for x in (avis_des_montants(absents, bilan), bilan.suivis_en_clair() if bilan.suivis else "", bilan.ecarts_en_clair() if bilan.ecarts else "", bilan.perdus_en_clair() if bilan.perdus else "") if x]:
            arguments[CLE_ECRAN]["avis"] = a_lire
            arguments[CLE_RETOUCHE]["avis"] = " ".join(a_lire)
    if fmt == "pptx":
        if bilan and bilan.avis:
            arguments[CLE_ECRAN].setdefault("avis", []).extend(bilan.avis)
        return _note_presentation(arguments[CLE_ECRAN])
    if demande.fond or demande.grand:
        return (f" Le fichier « {source.nom} » est repris en copie avec {en_clair(demande, rendu, bilan, fmt)}. "
                f"L'original est intact. {' '.join(reserves(rendu, fmt))} N'annonce que cela.")
    return (f" Le fichier « {source.nom} » de l'utilisateur est repris tel quel, avec : {en_clair(demande, rendu, bilan, fmt)}. "
            f"Texte, chiffres{', formules, graphiques' if fmt == 'xlsx' else ''} et mise en page sont gardés, l'original n'est pas touché. {' '.join(reserves(rendu, fmt))} N'annonce que cela.")


async def _refaire_la_presentation(arguments: dict[str, Any], sources: Sequence[_Source], fmt: str, contenu: str) -> str | None:
    """« Arrange-moi ça » : le gabarit prend le relais, dans les couleurs du fichier. None : un Excel, qui se rhabille sur place."""
    from app.services.skills.demande_de_document import ASPECT_INCHANGE

    source: _Source | None = None
    for candidate in sources:
        if await asyncio.to_thread(_meme_document, candidate.chemin, contenu):
            source = candidate
            break
    if source is None:
        return ""
    sienne = None if source.du_gabarit else await asyncio.to_thread(couleur_principale, fmt, source.chemin)
    style = couleurs_a_garder(arguments.get("_style_demande"), str(arguments.get("style") or ""), sienne)
    siennes = sienne is not None and style.get("accents") == [sienne]
    if style:
        arguments["_style_demande"] = style
    if fmt == "xlsx" and not source.du_gabarit and se_rhabille(source.chemin):
        arguments[CLE_COMPRISE] = {**(arguments.get(CLE_COMPRISE) or {}), "reprise": REFAIRE, "habit": style or None}
        return None
    if fmt == "pptx":
        if style and not source.du_gabarit:
            style["titres_uniformes"] = True
        arguments["content"] = contenu = await asyncio.to_thread(
            cartes_en_colonnes, source.chemin, contenu, style_repris=style if siennes else None,
        )
    part, lignes = await asyncio.to_thread(ce_qui_manque, source.chemin, contenu)
    if revoir := a_recopier(part, lignes):
        arguments[CLE_A_REVOIR] = revoir
    if source.du_gabarit:
        return ""
    avis = f"« {source.nom} » est refait avec une nouvelle mise en page{', dans ses couleurs' if siennes else ''}. L'original est intact."
    arguments[ASPECT_INCHANGE] = " ".join(x for x in (avis, manque_en_clair(lignes) if part > 0.01 else "") if x)
    return f" À dire à l'utilisateur : {arguments[ASPECT_INCHANGE]} {'Si tu as annoncé une autre couleur, corrige-toi. ' if siennes else ''}N'écris pas que sa mise en page est conservée."


async def poser_la_retouche(
    arguments: dict[str, Any], session: Any, conversation_id: str | None, message: str, annonce: str = "",
    *, carnet_autorise: bool = False,
) -> str:
    note = await _poser_la_retouche(arguments, session, conversation_id, message, annonce, carnet_autorise=carnet_autorise)
    if annonce and str(arguments.get("format") or "").strip().lower() in ("docx", "pdf") and CLE_REFUS not in arguments:
        from app.services.retouche.annonce import MARQUE_A_REVOIR
        from app.services.retouche.precisions import verifier_precisions

        if avis := await asyncio.to_thread(verifier_precisions, arguments, annonce):
            arguments["a_savoir"] = " ".join(filter(None, (arguments.get("a_savoir"), avis)))
            arguments.setdefault(CLE_A_REVOIR, f"{MARQUE_A_REVOIR} : {avis} Corrige la réponse ou rappelle generate_document selon la demande.")
            note += f" À dire à l'utilisateur : {avis}"
    return note


async def _poser_la_retouche(
    arguments: dict[str, Any], session: Any, conversation_id: str | None, message: str, annonce: str,
    *, carnet_autorise: bool,
) -> str:
    """Pose sur la carte le fichier à retoucher. Rend ce que le modèle peut en dire.

    `annonce` : ce que la réponse a déjà écrit à la personne ; ses montants se comparent à ceux du classeur."""
    from app.services.retouche.annonce import (
        MARQUE_A_REVOIR,
        a_revoir,
        avis_des_montants,
        montants_absents,
    )
    from app.services.skills.demande_de_document import ASPECT_INCHANGE

    for posee in (CLE_RETOUCHE, CLE_ECRAN, CLE_A_REVOIR, CLE_REFUS):
        arguments.pop(posee, None)
    fmt = str(arguments.get("format") or "").strip().lower()
    contenu = str(arguments.get("content") or "")
    if fmt not in _SUFFIXES or not conversation_id or not contenu.strip() or not isinstance(session, AsyncSession):
        return ""
    sources = await fichiers_du_fil(session, conversation_id, fmt)
    if sources and sources[0].du_gabarit and sources[0].contenu:
        from app.services.retouche.retrait_du_fil import verifier_la_reprise

        if avis_reprise := verifier_la_reprise(arguments, fmt, sources[0].contenu, message):
            arguments["a_savoir"] = " ".join(filter(None, (arguments.get("a_savoir"), avis_reprise)))
            arguments[CLE_A_REVOIR] = (f"{MARQUE_A_REVOIR} : {avis_reprise} Rappelle generate_document avec le changement dans content. "
                                       "Si le retrait est ambigu, demande une précision.")
            return f" À dire à l'utilisateur : {avis_reprise} N'annonce aucune correction."
        contenu = str(arguments["content"])
    if fmt == "pdf":
        # Un PDF joint est recomposé, même si une première copie existe déjà dans le fil.
        for piece in (s for s in sources if not s.du_gabarit):
            if not (piece.nom in message or (piece is sources[0] and (arguments.get(CLE_COMPRISE) or {}).get("reprise"))
                    or await asyncio.to_thread(_meme_document, piece.chemin, contenu)):
                continue
            avis = (f"Je reprends le texte de « {piece.nom} » dans un nouveau PDF. Sa mise en page, ses couleurs, son logo, "
                    "ses images et ses champs ne sont pas repris. L’original reste intact.")
            for champ in (ASPECT_INCHANGE, "a_savoir"):
                arguments[champ] = " ".join(filter(None, (arguments.get(champ), avis)))
            return f" À dire à l'utilisateur : {avis} N'annonce pas que le papier d'origine est conservé."
        return ""
    siens = [s for s in sources if not s.du_gabarit]
    noms = [s.nom for s in siens]
    comprise: dict[str, Any] = arguments.get(CLE_COMPRISE) or {}
    if siens and (retour := retour_aux_couleurs(message) or retour_demande(comprise)) and (
            note := await _couleurs_d_avant(arguments, session, conversation_id, message, fmt, contenu, retour)) is not None:
        return note
    demande = (demande_d_aspect(message, noms) or await _suite_des_couleurs(session, conversation_id, message, noms) if siens else None) or demande_de_couleur(
        message, arguments.get("_style_demande"), noms) or (
        await _couleur_en_attente(session, conversation_id, message, noms) if siens else None)
    if demande is not None and not (demande.grand or demande.fond) and not couleur_demandee(comprise) and (comprise.get("a_colorer") or (
            demande.dites == "à ces couleurs" and (arguments.get("_style_demande") or {}).get("mots"))):
        # « Mets-les-moi d'une couleur qui se remarque, du rouge » : le modèle, qui sait dire « tout le document », a cité trois lignes (passe 9).
        demande = None
    if siens and demande is None and comprise.get("texte_plus_grand") and not any(m.get("plus_grand") for m in comprise.get("a_colorer") or []):
        # « On n'arrive pas à lire », « c'est pour la salle d'attente » : le modèle a coché la case. Faute de mots connus, le fichier se refaisait au gabarit.
        demande = DemandeDeCouleur((), "", seule=False, grand=True)
    if siens and (couleur := couleur_demandee(comprise)):
        # Le champ rempli lève aussi une ambiguïté de nuance dans la phrase.
        lue = suite_de_couleur(f"un {couleur}", [], noms) or demande_de_couleur(f"Mets tout en {couleur}", None, noms)
        if demande is None and lue is not None:
            demande = replace(lue, seule=False)
        elif (demande and lue and len(lue.cibles) == 1 and len(demande.cibles) > 1
              and lue.cibles[0] in demande.cibles and all(meme_teinte(c, lue.cibles[0]) for c in demande.cibles)):
            demande = replace(demande, cibles=lue.cibles, dites=lue.dites)
    if demande is not None and await _redemande_sa_couleur(siens, demande, fmt, message) and (
            note := await _couleurs_d_avant(arguments, session, conversation_id, message, fmt, contenu, "origine")) is not None:
        return note
    if demande is not None and (note := await _poser_les_couleurs(arguments, session, conversation_id, message, fmt, contenu, demande, annonce)) is not None:
        return note
    couleurs_refusees = arguments.pop(CLE_REFUS, None)
    refaire = comprise.get("reprise") == REFAIRE or (_AUTRE_PRESENTATION_RE.search(message) is not None and _GARDER_RE.search(message) is None)
    if refaire:
        if (note := await _refaire_la_presentation(arguments, await fichiers_du_fil(session, conversation_id, fmt), fmt, contenu)) is not None:
            return note
        comprise = arguments[CLE_COMPRISE]
    style = arguments.get("_style_demande") or {}
    aspect = not refaire and any(style.get(x) for x in _ASPECT_DU_DOCUMENT)
    # « M. Dol | 207,36 € | non », cité en entier : une ligne se désigne par sa première case.
    passages = [{**m, "texte": debut} if fmt != "xlsx" and len(debut := str(m.get("texte") or "").strip(" |").split("|")[0].strip()) >= 2 and "critere" not in m else m
                for m in style.get("mots") or [] if isinstance(m, dict)]
    dit_par_elle = any((style_dans(message) or {}).get(x) for x in _ASPECT_DU_DOCUMENT)
    if passages and not couleur_demandee(comprise) and not dit_par_elle:
        aspect = False  # « Fond rouge clair », dans la phrase qui cite trois lignes : l'aspect de ces lignes, pas celui du fichier.
    if couleurs_refusees or not dit_par_elle and await _deja_retouche(session, conversation_id, fmt):
        # « Mets tout en vert », puis « enlève la diapo du graphique » : la copie est déjà verte, il ne reste que la diapositive.
        aspect = False
    if not comprise.get("a_colorer") and (designees := _lignes_designees(arguments, message, contenu)):
        passages, aspect = [*passages, *designees], False
    titre = arguments.get("title") if isinstance(arguments.get("title"), str) else None
    avis_adresse = ""
    if fmt == "docx" and siens and not (refaire or aspect or comprise.get("reprise") == "vider"):
        from app.services.retouche.adresse_word import adresse_de_la_fiche

        contenu, avis_adresse = await adresse_de_la_fiche(session, contenu, message, carnet_autorise)
    # « Ajoute une colonne avec la couleur : blanc partout » : le modèle, qui a des champs pour demander un aspect, n'en demande aucun. Ces mots
    # vont dans le tableau, pas sur lui, et le document entier se refaisait au gabarit.
    sans_aspect = bool(comprise.get("reprise")) and not any(comprise.get(x) for x in ("couleur", "texte_plus_grand", "a_colorer")) and (
        not str(arguments.get("style") or "").strip()) and not any(style.get(x) for x in ("theme", "police", "grand", "centre"))
    proche: _Source | None = None
    lectrices: tuple[str, ...] = ()
    for source in sources:
        if source.chemin.suffix.lower() in (".csv", ".tsv") and (_EN_CLASSEUR_RE.search(message) or refaire or comprise.get("une_page")):
            continue
        try:
            bilan = await asyncio.to_thread(_essayer, fmt, source, contenu, titre, message, passages, comprise)
        except NonRetouchable as refus:
            logger.info("Retouche écartée pour ce fichier : %s", refus)
            if not source.du_gabarit and proche is None and (
                    refus.part >= _PART_COMMUNE or permis(message, (), comprise).traduction
                    or await asyncio.to_thread(_meme_document, source.chemin, contenu)):
                proche, lectrices = source, refus.lectrices
            continue
        except Exception as exc:  # noqa: BLE001 - un fichier qu'on ne sait pas reprendre se refait au gabarit
            logger.warning("Retouche impossible (%s), gabarit", type(exc).__name__)
            proche = proche or (None if source.du_gabarit else source)
            continue
        if source.du_gabarit:
            return ""  # Sa dernière version vient du gabarit : la suivante aussi, avec le même aspect.
        if aspect and not (sans_aspect and bilan.change()):
            proche = source
            break
        absents = montants_absents(annonce, message, bilan)
        avis_annonce = avis_des_montants(absents, bilan)
        if avis_adresse:
            bilan.avis.append(avis_adresse)
            arguments["content"] = contenu
        if bilan.introuvables:
            arguments[CLE_A_REVOIR] = (f"{MARQUE_A_REVOIR} : dans « {source.nom} », {' ; '.join(bilan.introuvables[:3])}. Aucune carte n'est posée. "
                                       "Rappelle generate_document avec, dans a_colorer, le titre de la colonne et la valeur tels que le fichier les écrit.")
            bilan.avis += [x[0].upper() + x[1:] + "." for x in bilan.introuvables[:2]]
        elif bilan.gardes and comprise.get("reprise") and not comprise.get("a_retirer") and (not bilan.change() or demande_un_retrait(message)):
            # « Enlève la dernière diapo » : le modèle l'a ôtée de son texte sans la citer. La copie sortait identique, et il lisait « ce contenu est identique ».
            # « diapositive » explique le retrait sur la carte, mais ne fait pas partie du titre à recopier dans a_retirer.
            citations = [re.sub(r"^diapositive « (.+) »$", r"\1", x) if fmt == "pptx" else x for x in bilan.gardes[:3]]
            oublies = " ni ".join(f"« {' '.join(x.split())[:80]} »" for x in citations)
            arguments[CLE_A_REVOIR] = (
                f"{MARQUE_A_REVOIR} : ton texte n'a plus {oublies}, mais a_retirer est vide : ce passage resterait dans « {source.nom} ». Aucune carte n'est posée. "
                "Si l'utilisateur veut l'enlever, rappelle generate_document avec le même contenu et ce passage recopié dans a_retirer. Sinon, remets-le dans content.")
        elif revoir := a_revoir(absents, bilan, source.nom):
            arguments[CLE_A_REVOIR] = revoir
        arguments[CLE_RETOUCHE] = {
            "chemin": str(source.chemin), "nom": source.nom, "message": message[:2000], "contenu": contenu, "passages": passages,
            CLE_COMPRISE: comprise,
            **({"avis": avis} if (avis := " ".join(x for x in (couleurs_refusees, avis_annonce, avis_adresse) if x)) else {}),
        }
        if bilan.aspects:
            arguments.pop(ASPECT_INCHANGE, None)
        arguments[CLE_ECRAN] = {
            "nom": source.nom, "bilan": bilan.en_clair(), "changements": [[a[:200], b[:200]] for a, b in bilan.modifies[:8]],
            "ajouts": [x[:200] for x in bilan.ajoutes[:8]], "retires": [x[:200] for x in bilan.retires[:8]],
            "aspects": bilan.aspects if fmt == "xlsx" else [x[:200] for x in bilan.aspects[:8]],
        }
        if fmt in ("docx", "pptx") and bilan.gardes:
            bilan.avis.append("Ces passages de l’original restent dans la copie : " + " / ".join(bilan.gardes))
        # Ce qui contredit la réponse se lit sur la carte, pas seulement sous le fichier une fois créé.
        if a_lire := [x for x in (couleurs_refusees, avis_annonce, bilan.suivis_en_clair() if bilan.suivis else "", bilan.ecarts_en_clair() if bilan.ecarts else "", bilan.perdus_en_clair() if bilan.perdus else "", *bilan.avis) if x]:
            arguments[CLE_ECRAN]["avis"] = a_lire
        if not bilan.change() and comprise.get("une_page"):
            from app.services.retouche.une_page import rien_a_resserrer

            arguments.pop(CLE_RETOUCHE), arguments.pop(CLE_ECRAN)
            arguments[CLE_REFUS] = await asyncio.to_thread(rien_a_resserrer, source.nom, fmt, source.chemin, bilan)
            return ""
        if not bilan.change():
            if _COPIE_IDENTIQUE not in bilan.avis:  # Déjà dit par le bilan d'un classeur aux listes ambiguës : une seule fois sur la carte.
                arguments["a_savoir"] = " ".join(filter(None, (arguments.get("a_savoir"), _COPIE_IDENTIQUE)))
            return (f" Attention : ce contenu est identique à « {source.nom} », le fichier ne changera pas. "
                    f"{bilan.perdus_en_clair() + ' ' if bilan.perdus else ''}Si une "
                    "modification était demandée, rappelle l'outil avec le contenu modifié.")
        if fmt == "pptx":
            return _note_presentation(arguments[CLE_ECRAN])
        note = (f" Le fichier « {source.nom} » de l'utilisateur est repris tel quel, avec : {bilan.en_clair()}. Sa mise en page "
                "est gardée et l'original n'est pas touché. N'annonce que cela.")
        if aspect:
            note += " Les mots de couleur de la demande sont écrits dans le texte : aucune couleur du fichier ne change, n'en annonce aucune."
        if bilan.gardes:
            note += (f" {len(bilan.gardes)} passage(s) absent(s) de ton texte restent dans le fichier : "
                     f"« {bilan.gardes[0][:80]} ». N'annonce pas leur retrait.")
        if bilan.suivis:
            note += f" À dire à l'utilisateur : {bilan.suivis_en_clair()}"
        if bilan.ecarts:
            note += f" À dire à l'utilisateur : {bilan.ecarts_en_clair()}"
        if bilan.perdus:
            note += f" À dire à l'utilisateur : {bilan.perdus_en_clair()}"
        if bilan.calcules:
            note += " Résultats calculés par le fichier, les seuls à citer : " + " ; ".join(f"{nom}, {lu}" for nom, _, lu in bilan.calcules[:4]) + "."
        if bilan.recalcules and len(bilan.recalcules) <= 15:
            note += (f" Dans la copie, les formules donnent : {' ; '.join(bilan.recalcules)}. Si l'utilisateur a demandé un de ces chiffres, écris-les "
                     "dans ta réponse, sans attendre qu'il ouvre le fichier.")
        if couleurs_refusees:
            note += f" À dire à l'utilisateur : {couleurs_refusees}"
        if avis_annonce:
            note += f" À dire à l'utilisateur : {avis_annonce}"
        return note
    if proche is None:
        return ""
    if fmt == "docx" and not aspect and not refaire and await asyncio.to_thread(_tableaux_a_plat, proche.chemin, contenu):
        # « Arrosage  2  2  2 », dans un calendrier : rien ne dit quels mois. Le modèle, qui le sait, récrit ses tableaux avant toute carte.
        arguments[CLE_A_REVOIR] = (
            f"{MARQUE_A_REVOIR} : ce texte ne retrouve pas ses colonnes dans « {proche.nom} », et le document serait refait sans sa mise en page. Aucune carte n'est posée. "
            "Rappelle generate_document avec tout le contenu, chaque tableau du fichier en tableau Markdown : | entre les colonnes, une case vide pour chaque case vide, "
            "les mêmes lignes dans le même ordre. N'en parle pas à l'utilisateur.")
    if lectrices and not aspect and not refaire:
        # « On ne loue plus le Pigeonnier » : une réservation en lisait le tarif. Le classeur se refaisait sans ses formules, et la carte ne parlait que de couleurs.
        arguments[CLE_A_REVOIR] = (
            f"{MARQUE_A_REVOIR} : dans « {proche.nom} », des calculs se servent de ce que tu retires : {', '.join(lectrices[:4])}{' et d’autres' if len(lectrices) > 4 else ''}. "
            "Sans lui, ils seraient en erreur, et le classeur serait refait sans ses formules. Aucune carte n'est posée. Rappelle generate_document avec ce passage remis, "
            "ou en retirant aussi les lignes qui s'en servent si l'utilisateur l'a demandé, ou en écrivant dans ces cases la formule qui s'en passe. "
            "Si tu ne peux pas choisir à sa place, dis-lui quelles lignes s'en servent et demande-lui.")
    avis = _refait(proche.nom, proche.chemin, contenu)
    if fmt == "docx":
        avis += " Les images et les champs Word du modèle ne sont pas repris. L’original reste intact."
        arguments["a_savoir"] = " ".join(filter(None, (arguments.get("a_savoir"), avis)))
    arguments[ASPECT_INCHANGE] = " ".join(p for p in (arguments.get(ASPECT_INCHANGE), avis) if p)
    return f" À dire à l'utilisateur : {avis} N'écris pas que le reste est conservé tel quel."


async def deposer_la_retouche(
    registre: SkillsRegistry, skill_id: str, requete: SkillExecuteRequest, arguments: dict[str, Any],
) -> SkillExecuteResponse | None:
    """Le fichier retouché, rangé comme tout document produit. None : le gabarit prend le relais."""
    from app.services.marquage_ia import marquer_document
    from app.services.path_security import validate_file_path
    from app.services.skills.base import SkillExecuteResponse, SkillResult

    pose = arguments.get(CLE_RETOUCHE)
    skill = registre.get(skill_id)
    if not isinstance(pose, dict) or skill is None:
        return None
    fmt = skill_id.removesuffix("-pro")
    identifiant = skill.generate_file_id()
    nom = str(pose.get("nom") or "")
    sortie = skill.get_output_path(identifiant, Path(nom).stem or requete.title or "document")
    suffixe = Path(nom).suffix.lower()
    if suffixe in _MIMES:
        sortie = sortie.with_suffix(suffixe)

    if isinstance(couleurs := pose.get(CLE_COULEURS), dict):
        return await _deposer_les_couleurs(registre, skill, pose, couleurs, identifiant, nom, sortie, requete)

    def ecrire() -> Bilan:
        source = validate_file_path(str(pose.get("chemin") or ""))
        if CLE_D_AVANT in pose and not pose.get("contenu"):
            shutil.copyfile(source, sortie)
            marquer_document(sortie, requete.context.get("_ai_provenance"))
            return Bilan(avis=[str(pose["avis"])] if pose.get("avis") else [])
        bilan = retoucher(fmt, source, str(pose.get("contenu") or ""), sortie,
                          titre=requete.title, message=str(pose.get("message") or ""), passages=pose.get("passages") or (), comprise=pose.get(CLE_COMPRISE))
        if isinstance(pose.get("avis"), str):
            bilan.avis.append(pose["avis"].replace("À vérifier avant d'accepter : ", "À vérifier : "))
        marquer_document(sortie, requete.context.get("_ai_provenance"))
        return bilan

    try:
        bilan = await asyncio.to_thread(ecrire)
    except Exception as exc:  # noqa: BLE001 - l'original a pu être déplacé entre la carte et l'accord
        logger.warning("Retouche non écrite (%s), gabarit", type(exc).__name__)
        sortie.unlink(missing_ok=True)
        arguments["_aspect_inchange"] = _refait(nom, Path(str(pose.get("chemin") or "")), str(pose.get("contenu") or ""))
        return None
    resultat = SkillResult(
        file_id=identifiant, file_path=sortie, file_name=sortie.name, file_size=sortie.stat().st_size,
        mime_type=_MIMES.get(suffixe) or skill.get_mime_type(), format=skill.output_format,
        avertissement=recu(nom, bilan, str(pose.get(CLE_D_AVANT) or "")),
    )
    registre._file_cache[identifiant] = resultat
    return SkillExecuteResponse(
        success=True, file_id=identifiant, file_name=sortie.name, file_size=resultat.file_size,
        download_url=f"/api/skills/download/{identifiant}", preview=None, avertissement=resultat.avertissement, retouche=True,
    )


async def _deposer_les_couleurs(
    registre: SkillsRegistry, skill: Any, pose: dict[str, Any], couleurs: dict[str, Any], identifiant: str, nom: str, sortie: Path,
    requete: SkillExecuteRequest,
) -> SkillExecuteResponse:
    """La copie recolorée. Un échec se dit : le fichier de la personne ne se refait pas au gabarit."""
    from app.services.marquage_ia import marquer_document
    from app.services.path_security import validate_file_path
    from app.services.skills.base import SkillExecuteResponse, SkillResult

    demande, fmt = relire(couleurs), str(skill.output_format.value)

    def ecrire() -> str:
        source = validate_file_path(str(pose.get("chemin") or ""))
        rendu, bilan = ecrire_les_couleurs(fmt, source, sortie, demande, partial(retoucher, comprise=pose.get(CLE_COMPRISE)), contenu=str(pose.get("contenu") or "") if couleurs.get("texte") else "",
                                           titre=requete.title, message=str(pose.get("message") or ""))
        marquer_document(sortie, requete.context.get("_ai_provenance"))
        avis = str(pose.get("avis") or "").replace("À vérifier avant d'accepter : ", "À vérifier : ")
        return f"{recu_des_couleurs(nom, demande, rendu, bilan, fmt)} {avis}".strip()

    try:
        dit = await asyncio.to_thread(ecrire)
    except Exception as exc:  # noqa: BLE001 - l'original a pu être déplacé entre la carte et l'accord
        logger.warning("Copie recolorée non écrite (%s)", type(exc).__name__)
        sortie.unlink(missing_ok=True)
        motif = str(exc) if isinstance(exc, NonRetouchable) else "ce fichier n'est plus à sa place ou ne se lit plus"
        return SkillExecuteResponse(success=False, download_url="", error=f"« {nom} » garde ses couleurs : {motif}. Rien n'a été créé")
    resultat = SkillResult(
        file_id=identifiant, file_path=sortie, file_name=sortie.name, file_size=sortie.stat().st_size,
        mime_type=_MIMES.get(sortie.suffix.lower()) or skill.get_mime_type(), format=skill.output_format, avertissement=dit,
    )
    registre._file_cache[identifiant] = resultat
    return SkillExecuteResponse(
        success=True, file_id=identifiant, file_name=sortie.name, file_size=resultat.file_size,
        download_url=f"/api/skills/download/{identifiant}", preview=None, avertissement=dit, retouche=True,
    )


def recu(nom: str, bilan: Bilan, couleurs: str = "") -> str:
    """Ce que la personne lit sous son fichier. `couleurs` : « ses couleurs d'avant », quand c'est la demande."""
    suite = (f"L’original est intact. {AVIS_PRESENTATION}" if Path(nom).suffix.lower() == ".pptx"
             else "Le reste n'a pas bougé et l'original est intact.")
    if couleurs and not bilan.change():
        return " ".join([f"c'est ton fichier « {nom} », avec {couleurs}. {suite}", *bilan.avis])
    if not bilan.change():
        return " ".join([f"c'est une copie de « {nom} », sans aucun changement.", *([bilan.perdus_en_clair()] if bilan.perdus else [])])
    phrase = f"c'est ton fichier « {nom} », avec {couleurs + ' et ' if couleurs else ''}{bilan.en_clair()}. {suite}"
    if bilan.gardes:
        extrait = " ".join(bilan.gardes[0].split())
        phrase += f" Gardé aussi, faute de demande de retrait : « {extrait[:80]}{'…' if len(extrait) > 80 else ''} »"
        phrase += f" et {len(bilan.gardes) - 1} autre(s) passage(s)." if len(bilan.gardes) > 1 else "."
    if bilan.suivis:
        phrase += f" {bilan.suivis_en_clair()}"
    if bilan.ecarts:
        phrase += f" {bilan.ecarts_en_clair()}"
    if bilan.perdus:
        phrase += f" {bilan.perdus_en_clair()}"
    return " ".join([phrase, *bilan.avis])
