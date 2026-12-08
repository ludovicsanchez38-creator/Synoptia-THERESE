from pathlib import Path
from unittest.mock import patch

import pytest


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


@pytest.mark.parametrize(("lieu", "phrases", "nom"), [
    ("Desktop", ["tu peux creer un dossier sur mon bureau?", "Ok dossier TEST"], "TEST"),
    # 0.91 (point 17 quinquies) : un nom libre, avec ou sans formule d'appel.
    ("Desktop", ["tu peux creer un dossier sur mon bureau?", "Appelle-le Clients 2027"], "Clients 2027"),
    ("Desktop", ["Crée un dossier sur mon bureau.", "Clients 2027"], "Clients 2027"),
    ("Desktop", ["Crée un dossier TEST sur mon bureau."], "TEST"),
    ("Documents", ["Crée un dossier Essai-Vitrail dans mes Documents."], "Essai-Vitrail"),
])
async def test_geste_dossier_choix_ecriture_puis_disque(client, profil_fictif, monkeypatch, lieu, phrases, nom):
    domicile = profil_fictif
    base = domicile / lieu
    base.mkdir(parents=True)
    conversation = None
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        for index, phrase in enumerate(phrases):
            reponse = await client.post("/api/chat/send", json={
                "message": phrase, "conversation_id": conversation, "stream": False,
            })
            assert reponse.status_code == 200
            tour = reponse.json()
            conversation = tour["conversation_id"]
            if index < len(phrases) - 1:
                assert tour["confirmations"] is None
                assert "Quel nom" in tour["content"]
        assert len(tour["confirmations"]) == 1
        autorisation = tour["confirmations"][0]
        assert autorisation["tool_name"] == "autoriser_dossier_local"
        assert not (base / nom).exists()

        choix = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": autorisation["confirmation_id"], "approved": True,
            "conversation_id": conversation, "dossier_choisi": str(base),
        })
        assert choix.status_code == 200
        assert choix.json()["status"] == "executed"
        assert str(base) in choix.json()["result"]
        carte = choix.json()["confirmation"]
        assert carte["tool_name"] == "creer_dossier_local"
        assert carte["arguments"]["chemin"] == str(base / nom)
        assert not (base / nom).exists()
        cree = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": conversation,
        })
        assert cree.status_code == 200
        assert cree.json()["status"] == "executed"
        assert cree.json()["dossier_cree"] == str(base / nom)
        assert (base / nom).is_dir()
        assert list(base.iterdir()) == [base / nom]

        from app.services import dossiers_du_chat

        ouvertures = []
        monkeypatch.setattr(dossiers_du_chat, "ouvrir_dossier_cree", lambda p, _root: ouvertures.append(p))
        ouverture = await client.post("/api/chat/dossiers/" + cree.json()["message_id"] + "/ouvrir")
        assert ouverture.json() == {"ouvert": True}
        assert ouvertures == [base / nom]

        suivant = await client.post("/api/chat/send", json={
            "message": f"Crée un dossier AUTRE {'sur mon bureau' if lieu == 'Desktop' else 'dans mes Documents'}.",
            "stream": False,
        })
        assert suivant.json()["confirmations"][0]["tool_name"] == "creer_dossier_local"
        assert not (base / "AUTRE").exists()


