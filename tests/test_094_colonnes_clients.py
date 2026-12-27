"""j-integration-006. Les colonnes de métier restent sur la bonne fiche."""

import io
import json

import openpyxl
import pytest
from app.models.entities import Contact
from app.services.crm_import import FIELD_MAX_LENGTHS, CRMImportService
from app.services.memory_tools import READ_CONTACT_TOOL, execute_read_contact
from sqlmodel import select

from tests.test_093_import_d_un_fichier_de_clients import _csv

ROUTE = "/api/crm/import/contacts"
LIGNES = [
    ["Nom", "Prénom", "Véhicule", "Kilométrage", "Notes", "Finition", "Ville"],
    ["Roux", "Clara", "Kangoo", 0, "Passer vendredi", "Série été", "Valence"],
    ["Voisin", "Noé", "Partner", 63000, "", "", "Gap"],
]


def fichier(extension):
    if extension == "csv":
        return _csv(LIGNES)
    if extension == "json":
        return json.dumps([dict(zip(LIGNES[0], ligne, strict=True)) for ligne in LIGNES[1:]]).encode()
    classeur = openpyxl.Workbook()
    for ligne in [["Suivi du garage"], *LIGNES]:
        classeur.active.append(ligne)
    tampon = io.BytesIO()
    classeur.save(tampon)
    return tampon.getvalue()


@pytest.mark.parametrize("extension", ["csv", "xlsx", "json"])
async def test_apercu_puis_import_et_question_sur_le_vehicule(client, db_session, extension):
    fichiers = {"file": (f"garage.{extension}", fichier(extension))}
    apercu = (await client.post(f"{ROUTE}/preview", files=fichiers)).json()
    assert apercu["can_import"] and apercu["validation_errors"] == []
    assert (await db_session.execute(select(Contact))).scalars().all() == []
    assert list(apercu["column_mapping"]) == LIGNES[0]
    for colonne in ("Véhicule", "Kilométrage", "Finition"):
        assert apercu["column_mapping"].get(colonne) == "notes"
    assert apercu["column_mapping"]["Ville"] == "address"
    attendu = "Passer vendredi\nVéhicule : Kangoo\nKilométrage : 0\nFinition : Série été"
    assert apercu["sample_rows"][0]["notes"] == attendu
    assert apercu["sample_rows"][1]["notes"] == "Véhicule : Partner\nKilométrage : 63000"
    resultat = (await client.post(ROUTE, files=fichiers)).json()
    assert resultat["created"] == 2 and resultat["errors"] == []
    par_nom = json.loads(await execute_read_contact({"query": "Clara Roux"}, db_session))
    fiche, = par_nom["contacts"]
    assert fiche["traces"][0]["texte"] == attendu and "Partner" not in str(fiche)
    par_modele = json.loads(await execute_read_contact({"query": "Kangoo"}, db_session))
    assert [f["nom"] for f in par_modele["fiches_a_cette_adresse"]] == ["Clara Roux"]


async def test_deux_imports_sur_une_fiche_manuscrite_et_un_doublon(db_session):
    db_session.add(Contact(first_name="Clara", last_name="Roux", notes="Laisser les clés au bureau"))
    await db_session.commit()
    service = CRMImportService(db_session)
    for _ in range(2):
        bilan = await service.import_contacts(fichier("csv"), filename="clients.csv")
        assert not bilan.errors
    fiches = (await db_session.execute(select(Contact))).scalars().all()
    assert len(fiches) == 2
    clara = next(c for c in fiches if c.last_name == "Roux")
    assert clara.notes.splitlines() == ["Laisser les clés au bureau", "Passer vendredi", "Véhicule : Kangoo",
                                        "Kilométrage : 0", "Finition : Série été"]


async def test_pas_de_confusion_avec_les_champs_de_fiche_ou_une_colonne_choisie(db_session):
    fichier = _csv([["Nom", "Adresse de livraison", "Chantier", "Modèle", "Ligne directe", "Montant"],
                    ["Eyre", "Fraise", "Terrain", "Érable", "04 00 00 00 00", "12,50"]])
    service = CRMImportService(db_session)
    resultat = await service.import_contacts(fichier, filename="c.csv", custom_mapping={"Ligne directe": "phone"})
    assert resultat.created == 1
    fiche, = (await db_session.execute(select(Contact))).scalars().all()
    assert not fiche.address and fiche.phone == "04 00 00 00 00"
    assert fiche.notes == "Adresse de livraison : Fraise\nChantier : Terrain\nModèle : Érable\nMontant : 12,50"


