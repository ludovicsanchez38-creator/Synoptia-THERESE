"""Préparation locale depuis la fiche CRM et ses rattachements explicites."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.models import database
from app.models.entities import Activity, Contact, Document, FileMetadata, Project


@pytest.mark.asyncio
async def test_preparation_limitee_a_la_fiche_et_a_ses_dossiers(client):
    contact = Contact(first_name="Camille", last_name="Martin", company="Pompes Exemple",
                      notes="Prévoir un badge.", email="camille@example.test")
    autre = Contact(first_name="Paul", company=contact.company)
    projet = Project(name="Diagnostic station", contact_id=contact.id)
    hors_projet = Project(name="Dossier de Paul", contact_id=autre.id)
    mesures = Project(name="Mesures", scope="project", scope_id=projet.id)
    sous_dossier_autre = Project(name="Travaux de Paul", contact_id=autre.id,
                                scope="project", scope_id=projet.id)
    appel = Activity(contact_id=contact.id, type="call", title="Appel de cadrage",
                     description="Confirmer le diamètre de la bride.",
                     created_at=datetime(2026, 11, 24, 11, tzinfo=UTC))
    echange = Activity(project_id=projet.id, type="email", title="Plan reçu",
                       created_at=datetime(2026, 11, 27, 11, tzinfo=UTC))
    fiche = f"/api/crm/contacts/{contact.id}/preparation-rendez-vous"

    def fichier(nom, portee, cible):
        return FileMetadata(name=nom, path=f"/local/fictif/{nom}", extension=".pdf", size=10,
                            scope=portee, scope_id=cible)

    async with database.AsyncSessionLocal() as session:
        session.add_all([
            contact, autre, projet, hors_projet, mesures, sous_dossier_autre, appel, echange,
            Activity(contact_id=autre.id, type="note", title="Note de Paul"),
            Activity(contact_id=autre.id, project_id=projet.id, type="call", title="Appel de Paul"),
            Activity(contact_id=contact.id, type="note", title="Trace annulée", statut="annulee"),
            Activity(contact_id=contact.id, type="score_change", title="Score"),
            fichier("Courbe de pompe.pdf", "project", projet.id),
            fichier("Débit mesuré.pdf", "project", mesures.id),
            fichier("Accès visiteur.pdf", "contact", contact.id),
            fichier("Offre de Paul.pdf", "project", hors_projet.id),
            fichier("Essais de Paul.pdf", "project", sous_dossier_autre.id),
            fichier("Document général.pdf", "global", None),
            Document(title="Compte rendu de qualification", contact_id=contact.id),
            Document(title="Document de Paul", contact_id=autre.id, project_id=projet.id),
        ])
        await session.commit()

    note = await client.put(f"/api/crm/notes-datees/{uuid4()}", json={
        "fiche_id": contact.id, "date": "2026-11-25", "titre": "Visite initiale",
        "texte": "Vibration observée.", "prochaines_etapes": ["Relever le débit."],
    })
    assert note.status_code == 200
    resultat = await client.get(fiche)
    assert resultat.status_code == 200
    assert resultat.headers["cache-control"] == "no-store"
    preparation = resultat.json()
    assert preparation["contact"] == {
        "personne": "Camille Martin", "entreprise": "Pompes Exemple", "email": "camille@example.test",
        "telephone": None, "adresse": None, "notes": "Prévoir un badge.",
    }
    assert [(ligne["titre"], ligne["date"]) for ligne in preparation["historique"]] == [
        ("Plan reçu", "2026-11-27"), ("Visite initiale", "2026-11-25"), ("Appel de cadrage", "2026-11-24"),
    ]
    assert preparation["historique"][1]["prochaine_etape"] == "Relever le débit."
    assert preparation["historique"][2]["extrait"] == "Confirmer le diamètre de la bride."
    assert {(ligne["titre"], ligne["dossier"]) for ligne in preparation["documents"]} == {
        ("Courbe de pompe.pdf", "Diagnostic station"), ("Débit mesuré.pdf", "Mesures"),
        ("Accès visiteur.pdf", None),
        ("Compte rendu de qualification", None),
    }
    assert "/local/fictif/" not in resultat.text


@pytest.mark.asyncio
async def test_preparation_fiche_entreprise_sans_historique_et_fiche_absente(client):
    contact = Contact(company="Atelier Exemple")
    async with database.AsyncSessionLocal() as session:
        session.add(contact)
        await session.commit()

    resultat = await client.get(f"/api/crm/contacts/{contact.id}/preparation-rendez-vous")
    assert resultat.status_code == 200
    assert resultat.json()["contact"]["personne"] is None
    assert resultat.json()["contact"]["entreprise"] == "Atelier Exemple"
    assert resultat.json()["historique"] == []
    assert resultat.json()["documents"] == []
    absente = await client.get("/api/crm/contacts/absente/preparation-rendez-vous")
    assert absente.status_code == 404
    assert absente.json()["message"] == "Fiche CRM introuvable."


@pytest.mark.asyncio
async def test_preparation_signale_les_listes_courtes_et_accepte_les_anciennes_notes(client):
    contact = Contact(company="Atelier Exemple")
    async with database.AsyncSessionLocal() as session:
        session.add(contact)
        for numero in range(7):
            session.add(Activity(
                contact_id=contact.id, type="note", title=f"Note {numero}",
                description="long " * 120, extra_data="ancien texte",
                created_at=datetime(2026, 11, 10 + numero, 11, tzinfo=UTC),
            ))
            session.add(Document(title=f"Document {numero}", contact_id=contact.id,
                                 updated_at=datetime(2026, 11, 10 + numero, 11, tzinfo=UTC)))
        await session.commit()

    resultat = await client.get(f"/api/crm/contacts/{contact.id}/preparation-rendez-vous")
    assert resultat.status_code == 200
    preparation = resultat.json()
    assert preparation["historique_complet"] is False
    assert preparation["documents_complets"] is False
    assert [ligne["titre"] for ligne in preparation["historique"]] == [f"Note {n}" for n in range(6, 1, -1)]
    assert len(preparation["historique"][0]["extrait"]) == 200
    assert [ligne["titre"] for ligne in preparation["documents"]] == [f"Document {n}" for n in range(6, 1, -1)]
