"""US-011 : le backup doit inclure tout (DB + Qdrant + images + mcp_servers.json),
pas seulement therese.db. Sinon un restore perd la mémoire vectorielle.
Test round-trip : backup -> effacement -> restore -> données revenues."""
import shutil
import tarfile
from pathlib import Path

import pytest
from app.config import settings
from app.routers import data as data_router


@pytest.mark.asyncio
async def test_backup_restore_round_trip_complet(client):
    data_dir = Path(settings.data_dir)

    # Données annexes (au-delà de therese.db)
    (data_dir / "qdrant").mkdir(parents=True, exist_ok=True)
    (data_dir / "qdrant" / "collection.bin").write_bytes(b"vecteurs-importants")
    (data_dir / "images").mkdir(parents=True, exist_ok=True)
    (data_dir / "images" / "img.png").write_bytes(b"image")
    (data_dir / "mcp_servers.json").write_text('{"servers": []}', encoding="utf-8")

    # Backup
    resp = await client.post("/api/data/backup", json={"password": "Passphrase-Test-123"})
    assert resp.status_code == 200
    name = resp.json()["backup_name"]

    # Simuler une perte des données annexes
    shutil.rmtree(data_dir / "qdrant")
    shutil.rmtree(data_dir / "images")
    (data_dir / "mcp_servers.json").unlink()

    # Restore
    resp = await client.post(
        f"/api/data/restore/{name}?confirm=true", json={"password": "Passphrase-Test-123"}
    )
    assert resp.status_code == 200

    # Les données annexes sont revenues à l'identique
    assert (data_dir / "qdrant" / "collection.bin").read_bytes() == b"vecteurs-importants"
    assert (data_dir / "images" / "img.png").exists()
    assert (data_dir / "mcp_servers.json").exists()


@pytest.mark.asyncio
async def test_backup_liste_les_elements_inclus(client):
    data_dir = Path(settings.data_dir)
    (data_dir / "mcp_servers.json").write_text("{}", encoding="utf-8")

    resp = await client.post("/api/data/backup", json={"password": "Passphrase-Test-123"})
    assert resp.status_code == 200
    body = resp.json()
    assert "therese.db" in body.get("included", [])
    assert "mcp_servers.json" in body.get("included", [])


@pytest.mark.asyncio
async def test_restore_supprime_les_orphelins(client):
    """Restore PROPRE : un fichier créé dans qdrant/ APRÈS le backup doit
    disparaître après restauration (sinon on mélange deux états de la mémoire
    vectorielle, ce qui corrompt l'index)."""
    data_dir = Path(settings.data_dir)
    (data_dir / "qdrant").mkdir(parents=True, exist_ok=True)
    (data_dir / "qdrant" / "ancien.bin").write_bytes(b"etat-1")

    resp = await client.post("/api/data/backup", json={"password": "Passphrase-Test-123"})
    assert resp.status_code == 200
    name = resp.json()["backup_name"]

    # Pollution APRÈS le backup : un orphelin qui n'est PAS dans l'archive
    (data_dir / "qdrant" / "orphelin.bin").write_bytes(b"cree-apres-backup")

    resp = await client.post(
        f"/api/data/restore/{name}?confirm=true", json={"password": "Passphrase-Test-123"}
    )
    assert resp.status_code == 200

    # L'état du backup est revenu, l'orphelin a disparu
    assert (data_dir / "qdrant" / "ancien.bin").read_bytes() == b"etat-1"
    assert not (data_dir / "qdrant" / "orphelin.bin").exists()


