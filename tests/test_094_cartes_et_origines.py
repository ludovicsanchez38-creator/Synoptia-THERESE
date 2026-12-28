"""j-factures-026. La carte, sa reprise et le clic après la lecture d'un client importé."""

import json
from contextlib import nullcontext
from datetime import date, timedelta

import app.routers.chat as chat
import pytest
from app.models.entities import (
    CalendarEvent,
    Contact,
    Conversation,
    Invoice,
    Message,
    Programmation,
    Task,
)
from app.services import changements
from app.services import origines_documentaires as od
from app.services.llm import ToolCall
from app.services.provenance_documents import provenance
from app.services.tool_confirmations import cartes_du_fil
from sqlmodel import select

from tests.test_092_accord_de_tache import (  # noqa: F401
    FIL,
    FIN_OUTILS,
    ModeleScenarise,
    _appel,
    _contexte,
    _evenements,
    _files_isolees,
    _outil,
    _texte,
)
from tests.test_093_avoir_par_la_conversation import _avoir
from tests.test_093_ecriture_apres_document import _sans_masque, accord  # noqa: F401
from tests.test_094_corriger_brouillon import brouillon, lire, remise
from tests.test_094_paiements import emettre, paiement
from tests.test_094_pdf_au_mail import boite  # noqa: F401

FICHIER = "participants.csv"
DEVIS = "jeanne lacaze, buffet de crémaillère, 462 € ttc dont tva 10 %. un devis"


async def _demande(genre):
    jour = (date.today() + timedelta(days=7)).isoformat()
    if genre in ("devis", "facture"):
        return (DEVIS if genre == "devis" else "Facture le buffet à Jeanne Lacaze.",
                "create_invoice", {"contact_id": "jeanne", "document_type": genre, "lines": [
                    {"description": "Buffet de crémaillère", "quantity": 1, "unit_price_ht": 420, "tva_rate": 10}]})
    if genre == "avoir":
        return "Fais un avoir de 100 € HT à Zoé.", "create_invoice", _avoir((await emettre()).invoice_number)
    if genre == "correction":
        return "fais-lui cadeau de 10 %", changements.OUTIL, remise(await brouillon())
    if genre == "paiement":
        return "Zoé m’a réglé 120 € aujourd’hui.", changements.OUTIL, paiement(
            await emettre(), montant=120, date=date.today().isoformat())
    if genre == "contact":
        return "Ajoute Alain Paris.", "create_contact", {"first_name": "Alain", "last_name": "Paris"}
    if genre == "tâche":
        return "Note de laver les nappes.", "create_task", {"title": "Laver les nappes"}
    if genre == "rappel":
        return "Pense à me rappeler de réserver.", "programmer", {
            "type": "rappel", "texte": "Réserver la salle", "date": jour, "heure": "09:00"}
    assert genre == "rendez-vous"
    return "Inscris la visite dans une semaine.", "create_calendar_event", {
        "summary": "Visite", "start": jour + "T10:00:00", "end": jour + "T11:00:00"}


async def _jouer(session, phrase, outil, arguments, *, document, courrier, lecture, adresse=None, client_saisi=False):
    accord()
    od.masquer(False)
    session.add(Conversation(id=FIL, title="Réception"))
    await session.commit()
    with nullcontext() if client_saisi else od.ecriture_documentaire("import", [FICHIER]):
        session.add(Contact(id="jeanne", first_name="Jeanne", last_name="Lacaze",
                            address="1 rue du Port" if adresse else None, email=adresse))
        await session.commit()
    session.add(Contact(id="autre", first_name="Alix", last_name="Lenoir"))
    await session.commit()
    # La mémoire peut avoir déjà rendu la fiche au premier tour. Sinon c'est
    # sa lecture par l'outil qui introduit le document dans le contexte.
    if document and not lecture:
        od.noter_lecture("contact", ["jeanne"])
        assert await od.contexte_a_marquer(session)
    contexte = _contexte(contient_documents=document and not lecture)
    contexte.messages[-1].content = phrase
    action = _appel(outil, "ecrire", **arguments)
    etapes = [_texte("Vérifie la carte.")]
    appels = [action.tool_call]
    if lecture:
        nom = "Lacaze" if document or client_saisi else "Lenoir"
        appels = [ToolCall(id="lire", name="read_contact", arguments={"query": nom})]
        etapes.insert(0, [action, FIN_OUTILS])
    noms = ["read_contact", outil] + (["send_email"] if courrier else [])
    modele = ModeleScenarise(etapes)
    flux = [bloc async for bloc in chat._execute_tools_and_continue(
        modele, None, contexte, "", appels, [_outil(nom) for nom in noms], FIL, 5, session=session)]
    evenements = _evenements(flux)
    cartes = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    return cartes, "".join(e.get("content") or "" for e in evenements if e["type"] == "text")


async def _confirmer(client, carte, champs):
    return await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": FIL,
        "champs_valides": champs})


@pytest.mark.parametrize("lecture", [False, True], ids=["direct", "après-lecture"])
@pytest.mark.parametrize("courrier", [False, True], ids=["sans-mail", "avec-mail"])
@pytest.mark.parametrize("document", [False, True], ids=["manuel", "importé"])
@pytest.mark.parametrize("genre", [
    "devis", "facture", "avoir", "correction", "paiement", "contact", "tâche", "rappel", "rendez-vous"])
