"""j-factures-027. Une date ou une mention du brouillon, seule ou avec ses lignes."""

from datetime import date
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Invoice
from app.models.schemas import UpdateInvoiceRequest
from app.routers import invoices
from app.services import changements, changements_factures
from app.services.user_profile import UserProfile
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, confirmer, outils, preparer, ranger
from tests.test_094_changements_groupes import cible
from tests.test_094_corriger_brouillon import brouillon, lire, pdf
from tests.test_094_iban import FR
from tests.test_094_mail_apres_brouillon import reprendre
from tests.test_094_pdf_au_mail import accord

DEPART = "2026-12-28"
FIN = "2027-02-20"
BUFFET = {"description": "Buffet", "quantity": 35, "unit_price_ht": 24, "tva_rate": 10}
SERVICE = {"description": "Service", "quantity": 8, "unit_price_ht": 33, "tva_rate": 10}
B11 = "Elle s'en va trois semaines en croisière, la veinarde. Laisse-lui jusqu'au 20 février pour se décider"


@pytest.fixture
def papier(monkeypatch, tmp_path):
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    monkeypatch.setattr(invoices, "get_cached_profile", lambda: UserProfile(
        name="Ada Fictive", legal_form="EI", address="1 rue des Essais", siret="73282932000074"))


@pytest.mark.parametrize("phrase,champ,plus", [
    ("validité : 20 février", "date", {}),
    (B11, "date", {"operations": [{"ligne": "1", "quantity": 35}]}),
    ("ah et mets qu'il est valable jusqu'au vingt février", "due_date", {}),
])
async def test_validite_dans_le_meme_fil(client, monkeypatch, papier, phrase, champ, plus):
    (contact,) = await ranger(Contact(first_name="Clémence", last_name="Barrau", address="2 rue des Essais"))
    creation = {"contact_id": contact, "document_type": "devis", "lines": [BUFFET, SERVICE],
                "due_date": "2027-01-27", "issue_date": DEPART}
    _, cartes, _ = await _jouer(client, monkeypatch, "Un devis pour Clémence Barrau, 35 buffets à 24 € HT et 8 h à 33 € HT, TVA 10 %.", [
        outils(("create_invoice", creation)), flux_texte("Vérifie le devis.")])
    premiere = cartes["create_invoice"]
    fil = premiere["conversation_id"]
    assert (await accord(client, fil, premiere["confirmation"])).json()["status"] == "executed"
    async with get_session_context() as session:
        identifiant = (await session.execute(select(Invoice.id))).scalar_one()
    avant = await lire(identifiant)
    assert "27/01/2027" in await pdf(identifiant)
    reprendre(client, monkeypatch, fil)
    action = {"quoi": "devis", "geste": "modifier", "cible": "ce_brouillon", champ: FIN, **plus}
    appels, cartes, _ = await _jouer(client, monkeypatch, phrase, [
        outils((OUTIL, action)), flux_texte("Vérifie la validité.")])
    assert set(cartes) == {OUTIL}
    schema = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == OUTIL)
    assert {"date", "due_date", "service_date", "purchase_order", "notes"} <= schema["parameters"]["properties"].keys()
    carte = cartes[OUTIL]["confirmation"]
    vue = carte["arguments"]
    assert "27/01/2027" in vue["avant"] and "20/02/2027" in vue["apres"]
    assert "validité" in vue["apres"].lower() and "20/02/2027" in str(appels[-1]["messages"][-1])
    assert (await lire(identifiant)).due_date == avant.due_date
    assert "20/02/2027" in (await accord(client, fil, carte)).json()["result"]
    apres = await lire(identifiant)
    assert (apres.status, apres.total_ttc, apres.lines, apres.invoice_number) == ("draft", 1214.4, avant.lines, avant.invoice_number)
    assert apres.due_date.startswith(FIN)
    assert apres.validite_jours == (date.fromisoformat(FIN) - date.fromisoformat(DEPART)).days
    texte = await pdf(identifiant)
    assert "20/02/2027" in texte and "27/01/2027" not in texte