@pytest.mark.asyncio
async def test_pre_restore_devient_une_sauvegarde_visible_et_chiffree(client):
    """Revue 0.40 : l'archive pre_restore_* restait en clair, sans métadonnées
    (donc invisible dans la liste) et jamais nettoyée -> ~230 Mo cachés par
    restauration. Attendu : convertie en sauvegarde chiffrée visible, avec la
    passphrase que l'utilisateur vient de saisir pour restaurer."""
    resp = await client.post("/api/data/backup", json={"password": "Passphrase-Test-123"})
    assert resp.status_code == 200
    name = resp.json()["backup_name"]

    resp = await client.post(
        f"/api/data/restore/{name}?confirm=true", json={"password": "Passphrase-Test-123"}
    )
    assert resp.status_code == 200
    safety = resp.json()["safety_backup"]

    backup_dir = Path(settings.data_dir) / "backups"
    # Plus d'archive en clair qui traîne
    assert not (backup_dir / f"{safety}.tar.gz").exists()
    # À la place : archive chiffrée + métadonnées -> visible et supprimable
    assert (backup_dir / f"{safety}.tar.gz.enc").exists()
    assert (backup_dir / f"{safety}.json").exists()

    listed = await client.get("/api/data/backups")
    entry = next(b for b in listed.json()["backups"] if b.get("backup_name") == safety)
    assert entry.get("encrypted") is True


@pytest.mark.asyncio
async def test_pre_restore_retention_une_seule_archive(client):
    """Deux restaurations successives ne laissent qu'UNE archive de sécurité
    (la plus récente) - sinon le dossier de données gonfle sans limite."""
    resp = await client.post("/api/data/backup", json={"password": "Passphrase-Test-123"})
    assert resp.status_code == 200
    name = resp.json()["backup_name"]

    r1 = await client.post(
        f"/api/data/restore/{name}?confirm=true", json={"password": "Passphrase-Test-123"}
    )
    assert r1.status_code == 200
    first_safety = r1.json()["safety_backup"]

    r2 = await client.post(
        f"/api/data/restore/{name}?confirm=true", json={"password": "Passphrase-Test-123"}
    )
    assert r2.status_code == 200
    second_safety = r2.json()["safety_backup"]
    assert second_safety != first_safety

    backup_dir = Path(settings.data_dir) / "backups"
    artefacts = sorted(p.name for p in backup_dir.glob("pre_restore_*") if p.suffix != ".json")
    assert artefacts == [f"{second_safety}.tar.gz.enc"]
    assert not (backup_dir / f"{first_safety}.json").exists()
    assert (backup_dir / f"{second_safety}.json").exists()


@pytest.mark.asyncio
async def test_pre_restore_legacy_sans_passphrase_aucun_clair(client):
    """Restauration legacy en clair (pré-US-003, pas de passphrase) : le
    chiffrement de l'archive de sécurité est impossible -> elle n'est PAS
    conservée. US-003 : l'archive contient .encryption_key, un .tar.gz
    persistant équivaudrait à une base en clair (revue 0.40.1, F1)."""
    data_dir = Path(settings.data_dir)
    backup_dir = data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    legacy_name = "legacy_plain_backup"
    with tarfile.open(backup_dir / f"{legacy_name}.tar.gz", "w:gz") as tar:
        tar.add(str(data_dir / "therese.db"), arcname="therese.db")

    resp = await client.post(f"/api/data/restore/{legacy_name}?confirm=true")
    assert resp.status_code == 200
    body = resp.json()
    assert body["safety_backup"] is None
    assert "en clair" in body["note"]

    # Aucune archive pre_restore ne subsiste, ni en clair ni en métadonnées.
    assert list(backup_dir.glob("pre_restore_*")) == []


@pytest.mark.asyncio
async def test_restore_signale_sur_disque_le_remplacement_avant_l_extraction(client, monkeypatch):
    from app.services.reprise_auto import TEMOIN

    data_dir = Path(settings.data_dir)
    temoin = data_dir / TEMOIN
    sauvegarde = await client.post("/api/data/backup", json={"password": "Passphrase-Test-123"})
    assert sauvegarde.status_code == 200
    nom = sauvegarde.json()["backup_name"]
    observation = []
    extraire = data_router._safe_extractall

    def examiner(archive, destination):
        observation.append(temoin.is_file())
        return extraire(archive, destination)

    monkeypatch.setattr(data_router, "_safe_extractall", examiner)
    reponse = await client.post(
        f"/api/data/restore/{nom}?confirm=true", json={"password": "Passphrase-Test-123"},
    )
    assert reponse.status_code == 200, reponse.text
    assert observation == [True]
    assert not temoin.exists()