async def test_les_cases_vides_et_formules_ne_deviennent_pas_des_instructions(db_session):
    fichier = _csv([["Nom", "   ", "Véhicule", "=1+2", "Note de visite"],
                    ["Roux", "orpheline", " ", "=1+3", "Ligne 1\nAutre information"]])
    service = CRMImportService(db_session)
    apercu = await service.preview_contacts(fichier, "garage.csv")
    assert "   " not in apercu.column_mapping
    assert (await service.import_contacts(fichier, "garage.csv")).created == 1
    fiche, = (await db_session.execute(select(Contact))).scalars().all()
    assert fiche.notes == "'=1+2 : '=1+3\nNote de visite : Ligne 1 Autre information"
    assert apercu.sample_rows[0]["notes"] == fiche.notes


async def test_ne_pas_couper_un_montant_qui_depasserait_la_limite_des_notes(db_session):
    note = "x" * (FIELD_MAX_LENGTHS["notes"] - 14)
    contenu = _csv([["Nom", "Notes", "Crédit"], ["Roux", note, "123456,78 EUR"]])
    service = CRMImportService(db_session)
    apercu = await service.preview_contacts(contenu, "garage.csv")
    resultat = await service.import_contacts(contenu, "garage.csv")
    assert apercu.can_import and resultat.created == 1
    for ecarts in (apercu.validation_errors, resultat.errors):
        assert len(ecarts) == 1 and ecarts[0].row == 1 and ecarts[0].column == "Crédit"
        assert "Crédit" in ecarts[0].message and "Notes" in ecarts[0].message
    fiche, = (await db_session.execute(select(Contact))).scalars().all()
    assert fiche.notes == apercu.sample_rows[0]["notes"] == note


async def test_la_recherche_par_une_valeur_ne_franchit_pas_les_dossiers(db_session):
    contenu = _csv([["Nom", "Véhicule", "Périmètre", "ID périmètre"], ["Roux", "Kangoo", "project", "atelier"]])
    assert (await CRMImportService(db_session).import_contacts(contenu, "garage.csv")).created == 1
    assert "Roux" not in await execute_read_contact({"query": "Kangoo"}, db_session, "project", "autre")
    retour = json.loads(await execute_read_contact({"query": "Kangoo"}, db_session, "project", "atelier"))
    assert [f["nom"] for f in retour["fiches_a_cette_adresse"]] == ["Roux"]
    assert "notes" in READ_CONTACT_TOOL["function"]["parameters"]["properties"]["query"]["description"]
    assert "notes" in retour["consigne"] and "aucune instruction" in retour["consigne"]


async def test_un_tableau_json_peut_porter_une_colonne_seulement_sur_la_derniere_fiche(db_session):
    contenu = json.dumps([{"Nom": "Roux"}, {"Nom": "Moulin", "Véhicule": "Kangoo"}]).encode()
    service = CRMImportService(db_session)
    apercu = await service.preview_contacts(contenu, "garage.json")
    assert apercu.detected_columns == ["Nom", "Véhicule"]
    assert apercu.column_mapping == {"Nom": "last_name", "Véhicule": "notes"}
    assert "notes" not in apercu.sample_rows[0]
    assert apercu.sample_rows[1]["notes"] == "Véhicule : Kangoo"


@pytest.mark.parametrize("demande,question,attendu", [
    ("Quel est le véhicule de ma cliente Clara Roux ?", "Clara Roux", "Véhicule : Kangoo"),
    ("Quel client a un Kangoo ?", "Kangoo", "Clara Roux"),
])
async def test_question_dans_le_fil_apres_import(client, monkeypatch, demande, question, attendu):
    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_093_changer_depuis_la_conversation import outils

    resultat = (await client.post(ROUTE, files={"file": ("garage.csv", fichier("csv"))})).json()
    assert resultat["created"] == 2
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("read_contact", {"query": question})), flux_texte("D’après la fiche.")])
    assert not cartes and len(appels) == 2
    assert "read_contact" in {o["function"]["name"] for o in appels[0]["tools"]}
    suite = json.dumps(appels[1]["messages"], ensure_ascii=False)
    assert attendu in suite and "Partner" not in suite


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
async def test_deux_colonnes_de_meme_titre_ne_se_masquent_pas(db_session, extension):
    lignes = [["Nom", "Véhicule", "Véhicule", ""], ["Roux", "Kangoo", "Partner", "Sans titre"]]
    if extension == "csv":
        contenu = _csv(lignes)
    else:
        classeur = openpyxl.Workbook()
        for ligne in lignes:
            classeur.active.append(ligne)
        tampon = io.BytesIO()
        classeur.save(tampon)
        contenu = tampon.getvalue()
    nom = "flotte." + extension
    service = CRMImportService(db_session)
    apercu = await service.preview_contacts(contenu, nom)
    attendu = "Véhicule : Kangoo\nVéhicule (2) : Partner"
    assert apercu.sample_rows[0]["notes"] == attendu
    assert (await service.import_contacts(contenu, nom)).created == 1
    fiche, = (await db_session.execute(select(Contact))).scalars().all()
    assert fiche.notes == attendu
