"""Revue 30/08 : l'upload écrivait avant de valider.

Un nom en `../` sortait du dossier projet, un nom avec `/` créait des
sous-dossiers, et la limite de 50 Mo n'était consultée qu'après la copie :
un binaire de 800 Mo saturait le disque avant le 413. Un échec franc
avant toute écriture vaut mieux qu'un fichier hors périmètre ou trop gros.
"""
from __future__ import annotations

import errno
import io
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from app.config import settings
from app.routers.files import (
    FichierTropVolumineux,
    NomDeFichierInvalide,
    chemin_de_depot,
    copier_plafonne,
)


def test_chemin_de_depot_refuse_la_traversee(tmp_path: Path) -> None:
    depot = tmp_path / "projects" / "p1" / "files"
    depot.mkdir(parents=True)

    with pytest.raises(NomDeFichierInvalide):
        chemin_de_depot(depot, "../escape.txt")
    with pytest.raises(NomDeFichierInvalide):
        chemin_de_depot(depot, "..\\..\\backups\\x.txt")
    with pytest.raises(NomDeFichierInvalide):
        chemin_de_depot(depot, "sous/dossier.txt")


def test_chemin_de_depot_accepte_un_nom_simple(tmp_path: Path) -> None:
    depot = tmp_path / "files"
    depot.mkdir()
    dest = chemin_de_depot(depot, "rapport.pdf")
    assert dest == (depot / "rapport.pdf").resolve()
    assert dest.is_relative_to(depot.resolve())


def test_copier_plafonne_refuse_sans_laisser_le_fichier(tmp_path: Path) -> None:
    dest = tmp_path / "out.bin"
    with pytest.raises(FichierTropVolumineux):
        copier_plafonne(io.BytesIO(b"x" * 50), dest, plafond=10)
    assert not dest.exists()


def test_copier_plafonne_ecrit_un_fichier_sous_le_plafond(tmp_path: Path) -> None:
    dest = tmp_path / "ok.bin"
    copier_plafonne(io.BytesIO(b"hello"), dest, plafond=10)
    assert dest.read_bytes() == b"hello"


@pytest.mark.asyncio
async def test_upload_refuse_un_nom_qui_sort_du_projet(client) -> None:
    resp = await client.post("/api/memory/projects", json={"name": "Lot G upload"})
    assert resp.status_code in (200, 201), resp.text
    projet_id = resp.json()["id"]
    hors_cible = Path(settings.data_dir) / "projects" / projet_id / "escape.txt"

    resp = await client.post(
        "/api/files/upload",
        files={"file": ("../escape.txt", b"contenu interdit", "text/plain")},
        data={"project_id": projet_id},
    )
    assert resp.status_code == 400
    assert not hors_cible.exists()


@pytest.mark.asyncio
async def test_upload_refuse_avant_d_ecrire_un_fichier_trop_gros(
    client, monkeypatch
) -> None:
    import app.routers.files as files_router

    monkeypatch.setattr(files_router, "MAX_INDEXABLE_SIZE", 20)

    resp = await client.post("/api/memory/projects", json={"name": "Lot G gros"})
    assert resp.status_code in (200, 201), resp.text
    projet_id = resp.json()["id"]
    dest = (
        Path(settings.data_dir)
        / "projects"
        / projet_id
        / "files"
        / "gros.txt"
    )

    resp = await client.post(
        "/api/files/upload",
        files={"file": ("gros.txt", b"x" * 80, "text/plain")},
        data={"project_id": projet_id},
    )
    assert resp.status_code == 413
    assert not dest.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize('nom', [
    'note.md', 'contrat.txt', 'pièces.md', 'livraison finale.txt', 'cap-01.md',
    'CHECKLIST.md', 'plan.v2.txt', 'préparation.md', 'essai (2).txt', 'facture-test.md',
])
async def test_depot_explique_l_indisponibilite_de_l_indexation(client, monkeypatch, nom):
    from unittest.mock import AsyncMock, Mock

    from app.services import indexation

    qdrant = Mock()
    qdrant.async_add_memories = AsyncMock(side_effect=OSError('modèle local absent du cache'))
    monkeypatch.setattr(indexation, 'get_qdrant_service', lambda: qdrant)
    projet = await client.post('/api/memory/projects', json={'name': 'Dépôt hors ligne'})
    identifiant = projet.json()['id']

    reponse = await client.post(
        '/api/files/upload',
        files={'file': (nom, b'Note de recette pour un projet fictif.', 'text/plain')},
        data={'project_id': identifiant},
        headers={'Origin': 'http://localhost:1420'},
    )

    assert reponse.status_code == 503, reponse.text
    assert reponse.headers['access-control-allow-origin'] == 'http://localhost:1420'
    assert 'indexation' in reponse.text.lower()
    assert 'déposé' in reponse.text
    assert 'absent du cache' not in reponse.text
    assert (settings.data_dir / 'projects' / identifiant / 'files' / nom).exists()


