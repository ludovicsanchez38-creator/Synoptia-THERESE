"""0.93 (Plateau, passe 9) : le modèle dit dans des champs ce qu'il a compris, le moteur ne relit plus seulement les mots.

« Idem pour l'hôtel » laissait le numéro de facture du premier client, « remé comme au debu » rendait un fichier encore vert, « A4 à scotcher à
l'entrée » sortait en petits caractères : le modèle avait compris les trois. Données inventées."""
from pathlib import Path

import pytest
from app.models.entities import Conversation
from app.services.demande_comprise import CHAMPS_DU_DOCUMENT, CLE_COMPRISE, sans_ces_champs
from app.services.file_parser import extract_text
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.couleurs import palette
from app.services.retouche.geste import CLE_D_AVANT, retoucher
from app.services.skills.demande_de_document import note_sur_l_aspect, poser_la_demande
from app.services.tool_confirmations import refus_de_document
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL
from docx import Document

from tests.test_093_la_couleur_d_apres import _copie, _fil, _ordre

VERT = "2E7D4F"


@pytest.fixture
def ordre(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    return _ordre(tmp_path)


def _bon(tmp_path: Path) -> Path:
    d = Document()
    d.add_paragraph("Bon de livraison")
    grille = d.add_table(rows=0, cols=2)
    for a, b in (("Client", "Cave des Tilleuls, M. Paul Bertin"), ("Date", "jeudi 10 décembre 2026"), ("Facture", "FACT-2026-005")):
        cases = grille.add_row().cells
        cases[0].text, cases[1].text = a, b
    d.add_paragraph("Reçu en bon état, date et signature :")
    chemin = tmp_path / "bon.docx"
    d.save(chemin)
    return chemin


#: Ce que le modèle avait écrit : la référence sort du tableau, à compléter.
POUR_L_HOTEL = ("Bon de livraison\n\nClient : Hôtel des Pins, Mme Anne Vidal\nDate : mercredi 30 décembre 2026\nFacture : ........\n\n"
                "Reçu en bon état, date et signature :")


@pytest.mark.parametrize("comprise", [{"reprise": "autre_destinataire"}, {"a_retirer": ["FACT-2026-005"]}, {"a_retirer": ["Facture | FACT-2026-005"]}])
def test_idem_pour_l_hotel_ne_garde_pas_la_facture_du_premier(tmp_path, comprise):
    copie = tmp_path / "copie.docx"
    retoucher("docx", _bon(tmp_path), POUR_L_HOTEL, copie, message="idem pour l'hôtel des pins, livré mercredi 30", comprise=comprise)
    lu = extract_text(copie)
    assert "FACT-2026-005" not in lu and "Hôtel des Pins" in lu and "Reçu en bon état" in lu


def test_un_passage_oublie_sans_etre_nomme_reste_dans_le_fichier(tmp_path):
    copie = tmp_path / "copie.docx"
    bilan = retoucher("docx", _bon(tmp_path), "Bon de livraison\n\n| Client | Cave des Tilleuls, M. Paul Bertin |\n| --- | --- |\n| Date | vendredi 11 décembre 2026 |",
                      copie, message="livré vendredi 11", comprise={"reprise": "corriger", "a_retirer": ["Bon de commande"]})
    assert "FACT-2026-005" in extract_text(copie) and "Reçu en bon état" in extract_text(copie) and bilan.gardes


async def test_reme_comme_au_debu_rend_les_couleurs_d_origine(db_session, ordre):
    verte, fait = _copie(ordre, "ordre_faute.docx")
    await _fil(db_session, ordre, ("assistant", "Voilà", fait), ("user", "non remé comme au debu", {}))
    arguments = {"format": "docx", "content": extract_text(verte), "couleur_generale": "origine", "reprise": "corriger"}
    poser_la_demande(arguments, ["non remé comme au debu", "Mets tout en vert"], deja_rendu=True)
    await poser_la_retouche(arguments, db_session, "fil", "non remé comme au debu")
    assert arguments[CLE_RETOUCHE]["chemin"] == str(ordre) and arguments[CLE_RETOUCHE][CLE_D_AVANT] == "ses couleurs d'origine"
    assert "couleur_generale" not in arguments and "reprise" not in arguments, "ces champs ne s'affichent pas sur la carte"


async def test_assorti_a_mes_etiquettes_recolore_le_fichier(db_session, ordre, tmp_path):
    db_session.add(Conversation(id="autre", title="Ordre"))
    await db_session.commit()
    demande = "Il est triste, mon ordre de réparation. Fais-le aller avec mes étiquettes sapin"
    from tests.test_093_la_couleur_d_apres import Message, datetime, json

    db_session.add(Message(conversation_id="autre", role="user", content=demande, created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"attachments": [{"path": str(ordre)}]})))
    await db_session.commit()
    arguments = {"format": "docx", "content": extract_text(ordre), "couleur_generale": "vert"}
    poser_la_demande(arguments, [demande])
    await poser_la_retouche(arguments, db_session, "autre", demande)
    assert arguments["_retouche_ecran"]["bilan"] == "ses couleurs passées en vert"
    assert palette("docx", ordre), "l'original a des couleurs"


