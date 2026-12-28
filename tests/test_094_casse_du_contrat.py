"""Le prix change. La copie garde la casse du reste du contrat."""

from app.services.retouche.commun import permis
from app.services.retouche.coquilles import rendre_les_mots_du_fichier
from app.services.retouche.geste import retoucher
from docx import Document


def _copie(tmp_path, message):
    source, sortie = tmp_path / "studio.docx", tmp_path / "copie.docx"
    document = Document()
    lignes = ["Location du studio", "Bail du 1er mai au 30 juin", "La séance coûte 30 € HT."]
    for ligne in lignes:
        document.add_paragraph(ligne)
    document.save(source)
    ancien = source.read_bytes()
    proposition = "\n\n".join(lignes).replace("du 1er", "dU 1er").replace("au 30", "aU 30").replace("30 €", "35 €")
    retoucher("docx", source, proposition, sortie, message=message, comprise={"reprise": "corriger"})
    assert [p.text for p in Document(sortie).paragraphs] == lignes[:2] + ["La séance coûte 35 € HT."]
    assert source.read_bytes() == ancien


def test_seul_le_prix_change(tmp_path):
    _copie(tmp_path, "35 euros la séance, ne change rien d’autre")


def test_la_casse_demandee_reste():
    avant = "Au port du Havre le 18 juin."
    apres = "Au port dU Havre le 19 juin."
    assert rendre_les_mots_du_fichier(avant, apres, permis("Écris dU et mets le 19 juin")) == apres


def test_sigle_et_nom_de_marque():
    avant = "Prêt du vélo de Marc en avril."
    apres = "Prêt DU vélo de MaRc en mai."
    assert rendre_les_mots_du_fichier(avant, apres, permis("DU en capitales, MaRc est son nom, passe à mai")) == apres


def test_meme_correction_demandee_autrement(tmp_path):
    for message in (
        "On s’est mis d’accord sur trente-cinq pour chaque séance.",
        "Nouveau tarif 35, ça s’arrête là.",
        "Le studio passe de 30 à 35, garde la rédaction.",
    ):
        _copie(tmp_path, message)


def test_la_date_ouvre_le_contrat():
    texte = "Du 1er au 15 mars, tarif de 60 €."
    copie = "dU 1er au 15 mars, tarif de 65 €."
    assert rendre_les_mots_du_fichier(texte, copie, permis("Passe à 65 €")) == texte.replace("60", "65")


def test_le_sigle_et_le_nom_du_fichier_sont_intacts():
    texte = "Acompte de la SAS. Matériel fourni, un iPad neuf. Annexe HT"
    copie = "Acompte de la sAS. Matériel fourni, un iPad neuf. Annexe hT"
    assert rendre_les_mots_du_fichier(texte, copie, permis("Le prix est à vérifier")) == texte


def test_pas_de_choix_entre_deux_graphies_de_la_piece():
    texte = "Séance du lundi. Séance DU lundi."
    copie = "Séance dU lundi. Séance DU lundi."
    assert rendre_les_mots_du_fichier(texte, copie, permis("Ne change pas les noms")) == copie


def test_un_mot_court_ne_devient_pas_une_reference_orthographique():
    avant = "Le prix des pose est de 45 €."
    apres = "Le prix des poses est de 50 €."
    assert rendre_les_mots_du_fichier(avant, apres, permis("Passe à 50 € et vérifie les accords")) == apres


def test_la_correction_du_prix_ne_donne_pas_le_droit_de_reecrire(tmp_path):
    _copie(tmp_path, "Corrige seulement le prix de la séance, c’est 35 euros.")


def test_le_tarif_d_un_traducteur_n_est_pas_une_traduction(tmp_path):
    _copie(tmp_path, "Chaque séance du traducteur passe à 35 €.")


def test_la_traduction_et_la_reecriture_restent_possibles():
    avant = "Date du 15 mars, tarif de 60 €."
    consigne = "Date dU 15 mars, tarif de 65 €."
    for action in ("traduire", "reecrire", "raccourcir"):
        assert rendre_les_mots_du_fichier(avant, consigne, permis("Vas-y", comprise={"reprise": action})) == consigne
