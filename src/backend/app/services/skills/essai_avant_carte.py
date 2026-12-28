"""Le document se fabrique une première fois avant sa carte (0.94).

Un classeur aux formules fausses, un Word presque vide ou des diapositives en boucle n'étaient refusés qu'au clic : la
personne avait dit oui, et lisait « Planning!D4 donne #VALUE! ». Le même gabarit tourne ici, dans un dossier jetable ; ce
qu'il refuse revient au modèle, qui corrige avant qu'une carte se pose."""

from __future__ import annotations

import inspect
import tempfile
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from app.services.skills.base import SkillParams
from app.services.skills.code_executor import (
    MARQUE_LIVRABLE_FAUX,
    CodeExecutionError,
    extract_python_code,
)
from app.services.skills.markdown_table import sans_balises_de_retour

#: Ce que le gabarit lit de la carte ; la création transmet les mêmes clés.
CLES_TRANSMISES = ("_demande_lue", "_style_demande", "_nb_diapositives", "_une_page", "_affiche")
_REGLES_DES_FORMULES = (
    " Noms anglais (SUM, IF), virgule entre les arguments, l'en-tête du tableau est la ligne 1, une plage d'un autre "
    "onglet porte son nom ('Données'!$B$2:$B$7), une case de calcul lit des nombres : l'unité va dans l'en-tête.")


def contexte_du_document(arguments: dict[str, Any]) -> dict[str, Any]:
    """Les réglages que la carte porte jusqu'au gabarit."""
    return {
        "_ai_provenance": arguments.get("_ai_provenance"),
        "_filtres_colonnes": arguments.get("_filtres_colonnes") is True,
        "_echeance_30_jours": arguments.get("_echeance_30_jours") is True,
        "_dates_facturation": arguments.get("_dates_facturation"),
        "_montants_ht_facturation": arguments.get("_montants_ht_facturation"),
        "_taux_tva_facturation": arguments.get("_taux_tva_facturation"),
        "_formules_facturation": arguments.get("_formules_facturation") is True,
        "_reglement_inconnu": arguments.get("_reglement_inconnu") is True,
        "_graphiques_demandes": arguments.get("_graphiques_demandes") is True,
        **{cle: arguments[cle] for cle in CLES_TRANSMISES if cle in arguments},
    }


def _jouer(travail: Coroutine[Any, Any, Any]) -> None:
    """Le gabarit n'attend rien : sa coroutine va au bout d'un trait. Si un jour elle attend, l'essai s'arrête sans rien conclure."""
    try:
        travail.send(None)
    except StopIteration:
        return
    travail.close()


def refus_du_clic(arguments: dict[str, Any]) -> str | None:
    """Ce qui arrêterait la création après l'accord, dit au modèle. None : le document se fait."""
    from app.services.retouche.geste import CLE_RETOUCHE
    from app.services.skills.registry import get_skills_registry

    fmt = str(arguments.get("format") or "").strip().lower()
    contenu = str(arguments.get("content") or "").strip()
    if fmt not in ("docx", "xlsx", "pptx") or CLE_RETOUCHE in arguments or not contenu or extract_python_code(contenu):
        return None
    registre = get_skills_registry()
    skill = registre.get(f"{fmt}-pro")
    if skill is None or not inspect.iscoroutinefunction(skill.execute):
        return None
    contenu, titre = sans_balises_de_retour(contenu), str(arguments.get("title") or "")
    params = SkillParams(
        title=titre or registre._extract_title_from_content(contenu) or registre._extract_title(contenu[:120]),
        content=contenu, metadata=contexte_du_document(arguments))
    with tempfile.TemporaryDirectory(prefix="therese-essai-", ignore_cleanup_errors=True) as dossier:
        try:
            _jouer(type(skill)(Path(dossier)).execute(params))
        except CodeExecutionError as refus:
            _, marque, detail = str(refus).partition(MARQUE_LIVRABLE_FAUX)
            if marque:
                return f"le classeur serait faux{detail}.{_REGLES_DES_FORMULES}"
            if "aucun tableau" in str(refus):
                return "le classeur n'aurait aucun tableau. Mets les données dans un tableau Markdown, une ligne par élément."
            return ("le document serait presque vide, ou répéterait les mêmes pages. Écris tout son contenu dans content, "
                    "avec un titre (#), sans y poser de question.")
    return None