def test_une_affiche_se_reconnait_au_champ_et_plus_seulement_a_ses_mots():
    demande = "A4 pour l'entrée du caveau : on est fermés, retour le 4 janvier"
    arguments = {"format": "docx", "content": "# Fermé", "affiche": True, "texte_plus_grand": "true"}
    poser_la_demande(arguments, [demande])
    assert arguments["_affiche"] is True and arguments["_style_demande"]["grand"] is True and "affiche" not in arguments
    sans = {"format": "docx", "content": "# Fermé"}
    poser_la_demande(sans, [demande])
    assert "_affiche" not in sans and CLE_COMPRISE not in sans


@pytest.mark.parametrize("champs", [{"affiche": "peut-être"}, {"couleur_generale": ""}, {"couleur_generale": None}, {"reprise": "tout"}, {"a_retirer": "la clause"}, {"a_retirer": [""]}])
def test_un_champ_mal_rempli_ne_change_rien(champs):
    arguments = {"format": "docx", "content": "# Fermé", **champs}
    poser_la_demande(arguments, ["un word pour la banque"])
    assert CLE_COMPRISE not in arguments and "_style_demande" not in arguments and not set(champs) & set(arguments)


def test_met_en_rouje_ceu_ki_on_pa_regle():
    """Le modèle cite les lignes et leur couleur : la copie sortait « sans aucun changement »."""
    arguments = {"format": "xlsx", "content": "| Client | Réglé |\n| --- | --- |\n| M. Dol | non |", "style": "« M. Dol » en rouge ; « non » en rouge."}
    poser_la_demande(arguments, ["met en rouje ceu ki on pa reglé"])
    assert [m["texte"] for m in arguments["_style_demande"]["mots"]] == ["M. Dol", "non"]
    assert "« M. Dol » en couleur" in note_sur_l_aspect(arguments, "met en rouje ceu ki on pa reglé")


def test_une_couleur_que_personne_n_a_demandee_ne_colore_pas_un_document_neuf():
    arguments = {"format": "docx", "content": "# Tarifs", "style": "Fond blanc, accents bordeaux et doré, typographie élégante."}
    poser_la_demande(arguments, ["Fais-moi une belle feuille Word avec mes prix"])
    assert not (arguments.get("_style_demande") or {}).get("accents")


def test_l_outil_porte_ces_champs_et_la_garde_les_connait():
    proprietes = GENERATE_DOCUMENT_TOOL["function"]["parameters"]["properties"]
    assert set(CHAMPS_DU_DOCUMENT) <= set(proprietes)
    appel = {"format": "docx", "title": "Bon", "content": "# Bon", "affiche": True, "texte_plus_grand": False, "couleur_generale": "vert", "reprise": "corriger", "a_retirer": ["x"]}
    assert refus_de_document(appel) is None and refus_de_document({**appel, "couleur": "vert"}) is not None


def test_l_analyse_d_un_dossier_s_en_passe():
    leger, = sans_ces_champs([GENERATE_DOCUMENT_TOOL])
    assert set(leger["function"]["parameters"]["properties"]) == {"format", "title", "style", "content"}
    assert set(CHAMPS_DU_DOCUMENT) <= set(GENERATE_DOCUMENT_TOOL["function"]["parameters"]["properties"]), "l'outil d'origine n'est pas touché"


async def test_une_affiche_reste_une_affiche_a_la_version_suivante(db_session, tmp_path, monkeypatch):
    from app.services.retouche import poser_la_demande_du_fil
    from app.services.skills import get_skills_registry
    from app.services.skills.base import SkillParams
    from app.services.skills.docx_generator import DocxSkill

    texte = "# Domaine des Tilleuls\n\n## CAVEAU FERMÉ POUR LES FÊTES\n\n**Réouverture lundi 4 janvier 2027 à 10 heures**\n\nUrgences : anne@tilleuls.test"
    sortie = Path(get_skills_registry().output_dir)
    for nom, affiche in (("panneau.docx", True), ("note.docx", False)):
        await DocxSkill(sortie)._fallback_execute(SkillParams(title="Panneau", content=texte, metadata={"_affiche": affiche}), "x", sortie / nom)
        db_session.add(Conversation(id=nom, title="Panneau"))
        await db_session.commit()
        from tests.test_093_la_couleur_d_apres import Message, datetime, json

        db_session.add(Message(conversation_id=nom, role="assistant", content="Voilà", created_at=datetime(2027, 1, 4, 9), extra_data=json.dumps({"skill_files": [{"file_name": nom}]})))
        await db_session.commit()
        suite = {"format": "docx", "content": texte, "style": "« Réouverture lundi 4 janvier 2027 à 10 heures » en rouge"}
        await poser_la_demande_du_fil(suite, ["la date en rouje"], db_session, nom)
        assert ("_affiche" in suite) is affiche
    autre = {"format": "docx", "content": "# Contrat de prêt\n\nEntre les soussignés, il est convenu ce qui suit."}
    await poser_la_demande_du_fil(autre, ["fais-moi un contrat"], db_session, "panneau.docx")
    assert "_affiche" not in autre