async def test_carte_jusqu_au_clic(client, db_session, genre, document, courrier, lecture):
    phrase, outil, arguments = await _demande(genre)
    cartes, texte = await _jouer(db_session, phrase, outil, arguments, document=document, courrier=courrier, lecture=lecture)
    assert len(cartes) == 1, texte
    carte, = cartes
    assert carte["tool_name"] == outil
    vue = carte["arguments"]
    reprise, = cartes_du_fil(FIL)
    assert reprise["confirmation_id"] == carte["confirmation_id"]
    champs = vue.get(od.CHAMPS, [])
    assert champs == reprise["arguments"].get(od.CHAMPS, [])
    if document and outil in od.OUTILS:
        assert vue.get(od.DOCUMENTS) == reprise["arguments"].get(od.DOCUMENTS) == [FICHIER]
        assert champs and champs == od.champs_a_valider(vue)
        assert (await _confirmer(client, carte, champs[:-1])).status_code == 422
    else:
        assert not champs
    reponse = await _confirmer(client, reprise, champs)
    assert reponse.status_code == 200 and reponse.json()["status"] == "executed", reponse.text
    db_session.expire_all()
    if genre in ("correction", "paiement"):
        piece = (await db_session.execute(select(Invoice))).scalars().one()
        recu = (await db_session.execute(select(Message).where(Message.conversation_id == FIL))).scalars().one()
        assert provenance(recu) == ("documents" if document else "sans_document")
        if genre == "correction":
            assert piece.total_ttc == 414
            assert json.loads(recu.extra_data)["brouillon_id"] == piece.id
        else:
            assert (await lire(piece.id)).reste_du == 340
        return
    if genre in ("devis", "facture", "avoir"):
        objet = (await db_session.execute(select(Invoice).where(Invoice.status == "draft"))).scalars().one()
        assert (objet.document_type, objet.total_ttc) == (genre, 120 if genre == "avoir" else 462)
    elif genre == "contact":
        objet = (await db_session.execute(select(Contact).where(Contact.last_name == "Paris"))).scalars().one()
    else:
        modele = {"tâche": Task, "rappel": Programmation, "rendez-vous": CalendarEvent}[genre]
        objet = (await db_session.execute(select(modele))).scalars().one()
    origines = await od.documents_par_fiche(db_session, od.TYPES[type(objet)], [objet.id])
    assert origines.get(objet.id, []) == ([FICHIER] if document else [])


async def test_un_texte_exterieur_n_est_pas_recopie_par_une_correction(client, db_session):
    piece = await brouillon()
    cartes, texte = await _jouer(
        db_session, "Change la ligne de pose.", changements.OUTIL,
        {"quoi": "devis", "geste": "modifier", "cible": piece.invoice_number,
         "operations": [{"ligne": "1", "description": "Texte du fichier"}]},
        document=True, courrier=True, lecture=True)
    assert not cartes and chat.REFUS_ECRITURE_APRES_DOCUMENT in texte
    assert (await lire(piece.id)).lines == piece.lines


@pytest.mark.parametrize("phrase", [
    "Chiffre la crémaillère de Jeanne Lacaze à 462 € TTC, TVA de 10 %, et adresse-lui le devis.",
    "Après vérification de sa fiche, un devis pour Jeanne, buffet à 420 € HT plus 10 % de TVA, à lui envoyer.",
    "Tu me prépares le devis à expédier à Lacaze pour le buffet ? J’ai annoncé 462 € dont 42 € de TVA.",
])
async def test_le_mail_ajoute_apres_la_lecture_ne_perime_pas_les_cases(client, db_session, phrase):
    _, outil, arguments = await _demande("devis")
    cartes, texte = await _jouer(db_session, phrase, outil, dict(arguments, preparer_envoi=True),
                                document=True, courrier=True, lecture=True)
    assert len(cartes) == 1, texte
    vue = cartes[0]["arguments"]
    assert vue[od.DOCUMENTS] == [FICHIER]
    assert "a_savoir" in vue[od.CHAMPS] and "mail" in vue["a_savoir"]
    assert (await _confirmer(client, cartes[0], vue[od.CHAMPS])).json()["status"] == "executed"
    devis = (await db_session.execute(select(Invoice))).scalars().one()
    assert (devis.status, devis.total_ttc) == ("draft", 462)


@pytest.mark.parametrize("document", [False, True], ids=["saisi", "importé"])
async def test_nom_sur_le_mail_apres_lecture_du_client(client, db_session, boite, document):  # noqa: F811
    _, outil, arguments = await _demande("devis")
    (carte,), _ = await _jouer(
        db_session, "Envoie à Jeanne Lacaze le devis du buffet à 462 € TTC.", outil, dict(arguments, preparer_envoi=True),
        document=document, courrier=True, lecture=True, adresse="jeanne@exemple.test", client_saisi=not document)
    champs = carte["arguments"].get(od.CHAMPS, [])
    assert bool(champs) == document
    resultat = (await _confirmer(client, carte, champs)).json()
    assert resultat.get("confirmations"), resultat
    mail, = resultat["confirmations"]
    assert mail["arguments"]["body"].endswith("Bien cordialement,\nAda Fictive")
    boite.send_message.assert_not_called()
    reponse = await _confirmer(client, mail, [])
    assert reponse.json()["status"] == "executed", reponse.text
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.body == mail["arguments"]["body"] and envoi.to == ["jeanne@exemple.test"]
