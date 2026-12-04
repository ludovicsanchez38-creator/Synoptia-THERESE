"""A3 : preuve sur disque pour les sauvegardes, restaurations et purges."""

import io
import json
import tarfile
from pathlib import Path

import pytest
from app.config import settings
from app.routers import data
from app.services.llm import load_therese_md, reload_therese_md

PHRASE = "Phrase fictive pour les archives"
HISTORIQUE = "THERESE.md"
NOUVEAU = "agent.md"
ETAT = ".consignes.json"


@pytest.fixture(name="profil")
def fixture_profil(tmp_path, monkeypatch):
    # La fixture précède le client, qui initialise sa base dans ce profil.
    compte = tmp_path / "compte"
    compte.mkdir()
    dossier = compte / "profil"
    dossier.mkdir()
    with monkeypatch.context() as profil_isole:
        profil_isole.setattr(Path, "home", lambda: compte)
        profil_isole.setattr(settings, "data_dir", dossier)
        profil_isole.setattr(settings, "db_path", dossier / "therese.db")
        profil_isole.setattr(settings, "qdrant_path", dossier / "qdrant")
        reload_therese_md()
        yield dossier
    # Restaurer la résolution des autres tests avec leur propre profil.
    reload_therese_md()


@pytest.mark.asyncio
async def test_archive_et_restauration_conservent_les_deux_noms_et_la_source(profil, client):
    temoins = {
        HISTORIQUE: b"Anciennes consignes\r\n",
        NOUVEAU: "Préférer des phrases courtes.\n".encode(),
        ETAT: b'{"active":"agent.md"}',
    }
    for nom, contenu in temoins.items():
        (profil / nom).write_bytes(contenu)

    sauvegarde = await client.post("/api/data/backup", json={"password": PHRASE})
    assert sauvegarde.status_code == 200, sauvegarde.text
    assert temoins.keys() <= set(sauvegarde.json()["included"])
    for nom in temoins:
        (profil / nom).write_bytes(b"Contenu modifie")

    nom = sauvegarde.json()["backup_name"]
    restauration = await client.post(f"/api/data/restore/{nom}?confirm=true", json={"password": PHRASE})
    assert restauration.status_code == 200, restauration.text
    assert {nom: (profil / nom).read_bytes() for nom in temoins} == temoins


@pytest.mark.asyncio
async def test_archive_088_rend_le_fichier_historique_actif(profil, client):
    (profil / NOUVEAU).write_text("Consignes du profil 0.89", encoding="utf-8")
    (profil / ETAT).write_bytes(b'{"active":"agent.md"}')
    sauvegardes = profil / "backups"
    sauvegardes.mkdir()
    # Format du tag 0.88, avec la déclaration de ce que l'archive couvre.
    with tarfile.open(sauvegardes / "historique.tar.gz", "w:gz") as archive:
        membres = {
            HISTORIQUE: b"Consignes du profil 0.88",
            data.MANIFESTE_SAUVEGARDE: json.dumps(
                {"version": 1, "couverts": [HISTORIQUE]}
            ).encode(),
        }
        for nom, contenu in membres.items():
            membre = tarfile.TarInfo(nom)
            membre.size = len(contenu)
            archive.addfile(membre, io.BytesIO(contenu))

    resultat = await client.post("/api/data/restore/historique?confirm=true")
    assert resultat.status_code == 200, resultat.text
    assert load_therese_md() == "Consignes du profil 0.88"
    assert not (profil / ETAT).exists()


@pytest.mark.asyncio
async def test_purge_garde_le_fichier_exterieur_mais_ecarte_durablement_son_texte(profil, client):
    exterieur = profil.parent / HISTORIQUE
    exterieur.write_text("Consignes hors du profil", encoding="utf-8")
    assert reload_therese_md() == "Consignes hors du profil"
    (profil / HISTORIQUE).write_text("Consignes du profil", encoding="utf-8")
    (profil / NOUVEAU).write_text("Autres consignes du profil", encoding="utf-8")
    (profil / ETAT).write_bytes(b'{"active":"agent.md"}')

    resultat = await client.delete("/api/data/all?confirm=true")
    assert resultat.status_code == 200, resultat.text
    assert load_therese_md() is None
    assert reload_therese_md() is None
    assert exterieur.read_text(encoding="utf-8") == "Consignes hors du profil"
    assert all(not (profil / nom).exists() for nom in (HISTORIQUE, NOUVEAU, ETAT))


@pytest.mark.asyncio
async def test_restauration_en_echec_ne_modifie_pas_le_choix_de_repli(profil, client, monkeypatch):
    from app.services.consignes import SANS_REPLI

    personnel = profil.parent / HISTORIQUE
    personnel.write_bytes(b"Consignes du compte")
    sauvegardes = profil / "backups"
    sauvegardes.mkdir()
    with tarfile.open(sauvegardes / "autre-profil.tar.gz", "w:gz") as archive:
        manifeste = json.dumps({"version": 1, "repli_consignes_ferme": True}).encode()
        membre = tarfile.TarInfo(data.MANIFESTE_SAUVEGARDE)
        membre.size = len(manifeste)
        archive.addfile(membre, io.BytesIO(manifeste))
    assert load_therese_md() == "Consignes du compte"

    def verification_impossible():
        raise RuntimeError("Échec fictif après l’extraction")

    monkeypatch.setattr(data, "_verify_restored_db", verification_impossible)
    resultat = await client.post("/api/data/restore/autre-profil?confirm=true")
    assert resultat.status_code == 500, resultat.text
    assert "Données restaurées à l'état précédent" in resultat.text
    assert not (profil / SANS_REPLI).exists()
    assert not (profil / HISTORIQUE).exists()
    personnel.write_bytes(b"Consignes personnelles retouchees")
    assert load_therese_md() == "Consignes personnelles retouchees"


@pytest.mark.asyncio
async def test_archive_d_un_profil_purge_ferme_le_repli_apres_restauration_reussie(profil, client):
    from app.services.consignes import SANS_REPLI

    assert (await client.delete("/api/data/all?confirm=true")).status_code == 200
    sauvegarde = await client.post("/api/data/backup", json={"password": PHRASE})
    assert sauvegarde.status_code == 200, sauvegarde.text

    # Simule l'installation destinataire de cette archive sur un autre compte.
    (profil / SANS_REPLI).rename(profil.parent / "marqueur-profil-source")
    (profil.parent / HISTORIQUE).write_bytes(b"Consignes du compte destinataire")
    assert load_therese_md() == "Consignes du compte destinataire"
    nom = sauvegarde.json()["backup_name"]
    restauration = await client.post(f"/api/data/restore/{nom}?confirm=true", json={"password": PHRASE})
    assert restauration.status_code == 200, restauration.text
    assert (profil / SANS_REPLI).is_file()
    assert load_therese_md() is None
