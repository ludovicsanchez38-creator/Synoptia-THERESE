"""Une sauvegarde faite pendant que THÉRÈSE tourne doit réussir aussi sous Windows.

Construction à blanc de la 0.89 (run Windows 47438658185) : POST /api/data/backup
rendait 503 parce que tar.add("qdrant") lisait `qdrant/.lock`, que le client Qdrant
embarqué tient verrouillé (portalocker) tant que l'index est ouvert. Sous Windows ce
verrou est obligatoire : la lecture par une autre poignée échoue avec
« [Errno 13] Permission denied ». Sous Linux et macOS il n'est que consultatif.

Pour garder la correction hors de Windows, l'essai rend le verrou obligatoire :
un fichier que portalocker tient (flock exclusif d'une autre description) se
lit en PermissionError(EACCES), comme sous Windows. Sous Windows, rien n'est
simulé, le verrou réel suffit.
"""

import errno
import io
import sys
import tarfile
from pathlib import Path

import pytest
from app.config import settings
from app.routers import data as data_router
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

COLLECTION = "memoire_essai"


class _LectureRefusee(io.RawIOBase):
    """Une poignée dont la lecture échoue comme sur une plage verrouillée sous Windows."""

    def __init__(self, fichier):
        self._fichier = fichier

    def readable(self):
        return True

    def readinto(self, _tampon):
        raise PermissionError(errno.EACCES, "Permission denied")

    def close(self):
        self._fichier.close()
        super().close()


@pytest.fixture
def verrous_obligatoires(monkeypatch):
    """Hors Windows : un fichier verrouillé par une autre description refuse la lecture."""
    if sys.platform == "win32":
        return
    import fcntl

    ouvrir = tarfile.bltn_open

    def ouvrir_comme_windows(chemin, mode="r", *args, **kwargs):
        fichier = ouvrir(chemin, mode, *args, **kwargs)
        if "r" in mode and "+" not in mode:
            try:
                fcntl.flock(fichier.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return io.BufferedReader(_LectureRefusee(fichier))
            fcntl.flock(fichier.fileno(), fcntl.LOCK_UN)
        return fichier

    monkeypatch.setattr(tarfile, "bltn_open", ouvrir_comme_windows)


def _index_ouvert(dossier: Path) -> QdrantClient:
    client = QdrantClient(path=str(dossier))
    client.create_collection(COLLECTION, vectors_config=VectorParams(size=4, distance=Distance.COSINE))
    client.upsert(COLLECTION, points=[
        PointStruct(id=1, vector=[0.1, 0.2, 0.3, 0.4], payload={"texte": "souvenir de l’essai"}),
    ])
    return client


def test_la_sauvegarde_passe_pendant_que_l_index_est_ouvert(tmp_path, monkeypatch, verrous_obligatoires):
    profil = tmp_path / "profil"
    profil.mkdir()
    (profil / "images").mkdir()
    (profil / "images" / "photo.png").write_bytes(b"image")
    monkeypatch.setattr(settings, "data_dir", profil)
    monkeypatch.setattr(settings, "db_path", profil / "therese.db")
    monkeypatch.setattr(settings, "qdrant_path", profil / "qdrant")

    index = _index_ouvert(profil / "qdrant")
    try:
        # Le banc reproduit bien le refus de Windows : sans la correction,
        # tar.add("qdrant") lisait ce fichier et la sauvegarde échouait.
        with pytest.raises(PermissionError) as refus, tarfile.bltn_open(profil / "qdrant" / ".lock", "rb") as verrou:
            verrou.read()
        assert refus.value.errno == errno.EACCES

        archive = tmp_path / "sauvegarde.tar.gz"
        inclus = data_router._create_archive(archive)
    finally:
        index.close()

    assert {"qdrant", "images"} <= set(inclus)
    with tarfile.open(archive, "r:gz") as tar:
        noms = tar.getnames()
        assert "qdrant/.lock" not in noms
        assert any(nom.startswith("qdrant/collection/") for nom in noms), noms
        assert data_router.MANIFESTE_SAUVEGARDE in noms
        restauree = tmp_path / "restauree"
        restauree.mkdir()
        data_router._safe_extractall(tar, restauree)

    # L'index restauré s'ouvre (Qdrant recrée son verrou) et garde le souvenir.
    relu = QdrantClient(path=str(restauree / "qdrant"))
    try:
        points, _ = relu.scroll(COLLECTION, with_payload=True)
    finally:
        relu.close()
    assert [p.payload for p in points] == [{"texte": "souvenir de l’essai"}]
    assert (restauree / "images" / "photo.png").read_bytes() == b"image"


def test_seul_le_verrou_de_l_index_est_ecarte(tmp_path, monkeypatch):
    """Un fichier nommé .lock ailleurs que dans l'index reste sauvegardé."""
    profil = tmp_path / "profil"
    (profil / "outputs").mkdir(parents=True)
    (profil / "outputs" / ".lock").write_text("document de l’utilisateur", encoding="utf-8")
    (profil / "qdrant").mkdir()
    (profil / "qdrant" / ".lock").write_text("tmp lock file", encoding="utf-8")
    (profil / "qdrant" / "meta.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(settings, "data_dir", profil)
    monkeypatch.setattr(settings, "db_path", profil / "therese.db")
    monkeypatch.setattr(settings, "qdrant_path", profil / "qdrant")

    archive = tmp_path / "sauvegarde.tar.gz"
    data_router._create_archive(archive)

    with tarfile.open(archive, "r:gz") as tar:
        noms = set(tar.getnames())
    assert "qdrant/meta.json" in noms
    assert "outputs/.lock" in noms
    assert "qdrant/.lock" not in noms
