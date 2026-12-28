"""V06. Une ressemblance à l'oreille n'est ni un accord ni une identité."""
import json

import pytest
from app.models.entities import Contact
from app.services.memory_tools import contact_deja_present, execute_read_contact
from app.services.tool_confirmations import register_pending

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_devis_du_nouveau_client import _confirmer, _outils

CARNET = {"first_name": "Kévin", "last_name": "Auber", "email": "kevin.auber@mail.test"}
DIT = {"first_name": "Kevin", "last_name": "Ober"}
DEMANDE = "devi pour kevin ober, une semène de tandem 210 euro ttc"
DEVIS = {"document_type": "devis", "lier_au_contact_en_attente": True, "lines": [
    {"description": "Location du tandem", "quantity": 1, "unit_price_ht": 175, "tva_rate": 20},
]}


async def test_la_question_reste_meme_avec_une_seule_fiche(db_session):
    contact = Contact(**CARNET)
    db_session.add(contact)
    await db_session.commit()
    lecture = json.loads(await execute_read_contact({"query": "Kevin Ober"}, db_session, "global"))
    assert lecture["found"] is False and "Voulais-tu dire" in lecture["message"]
    assert lecture["suggestions"] == ["Kévin Auber"]
    reponse = await contact_deja_present(db_session, DIT)
    assert reponse and contact.id not in reponse and contact.email not in reponse
    avis = json.loads(reponse)
    assert not avis["success"] and "contact_id" not in avis and not avis.get("already_existed")
    assert avis["suggestions"] == lecture["suggestions"]
    assert "Voulais-tu dire" in avis["message"] and "Auber" not in avis["message"]


@pytest.mark.parametrize("inverse", [False, True])
async def test_le_devis_attend_la_reponse(client, monkeypatch, inverse):
    contact = (await client.post("/api/memory/contacts", json=CARNET)).json()
    appels = [("create_contact", DIT), ("create_invoice", DEVIS)]
    tours, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        _outils(*(appels[::-1] if inverse else appels)), flux_texte("Voulais-tu dire Kévin Auber ?")])
    assert not cartes, "aucun accord de création à la place du choix de la personne"
    assert len(tours) == 2 and "Voulais-tu dire" in texte
    retours = [m["content"] for m in tours[1]["messages"] if m.get("role") == "tool"]
    assert "Kévin Auber" in str(retours) and "Voulais-tu dire" in str(retours)
    assert "juste après l’accord" not in str(retours) and "rattachée à la fiche" not in str(retours)
    assert (await client.get("/api/invoices/")).json() == []
    seul, = (await client.get("/api/memory/contacts")).json()
    assert seul["id"] == contact["id"]


async def test_une_fiche_arrive_entre_la_carte_et_le_clic(client):
    fil = (await client.post("/api/chat/conversations", json={"title": "Le tandem"})).json()["id"]
    from app.services import devis_du_contact

    fiche = DIT | {"phone": "0639984177", "_provenance_documents": "sans_document", devis_du_contact.CLE: DEVIS}
    carte = register_pending("create_contact", fiche, conversation_id=fil)
    premier = (await client.post("/api/memory/contacts", json=CARNET | {"phone": "0600000001"})).json()
    oui = await _confirmer(client, {"confirmation_id": carte}, fil)
    fiches = (await client.get("/api/memory/contacts")).json()
    assert [(f["id"], f["phone"]) for f in fiches] == [(premier["id"], premier["phone"])]
    assert "même prononciation" in oui["result"] and not oui.get("confirmations")
    assert (await client.get("/api/invoices/")).json() == []


@pytest.mark.parametrize("demande", [
    "fé lui moin 10 pourcen",
    "Le tandem pour Kevin Ober, tu le lui chiffres sur la semaine ?",
    "J’ai dit 210 euros tout compris à Kevin Ober. Prépare le papier.",
    "Mets la location au nom de Kevin Ober, c’est pour son père.",
    "kevin ober a changé de portable cé le 0639984177",
])
async def test_la_creation_ne_tranche_pas_la_question(client, monkeypatch, demande):
    premier = (await client.post("/api/memory/contacts", json=CARNET | {"phone": "0600000001"})).json()
    tours, cartes, _ = await _jouer(client, monkeypatch, demande, [
        _outils(("create_contact", DIT | {"phone": "0639984177"})), flux_texte("Voulais-tu dire Kévin Auber ?")])
    assert not cartes
    retour = [m["content"] for m in tours[1]["messages"] if m.get("role") == "tool"]
    assert retour and "Voulais-tu dire" in str(retour) and "Kévin Auber" in str(retour)
    assert premier["id"] not in str(retour) and premier["email"] not in str(retour)
    assert "ce contact existe déjà" not in str(retour)
    seule, = (await client.get("/api/memory/contacts")).json()
    assert seule["id"] == premier["id"] and seule["phone"] == premier["phone"]