async def test_nom_deja_pris_permet_de_repondre_dans_le_meme_fil(client, profil_fictif):
    bureau = profil_fictif / "Desktop"
    bureau.mkdir()
    original = bureau / "TEST"
    original.write_text("Fichier d’essai", encoding="utf-8")
    assert (await client.post("/api/config/working-directory", json={"path": str(bureau)})).status_code == 200

    async def envoyer(message, fil=None):
        return await client.post("/api/chat/send", json={
            "message": message, "conversation_id": fil, "stream": False, "locale_seulement": True,
        })

    premier = (await envoyer("Crée un dossier TEST sur mon bureau.")).json()
    fil = premier["conversation_id"]
    accord = premier["confirmations"][0]["confirmation_id"]
    decision = {"confirmation_id": accord, "approved": True, "conversation_id": fil}
    refus = (await client.post("/api/chat/confirm-tool", json=decision)).json()
    assert refus["status"] == "refused"
    assert "porte déjà ce nom" in refus["result"]
    assert (await client.post("/api/chat/confirm-tool", json=decision)).status_code == 404

    reponse = await envoyer("Ok dossier TEST-B", fil)
    assert reponse.status_code == 200
    carte = reponse.json()["confirmations"][0]
    cible = bureau / "TEST-B"
    assert carte["arguments"]["chemin"] == str(cible)
    assert not cible.exists()
    resultat = (await client.post("/api/chat/confirm-tool", json={
        **decision, "confirmation_id": carte["confirmation_id"],
    })).json()
    assert resultat["dossier_cree"] == str(cible)
    assert cible.is_dir()
    assert original.read_text(encoding="utf-8") == "Fichier d’essai"


@pytest.mark.parametrize("choix", ["autre", "domicile", "racine", "interdit-os"])
async def test_choix_refuse_ne_donne_aucune_carte_d_ecriture(client, profil_fictif, monkeypatch, choix):
    from app.services import dossiers_du_chat

    domicile = profil_fictif
    base = domicile / "Desktop"
    base.mkdir(parents=True)
    (domicile / "Documents").mkdir()
    chemin = {
        "autre": domicile / "Documents", "domicile": domicile, "racine": Path(base.anchor),
        "interdit-os": base,
    }[choix]
    if choix == "interdit-os":
        filtre = dossiers_du_chat.os.access
        monkeypatch.setattr(dossiers_du_chat.os, "access", lambda p, flags: p != base and filtre(p, flags))

    premier = (await client.post("/api/chat/send", json={
        "message": "Crée un dossier TEST sur mon bureau.", "stream": False,
    })).json()
    accord = premier["confirmations"][0]
    refus = (await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": accord["confirmation_id"], "approved": True,
        "conversation_id": premier["conversation_id"], "dossier_choisi": str(chemin),
    })).json()
    assert refus["status"] == "refused"
    assert "confirmation" not in refus
    assert (await client.get("/api/config/working-directory")).json()["path"] is None
    assert not (base / "TEST").exists()


@pytest.mark.parametrize("changement", ["cible-liee", "racine-liee", "preference", "annulation"])
async def test_ecriture_garde_exactement_le_fil_et_le_dossier_approuves(
    client, profil_fictif, changement,
):
    domicile = profil_fictif
    base = domicile / "Desktop"
    autre = domicile / "Documents"
    base.mkdir(parents=True)
    autre.mkdir()
    assert (await client.post("/api/config/working-directory", json={"path": str(base)})).status_code == 200
    tour = (await client.post("/api/chat/send", json={
        "message": "Crée un dossier TEST sur mon bureau.", "stream": False,
    })).json()
    carte = tour["confirmations"][0]
    assert carte["tool_name"] == "creer_dossier_local"

    corps = {"confirmation_id": carte["confirmation_id"], "approved": True}
    assert (await client.post("/api/chat/confirm-tool", json={**corps, "conversation_id": "autre-fil"})).status_code == 404
    assert not (base / "TEST").exists()

    if changement in ("cible-liee", "racine-liee"):
        try:
            if changement == "cible-liee":
                (base / "TEST").symlink_to(autre, target_is_directory=True)
            else:
                base.rename(domicile / "Ancien-Bureau")
                base.symlink_to(autre, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            pytest.skip("La création de liens demande un privilège Windows absent.")
    elif changement == "preference":
        assert (await client.post("/api/config/working-directory", json={"path": str(autre)})).status_code == 200

    corps["conversation_id"] = tour["conversation_id"]
    corps["approved"] = changement != "annulation"
    reponse = await client.post("/api/chat/confirm-tool", json=corps)
    assert reponse.status_code == 200
    assert reponse.json()["status"] == ("cancelled" if changement == "annulation" else "refused")
    assert reponse.json().get("dossier_cree") is None
    assert list(autre.iterdir()) == []
    assert not (domicile / "Ancien-Bureau" / "TEST").exists()
    assert (await client.post("/api/chat/confirm-tool", json=corps)).status_code == 404


@pytest.mark.parametrize("nom", ["../Ailleurs", "A/B", r"A\B", "CON", ".caché"])
async def test_nom_de_dossier_refuse_avant_la_carte(client, nom):
    reponse = await client.post("/api/chat/send", json={
        "message": f"Crée un dossier {nom} sur mon bureau.", "stream": False,
    })
    assert reponse.status_code == 200
    assert "sans chemin ni caractère réservé" in reponse.json()["content"]
    assert reponse.json()["confirmations"] is None


# 0.91 (point 17 quinquies, relance 19h40) : « ici » ou « dans ce répertoire »
# en voie locale quand le volet Fichiers montre le dossier déjà autorisé.
async def _autoriser_le_bureau(client, base):
    tour = (await client.post("/api/chat/send", json={
        "message": "Crée un dossier TEST sur mon bureau.", "stream": False,
    })).json()
    autorisation = tour["confirmations"][0]
    choix = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": autorisation["confirmation_id"], "approved": True,
        "conversation_id": tour["conversation_id"], "dossier_choisi": str(base),
    })
    assert choix.json()["status"] == "executed"


