"""0.93 (Plateau, passe 10) : « + onglet : à relancer », « fé un onglé », « sur une page séparée du classeur ». Données inventées."""
import pytest
from app.services.retouche.commun import permis
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook

RELANCES = "## Feuille : Relances\n\n| Client | Montant |\n| --- | --- |\n| M. Dol | 207,36 |\n| M. Imbert | 144 |\n"


@pytest.fixture
def salon(tmp_path):
    w = Workbook()
    w.active.title = "Salon"
    for ligne in (["Client", "Montant", "Réglé"], ["Mme Caire", 103.68, "oui"], ["M. Dol", 207.36, "non"], ["M. Imbert", 144, "non"], ["Mme Fine", 72, "oui"]):
        w.active.append(ligne)
    w.save(tmp_path / "salon.xlsx")
    return tmp_path / "salon.xlsx"


@pytest.mark.parametrize("message", ["fé moi une liste a par des relance", "les gens à relancer, à part"])
def test_le_champ_suffit(salon, tmp_path, message):
    """Le modèle n'écrit parfois que la feuille neuve. Sans le mot « feuille » ou « onglet » dans la phrase, elle n'arrivait jamais."""
    bilan = retoucher("xlsx", salon, RELANCES, tmp_path / "s.xlsx", message=message, comprise={"reprise": "ajouter_un_onglet"})
    w = load_workbook(tmp_path / "s.xlsx")
    assert w.sheetnames == ["Salon", "Relances"] and bilan.ajoutes == ["feuille « Relances »"] and w["Salon"]["B3"].value == 207.36
    retoucher("xlsx", salon, RELANCES, tmp_path / "t.xlsx", message=message)
    assert load_workbook(tmp_path / "t.xlsx").sheetnames == ["Salon"], "sans le champ, ces deux lignes passaient pour celles du salon"


def test_les_mots_restent_pour_un_modele_qui_laisse_le_champ_vide():
    assert permis("Ajoute un onglet Relances").feuille and not permis("à part, les relances").feuille
    assert permis("à part, les relances", comprise={"reprise": "ajouter_un_onglet"}).feuille