@pytest.mark.asyncio
async def test_echec_de_restauration_ne_laisse_aucun_clair(client):
    """Échec APRÈS création de l'archive de sécurité (DB restaurée illisible) :
    rollback, et aucun pre_restore_*.tar.gz en clair ne survit (revue 0.40.1,
    F1 - avant ce fix, l'échec enregistrait l'archive en clair)."""
    data_dir = Path(settings.data_dir)
    backup_dir = data_dir / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    bad_db = data_dir / "db-invalide.bin"
    bad_db.write_bytes(b"pas une base sqlite du tout")
    legacy_name = "legacy_backup_corrompu"
    with tarfile.open(backup_dir / f"{legacy_name}.tar.gz", "w:gz") as tar:
        tar.add(str(bad_db), arcname="therese.db")

    resp = await client.post(f"/api/data/restore/{legacy_name}?confirm=true")
    assert resp.status_code in (409, 500)

    plaintext = [p.name for p in backup_dir.glob("pre_restore_*.tar.gz")]
    assert plaintext == [], f"archives en clair persistantes : {plaintext}"


class _CheckpointConnection:
    def __init__(self, rows):
        self.rows = list(rows)
        self.calls = 0

    def execute(self, _statement):
        self.calls += 1
        return self

    def fetchone(self):
        return self.rows.pop(0)

    def close(self):
        return None


def test_un_checkpoint_occupe_sans_frame_en_attente_est_complet(tmp_path, monkeypatch):
    """B-1704 : SQLite répond busy=1, log=0, checkpointed=0 quand une autre
    connexion l'empêche de remettre le WAL à zéro, alors que toutes les frames
    sont déjà dans therese.db.

    Le code traitait ça comme un checkpoint raté et exigeait les sidecars.
    Ils disparaissent dès que la connexion lâche (suite Linux, UTC) : la
    sauvegarde levait et l'écran recevait « cohérence non garantie »."""
    db_path = tmp_path / "therese.db"
    db_path.write_bytes(b"SQLite format 3\x00")
    connection = _CheckpointConnection([(1, 0, 0), (1, 0, 0), (1, 0, 0)])

    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr("app.models.database.db_connect", lambda _path: connection)
    monkeypatch.setattr("time.sleep", lambda _delay: None)

    assert data_router._checkpoint_db() is True


def test_l_archive_se_fait_sans_sidecar_quand_aucune_frame_ne_manque(tmp_path, monkeypatch):
    db_path = tmp_path / "therese.db"
    db_path.write_bytes(b"SQLite format 3\x00")
    archive_path = tmp_path / "backup.tar.gz"
    connection = _CheckpointConnection([(1, 0, 0), (1, 0, 0), (1, 0, 0)])

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "qdrant_path", tmp_path / "qdrant")
    monkeypatch.setattr("app.models.database.db_connect", lambda _path: connection)
    monkeypatch.setattr("time.sleep", lambda _delay: None)

    included = data_router._create_archive(archive_path)

    assert "therese.db" in included
    assert "therese.db-wal" not in included
    assert archive_path.is_file()


def test_checkpoint_reessaie_quand_sqlite_est_occupe(tmp_path, monkeypatch):
    db_path = tmp_path / "therese.db"
    db_path.write_bytes(b"SQLite format 3\x00")
    # La deuxième ligne a encore des frames hors du fichier principal :
    # busy=1 avec tout déjà recopié (checkpointed >= log) est un succès.
    connection = _CheckpointConnection([(1, 4, 2), (1, 5, 3), (0, 0, 0)])

    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr("app.models.database.db_connect", lambda _path: connection)
    monkeypatch.setattr("time.sleep", lambda _delay: None)

    assert data_router._checkpoint_db() is True
    assert connection.calls == 3