@pytest.mark.parametrize("phrase", [
    "Crée un dossier Clients 2027 ici.",
    "peux-tu créer un dossier Clients 2027 dans ce répertoire ?",
    "Crée un dossier Clients 2027 dans ce dossier",
])
async def test_ici_cree_dans_le_dossier_autorise_montre_par_le_volet(client, profil_fictif, phrase):
    base = profil_fictif / "Desktop"
    base.mkdir(parents=True)
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        await _autoriser_le_bureau(client, base)
        tour = (await client.post("/api/chat/send", json={
            "message": phrase, "stream": False, "repertoire_ouvert": str(base),
        })).json()
        carte = tour["confirmations"][0]
        assert carte["tool_name"] == "creer_dossier_local"
        assert carte["arguments"]["chemin"] == str(base / "Clients 2027")
        cree = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "approved": True,
            "conversation_id": tour["conversation_id"],
        })
        assert cree.json()["status"] == "executed"
        assert (base / "Clients 2027").is_dir()


async def test_ici_sans_nom_demande_le_nom_puis_cree(client, profil_fictif):
    base = profil_fictif / "Desktop"
    base.mkdir(parents=True)
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        await _autoriser_le_bureau(client, base)
        tour = (await client.post("/api/chat/send", json={
            "message": "Crée un dossier ici", "stream": False, "repertoire_ouvert": str(base),
        })).json()
        assert tour["confirmations"] is None
        assert "Quel nom" in tour["content"]
        suite = (await client.post("/api/chat/send", json={
            "message": "Appelle-le Clients 2027", "conversation_id": tour["conversation_id"],
            "stream": False, "repertoire_ouvert": str(base),
        })).json()
        assert suite["confirmations"][0]["arguments"]["chemin"] == str(base / "Clients 2027")


