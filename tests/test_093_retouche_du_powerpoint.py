"""0.93 (Plateau, passe 1) : une présentation retouchée est celle que le modèle vient d'écrire.

« Enlève la diapo 3 et le fond noir » rendait l'ancienne présentation, avec sur
sa couverture la note que le logiciel écrit pour le modèle. Le reçu du premier
fichier, relu avec son contenu, passait pour un plan montré à la personne.
"""

from __future__ import annotations

import json

import pytest
from app.models.entities import Message
from app.routers.chat import MODELE_RECU_CONFIRME, TRACE_TOUR_DE_CARTE, _contenu_rejoue
from app.services.skills.demande_de_document import nombre_de_diapositives
from app.services.skills.pptx_generator import reprendre_plan_vu

PLAN = (
    "# Réunion d'équipe\nBilan et objectifs\n\n---\n\n"
    "## Bilan de l'année\n- 142 chantiers livrés\n- 318 000 € de chiffre d'affaires\n\n---\n\n"
    "## Deux indicateurs à suivre\n- Panier moyen par chantier\n- Retours pour cent chantiers\n\n---\n\n"
    "## Objectifs de l'année prochaine\n- Chantiers : [à définir]\n- Chiffre d'affaires : [à définir]\n\n---\n\n"
    "## Règles de sécurité\n- Règle 1 : [à préciser]\n- Règle 2 : [à préciser]\n"
)
RETOUCHE = (
    "# Réunion d'équipe\nBilan et objectifs\n\n---\n\n"
    "## Bilan de l'année\n- 142 chantiers livrés\n- 318 000 € de chiffre d'affaires\n\n---\n\n"
    "## Objectifs de l'année prochaine\n- 160 chantiers\n- 350 000 €\n\n---\n\n"
    "## Règles de sécurité\n- Casque obligatoire\n- Harnais en hauteur\n"
)


def _args(contenu: str) -> dict[str, str]:
    return {"format": "pptx", "title": "Réunion d'équipe", "content": contenu}


def _recu(contenu: str) -> str:
    extra = {"skill_files": [{"file_name": "reunion.pptx", "format": "pptx"}], "contenu_de_l_appel": contenu}
    return _contenu_rejoue(Message(
        conversation_id="c", role="assistant", model=MODELE_RECU_CONFIRME,
        content="Document PPTX créé : reunion.pptx (5 diapositives).", extra_data=json.dumps(extra),
    ))


@pytest.mark.parametrize("demande", [
    "Enlève la diapo 3 et mets les objectifs : 160 chantiers, 350 000 €",
    "Mets plutôt un fond blanc et raccourcis les règles",
    "C'est trop long, vas à l'essentiel",
])
def test_une_retouche_apres_le_fichier_garde_la_version_du_modele(demande: str):
    assert reprendre_plan_vu(_args(RETOUCHE), "", [_recu(PLAN), PLAN], demande)["content"] == RETOUCHE


def test_la_trace_du_logiciel_n_entre_jamais_dans_le_fichier():
    """Un plan écrit dans le tour d'une carte refusée porte une trace pour le modèle."""
    maigre = "- Bilan : 142 chantiers livrés\n- Objectifs et règles de sécurité"
    contenu = reprendre_plan_vu(_args(maigre), "", [f"{TRACE_TOUR_DE_CARTE}\n{PLAN}"], "vas-y")["content"]
    assert "Deux indicateurs à suivre" in contenu, "le plan vu reste repris"
    assert "Trace du logiciel" not in contenu


@pytest.mark.parametrize(("demande", "attendu"), [
    ("Supprime la diapo sur les indicateurs et fais le PowerPoint", RETOUCHE),
    ("Fais-le en 4 diapositives", RETOUCHE),
    ("Objectifs : 160 chantiers. Fais le PowerPoint", RETOUCHE),
    ("Vas-y, fais le PowerPoint", PLAN.strip()),
])
def test_un_plan_corrige_en_demandant_le_fichier_n_est_pas_remplace(demande: str, attendu: str):
    assert reprendre_plan_vu(_args(RETOUCHE), "", [PLAN], demande)["content"] == attendu


def test_la_diapositive_des_sources_peut_se_retirer():
    vu = "J'ai trouvé cette page : [Barème 2027](https://www.exemple.test/bareme)."
    assert "## Sources" in reprendre_plan_vu(_args(PLAN), "", [vu], "Fais le PowerPoint")["content"]
    assert "## Sources" not in reprendre_plan_vu(_args(PLAN), "", [vu], "Refais-le et enlève les sources")["content"]


@pytest.mark.parametrize(("retouche", "attendu"), [
    ("Enlève la diapo 3 et le fond noir", None),
    ("Ajoute deux diapos sur les prix", None),
    ("Supprime les diapositives sur les congés", None),
    ("Enlève la diapo 3, je veux 5 diapositives en tout", 5),
    ("Mets un fond blanc", 6),
])
def test_retirer_ou_ajouter_une_diapositive_change_le_compte(retouche: str, attendu: int | None):
    assert nombre_de_diapositives([retouche, "Prépare un PowerPoint de 6 diapos"]) == attendu
