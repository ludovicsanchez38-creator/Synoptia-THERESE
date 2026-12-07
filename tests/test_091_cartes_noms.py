"""0.91, lot cartes (07/12/2026) : restes de la seconde vague de personas.

1. Le nom proposé ne garde ni ponctuation de fin de phrase ni mot de liaison
   (Hélène : « chantier Blanc, » créé avec la virgule).
2. « Ouvre-moi un dossier… » est reconnu ; « ouvre le dossier Martin » ne
   crée rien. Les 22 phrases pièges du lot dossier2 restent refusées (leur
   jeu, `tests/test_dossier_mots_de_gerante_091.py`, n'est pas modifié).
6. Le refus de `~/.ssh` comme dossier de travail dit pourquoi.
"""
import json
from pathlib import Path

import pytest
from app.services.dossiers_du_chat import demande_de_dossier

# Trente phrases réelles : virgule, point, question, politesse, guillemets,
# tiret, apostrophe, chiffres. Le nom attendu est celui qu'une gérante lirait.
NOMS = [
    ("fais-moi un dossier chantier Blanc, sur le bureau", "bureau", "Chantier Blanc"),
    ("Crée un dossier Martin, sur le bureau.", "bureau", "Martin"),
    ("Crée un dossier Martin. sur le bureau", "bureau", "Martin"),
    ("Tu peux me créer un dossier Durand, dans Documents ?", "documents", "Durand"),
    ("Crée un dossier Martin, s'il te plaît, sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin stp sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin merci sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin sur le bureau, merci beaucoup !", "bureau", "Martin"),
    ("Crée un dossier Martin sur le bureau s'il vous plaît.", "bureau", "Martin"),
    ("Crée un dossier « Chantier Martin » sur le bureau", "bureau", "Chantier Martin"),
    ('Crée un dossier "Chantier Martin" sur le bureau', "bureau", "Chantier Martin"),
    ("Crée un dossier “Factures 2027” dans Documents", "documents", "Factures 2027"),
    ("Crée un dossier 'Devis Roux' sur le bureau", "bureau", "Devis Roux"),
    ("Crée un dossier Saint-Rémy sur le bureau", "bureau", "Saint-Rémy"),
    ("Crée un dossier L'Atelier d'Hélène sur le bureau", "bureau", "L'Atelier d'Hélène"),
    ("Fais-moi un dossier pour l'escalier Moreau sur le bureau", "bureau", "Escalier Moreau"),
    ("Crée un dossier Chantier n°12 sur le bureau", "bureau", "Chantier n°12"),
    ("Crée un dossier Factures 2026-2027 dans Documents", "documents", "Factures 2026-2027"),
    ("Crée un dossier 3 rue des Lilas sur le bureau", "bureau", "3 rue des Lilas"),
    ("Crée un dossier chantier Rossi sur le bureau", "bureau", "Chantier Rossi"),
    ("Crée un dossier iPhone sur le bureau", "bureau", "iPhone"),
    ("Crée un dossier Martin et Fils sur le bureau", "bureau", "Martin et Fils"),
    ("Crée un dossier Martin et sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin puis sur le bureau", "bureau", "Martin"),
    ("Merci de me créer un dossier Martin sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin… sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin ; sur le bureau", "bureau", "Martin"),
    ("Crée un dossier, Martin, sur le bureau", "bureau", "Martin"),
    ("Crée un dossier Martin là sur le bureau", "bureau", "Martin"),
    ("Il me faudrait un dossier pour le chantier Blanc, sur le bureau, merci", "bureau", "Chantier Blanc"),
]


@pytest.mark.parametrize(("phrase", "lieu", "nom"), NOMS)
def test_nom_sans_ponctuation_ni_mot_de_liaison(phrase, lieu, nom):
    assert demande_de_dossier(phrase, None) == (lieu, nom)


def test_nom_en_reponse_sans_ponctuation_de_fin():
    assert demande_de_dossier("Appelle-le Chantier Martin cuisine,", "bureau") == ("bureau", "Chantier Martin cuisine")
    # Les guillemets d'une réponse restent ici ; nom_de_dossier les retire.
    from app.services.dossiers_du_chat import nom_de_dossier

    assert nom_de_dossier(demande_de_dossier("« Chantier Roux ».", "bureau")[1]) == "Chantier Roux"


