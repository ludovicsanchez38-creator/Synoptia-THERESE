"""0.91, lot dossier2 (07/12/2026) : défauts relevés par les personas Hélène et Bruno.

1. Une demande de dossier dite avec les mots d'une gérante est reconnue ; une
   phrase qui ne demande pas de créer un dossier ne l'est pas (un faux
   déclenchement coûte plus qu'un raté).
2. Le nom proposé est celui que la personne attend, et il figure sur la carte
   avant toute création.
3. Une nouvelle carte de dossier remplace les anciennes du même fil ; Annuler
   se dit dans le fil.
4. Le réglage du dossier de travail refuse ce que le chat refuse (~/.ssh).
"""
from pathlib import Path
from unittest.mock import patch

import pytest
from app.services.dossiers_du_chat import demande_de_dossier

RECONNUES = [
    ("tu me fais un dossier pour le chantier Martin sur le bureau ?", "bureau", "Chantier Martin"),
    ("Fais-moi un dossier pour le chantier Martin sur le bureau", "bureau", "Chantier Martin"),
    ("Crée-moi un dossier Chantier Martin sur le bureau", "bureau", "Chantier Martin"),
    ("Tu peux me créer un dossier Martin sur mon bureau ?", "bureau", "Martin"),
    ("Peux-tu me faire un dossier au nom de Durand dans Documents ?", "documents", "Durand"),
    ("Pouvez-vous me créer un dossier Factures 2027 dans mes documents ?", "documents", "Factures 2027"),
    ("Vous pouvez me faire un dossier pour la cliente Durand sur le bureau ?", "bureau", "Cliente Durand"),
    ("Créez un dossier appelé Devis 2027 dans Documents, s'il vous plaît", "documents", "Devis 2027"),
    ("Il me faudrait un dossier pour le chantier Blanc sur le bureau", "bureau", "Chantier Blanc"),
    ("Il me faut un nouveau dossier Fournisseurs dans Documents", "documents", "Fournisseurs"),
    ("J'aurais besoin d'un dossier Chantier Martin sur le bureau", "bureau", "Chantier Martin"),
    ("J’ai besoin d’un dossier pour l’atelier sur mon bureau", "bureau", "Atelier"),
    ("Je voudrais un dossier nommé Archives 2026 dans les documents", "documents", "Archives 2026"),
    ("Est-ce que tu peux me créer un dossier Martin sur le bureau ?", "bureau", "Martin"),
    ("Tu pourrais me faire un dossier pour le chantier Martin dans Documents ?", "documents", "Chantier Martin"),
    ("Faites-moi un dossier au nom d'Hélène sur le bureau merci", "bureau", "Hélène"),
    ("Vous me créez un dossier Chantier Roux sur le bureau ?", "bureau", "Chantier Roux"),
    ("Crée un dossier qui s'appelle Photos chantier sur le bureau stp", "bureau", "Photos chantier"),
    ("Fais-moi un dossier Martin ici", "ici", "Martin"),
    ("tu me fais un dossier sur le bureau ?", "bureau", None),
    ("Crée un dossier Desjardins sur le bureau", "bureau", "Desjardins"),
    # Déjà reconnues avant ce lot : elles le restent (Camille, Bruno).
    ("Crée-moi un dossier Notes de frais 2026 sur le bureau", "bureau", "Notes de frais 2026"),
    ("Crée un dossier appelé TEST sur mon bureau.", "bureau", "TEST"),
    ("Tu peux me créer un dossier dans Documents ?", "documents", None),
    # 0.91, proposition du lot cartes, décision de Syn du 07/12 (à confirmer par
    # Ludo à la release) : le piège 22 change de camp, la carte demande avant de créer.
    ("Prépare un dossier Martin sur le bureau", "bureau", "Martin"),
    ("Prépare un dossier pour l'escalier Moreau sur le bureau", "bureau", "Escalier Moreau"),
]

REFUSEES = [
    "range ce dossier client",
    "où en est le dossier Martin ?",
    "prépare-moi le dossier de candidature en Word",
    "Fais-moi un dossier de candidature en Word dans Documents",
    "Fais-moi un dossier sur la rénovation énergétique",
    "Crée un dossier de presse sur la rénovation dans Documents",
    "Fais le dossier Martin sur le bureau",
    "Il me faudrait le dossier Martin sur le bureau",
    "Tu as fait un dossier sur le bureau ?",
    "Tu m'as créé un dossier sur le bureau ?",
    "Fais-moi un résumé du dossier Martin sur le bureau",
    "Crée un dossier TEST",
    "Crée un dossier client pour Martin dans Twenty",
    "Fais un dossier sur le bureau de Martin",
    "Envoie le dossier Martin sur le bureau",
    "Mets le dossier Martin sur le bureau",
    "Crée un dossier sur mon bureau et mets-y les factures",
    "Fais-moi un dossier PDF du chantier Martin sur le bureau",
    "Peux-tu me dire ce qu'il y a dans le dossier sur mon bureau ?",
    "Je veux savoir s'il y a un dossier sur le bureau",
    "Tu me fais un point sur le dossier Martin ?",
]


@pytest.mark.parametrize(("phrase", "lieu", "nom"), RECONNUES)
def test_demande_dite_avec_les_mots_d_une_gerante(phrase, lieu, nom):
    assert demande_de_dossier(phrase, None) == (lieu, nom)