@pytest.mark.parametrize("quoi", ["facture", "devis"])
async def test_mentions_sans_remplacer_les_lignes(client, papier, quoi):
    piece = await brouillon(quoi, issue_date=DEPART, service_date="2026-12-26", purchase_order="BC-12")
    carte = await preparer(**cible(piece), due_date=FIN, service_date="2026-12-27", purchase_order="BC-15",
                           notes="Entrée par la cour")
    assert all(v in carte["avant"] for v in ("27/01/2027", "26/12/2026", "BC-12", "Livraison sur place"))
    assert all(v in carte["apres"] for v in ("20/02/2027", "27/12/2026", "BC-15", "Entrée par la cour"))
    assert ("Échéance" if quoi == "facture" else "validité") in carte["apres"]
    assert (await confirmer(carte))["success"]
    assert not (await confirmer(carte))["success"]
    apres = await lire(piece.id)
    assert (apres.status, apres.total_ttc, apres.lines) == ("draft", 460, piece.lines)
    assert apres.due_date.startswith(FIN) and apres.service_date.startswith("2026-12-27")
    assert apres.notes == "Entrée par la cour" and apres.purchase_order == "BC-15"
    texte = await pdf(piece.id)
    assert all(v in texte for v in ("20/02/2027", "27/12/2026", "BC-15", "Entrée par la cour"))
    assert not any(v in texte for v in ("27/01/2027", "BC-12", "Livraison sur place"))


@pytest.mark.parametrize("plus,champ", [
    ({"validite": FIN}, "validite"), ({"quantity_extra": 2}, "quantity_extra"),
    ({"date": "2027-02-29"}, "date"), ({"due_date": "2026-12-15"}, "échéance"),
    ({"date": FIN, "due_date": "2027-02-22"}, "due_date"),
    ({"service_date": "2027-02-31"}, "service_date"), ({"notes": None}, "notes"),
    ({"purchase_order": False}, "purchase_order"), ({"notes": FR}, "IBAN"),
    ({"purchase_order": FR}, "IBAN"), ({"notes": " "}, "notes"),
    ({"operations": [{"ligne": "Pose", "quantity": 2, "date": FIN}]}, "date"),
])
async def test_champ_non_traite_nomme_meme_si_la_ligne_ne_change_pas(client, plus, champ):
    piece = await brouillon("facture", issue_date=DEPART)
    with pytest.raises(changements.Refus) as refus:
        await preparer(**cible(piece), **({"operations": [{"ligne": "Pose", "quantity": 2}]} | plus))
    assert champ in str(refus.value) and "déjà le cas" not in str(refus.value)
    assert (await lire(piece.id)).due_date == piece.due_date


@pytest.mark.parametrize("inverse", [False, True])
async def test_ligne_et_date_sur_deux_appels_une_carte(client, monkeypatch, inverse):
    piece = await brouillon("facture", issue_date=DEPART)
    gestes = [cible(piece) | {"date": FIN}, cible(piece) | {"ligne": "Pose", "quantity": 3}]
    if inverse:
        gestes.reverse()
    _, cartes, _ = await _jouer(client, monkeypatch, "Facture de Zoé, passe la pose à trois et échéance le 20 février.", [
        *(outils((OUTIL, g)) for g in gestes), flux_texte("Vérifie la carte.")])
    carte = cartes[OUTIL]["confirmation"]
    assert "570,00" in carte["arguments"]["apres"] and "20/02/2027" in carte["arguments"]["apres"]
    assert (await accord(client, cartes[OUTIL]["conversation_id"], carte)).json()["status"] == "executed"
    apres = await lire(piece.id)
    assert apres.total_ttc == 570 and apres.due_date.startswith(FIN)


async def test_deux_dates_contradictoires_ne_laissent_aucune_carte(client, monkeypatch):
    piece = await brouillon(issue_date=DEPART)
    appels, cartes, _ = await _jouer(client, monkeypatch, "Change la validité du devis.", [
        outils((OUTIL, cible(piece) | {"due_date": FIN})), outils((OUTIL, cible(piece) | {"date": "2027-03-01"})),
        flux_texte("Précise la date.")])
    assert cartes == {} and (await lire(piece.id)).due_date == piece.due_date
    assert "Plus aucune correction" in appels[-1]["messages"][-1]["content"]