OUVRE_RECONNUES = [
    ("Ouvre-moi un dossier Moreau sur le bureau", "bureau", "Moreau"),
    ("Ouvre un dossier pour le chantier Lefèvre dans Documents", "documents", "Chantier Lefèvre"),
    ("Ouvre-moi un nouveau dossier Fournisseurs dans mes documents", "documents", "Fournisseurs"),
    ("Tu peux m'ouvrir un dossier Martin sur le bureau ?", "bureau", "Martin"),
    ("Peux-tu m’ouvrir un dossier pour la cliente Durand sur mon bureau ?", "bureau", "Cliente Durand"),
    ("Ouvrez-moi un dossier Chantier Roux sur le bureau, s'il vous plaît", "bureau", "Chantier Roux"),
    ("Prépare-moi un nouveau dossier Chantier Blanc sur le bureau", "bureau", "Chantier Blanc"),
]


@pytest.mark.parametrize(("phrase", "lieu", "nom"), OUVRE_RECONNUES)
def test_ouvre_moi_un_dossier_est_une_creation(phrase, lieu, nom):
    assert demande_de_dossier(phrase, None) == (lieu, nom)


# Dix pièges de plus : ouvrir un dossier existant, un document à préparer.
PIEGES_NOUVEAUX = [
    "Ouvre le dossier Martin",
    "Ouvre le dossier Martin sur le bureau",
    "Ouvre-moi le dossier Martin sur le bureau",
    "Ouvre mon dossier Martin dans Documents",
    "Peux-tu ouvrir le dossier Martin dans Documents ?",
    "Ouvre un dossier existant sur le bureau",
    "prépare-moi le dossier de candidature en Word sur le bureau",
    "Prépare-moi un dossier de candidature en Word dans Documents",
    "Ouvre-moi un dossier PDF du chantier Martin sur le bureau",
    "Prépare un nouveau dossier sur la rénovation dans Documents",
]


@pytest.mark.parametrize("phrase", PIEGES_NOUVEAUX)
def test_ouvrir_un_dossier_existant_ne_cree_rien(phrase):
    assert demande_de_dossier(phrase, None) is None


# ---------------------------------------------------------------- 6. ~/.ssh


@pytest.mark.parametrize("dossier", [".ssh", ".aws", ".gnupg"])
def test_refus_du_dossier_des_cles_dit_pourquoi(tmp_path, monkeypatch, dossier):
    from app.services.path_security import dossier_de_cles, refuse_comme_dossier_de_travail

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / dossier / "sous").mkdir(parents=True)
    for chemin in (tmp_path / dossier, tmp_path / dossier / "sous"):
        assert refuse_comme_dossier_de_travail(chemin)
        assert dossier_de_cles(chemin)
    (tmp_path / "Documents").mkdir()
    assert not dossier_de_cles(tmp_path / "Documents")
    assert not dossier_de_cles(tmp_path)


@pytest.mark.asyncio
async def test_reglage_refuse_ssh_avec_une_phrase_qui_explique(client, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".ssh").mkdir()
    reponse = await client.post("/api/config/working-directory", json={"path": str(tmp_path / ".ssh")})
    assert reponse.status_code == 400
    texte = json.dumps(reponse.json(), ensure_ascii=False)
    assert "clés d’accès" in texte or "clés d'accès" in texte
    assert "THÉRÈSE n’y travaille pas" in texte or "THÉRÈSE n'y travaille pas" in texte
    assert "Documents" in texte
    # Le refus de la racine garde sa phrase.
    racine = await client.post("/api/config/working-directory", json={"path": str(tmp_path)})
    assert racine.status_code == 400
    assert "clés" not in json.dumps(racine.json(), ensure_ascii=False)


def test_chat_ici_refuse_ssh_avec_la_meme_explication(tmp_path, monkeypatch):
    from app.services import dossiers_du_chat

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / ".ssh").mkdir()
    assert "clés" in dossiers_du_chat.refus_du_dossier(tmp_path / ".ssh")
    assert dossiers_du_chat.refus_du_dossier(tmp_path) == dossiers_du_chat.REFUS_DOSSIER_DE_TRAVAIL
