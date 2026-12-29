"""Vérifier sur le papier d'essai les mentions annoncées avant la carte."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from app.services.skills.additions import TARIF_SANS_UNITE

_AJOUT = re.compile(
    r"""\b(?:j['’](?:ajoute|inscris|écris|indique)|je (?:précise|rajoute|mets|note|mentionne|fais figurer))\s+"""
    r"""(?:(?:la |une )?(?:précision|mention|ligne|phrase|formule|indication)\s*:?\s*)?"""
    r"""(?:[«"“]\s*([^»"”\n]{2,100})[»"”]|((?:de |à )?l['’]heure|par heure)\b)""", re.I)
_HEURE = re.compile(r"(?:\b(?:de |à )?l['’]heure\b|\bpar heure\b|/\s*h(?:eure)?\b|\bhoraire\b)", re.I)
_NOMBRES = ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix")
_COMPTE = re.compile(r"\b(?:aux|à|les)\s+(" + "|".join(_NOMBRES) + r"|\d{1,3})\s+(?:endroits|occurrences|emplacements)\b", re.I)


def _relire(arguments: dict[str, Any], dossier: Path) -> tuple[str, int | None]:
    from app.services.file_parser import extract_text
    from app.services.retouche.geste import CLE_COMPRISE, CLE_RETOUCHE, retoucher
    from app.services.skills.base import SkillParams
    from app.services.skills.docx_generator import DocxSkill
    from app.services.skills.essai_avant_carte import contexte_du_document
    from app.services.skills.pdf_generator import PdfSkill
    from app.services.skills.registry import contenu_du_modele
    from pypdf import PdfReader

    fmt = str(arguments["format"]).strip().lower()
    titre = str(arguments.get("title") or "")
    sortie = dossier / "copie.docx"
    if pose := arguments.get(CLE_RETOUCHE):
        source = Path(pose["chemin"])
        if not pose.get("contenu"):
            return extract_text(source) or "", None
        bilan = retoucher(fmt, source, pose["contenu"], sortie, titre=titre, message=pose["message"],
                          passages=pose["passages"], comprise=pose.get(CLE_COMPRISE))
        # Une ligne modifiée peut contenir plusieurs remplacements. Ne compter que le cas univoque.
        nombres = [re.findall(r"\d+(?:[,.]\d+)?", t) for paire in bilan.modifies for t in paire]
        simple = bilan.nombres_seuls and all(len(n) == 1 for n in nombres) and len(set(n[0] for n in nombres)) == 2
        return extract_text(sortie) or "", len(bilan.modifies) if simple else None
    params = SkillParams(title=titre, content=contenu_du_modele(arguments["content"], fmt), metadata=contexte_du_document(arguments))
    if fmt == "pdf":
        pdf = PdfSkill(dossier)
        donnees = pdf._sur_une_page(params)[0] if params.metadata.get("_une_page") else pdf._construire(params)
        return "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(donnees)).pages), None
    DocxSkill(dossier).composer(params)[0].save(sortie)
    return extract_text(sortie) or "", None


def verifier_precisions(arguments: dict[str, Any], annonce: str) -> str:
    """Ne recomposer que sur une promesse explicite, sans lancer de code proposé par le modèle."""
    cites = [m[1] or m[2] for m in _AJOUT.finditer(annonce)]
    compte = _COMPTE.search(annonce) if arguments.get("_retouche") else None
    if not cites and not compte:
        return ""
    try:
        with TemporaryDirectory(prefix="therese-mention-") as dossier:
            texte, nombre = _relire(arguments, Path(dossier))
    except Exception:  # noqa: BLE001 - une relecture impossible ne bloque pas la carte
        return "Je n’ai pas pu vérifier les précisions annoncées dans le document."
    avis = []
    plat = " ".join(texte.casefold().replace("’", "'").split())
    for cite in dict.fromkeys(cites):
        cherche = " ".join(cite.casefold().replace("’", "'").split())
        if _HEURE.fullmatch(cherche):
            if not _HEURE.search(texte) and TARIF_SANS_UNITE.capitalize() not in avis:
                avis.append(TARIF_SANS_UNITE.capitalize())
        elif not re.search(r"(?<!\w)" + re.escape(cherche) + r"(?!\w)", plat):
            avis.append(f"Je ne retrouve pas la mention annoncée « {cite.strip()} » dans le document.")
    if compte and nombre is not None:
        dit = compte[1].casefold()
        if nombre != (int(dit) if dit.isdigit() else _NOMBRES.index(dit)):
            avis.append(f"La copie change le nombre à {nombre} endroits. La réponse en annonce {dit}.")
    return " ".join(avis[:3])