async def test_un_champ_inconnu_ne_retire_pas_la_date_deja_preparee(client, monkeypatch):
    piece = await brouillon(issue_date=DEPART)
    _, cartes, _ = await _jouer(client, monkeypatch, "Change la validité du devis.", [
        outils((OUTIL, cible(piece) | {"due_date": FIN})), outils((OUTIL, cible(piece) | {"delai": "un mois"})),
        flux_texte("Précise la date.")])
    apercu = cartes[OUTIL]["confirmation"]["arguments"]
    assert "20/02/2027" in apercu["apres"] and "autre correction" in apercu["a_savoir"]
    assert (await lire(piece.id)).due_date == piece.due_date


async def test_date_perimee_ou_emise(client):
    piece = await brouillon("facture", issue_date=DEPART)
    carte = await preparer(**cible(piece), date=FIN)
    async with get_session_context() as session:
        await invoices.update_invoice(piece.id, UpdateInvoiceRequest(notes="Revu"), session)
    assert not (await confirmer(carte))["success"]
    assert (await lire(piece.id)).due_date == piece.due_date
    async with get_session_context() as session:
        emise = await invoices.update_invoice(piece.id, UpdateInvoiceRequest(status="sent"), session)
    with pytest.raises(changements.Refus, match="avoir"):
        await preparer(**cible(emise), date=FIN)


@pytest.mark.parametrize("champ", ["purchase_order", "notes"])
def test_nouveaux_textes_sous_la_meme_garde_documentaire(champ):
    args = {"geste": "modifier", "quoi": "devis", champ: "Bon spécial"}
    assert changements_factures.texte_venu_d_ailleurs(args, "Corrige le devis")
    assert not changements_factures.texte_venu_d_ailleurs(args, "Écris Bon spécial sur le devis")


@pytest.mark.parametrize("phrase,quoi", [
    ("Sur son devis, je maintiens mon prix jusqu’au 20 février, laisse-lui le temps de réfléchir.", "devis"),
    ("Le client veut une semaine de rab. Notre offre du devis court maintenant jusqu’au 20 février.", "devis"),
    ("Pour cette facture le dernier jour pour payer sera le vingt février. Note-le.", "facture"),
])
async def test_date_seule_annulation_puis_confirmation(client, monkeypatch, papier, phrase, quoi):
    piece = await brouillon(quoi, issue_date=DEPART)
    action = cible(piece) | {"due_date": FIN}
    for oui in (False, True):
        _, cartes, _ = await _jouer(client, monkeypatch, phrase, [
            outils((OUTIL, action)), flux_texte("Vérifie la nouvelle date.")])
        assert set(cartes) == {OUTIL}
        carte = cartes[OUTIL]["confirmation"]
        fil = cartes[OUTIL]["conversation_id"]
        reprise, = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
        assert reprise["arguments"] == carte["arguments"]
        assert "27/01/2027" in carte["arguments"]["avant"] and "20/02/2027" in carte["arguments"]["apres"]
        assert (await lire(piece.id)).due_date == piece.due_date
        assert (await accord(client, fil, carte, oui)).json()["status"] == ("executed" if oui else "cancelled")
        if oui:
            async with get_session_context() as session:
                suite = await changements.preparer(action | {"cible": "ce_brouillon", "due_date": "2027-03-01"}, session, fil)
                assert suite["_cible"]["id"] == piece.id and "20/02/2027" in suite["avant"]
    assert "20/02/2027" in await pdf(piece.id)


async def test_carte_dont_la_date_aurait_change(client):
    piece = await brouillon(issue_date=DEPART)
    carte = await preparer(**cible(piece), date=FIN)
    carte["_valeurs"]["due_date"] = "2027-02-19"
    assert not (await confirmer(carte))["success"]
    assert (await lire(piece.id)).due_date == piece.due_date
    with pytest.raises(changements.Refus, match="validité"):
        await preparer(**cible(piece), date=DEPART)


async def test_le_paiement_et_le_numero_ne_corrigent_pas_un_brouillon(client):
    from tests.test_094_paiements import emettre, paiement

    with pytest.raises(changements.Refus, match="notes"):
        await preparer(quoi="facture", geste="modifier", cible="numerotation", premier_numero=42, notes="Textile")
    facture = await emettre()
    with pytest.raises(changements.Refus, match="due_date"):
        await preparer(**paiement(facture, montant=120, due_date=FIN))
    assert (await lire(facture.id)).status == "sent"
