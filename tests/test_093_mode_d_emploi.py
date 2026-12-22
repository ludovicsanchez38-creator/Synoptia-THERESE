"""0.93 : « comment je branche mon agenda Google ? » partait en recherche sur le web, et « où je change mon
logo et mon adresse ? » recevait des menus inventés (« Mon entreprise »)."""
import re
from pathlib import Path

import pytest
from app.services.llm import LLMConfig
from app.services.mode_d_emploi import (
    EMPLACEMENTS,
    note_des_donnees,
    note_du_mode_d_emploi,
    question_sur_l_application,
)
from app.services.providers.base import LLMProvider

INTERFACE = Path(__file__).resolve().parents[1] / "src/frontend/src"


@pytest.mark.parametrize("question", [
    "Comment je branche mon agenda Google ?", "Où est-ce que je change mon logo et mon adresse pour les devis ?",
    "Comment faire pour sauvegarder mes données ?", "Je ne trouve pas mes tâches", "Dans quel menu je mets ma clé Mistral ?",
    "Est-ce que je peux connecter Odoo ?", "où se règle le point du matin ?", "Comment passer en thème sombre ?", "Je ne vois plus mes projets",
])
def test_une_question_sur_l_application_recoit_les_emplacements(question):
    assert "Où se trouve quoi dans THÉRÈSE" in note_du_mode_d_emploi([question])


@pytest.mark.parametrize("demande", [
    "Où en est le chantier Les Cèdres ?", "Comment calculer une remise de 5 % ?", "Réponds à Karim que c'est d'accord", "Quels sont mes projets en cours ?",
    "Combien le fournisseur me réclame et pour quand ?", "Fais un devis pour Mme Delorme", "Où habite Mme Delorme ?", "",
])
def test_une_demande_de_travail_ne_le_recoit_pas(demande):
    assert not question_sur_l_application(demande) and note_du_mode_d_emploi([demande]) == ""


def test_les_libelles_sont_ceux_de_l_interface():
    """Un bouton renommé à l'écran fait rougir cet essai : la réponse enverrait nulle part."""
    sources = " ".join(f.read_text(encoding="utf-8") for f in INTERFACE.rglob("*.ts*") if ".test." not in f.name).replace("'", "’").replace("&apos;", "’")
    libelles = {n for _, ou in EMPLACEMENTS for n in re.findall(r"« ([^»]+) »", ou)}
    assert len(libelles) > 20
    assert sorted(n for n in libelles if n.replace("'", "’") not in sources) == []


@pytest.mark.parametrize("fichier", ["services/llm.py", "services/agents/runtime.py", "routers/voice.py", "services/voice_local.py", "services/voice_parakeet.py"])
def test_les_messages_du_moteur_nomment_les_rubriques_d_aujourd_hui(fichier):
    texte = (Path(__file__).resolve().parents[1] / "src/backend/app" / fichier).read_text(encoding="utf-8")
    assert "Paramètres, Modèles IA" not in texte and "Paramètres > Confidentialité" not in texte


def test_un_ecran_ne_s_invente_pas():
    """« Ouvre Mail et applique le filtre « Avec pièce jointe » » : ce filtre n'existe pas."""
    from app.services.tool_capabilities import capacites_outils

    assert "Ne cite un bouton, un filtre ou un menu de THÉRÈSE que s'il est nommé" in capacites_outils(["read_emails"])


@pytest.mark.parametrize("question", [
    "Mes données restent chez moi ou pas ?", "Où vont mes données ?", "C'est sécurisé ?", "Est-ce que mes infos clients partent sur internet, elles sont stockées où ?",
])
def test_ou_vont_les_donnees_se_dit_avec_le_service_actif(question):
    en_ligne = note_des_donnees([question], LLMConfig(LLMProvider.MISTRAL, "mistral-5-0-flash", api_key="fictive"))
    assert "Mistral" in en_ligne and "service en ligne" in en_ligne
    local = note_des_donnees([question], LLMConfig(LLMProvider.OLLAMA, "mistral:7b"))
    assert "installé sur cet ordinateur" in local
    assert "service en ligne" in note_des_donnees([question], LLMConfig(LLMProvider.OLLAMA, "gros:cloud"))


@pytest.mark.parametrize("demande", ["Mets les données du chantier dans un Excel", "Écris à mes clients que je ferme", "Combien de messages non lus ?"])
def test_une_autre_demande_ne_recoit_pas_cette_note(demande):
    assert note_des_donnees([demande], LLMConfig(LLMProvider.MISTRAL, "m", api_key="fictive")) == ""
