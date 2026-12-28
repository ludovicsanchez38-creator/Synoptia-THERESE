"""Une note datée appartient à une fiche et à la transaction de l'appelant."""

import json
from datetime import UTC, datetime

import pytest
from app.models.entities import Activity, Contact, Task
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlmodel import select

NOTE = {
    "date": "2026-11-26",
    "titre": "Visite de l’atelier",
    "texte": "Le client demande un essai à pression réduite.",
    "prochaines_etapes": ["Proposer un créneau d’essai."],
}


@pytest.mark.asyncio
@pytest.mark.parametrize("cible_entreprise", [False, True])
async def test_note_datee_sur_la_fiche_choisie(client, db_session, cible_entreprise):
    from app.services.notes_crm import NoteDatee, enregistrer_note_datee

    entreprise = await client.post("/api/memory/contacts", json={"company": "Pompes Exemple"})
    personne = await client.post(
        "/api/memory/contacts", json={"first_name": "Camille", "company": "Pompes Exemple"}
    )
    assert entreprise.status_code == personne.status_code == 200
    fiche, autre = (entreprise, personne) if cible_entreprise else (personne, entreprise)
    fiche_id, autre_id = fiche.json()["id"], autre.json()["id"]
    contact = await db_session.get(Contact, fiche_id)
    contact.last_interaction = datetime(2026, 11, 28, 16, tzinfo=UTC)
    contact.next_follow_up = datetime(2026, 12, 3, 9, tzinfo=UTC)
    await db_session.commit()

    await db_session.execute(text("BEGIN IMMEDIATE"))
    note = await enregistrer_note_datee(db_session, NoteDatee(fiche_id=fiche_id, **NOTE))
    await db_session.commit()
    note_id = note.id

    resultat = await client.get("/api/crm/activities", params={"contact_id": fiche_id, "type": "note"})
    assert resultat.status_code == 200
    [activite] = resultat.json()
    assert activite["id"] == note_id
    assert activite["description"] == NOTE["texte"]
    assert activite["created_at"] == note.created_at.replace(tzinfo=UTC).isoformat()
    assert json.loads(activite["extra_data"])["note_datee"]["date_metier"] == NOTE["date"]
    fiche_lue = (await client.get(f"/api/memory/contacts/{fiche_id}/fiche")).json()
    [trace] = [trace for trace in fiche_lue["traces"] if trace["titre"] == NOTE["titre"]]
    assert trace["date_metier"] == NOTE["date"]
    assert trace["date"] != NOTE["date"]
    assert trace["prochaines_etapes"] == NOTE["prochaines_etapes"]
    assert (await client.get("/api/crm/activities", params={"contact_id": autre_id, "type": "note"})).json() == []
    assert (await db_session.execute(select(Task))).scalars().all() == []

    await db_session.refresh(contact)
    assert contact.last_interaction.replace(tzinfo=UTC) == datetime(2026, 11, 28, 16, tzinfo=UTC)
    assert contact.next_follow_up.replace(tzinfo=UTC) == datetime(2026, 12, 3, 9, tzinfo=UTC)

    correction = await client.post(
        f"/api/crm/activities/{note_id}/correction", json={"description": "Essai à 4 bar."}
    )
    assert correction.status_code == 200
    fiche_corrigee = (await client.get(f"/api/memory/contacts/{fiche_id}/fiche")).json()
    [trace_corrigee] = [trace for trace in fiche_corrigee["traces"] if trace["titre"] == "Correction de trace"]
    assert trace_corrigee["statut"] == "en_vigueur"
    assert trace_corrigee["texte"] == "Essai à 4 bar."
    assert trace_corrigee["date_metier"] == NOTE["date"]
    assert trace_corrigee["prochaines_etapes"] == NOTE["prochaines_etapes"]


@pytest.mark.asyncio
async def test_note_annulee_avec_la_transaction_appelante(db_session):
    from app.services.notes_crm import NoteDatee, enregistrer_note_datee

    contact = Contact(first_name="Camille")
    db_session.add(contact)
    await db_session.commit()

    await db_session.execute(text("BEGIN IMMEDIATE"))
    note = await enregistrer_note_datee(db_session, NoteDatee(fiche_id=contact.id, **NOTE))
    assert note.id
    assert (await db_session.execute(select(Activity))).scalars().one().id == note.id
    await db_session.rollback()
    assert (await db_session.execute(select(Activity))).scalars().all() == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fiche_id", "champs", "statut"),
    [
        ("Pompes Exemple", {}, 404),
        ("fiche-existante", {"prochaines_etapes": ["Il souffre de diabète"]}, 422),
    ],
)
async def test_refus_sans_trace(db_session, caplog, fiche_id, champs, statut):
    from app.services.notes_crm import NoteDatee, enregistrer_note_datee

    db_session.add(Contact(id="fiche-existante", company="Pompes Exemple"))
    await db_session.commit()

    await db_session.execute(text("BEGIN IMMEDIATE"))
    with pytest.raises(HTTPException) as refus:
        await enregistrer_note_datee(db_session, NoteDatee(fiche_id=fiche_id, **(NOTE | champs)))
    assert refus.value.status_code == statut
    # 0.94 : le refus nomme le mot à la personne qui vient de l'écrire. Ni la base ni le journal ne le gardent.
    assert ("diabète" in refus.value.detail) == (statut == 422)
    assert "diabète" not in caplog.text
    assert (await db_session.execute(select(Activity))).scalars().all() == []


@pytest.mark.parametrize(
    "champs",
    [
        {"fiche_id": " "},
        {"date": "2026-02-29"},
        {"date": "2026-11-26T00:00:00Z"},
        {"date": 1795651200},
        {"titre": " "},
        {"titre": "a" * 161},
        {"texte": "a" * 1201},
        {"texte": "Brut\x00"},
        {"prochaines_etapes": [" "]},
        {"prochaines_etapes": ["a" * 301]},
        {"prochaines_etapes": ["Appeler"] * 11},
    ],
)
def test_note_invalide(champs):
    from app.services.notes_crm import NoteDatee

    with pytest.raises(ValidationError):
        NoteDatee(**({"fiche_id": "fiche-existante", **NOTE} | champs))