@pytest.mark.asyncio
@pytest.mark.parametrize(("premier_depot", "alias"), [
    pytest.param(True, False, id="premier-depot"),
    pytest.param(False, False, id="remplacement"),
    pytest.param(False, True, id="remplacement-chemin-equivalent"),
])
async def test_depot_disque_plein_explique_comment_reprendre(
    client, monkeypatch, premier_depot: bool, alias: bool,
) -> None:
    from app.services import indexation

    qdrant = AsyncMock()
    monkeypatch.setattr(indexation, "get_qdrant_service", lambda: qdrant)

    projet = await client.post("/api/memory/projects", json={"name": "Recette de dépôt"})
    assert projet.status_code in (200, 201), projet.text
    identifiant = projet.json()["id"]
    if alias:
        racine = Path(settings.data_dir)
        monkeypatch.setattr(settings, "data_dir", racine / ".." / racine.name)
    dossier = Path(settings.data_dir) / "projects" / identifiant / "files"
    destination = dossier / "note.txt"

    async def deposer(contenu: bytes):
        return await client.post(
            "/api/files/upload",
            files={"file": (destination.name, contenu, "text/plain")},
            data={"project_id": identifiant},
        )

    ancienne_version = b"Ancienne version de la note."
    nouvelle_version = b"Nouvelle version de la note."
    if not premier_depot:
        initial = await deposer(ancienne_version)
        assert initial.status_code == 200, initial.text

    creer_dossier = Path.mkdir
    remplacer_fichier = os.replace
    # Le dépôt résout le chemin, qui peut avoir une autre graphie sous Windows.
    cible_resolue = destination.resolve()
    remplacements = []

    def creation_disque_plein(path, *args, **kwargs):
        if path == dossier:
            raise OSError(errno.ENOSPC, "Disque plein au test")
        return creer_dossier(path, *args, **kwargs)

    def remplacement_disque_plein(source, cible, *args, **kwargs):
        if cible == cible_resolue:
            remplacements.append((source, cible))
            raise OSError(errno.ENOSPC, "Disque plein au test")
        return remplacer_fichier(source, cible, *args, **kwargs)

    with monkeypatch.context() as panne:
        if premier_depot:
            panne.setattr(Path, "mkdir", creation_disque_plein)
        else:
            panne.setattr(os, "replace", remplacement_disque_plein)
        refus = await deposer(nouvelle_version)

    if premier_depot:
        assert not destination.exists()
    else:
        assert remplacements == [(cible_resolue.with_name("note.txt.therese-tmp"), cible_resolue)]
        assert destination.read_bytes() == ancienne_version
    assert not dossier.joinpath("note.txt.therese-tmp").exists()
    assert refus.status_code == 507, refus.text
    message = refus.json()["message"]
    assert "Le fichier n’a pas été déposé" in message
    assert "Libère de la place sur le disque" in message
    assert "réessaie" in message

    reprise = await deposer(nouvelle_version)
    assert reprise.status_code == 200, reprise.text
    assert reprise.json()["chunk_count"] == 1
    assert destination.read_bytes() == nouvelle_version