@pytest.mark.parametrize("phrase", REFUSEES)
def test_phrase_qui_ne_demande_pas_de_dossier(phrase):
    assert demande_de_dossier(phrase, None) is None


@pytest.fixture
def profil_fictif(tmp_path, monkeypatch):
    from app.services import dossiers_du_chat

    domicile = tmp_path / "profil"
    domicile.mkdir()
    monkeypatch.setattr(Path, "home", lambda: domicile)
    monkeypatch.setattr(
        dossiers_du_chat, "dossier_du_systeme",
        lambda lieu: domicile / dossiers_du_chat.LIEUX[lieu][1],
    )
    return domicile


async def _envoyer(client, message, fil=None):
    reponse = await client.post("/api/chat/send", json={
        "message": message, "conversation_id": fil, "stream": False, "locale_seulement": True,
    })
    assert reponse.status_code == 200
    return reponse.json()


async def test_phrase_d_helene_sans_modele_et_nom_sur_la_carte_avant_creation(client, profil_fictif):
    bureau = profil_fictif / "Desktop"
    bureau.mkdir()
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        tour = await _envoyer(client, "tu me fais un dossier pour le chantier Martin sur le bureau ?")
        carte = tour["confirmations"][0]
        assert carte["tool_name"] == "autoriser_dossier_local"
        assert carte["arguments"] == {"libelle": "Bureau", "nom": "Chantier Martin"}
        assert list(bureau.iterdir()) == []

        choix = (await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "approved": True,
            "conversation_id": tour["conversation_id"], "dossier_choisi": str(bureau),
        })).json()
        creation = choix["confirmation"]
        assert creation["arguments"] == {"chemin": str(bureau / "Chantier Martin"), "nom": "Chantier Martin"}
        assert list(bureau.iterdir()) == []

        cree = (await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": creation["confirmation_id"], "approved": True,
            "conversation_id": tour["conversation_id"],
        })).json()
        assert cree["dossier_cree"] == str(bureau / "Chantier Martin")
        assert [p.name for p in bureau.iterdir()] == ["Chantier Martin"]


async def test_nouvelle_carte_de_dossier_remplace_l_ancienne_du_meme_fil(client, profil_fictif):
    bureau = profil_fictif / "Desktop"
    bureau.mkdir()
    premier = await _envoyer(client, "Crée un dossier Chantier Blanc sur le bureau")
    fil = premier["conversation_id"]
    ancienne = premier["confirmations"][0]["confirmation_id"]
    second = await _envoyer(client, "Crée un dossier Chantier Martin dans Documents", fil)
    nouvelle = second["confirmations"][0]

    perimee = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": ancienne, "approved": True, "conversation_id": fil, "dossier_choisi": str(bureau),
    })
    # 0.90.2 : la carte remplacée est refusée en disant pourquoi (409), plus
    # comme une action « introuvable » (404) ; rien n'est créé, comme avant.
    assert perimee.status_code == 409
    assert list(bureau.iterdir()) == []
    assert nouvelle["arguments"]["nom"] == "Chantier Martin"

    # Une carte d'un autre fil n'est pas touchée.
    autre = await _envoyer(client, "Crée un dossier Chantier Roux sur le bureau")
    await _envoyer(client, "Crée un dossier Chantier Vert sur le bureau", fil)
    garde = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": autre["confirmations"][0]["confirmation_id"], "approved": False,
        "conversation_id": autre["conversation_id"],
    })
    assert garde.status_code == 200


async def test_annuler_la_creation_se_dit_et_dit_comment_changer_le_nom(client, profil_fictif):
    bureau = profil_fictif / "Desktop"
    bureau.mkdir()
    assert (await client.post("/api/config/working-directory", json={"path": str(bureau)})).status_code == 200
    tour = await _envoyer(client, "Fais-moi un dossier pour le chantier Martin sur le bureau")
    carte = tour["confirmations"][0]
    assert carte["tool_name"] == "creer_dossier_local"
    assert carte["arguments"]["nom"] == "Chantier Martin"
    non = (await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": False,
        "conversation_id": tour["conversation_id"],
    })).json()
    assert non["status"] == "cancelled"
    assert non["result"].startswith("Rien n’a été créé.")
    assert "« Crée un dossier Chantier Martin sur le bureau »" in non["result"]
    assert list(bureau.iterdir()) == []


@pytest.mark.parametrize("cache", [".ssh", ".aws", ".gnupg", ".therese"])
async def test_reglage_refuse_les_dossiers_que_le_chat_refuse(client, profil_fictif, cache):
    sensible = profil_fictif / cache
    sensible.mkdir()
    reponse = await client.post("/api/config/working-directory", json={"path": str(sensible)})
    assert reponse.status_code == 400
    sous_dossier = sensible / "cles"
    sous_dossier.mkdir()
    assert (await client.post("/api/config/working-directory", json={"path": str(sous_dossier)})).status_code == 400
    # Un dossier ordinaire du profil reste accepté.
    chantier = profil_fictif / "Chantiers"
    chantier.mkdir()
    assert (await client.post("/api/config/working-directory", json={"path": str(chantier)})).status_code == 200
