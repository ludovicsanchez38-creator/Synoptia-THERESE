"""A3 : gestes lus et vérifiés via les routes publiques du profil."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from app.services.llm import load_therese_md

from tests.test_j89_consignes_donnees import ETAT, HISTORIQUE, NOUVEAU, fixture_profil  # noqa: F401

URL = "/api/config/therese-md"


@pytest.mark.asyncio
async def test_profil_neuf_enregistre_dans_agent_md(profil, client):
    vue = (await client.get(URL)).json()
    assert vue["mode"] == "neuf"
    assert Path(vue["path"]).name == NOUVEAU
    resultat = await client.post(URL, json={"content": "Première consigne", "revision": vue["revision"]})
    assert resultat.status_code == 200, resultat.text
    assert (profil / NOUVEAU).read_text(encoding="utf-8") == "Première consigne"
    assert load_therese_md() == "Première consigne"


@pytest.mark.asyncio
async def test_adoption_expresse_depuis_le_repli_archive_les_octets_exacts(profil, client):
    historique = b"\xef\xbb\xbfTexte ancien\r\n"
    source = profil.parent / HISTORIQUE
    source.write_bytes(historique)
    vue = (await client.get(URL)).json()
    assert vue["content"] == load_therese_md()
    assert vue["mode"] == "historique"
    assert not (profil / NOUVEAU).exists()

    resultat = await client.post(f"{URL}/adopter", json={
        "revision": vue["revision"], "source": HISTORIQUE,
    })
    assert resultat.status_code == 200, resultat.text
    assert resultat.json()["mode"] == "nouveau"
    assert (profil / NOUVEAU).read_bytes() == historique
    assert (profil / HISTORIQUE).read_bytes() == historique
    assert source.read_bytes() == historique
    assert json.loads((profil / ETAT).read_bytes())["empreinte_historique"] == hashlib.sha256(historique).hexdigest()


@pytest.mark.asyncio
async def test_deux_fichiers_divergents_exigent_un_choix_et_sont_conserves(profil, client):
    (profil / HISTORIQUE).write_bytes(b"Consignes anciennes")
    (profil / NOUVEAU).write_bytes(b"Autre version")
    vue = (await client.get(URL)).json()
    assert vue["conflit"]
    assert vue["content"] == "Consignes anciennes"
    sans_choix = await client.post(f"{URL}/adopter", json={"revision": vue["revision"]})
    assert sans_choix.status_code == 422
    resultat = await client.post(f"{URL}/adopter", json={
        "revision": vue["revision"], "source": NOUVEAU,
    })
    assert resultat.status_code == 200, resultat.text
    assert load_therese_md() == "Autre version"
    assert (profil / HISTORIQUE).read_bytes() == b"Consignes anciennes"


@pytest.mark.asyncio
async def test_copie_interrompue_laisse_la_source_historique_active(profil, client):
    (profil / HISTORIQUE).write_bytes(b"Stable")
    (profil / NOUVEAU).write_bytes(b"Copie deja ecrite")
    assert not (profil / ETAT).exists()
    assert load_therese_md() == "Stable"
    vue = (await client.get(URL)).json()
    assert vue["mode"] == "historique"
    assert vue["content"] == "Stable"


@pytest.mark.asyncio
async def test_octets_invalides_ne_sont_pas_convertis_durant_l_adoption(profil, client):
    (profil / HISTORIQUE).write_bytes(b"\xffilllisible")
    vue = (await client.get(URL)).json()
    assert vue["invalide"]
    resultat = await client.post(f"{URL}/adopter", json={
        "revision": vue["revision"], "source": HISTORIQUE,
    })
    assert resultat.status_code == 409, resultat.text
    assert (profil / HISTORIQUE).read_bytes() == b"\xffilllisible"
    assert not (profil / NOUVEAU).exists()
    assert load_therese_md() is None


@pytest.mark.asyncio
async def test_fichier_vide_local_prioritaire_sur_le_repli(profil, client):
    (profil / HISTORIQUE).write_bytes(b"")
    (profil.parent / HISTORIQUE).write_bytes(b"Consignes a ne pas utiliser")
    vue = (await client.get(URL)).json()
    assert vue["exists"] and vue["content"] == ""
    resultat = await client.post(f"{URL}/adopter", json={
        "revision": vue["revision"], "source": HISTORIQUE,
    })
    assert resultat.status_code == 200, resultat.text
    assert (profil / NOUVEAU).read_bytes() == b""
    assert load_therese_md() == ""


@pytest.mark.asyncio
async def test_lien_vers_un_fichier_exterieur_n_est_ni_lu_ni_ecrit(profil, client):
    cible = profil.parent / "cible.md"
    cible.write_bytes(b"Autre document")
    (profil / HISTORIQUE).symlink_to(cible)
    vue = (await client.get(URL)).json()
    assert vue["invalide"] and "Autre document" not in vue["content"]
    assert load_therese_md() is None
    refus = await client.post(URL, json={"content": "Nouvelle valeur", "revision": vue["revision"]})
    assert refus.status_code == 409, refus.text
    assert cible.read_bytes() == b"Autre document"


@pytest.mark.asyncio
async def test_deux_editeurs_necrasent_pas_une_version_plus_recente(profil, client):
    (profil / HISTORIQUE).write_bytes(b"Depart")
    revision = (await client.get(URL)).json()["revision"]
    versions = ("Première version", "Seconde version")

    def enregistrer(texte):
        return client.post(URL, json={"content": texte, "revision": revision}).status_code

    codes = await asyncio.gather(*(asyncio.to_thread(enregistrer, texte) for texte in versions))
    assert sorted(codes) == [200, 409]
    assert load_therese_md() == versions[codes.index(200)]


@pytest.mark.asyncio
async def test_retour_088_demande_l_accord_avant_de_remplacer_et_conserve_la_cible(profil, client):
    (profil / HISTORIQUE).write_bytes(b"Original")
    vue = (await client.get(URL)).json()
    adoption = await client.post(f"{URL}/adopter", json={
        "revision": vue["revision"], "source": HISTORIQUE,
    })
    assert adoption.status_code == 200, adoption.text
    edition = await client.post(URL, json={
        "content": "Version récente", "revision": adoption.json()["revision"],
    })
    assert edition.status_code == 200, edition.text
    (profil / HISTORIQUE).write_bytes(b"Cible retouchee")
    vue = (await client.get(URL)).json()
    assert vue["cible_retour_modifiee"]
    retour = await client.post(f"{URL}/retour-088", json={"revision": vue["revision"]})
    assert retour.status_code == 409, retour.text
    assert (profil / HISTORIQUE).read_bytes() == b"Cible retouchee"
    retour = await client.post(f"{URL}/retour-088", json={
        "revision": vue["revision"], "remplacer": True,
    })
    assert retour.status_code == 200, retour.text
    assert (profil / HISTORIQUE).read_text(encoding="utf-8") == "Version récente"
    copies = {p.read_bytes() for p in (profil / ".consignes-historique").glob("*.md")}
    assert {b"Original", b"Cible retouchee"} <= copies


@pytest.mark.asyncio
async def test_copie_sans_activation_peut_etre_reprise(profil, client, monkeypatch):
    from app.services import consignes

    (profil / HISTORIQUE).write_bytes(b"Source de depart")
    ecrire = consignes.ecrire_atomiquement

    def ecrire_avant_coupure(chemin, octets):
        if chemin.name == ETAT:
            raise OSError("Interruption simulée avant la validation")
        ecrire(chemin, octets)

    vue = (await client.get(URL)).json()
    with monkeypatch.context() as coupure:
        coupure.setattr(consignes, "ecrire_atomiquement", ecrire_avant_coupure)
        resultat = await client.post(f"{URL}/adopter", json={
            "revision": vue["revision"], "source": HISTORIQUE,
        })
    assert resultat.status_code == 503
    assert (profil / NOUVEAU).read_bytes() == b"Source de depart"
    assert not (profil / ETAT).exists()
    assert load_therese_md() == "Source de depart"
    reprise = (await client.get(URL)).json()
    assert reprise["mode"] == "historique"
    resultat = await client.post(f"{URL}/adopter", json={
        "revision": reprise["revision"], "source": HISTORIQUE,
    })
    assert resultat.status_code == 200, resultat.text
    assert resultat.json()["mode"] == "nouveau"


@pytest.mark.asyncio
async def test_casse_du_fichier_historique_suit_le_systeme_et_le_nom_adopte_est_canonique(profil, client):
    (profil / HISTORIQUE.lower()).write_bytes(b"Fichier basse casse")
    historique_visible = (profil / HISTORIQUE).exists()
    vue = (await client.get(URL)).json()
    if historique_visible:
        assert vue["content"] == "Fichier basse casse"
        resultat = await client.post(f"{URL}/adopter", json={
            "revision": vue["revision"], "source": HISTORIQUE,
        })
    else:
        assert vue["mode"] == "neuf"
        resultat = await client.post(URL, json={
            "revision": vue["revision"], "content": "Fichier basse casse",
        })
    assert resultat.status_code == 200, resultat.text
    assert NOUVEAU in {fichier.name for fichier in profil.iterdir()}
    assert (profil / HISTORIQUE.lower()).read_bytes() == b"Fichier basse casse"


@pytest.mark.asyncio
async def test_restaurer_volontairement_apres_la_purge_retablit_les_versions(profil, client):
    from tests.test_j89_consignes_donnees import PHRASE

    exterieur = profil.parent / HISTORIQUE
    exterieur.write_bytes(b"Consignes depuis le dossier personnel")
    (profil / NOUVEAU).write_bytes(b"Autre version a conserver")
    vue = (await client.get(URL)).json()
    adoption = await client.post(f"{URL}/adopter", json={
        "revision": vue["revision"], "source": HISTORIQUE,
    })
    assert adoption.status_code == 200, adoption.text
    sauvegarde = await client.post("/api/data/backup", json={"password": PHRASE})
    assert sauvegarde.status_code == 200, sauvegarde.text
    assert ".consignes-historique" in sauvegarde.json()["included"]
    purge = await client.delete("/api/data/all?confirm=true")
    assert purge.status_code == 200, purge.text
    assert load_therese_md() is None
    assert not (profil / ".consignes-historique").exists()

    nom = sauvegarde.json()["backup_name"]
    restaure = await client.post(f"/api/data/restore/{nom}?confirm=true", json={"password": PHRASE})
    assert restaure.status_code == 200, restaure.text
    assert (await client.get(URL)).json()["mode"] == "nouveau"
    assert load_therese_md() == exterieur.read_text(encoding="utf-8")
    copies = {copie.read_bytes() for copie in (profil / ".consignes-historique").glob("*.md")}
    assert b"Autre version a conserver" in copies
    assert (await client.delete("/api/data/all?confirm=true")).status_code == 200
    assert load_therese_md() is None
