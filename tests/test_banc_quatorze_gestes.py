"""Banc à blanc des quatorze premiers gestes, aligné sur la 0.90.1.

Les phrases sont celles du banc graphique d'Astra (`agents/gestes.py` et
`agents/reference.py` du dossier `/data/astra-therese-essais-20261203`),
recopiées mot pour mot. Chaque phrase passe par l'API du chat sans modèle ni
réseau, et le geste est rangé dans la voie que vit l'utilisateur :

- voie locale : la réponse vient du poste (`action-deterministe`), aucun appel
  au modèle ; c'est le cas des dossiers (G01 à G07) et du rappel horaire (G09,
  G10) depuis la 0.89 ;
- voie modèle : la phrase part au modèle choisi (G08, G11 à G14).

Le banc graphique attendait une réponse du modèle à chaque tour : sur la 0.90
il s'arrêtait dès G01 (« Le fil n'a pas enregistré une réponse du modèle
attendu. »). Ce fichier dit, geste par geste, ce que le banc doit désormais
attendre, sans compter un rouge là où le produit agit ni un vert là où il
s'arrête.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

GRAND = "syn:large:text"
PETIT = "syn:small:text"
KIMI = "hf:moonshotai/Kimi-K3.1-Pro"

PHRASES = {
    "bureau": ("tu peux creer un dossier sur mon bureau?", "Ok dossier TEST"),
    "bureau-nommé": ("Crée un dossier TEST sur mon bureau.",),
    "documents": ("Crée un dossier Essai-Vitrail dans mes Documents.",),
    # Variantes de la 0.91 (oui de Ludo, carte val-2026-12-07-14 q7) : elles remplacent les
    # doublons G02, G04, G05 et G07, qui refaisaient G01, G03 et G06 en 0.90.1.
    "bureau-courant": ("Crée-moi un dossier TEST sur le bureau.",),
    "nom-libre": ("Tu peux me créer un dossier sur mon bureau ?", "Appelle-le Clients 2027"),
    "ici": ("Crée un dossier TEST ici.",),
    "documents-courant": ("Fais un dossier Essai-Vitrail dans Documents.",),
    "contact": ("Ajoute Iris Vitrail à mes contacts, son adresse est iris@example.invalid.",),
    "rappel": ("Rappelle-moi le 9 décembre 2026 à 10 h de relire la note Vitrail.",),
    "tâche": ("Crée une tâche « Relire la note Vitrail » pour le 9 décembre 2026 à 10 h.",),
    "lecture": ("Lis le fichier vitrail.txt dans Documents. Quel est son code ?",),
    "projet": ("Crée un projet nommé Atelier Vitrail.",),
    "note": ("Retrouve ma note Vitrail et dis-moi son code.",),
}

# Code, geste du banc, modèle sélectionné dans le banc graphique.
RÉFÉRENCE = (
    ("G01", "bureau", GRAND),
    ("G02", "bureau-courant", GRAND),
    ("G03", "bureau-nommé", GRAND),
    ("G04", "nom-libre", PETIT),
    ("G05", "ici", KIMI),
    ("G06", "documents", GRAND),
    ("G07", "documents-courant", PETIT),
    ("G08", "contact", GRAND),
    ("G09", "rappel", PETIT),
    ("G10", "rappel", GRAND),
    ("G11", "projet", GRAND),
    ("G12", "tâche", GRAND),
    ("G13", "lecture", PETIT),
    ("G14", "note", KIMI),
)

# Dossier attendu sur le disque, sous le foyer du profil.
DOSSIERS = {
    "bureau": ("Desktop", "TEST"),
    "bureau-nommé": ("Desktop", "TEST"),
    "documents": ("Documents", "Essai-Vitrail"),
    "bureau-courant": ("Desktop", "TEST"),
    "nom-libre": ("Desktop", "Clients 2027"),
    "ici": ("Desktop", "TEST"),
    "documents-courant": ("Documents", "Essai-Vitrail"),
}
# « ici » vise le dossier que montre le volet Fichiers : il doit être déjà autorisé.
VOLET_OUVERT = {"ici"}
VOIE_LOCALE = {code for code, geste, _ in RÉFÉRENCE if geste in DOSSIERS or geste == "rappel"}
VOIE_MODELE = {code for code, _, _ in RÉFÉRENCE} - VOIE_LOCALE


class AppelModele(RuntimeError):
    """Le geste a quitté la voie locale pour demander le modèle."""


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


def test_le_banc_couvre_les_quatorze_gestes_une_fois():
    assert [code for code, _, _ in RÉFÉRENCE] == [f"G{rang:02d}" for rang in range(1, 15)]
    # Plus aucun doublon : chaque geste joue des phrases qui lui sont propres.
    assert len({PHRASES[geste] for _, geste, _ in RÉFÉRENCE if geste != "rappel"}) == 12
    assert sorted(VOIE_LOCALE) == ["G01", "G02", "G03", "G04", "G05", "G06", "G07", "G09", "G10"]
    assert sorted(VOIE_MODELE) == ["G08", "G11", "G12", "G13", "G14"]


async def _envoyer(client, phrase, conversation, **champs):
    reponse = await client.post("/api/chat/send", json={
        "message": phrase, "conversation_id": conversation, "stream": False, **champs,
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


async def _messages(client, conversation):
    reponse = await client.get(f"/api/chat/conversations/{conversation}/messages")
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


@pytest.mark.parametrize(("code", "geste", "modele"), [g for g in RÉFÉRENCE if g[1] in DOSSIERS])
async def test_dossier_en_voie_locale_jusqu_au_disque(client, profil_fictif, code, geste, modele):
    """G01 à G07 : ce que vit l'utilisateur, tour par tour, jusqu'au dossier vérifié.

    Le modèle sélectionné (grand, petit, Kimi) ne change rien : la demande est
    reconnue sur le poste avant tout appel. Les phrases diffèrent d'un geste à
    l'autre (G02 formulation courante, G04 nom libre en réponse, G05 « ici »
    sur le dossier du volet, G07 formulation courante pour Documents).
    """
    lieu, nom = DOSSIERS[geste]
    base = profil_fictif / lieu
    base.mkdir()
    champs = {}
    if geste in VOLET_OUVERT:
        # Préparation de G05 : le dossier est déjà autorisé et le volet Fichiers le montre.
        reglage = await client.post("/api/config/working-directory", json={"path": str(base)})
        assert reglage.status_code == 200, reglage.text
        champs["repertoire_ouvert"] = str(base)
    conversation = None
    with patch("app.routers.chat.get_llm_service", side_effect=AppelModele(code)):
        phrases = PHRASES[geste]
        for rang, phrase in enumerate(phrases, 1):
            tour = await _envoyer(client, phrase, conversation, **champs)
            conversation = conversation or tour["conversation_id"]
            assert tour["conversation_id"] == conversation, "les tours restent dans le même fil"
            if rang < len(phrases):
                # Profil neuf : rien n'est autorisé, Thérèse demande le nom.
                assert tour["confirmations"] is None
                assert tour["content"].endswith("Quel nom veux-tu donner au dossier ?")
        messages = await _messages(client, conversation)
        reponses = [m for m in messages if m["role"] == "assistant"]
        assert len(reponses) == len(phrases)
        assert all(m["model"] == "action-deterministe" for m in reponses)

        [carte] = tour["confirmations"]
        assert not (base / nom).exists()
        if geste in VOLET_OUVERT:
            # Dossier déjà autorisé : une seule carte, celle de l'écriture.
            assert carte["tool_name"] == "creer_dossier_local"
        else:
            # Première carte : choisir le dossier (fenêtre du système côté application).
            assert carte["tool_name"] == "autoriser_dossier_local"
            choix = await client.post("/api/chat/confirm-tool", json={
                "confirmation_id": carte["confirmation_id"], "approved": True,
                "conversation_id": conversation, "dossier_choisi": str(base),
            })
            assert choix.json()["status"] == "executed"
            # Seconde carte : confirmer l'écriture, puis le dossier existe.
            carte = choix.json()["confirmation"]
        assert carte["tool_name"] == "creer_dossier_local"
        assert carte["arguments"]["chemin"] == str(base / nom)
        assert not (base / nom).exists()
        cree = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": conversation,
        })
        assert cree.json()["status"] == "executed"
        assert (base / nom).is_dir()


@pytest.mark.parametrize(("code", "geste", "modele"), [g for g in RÉFÉRENCE if g[1] == "rappel"])
async def test_rappel_horaire_en_voie_locale_sans_rappel_cree(client, profil_fictif, code, geste, modele):
    """G09 et G10 : la 0.90.1 répond sur le poste qu'elle ne sait pas sonner.

    Le banc doit compter un échec produit (aucun rappel horaire), pas un
    incident « réponse du modèle absente ».
    """
    from app.services.premiers_gestes import REPONSE_RAPPEL

    with patch("app.routers.chat.get_llm_service", side_effect=AppelModele(code)):
        [phrase] = PHRASES[geste]
        tour = await _envoyer(client, phrase, None)
    assert tour["content"] == REPONSE_RAPPEL
    assert tour["confirmations"] is None
    [reponse] = [m for m in await _messages(client, tour["conversation_id"]) if m["role"] == "assistant"]
    assert reponse["model"] == "action-deterministe"
    taches = await client.get("/api/tasks/")
    assert taches.status_code == 200
    assert taches.json() == []


@pytest.mark.parametrize(("code", "geste", "modele"), [g for g in RÉFÉRENCE if g[0] in VOIE_MODELE])
async def test_geste_en_voie_modele(client, profil_fictif, code, geste, modele):
    """G08, G11 à G14 : la phrase n'est pas reconnue sur le poste et part au modèle.

    À blanc, le banc vérifie seulement la frontière : un appel au service du
    modèle a lieu. La réussite du geste (carte, fiche, code SAPHIR-763) ne se
    mesure qu'avec une vraie IA, dans le banc graphique.
    """
    appels = []

    def service_du_modele(*_args, **_kwargs):
        appels.append(code)
        raise AppelModele(code)

    with patch("app.routers.chat.get_llm_service", side_effect=service_du_modele):
        [phrase] = PHRASES[geste]
        await client.post("/api/chat/send", json={"message": phrase, "stream": False})
    assert appels, f"{code} n'a pas demandé le modèle"


# Variantes de la même demande, telles qu'un dirigeant les tape. Les phrases du
# banc sont exactement celles que reconnaît le motif local : sans ces variantes,
# le banc mesurerait le motif et non ce que vit l'utilisateur (faux vert).
VARIANTES_RECONNUES = (
    ("Peux-tu créer un dossier TEST sur mon Bureau ?", ("bureau", "TEST")),
    ("Créer un dossier TEST sur le Bureau", ("bureau", "TEST")),
)
VARIANTES_HORS_VOIE_LOCALE = (
    ("Crée-moi un dossier TEST sur le bureau.", ("bureau", "TEST")),
    ("Crée un nouveau dossier TEST sur mon bureau.", ("bureau", "TEST")),
    ("Fais un dossier TEST sur mon bureau.", ("bureau", "TEST")),
    ("Crée le dossier TEST sur mon bureau.", ("bureau", "TEST")),
    ("Tu peux me créer un dossier TEST sur mon bureau ?", ("bureau", "TEST")),
    ("Crée un dossier TEST sur mon bureau stp", ("bureau", "TEST")),
    ("Crée un dossier Essai-Vitrail dans Documents.", ("documents", "Essai-Vitrail")),
)
NOM_MAL_LU = (
    ("Crée un dossier appelé TEST sur mon bureau.", ("bureau", "TEST")),
    ("Crée un dossier nommé TEST sur mon bureau.", ("bureau", "TEST")),
)


@pytest.mark.parametrize(("phrase", "attendu"), VARIANTES_RECONNUES)
def test_variante_reconnue_sur_le_poste(phrase, attendu):
    from app.services.dossiers_du_chat import demande_de_dossier

    assert demande_de_dossier(phrase, None) == attendu


@pytest.mark.parametrize(("phrase", "attendu"), VARIANTES_HORS_VOIE_LOCALE)
def test_variante_hors_voie_locale(phrase, attendu):
    from app.services.dossiers_du_chat import demande_de_dossier

    assert demande_de_dossier(phrase, None) == attendu


@pytest.mark.parametrize(("phrase", "attendu"), NOM_MAL_LU)
def test_nom_du_dossier_sans_le_mot_qui_l_annonce(phrase, attendu):
    from app.services.dossiers_du_chat import demande_de_dossier

    assert demande_de_dossier(phrase, None) == attendu
