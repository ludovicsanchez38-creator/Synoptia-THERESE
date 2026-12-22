"""0.93, Plateau (passe 4) : « un dossier avec deux sous-dossiers » se crée d'un geste.

La phrase donnait un dossier nommé « Chantiers avec deux sous-dossiers Volx et Tilleuls »,
ou partait au modèle, qui proposait une commande à taper.
"""
import pytest
from app.services import dossiers_du_chat as d


@pytest.mark.parametrize(("phrase", "nom", "lieu", "sous"), [
    ("Crée un dossier « Chantiers 2027 » sur mon bureau, avec un sous-dossier Les Tilleuls et un sous-dossier Volx.", "Chantiers 2027", "bureau", ["Les Tilleuls", "Volx"]),
    ("Crée-moi un dossier Chantiers avec deux sous-dossiers Volx et Tilleuls dans mes documents.", "Chantiers", "documents", ["Volx", "Tilleuls"]),
    ("Crée un dossier Compta sur le bureau avec des sous-dossiers devis, factures, relevés", "Compta", "bureau", ["Devis", "Factures", "Relevés"]),
    ("Crée un dossier Clients sur mon bureau avec les sous-dossiers « Martin et Fils » et « Rolland »", "Clients", "bureau", ["Martin et Fils", "Rolland"]),
    ("Tu peux créer un dossier Photos sur mon bureau et dedans un sous-dossier avant ?", "Photos", "bureau", ["Avant"]),
    ("Crée un dossier Chantiers sur mon bureau avec un sous-dossier par client", "Chantiers", "bureau", []),
    ("Crée un dossier Factures 2027 sur mon bureau.", "Factures 2027", "bureau", []),
])
def test_la_phrase_se_lit(phrase, nom, lieu, sous):
    reste, noms = d.separer_les_sous_dossiers(phrase)
    assert noms == sous and d.demande_de_dossier(reste, None) == (lieu, nom)


def test_une_autre_phrase_ne_change_pas():
    phrase = "Range mes sous-dossiers de factures par année"
    assert d.demande_de_dossier(d.separer_les_sous_dossiers(phrase)[0], None) is None
    assert d.separer_les_sous_dossiers("Quel temps fait-il ?") == ("Quel temps fait-il ?", [])
    colle = "un dossier" + " " * 200_000 + "sous"
    assert d.separer_les_sous_dossiers(colle) == (colle, []), "un long collage n'arrête pas le moteur"


@pytest.fixture
def bureau(tmp_path, monkeypatch):
    lieu = (tmp_path / "Bureau").resolve()
    lieu.mkdir()
    monkeypatch.setattr(d, "dossier_du_systeme", lambda _: lieu)
    return lieu


async def test_du_message_au_disque(client, bureau):
    phrase = "Crée un dossier Chantiers sur mon bureau avec deux sous-dossiers Volx et Tilleuls"
    rendu = (await client.post("/api/chat/send", json={"message": phrase, "stream": False})).json()
    carte = rendu["confirmation"] if rendu.get("confirmation") else rendu["confirmations"][0]
    assert carte["arguments"]["sous_dossiers"] == ["Volx", "Tilleuls"]
    fil = rendu["conversation_id"]
    suite = (await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": fil, "dossier_choisi": str(bureau)})).json()
    suivante = suite["confirmation"]
    assert suivante["arguments"]["sous_dossiers"] == ["Volx", "Tilleuls"] and suivante["arguments"]["nom"] == "Chantiers"
    fin = (await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": suivante["confirmation_id"], "approved": True, "conversation_id": fil})).json()
    assert sorted(x.name for x in (bureau / "Chantiers").iterdir()) == ["Tilleuls", "Volx"]
    assert "avec les sous-dossiers « Volx » et « Tilleuls »" in fin["result"]


async def test_un_par_client_demande_les_noms(client, bureau):
    rendu = (await client.post("/api/chat/send", json={
        "message": "Crée un dossier Chantiers sur mon bureau avec un sous-dossier par client", "stream": False})).json()
    texte = rendu.get("response") or rendu.get("content") or str(rendu)
    assert "donne-moi leurs noms" in texte and "Crée un dossier Chantiers avec les sous-dossiers A et B sur le bureau" in texte