@pytest.mark.parametrize("ouvert", [None, "autre", "domicile"])
async def test_ici_hors_du_dossier_autorise(client, profil_fictif, ouvert):
    """Sans volet : le logiciel demande où (0.90.2). Autre dossier : carte « Ouvrir ce dossier
    à THÉRÈSE ? » (oui de Ludo du 07/12, carte val-2026-12-07-14 q4). Dossier
    personnel entier : refus en clair (B-513). Rien n'est créé ni autorisé."""
    from app.models.database import get_session_context
    from app.services import dossiers_du_chat

    base = profil_fictif / "Desktop"
    base.mkdir(parents=True)
    (profil_fictif / "Autre").mkdir()
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        await _autoriser_le_bureau(client, base)
    chemin = {None: None, "autre": str(profil_fictif / "Autre"), "domicile": str(profil_fictif)}[ouvert]
    async with get_session_context() as session:
        prepare = await dossiers_du_chat.preparer_ici(session, "Clients", "fil", chemin)
    if ouvert is None:
        assert prepare == (dossiers_du_chat.DEMANDE_LIEU, None)
    elif ouvert == "autre":
        assert prepare[1]["tool_name"] == "ouvrir_dossier_volet"
        assert prepare[1]["arguments"] == {"chemin": chemin, "nom": "Clients"}
    else:
        assert prepare == (dossiers_du_chat.REFUS_DOSSIER_DE_TRAVAIL, None)
    assert not (profil_fictif / "Autre" / "Clients").exists()
    assert (await client.get("/api/config/working-directory")).json()["path"] == str(base)


# 0.90.2 (persona Hélène, paquet du 08/12, défaut 5) : « Crée un dossier ici »,
# volet fermé, partait au modèle, qui niait savoir créer un dossier. Le
# logiciel demande où ; « Bureau » ou « Documents » reprend le parcours.
@pytest.mark.parametrize("phrase", [
    "Crée un dossier ici", "Crée un dossier Photos ici.", "peux-tu créer un dossier dans ce répertoire ?",
])
async def test_ici_sans_dossier_ouvert_demande_ou_sans_le_modele(client, profil_fictif, phrase):
    from app.services import dossiers_du_chat

    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        tour = (await client.post("/api/chat/send", json={"message": phrase, "stream": False})).json()
    assert tour["content"] == dossiers_du_chat.DEMANDE_LIEU
    assert tour["confirmations"] is None
    assert "Bureau" in tour["content"] and "Documents" in tour["content"]
    assert "volet Fichiers" in tour["content"]
    assert "—" not in tour["content"] and "/" not in tour["content"]


@pytest.mark.parametrize(("premiere", "reponse", "lieu", "libelle"), [
    ("Crée un dossier Photos ici", "Bureau", "Desktop", "Bureau"),
    ("Crée un dossier Photos ici", "sur le bureau.", "Desktop", "Bureau"),
    ("Crée un dossier Photos ici", "dans mes Documents", "Documents", "Documents"),
])
async def test_ici_sans_dossier_ouvert_puis_le_lieu_garde_le_nom(client, profil_fictif, premiere, reponse, lieu, libelle):
    (profil_fictif / lieu).mkdir(parents=True)
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        tour = (await client.post("/api/chat/send", json={"message": premiere, "stream": False})).json()
        suite = (await client.post("/api/chat/send", json={
            "message": reponse, "conversation_id": tour["conversation_id"], "stream": False,
        })).json()
    carte = suite["confirmations"][0]
    assert carte["tool_name"] == "autoriser_dossier_local"
    assert carte["arguments"] == {"libelle": libelle, "nom": "Photos"}
    assert not (profil_fictif / lieu / "Photos").exists()


async def test_ici_sans_dossier_ouvert_sans_nom_puis_le_lieu_demande_le_nom(client, profil_fictif):
    base = profil_fictif / "Desktop"
    base.mkdir(parents=True)
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        tour = (await client.post("/api/chat/send", json={"message": "Crée un dossier ici", "stream": False})).json()
        fil = tour["conversation_id"]
        lieu = (await client.post("/api/chat/send", json={"message": "Bureau", "conversation_id": fil, "stream": False})).json()
        assert lieu["confirmations"] is None
        assert lieu["content"].endswith("Quel nom veux-tu donner au dossier ?")
        nom = (await client.post("/api/chat/send", json={"message": "Photos", "conversation_id": fil, "stream": False})).json()
    assert nom["confirmations"][0]["arguments"] == {"libelle": "Bureau", "nom": "Photos"}