def test_archive_inclut_wal_et_shm_apres_checkpoint_occupe(tmp_path, monkeypatch):
    db_path = tmp_path / "therese.db"
    db_path.write_bytes(b"base")
    Path(f"{db_path}-wal").write_bytes(b"wal")
    Path(f"{db_path}-shm").write_bytes(b"shm")
    archive_path = tmp_path / "backup.tar.gz"

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "qdrant_path", tmp_path / "qdrant")
    monkeypatch.setattr(data_router, "_checkpoint_db", lambda: False)

    included = data_router._create_archive(archive_path)

    assert {"therese.db", "therese.db-wal", "therese.db-shm"} <= set(included)
    with tarfile.open(archive_path, "r:gz") as archive:
        assert {"therese.db", "therese.db-wal", "therese.db-shm"} <= set(
            archive.getnames()
        )


def test_archive_echoue_si_le_fallback_wal_est_incomplet(tmp_path, monkeypatch):
    db_path = tmp_path / "therese.db"
    db_path.write_bytes(b"base")
    Path(f"{db_path}-wal").write_bytes(b"wal")
    archive_path = tmp_path / "backup.tar.gz"

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "qdrant_path", tmp_path / "qdrant")
    monkeypatch.setattr(data_router, "_checkpoint_db", lambda: False)

    with pytest.raises(RuntimeError, match="sidecars impossible"):
        data_router._create_archive(archive_path)

    assert not archive_path.exists()


@pytest.mark.asyncio
async def test_restore_ferme_les_engines_avant_extraction(tmp_path, monkeypatch):
    from app.services import task_registry

    # La route est appelée avec une base fictive, sans cycle de vie HTTP.
    # Isoler son registre des traitements laissés par les autres essais.
    monkeypatch.setattr(task_registry, "_adaptateurs", {})

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    db_path = tmp_path / "therese.db"
    db_path.write_bytes(b"etat-courant")
    archive_path = backup_dir / "test_restore.tar.gz"
    restored_db = tmp_path / "restored.db"
    restored_db.write_bytes(b"etat-restaure")
    with tarfile.open(archive_path, "w:gz") as archive:
        archive.add(restored_db, arcname="therese.db")

    events = []
    original_extract = data_router._safe_extractall

    async def close_db_before_restore():
        events.append("close_db")

    async def reouvrir_base_fictive():
        assert events[:3] == ["accords", "close_db", "extract"]
        events.append("reouverture")
        return True

    def checked_extract(archive, destination):
        assert events == ["accords", "close_db"]
        events.append("extract")
        original_extract(archive, destination)

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "db_path", db_path)
    monkeypatch.setattr(settings, "qdrant_path", tmp_path / "qdrant")
    monkeypatch.setattr(data_router, "_backups_dir", lambda: backup_dir)
    monkeypatch.setattr(data_router, "close_db", close_db_before_restore)
    monkeypatch.setattr(data_router, "_checkpoint_db", lambda: True)
    monkeypatch.setattr(data_router, "_safe_extractall", checked_extract)
    monkeypatch.setattr(data_router, "_verify_restored_db", lambda: None)
    monkeypatch.setattr(data_router, "_rouvrir_la_base_apres_restauration", reouvrir_base_fictive)
    # La base fictive rend le réglage illisible et active le mode cabinet.
    monkeypatch.setattr("app.services.cloisonnement._mode_cabinet_cache", None)
    # Cette base factice teste l’ordre des opérations, pas SQL. Le parcours
    # réel des accords est exercé par test_t4_2_restauration_accords.py.
    monkeypatch.setattr("app.services.consentements.preparer_restauration", lambda: events.append("accords"))
    monkeypatch.setattr("app.services.consentements.terminer_restauration", lambda: events.append("accords_reappliques"))

    result = await data_router.restore_backup("test_restore", confirm=True)

    assert result["success"] is True
    assert events[:3] == ["accords", "close_db", "extract"]
    assert "reouverture" in events[3:]
    assert "accords_reappliques" in events[3:]
    assert db_path.read_bytes() == b"etat-restaure"


@pytest.mark.asyncio
async def test_une_passphrase_courte_est_refusee(client):
    """B-192 (P-007, décision de Ludo) : douze caractères minimum."""
    resp = await client.post("/api/data/backup", json={"password": "court-11car"})
    assert resp.status_code == 400, resp.text
    corps = resp.json()
    message = corps.get("detail") or corps.get("message") or ""
    assert "12" in message
