"""0.93, chasse « retouche » : un .csv corrigé reste un .csv, que le logiciel d'origine sait relire.

Il revenait en classeur Excel, à la mise en page de THÉRÈSE, sans que rien ne le dise. Données inventées.
"""
import json
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche.commun import NonRetouchable, permis
from app.services.retouche.geste import CLE_RETOUCHE, poser_la_retouche, retoucher

BANQUE = ('Date;Libellé;Débit;Crédit;Solde\r\n01/12/2026;"VIR SCI FICTIVE";;7 250,00;19 430,12\r\n'
          '07/12/2026;"CB SCIERIE; INVENTÉE";1 840,00;;17 590,12\r\n10/12/2026;CHQ 000412;426,40;;17 163,72\r\n')


@pytest.fixture
def banque(tmp_path: Path) -> Path:
    (tmp_path / "banque.csv").write_bytes(BANQUE.encode("cp1252"))
    return tmp_path / "banque.csv"


def _markdown(chemin: Path) -> str:
    lignes = [x for x in (extract_text(chemin) or "").split("\n") if not x.startswith("-----")]
    return "\n".join([f"| {lignes[0]} |", "|" + " --- |" * (lignes[0].count(" | ") + 1), *(f"| {x} |" for x in lignes[1:])])


@pytest.mark.parametrize("ecrire", [extract_text, _markdown])
def test_relu_tel_quel_les_octets_sont_les_memes(banque, tmp_path, ecrire):
    bilan = retoucher("xlsx", banque, ecrire(banque) or "", tmp_path / "s.csv")
    assert not bilan.change() and not bilan.gardes and (tmp_path / "s.csv").read_bytes() == banque.read_bytes()


def test_un_montant_garde_la_facon_d_ecrire_du_fichier(banque, tmp_path):
    bilan = retoucher("xlsx", banque, _markdown(banque).replace("426,40", "1430 €"), tmp_path / "s.csv", message="Le chèque 412 est de 1430 €")
    assert (tmp_path / "s.csv").read_bytes().decode("cp1252") == BANQUE.replace("426,40", "1430,00")
    assert bilan.modifies == [("CHQ 000412 : 426,40", "1430,00")] and not bilan.perdus


def test_une_ligne_de_plus_et_une_de_moins(banque, tmp_path):
    texte = _markdown(banque).replace("| 01/12/2026 | VIR SCI FICTIVE |  | 7 250,00 | 19 430,12 |\n", "") + "\n| 15/12/2026 | VIR; MAIRIE | | 5520 | |"
    bilan = retoucher("xlsx", banque, texte, tmp_path / "s.csv", message="Enlève le virement de la SCI et ajoute celui de la mairie, 5520 €")
    lignes = (tmp_path / "s.csv").read_bytes().decode("cp1252").split("\r\n")
    assert len(bilan.retires) == len(bilan.ajoutes) == 1
    assert lignes[1].startswith("07/12/2026") and lignes[3] == '15/12/2026;"VIR; MAIRIE";;5 520,00;' and lignes[4] == ""


def test_ce_que_le_modele_n_a_pas_lu_reste(tmp_path):
    lignes = ["Réf,Prix", *(f"A{i},{i}.50" for i in range(900))]
    (tmp_path / "tarif.csv").write_text("\n".join(lignes), encoding="utf-8")
    texte = (extract_text(tmp_path / "tarif.csv") or "").replace("A3 | 3.50", "A3 | 4.00").rpartition("\n")[0]
    bilan = retoucher("xlsx", tmp_path / "tarif.csv", texte, tmp_path / "s.csv", message="Enlève 10 % : A3 à 4 €")
    assert len(bilan.modifies) == 1 and not bilan.retires
    assert (tmp_path / "s.csv").read_text(encoding="utf-8") == "\n".join(lignes).replace("A3,3.50", "A3,4.00")


def test_une_colonne_de_plus_au_milieu_passe_par_un_classeur(banque, tmp_path):
    """Au milieu, chaque ligne du fichier serait à récrire : le reçu dit alors que c'est un classeur Excel."""
    texte = "\n".join("| Pointé " + x if r == 0 else "| " + x for r, x in enumerate(_markdown(banque).split("\n")))
    with pytest.raises(NonRetouchable):
        retoucher("xlsx", banque, texte, tmp_path / "s.csv")


def test_une_colonne_de_plus_au_bout_se_pose_dans_le_fichier(banque, tmp_path):
    """« Ajoute une colonne Catégorie » à l'export de la banque : il était rendu en classeur Excel."""
    texte = "\n".join(f"{x} Catégorie |" if r == 0 else f"{x} --- |" if r == 1 else f"{x} Frais; divers |" for r, x in enumerate(_markdown(banque).split("\n")))
    bilan = retoucher("xlsx", banque, texte, tmp_path / "s.csv", message="Ajoute une colonne Catégorie")
    avant, apres = BANQUE.splitlines(), (tmp_path / "s.csv").read_bytes().decode("cp1252").splitlines()
    assert apres == [avant[0] + ";Catégorie", *(x + ';"Frais; divers"' for x in avant[1:])]
    assert bilan.ajoutes == ["colonne « Catégorie »"] and not bilan.modifies and not bilan.gardes


@pytest.mark.parametrize(("demande", "retouche"), [("Le chèque 412 est de 430,00", True), ("Fais-en un Excel avec le chèque à 430,00", False)])
async def test_la_carte_reprend_le_csv_sauf_si_un_classeur_est_demande(db_session, banque, monkeypatch, demande, retouche):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    fil = Conversation(title="Banque")
    db_session.add(fil)
    await db_session.flush()
    db_session.add(Message(conversation_id=fil.id, role="user", content=demande, extra_data=json.dumps({"attachments": [{"path": str(banque)}]})))
    await db_session.commit()
    arguments = {"format": "xlsx", "content": _markdown(banque).replace("426,40", "430,00")}
    note = await poser_la_retouche(arguments, db_session, fil.id, demande)
    assert (CLE_RETOUCHE in arguments) is retouche and permis(demande) and ("repris tel quel" in note) is retouche


def test_une_formule_du_modele_devient_sa_valeur(banque, tmp_path):
    """« Corrige les soldes d'après » : le modèle écrivait « =E3-C4+D4 », et la formule partait telle quelle dans le fichier."""
    texte = _markdown(banque).replace("426,40", "430,00").replace("17 163,72", "=E3-C4+D4").replace("17 590,12", "=E2-C3+D3")
    bilan = retoucher("xlsx", banque, texte, tmp_path / "s.csv", message="Le chèque 412 est de 430 €, corrige les soldes")
    ecrit = (tmp_path / "s.csv").read_bytes().decode("cp1252")
    assert ecrit == BANQUE.replace("426,40", "430,00").replace("17 163,72", "17 160,12") and len(bilan.modifies) == 2