@pytest.mark.parametrize(("texte", "attendu"), [
    ("Bureau", "bureau"), ("documents !", "documents"), ("ok, sur mon bureau", "bureau"),
    ("Le bureau est rangé", None), ("Documents de Martin", None), ("ici", None),
])
def test_lieu_en_reponse(texte, attendu):
    from app.services import dossiers_du_chat

    assert dossiers_du_chat.lieu_en_reponse(texte) == attendu


# 0.90.2 (rejeu b, geste 4) : « Crée un dossier ici, nom « Photos » » partait au
# modèle, qui niait savoir créer un dossier. Les tournures où le nom suit
# « ici », ou « ici » suit le verbe, prennent le même parcours, nom rempli.
_ICI_AVEC_NOM = [
    "Crée un dossier ici, nom « Photos »",
    "Crée un dossier ici, nom \"Photos\"",
    "Crée un dossier ici, nom Photos",
    "Crée un dossier Photos ici",
    "Crée ici un dossier Photos",
    "Crée ici un dossier « Photos ».",
    "Crée un dossier ici qui s'appelle Photos",
    "Crée un dossier ici qui s’appelle « Photos »",
    "Crée un dossier nommé Photos ici",
    "Crée un dossier ici nommé Photos",
    "fais-moi un dossier Photos dans ce dossier",
    "Crée un dossier dans ce dossier, appelé Photos",
]


@pytest.mark.parametrize("phrase", _ICI_AVEC_NOM)
def test_ici_avec_le_nom_est_reconnu(phrase):
    from app.services import dossiers_du_chat

    assert dossiers_du_chat.demande_de_dossier(phrase, None) == ("ici", "Photos")


@pytest.mark.parametrize("phrase", [
    "range ce dossier ici", "ouvre le dossier ici", "Crée un dossier ici et mets-y le devis",
    "Crée un dossier ici pour que je range les photos du chantier Martin",
    "Crée ici un dossier de presse en Word",
])
def test_ici_qui_parle_d_autre_chose_n_est_pas_pris(phrase):
    from app.services import dossiers_du_chat

    assert dossiers_du_chat.demande_de_dossier(phrase, None) is None


@pytest.mark.parametrize("phrase", _ICI_AVEC_NOM)
async def test_ici_avec_le_nom_cree_dans_le_dossier_du_volet(client, profil_fictif, phrase):
    base = profil_fictif / "Desktop"
    base.mkdir(parents=True)
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        await _autoriser_le_bureau(client, base)
        tour = (await client.post("/api/chat/send", json={
            "message": phrase, "stream": False, "repertoire_ouvert": str(base),
        })).json()
        carte = tour["confirmations"][0]
        assert carte["tool_name"] == "creer_dossier_local"
        assert carte["arguments"]["nom"] == "Photos"
        cree = await client.post("/api/chat/confirm-tool", json={
            "confirmation_id": carte["confirmation_id"], "approved": True,
            "conversation_id": tour["conversation_id"],
        })
    assert cree.json()["dossier_cree"] == str(base / "Photos")
    assert (base / "Photos").is_dir()


@pytest.mark.parametrize("phrase", ["Crée un dossier ici, nom « Photos »", "Crée ici un dossier Photos"])
async def test_ici_avec_le_nom_sans_volet_demande_ou_et_garde_le_nom(client, profil_fictif, phrase):
    from app.services import dossiers_du_chat

    (profil_fictif / "Desktop").mkdir(parents=True)
    with patch("app.routers.chat.get_llm_service", side_effect=AssertionError("appel modèle")):
        tour = (await client.post("/api/chat/send", json={"message": phrase, "stream": False})).json()
        assert tour["content"] == dossiers_du_chat.DEMANDE_LIEU
        suite = (await client.post("/api/chat/send", json={
            "message": "Bureau", "conversation_id": tour["conversation_id"], "stream": False,
        })).json()
    assert suite["confirmations"][0]["arguments"] == {"libelle": "Bureau", "nom": "Photos"}