@pytest.mark.parametrize(("prenom", "nom", "ecrit"), [
    ("Philippe", "Faure", "Filipe Fore"),
    ("Élodie", "Baudin", "Elodie Bodin"),
    ("Jean-Pierre", "Hauber", "Jean Pierre Ober"),
])
async def test_le_son_de_chaque_mot_compte(db_session, prenom, nom, ecrit):
    db_session.add(Contact(first_name=prenom, last_name=nom))
    await db_session.commit()
    avis = json.loads(await contact_deja_present(db_session, {"last_name": ecrit}))
    assert avis["suggestions"] == [f"{prenom} {nom}"] and not avis.get("contact_id")
    for autre in ({"first_name": "Zoé", "last_name": nom}, {"last_name": nom}, {"company": ecrit}):
        assert await contact_deja_present(db_session, autre) is None


async def test_les_suggestions_restent_dans_le_dossier(db_session):
    db_session.add(Contact(**CARNET, scope="project", scope_id="dossier-a"))
    await db_session.commit()
    assert await contact_deja_present(db_session, DIT) is None
    assert await contact_deja_present(db_session, DIT, "project", "dossier-b") is None
    avis = json.loads(await contact_deja_present(db_session, DIT, "project", "dossier-a"))
    assert avis["suggestions"] == ["Kévin Auber"]


async def test_les_homophones_ne_fusionnent_pas_et_l_exact_reste_prioritaire(db_session):
    for nom in ("Hauber", "Auber"):
        db_session.add(Contact(first_name="Kévin", last_name=nom))
    await db_session.commit()
    doute = json.loads(await contact_deja_present(db_session, DIT))
    assert set(doute["suggestions"]) == {"Kévin Hauber", "Kévin Auber"} and "contact_id" not in doute
    exacte = Contact(**DIT)
    db_session.add(exacte)
    await db_session.commit()
    trouve = json.loads(await contact_deja_present(db_session, DIT))
    assert trouve["already_existed"] and trouve["contact_id"] == exacte.id


async def test_un_projet_lie_n_annonce_pas_la_mauvaise_fiche(client, monkeypatch):
    await client.post("/api/memory/contacts", json=CARNET)
    projet = {"name": "Le tandem", "lier_au_contact_en_attente": True}
    tours, cartes, _ = await _jouer(client, monkeypatch, "Crée un projet pour Kevin Ober", [
        _outils(("create_project", projet), ("create_contact", DIT)), flux_texte("Voulais-tu dire Kévin Auber ?")])
    assert not cartes and "Voulais-tu dire" in str(tours[1])
    assert "une fois les deux cartes confirmées" not in str(tours[1])


async def test_apres_le_choix_explicite_le_brouillon_garde_le_bon_client(client, monkeypatch):
    premier = (await client.post("/api/memory/contacts", json=CARNET)).json()
    _, cartes, _ = await _jouer(client, monkeypatch, "Oui, Kévin Auber. Fais-lui le devis pour le tandem à 210 euros TTC.", [
        _outils(("create_contact", {"first_name": "Kevin", "last_name": "Auber"}), ("create_invoice", DEVIS)),
        flux_texte("Le devis est à vérifier.")])
    assert set(cartes) == {"create_invoice"}
    carte = cartes["create_invoice"]
    assert "Auber" in carte["confirmation"]["arguments"]["_contact_ecran"]
    assert (await client.get("/api/invoices/")).json() == []
    await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    brouillon, = (await client.get("/api/invoices/")).json()
    assert brouillon["contact_id"] == premier["id"] and brouillon["status"] == "draft"
    assert brouillon["total_ttc"] == pytest.approx(210)


async def test_le_carnet_permet_de_distinguer_deux_personnes(client):
    for personne in (CARNET, DIT | {"email": "autre@exemple.test"}):
        reponse = await client.post("/api/memory/contacts", json=personne)
        assert reponse.status_code in {200, 201}
    fiches = (await client.get("/api/memory/contacts")).json()
    assert len({c["id"] for c in fiches}) == 2 and {c["last_name"] for c in fiches} == {"Ober", "Auber"}


async def test_aucun_rappel_lie_sans_identite(client, monkeypatch):
    await client.post("/api/memory/contacts", json=CARNET)
    tache = {"title": "Rappeler Kevin Ober", "due_date": "2027-01-04", "lier_au_contact_en_attente": True}
    tours, cartes, _ = await _jouer(client, monkeypatch, "Rappelle-moi de joindre Kevin Ober lundi.", [
        _outils(("create_task", tache), ("create_contact", DIT)), flux_texte("Voulais-tu dire Kévin Auber ?")])
    assert not cartes and "Voulais-tu dire" in str(tours[1])
    retours = [m["content"] for m in tours[1]["messages"] if m.get("role") == "tool"]
    assert len(retours) == 2 and "Attends que la personne précise" in str(retours)
    assert "après l’accord sur le contact" not in str(retours)
    assert (await client.get("/api/tasks/")).json() == []
