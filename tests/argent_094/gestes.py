"""Gestes courts, partagés par les essais ciblés. Tout passe par les routes et les outils de l'application."""
import json
from datetime import timedelta
from unittest.mock import AsyncMock

from app.models.database import get_session_context
from app.models.entities import Contact
from app.routers import invoices
from app.services import changements, user_profile
from app.services.user_profile import UserProfile
from app.services.workspace_tools import execute_workspace_tool

from tests.argent_094 import horloge
from tests.test_093_changer_depuis_la_conversation import OUTIL, ranger

R = "/api/invoices"
PROFIL = dict(name="Ada Fictive", company="Atelier Fictif", legal_form="EI", address="1 rue des Essais, Manosque", siret="73282932000074", tva_intra="FR44732829320")


def poste(monkeypatch, tmp_path, jour=(2026, 12, 28), heure=10, **profil):
    horloge.installer(monkeypatch)
    horloge.regler(*jour, heure)
    monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(return_value=str(tmp_path)))
    monkeypatch.setattr(user_profile, "_cached_profile", UserProfile(**{**PROFIL, **profil}))


async def client_fictif(prenom="Zoé", nom="Vidal", **champs):
    (fiche,) = await ranger(Contact(**{"first_name": prenom, "last_name": nom, "address": "2 rue des Essais, Manosque", "email": "zoe@exemple.test", **champs}))
    return fiche


def ligne(nom="Pose", quantite=1, prix=1000.0, taux=20.0):
    return {"description": nom, "quantity": quantite, "unit_price_ht": prix, "tva_rate": taux}


async def creer(client, fiche, genre="facture", lignes=None, **champs):
    rep = await client.post(R, json={"contact_id": fiche, "document_type": genre, "lines": lignes or [ligne()], **champs})
    assert rep.status_code == 200, rep.text
    return rep.json()


async def lire(client, piece):
    return (await client.get(f"{R}/{piece['id'] if isinstance(piece, dict) else piece}")).json()


async def emettre(client, piece):
    rep = await client.put(f"{R}/{piece['id']}", json={"status": "sent"})
    assert rep.status_code == 200, rep.text
    return rep.json()


async def payer(client, piece, montant, jour=None):
    vue = await lire(client, piece)
    return await client.patch(f"{R}/{piece['id']}/mark-paid", json={
        "payment_date": (jour or horloge.aujourdhui()).isoformat(), "montant": montant, "reste_attendu": vue["reste_du"]})


async def carte(**arguments):
    async with get_session_context() as session:
        return await changements.preparer(arguments, session, None, "global", None)


async def oui(la_carte):
    async with get_session_context() as session:
        return json.loads(await execute_workspace_tool(OUTIL, la_carte, session))


async def outil(nom, **arguments):
    async with get_session_context() as session:
        return await execute_workspace_tool(nom, arguments, session)


async def pdf(client, piece):
    from pypdf import PdfReader

    rep = await client.get(f"{R}/{piece['id']}/pdf")
    assert rep.status_code == 200, rep.text
    texte = " ".join(page.extract_text() for page in PdfReader(rep.json()["pdf_path"]).pages)
    return " ".join(texte.replace("\u00a0", " ").replace("\u202f", " ").split())


def dans(jours):
    return horloge.aujourdhui() + timedelta(days=jours)

