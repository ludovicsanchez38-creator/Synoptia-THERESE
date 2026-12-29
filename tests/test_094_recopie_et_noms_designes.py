"""0.94, seconde épreuve (garagiste) : ce que le modèle recopie de travers ne devient pas une demande, et un nom désigné ne vise que sa case."""
from datetime import datetime

import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.pdf_au_mail import _piece_annoncee
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import CLE_D_AVANT, _memes_mots, retoucher
from app.services.retouche.recoloriage import demande_de_couleur
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import RGBColor
from openpyxl import Workbook, load_workbook

ROUGE = "C2282D"
PIED = "Atelier Vial EI, SIRET 918 599 671 00012, page "


def _rouges(chemin):
    return {c.coordinate for ligne in load_workbook(chemin).active for c in ligne if c.font.color is not None and str(c.font.color.rgb).endswith(ROUGE)}


def _colorer(source, sortie, message, *mots):
    return retoucher("xlsx", source, extract_text(source), sortie, message=message, comprise={"reprise": "corriger"},
                     passages=[{"texte": f"{colonne} : {valeur}", "couleur": ROUGE, "colonne": colonne, "critere": valeur} for colonne, valeur in mots])


# --- Un planning : chaque ligne tient plusieurs personnes --------------------------------------------------------------------------

def _planning(tmp_path, titres):
    livre = Workbook()
    f = livre.active
    for ligne in (["Heure", *titres], ["8 h 30", "M. Aubert", "Mme L’Hostis", "Mme Rey"], [None, "réglé", "pas réglé", "réglé"],
                  ["9 h 30", "Mme Costa", "M. Tison", "M. Mével"], [None, "pas réglé", "réglé", "réglé"], ["10 h 30", "M. Brun", "libre", "Mme Salaün"],
                  [None, "réglé", None, "pas réglé"]):
        f.append(ligne)
    livre.save(tmp_path / "planning.xlsx")
    return tmp_path / "planning.xlsx"


@pytest.mark.parametrize("titres", [("samedi 5 décembre", "samedi 12 décembre", "samedi 19 décembre"), ("Lundi", "Mardi", "Mercredi"), ("9 h", "10 h 30", "14 h"),
                                    ("Semaine 1", "Semaine 2", "Semaine 3"), ("Pont 1", "Pont 2", "Pont 3")])
def test_les_noms_designes_se_colorent_seuls(tmp_path, titres):
    source = _planning(tmp_path, titres)
    bilan = _colorer(source, tmp_path / "s.xlsx", "ceux qui n'ont pas réglé, leurs noms en rouge",
                     (titres[0], "Mme Costa"), (titres[1], "Mme L'Hostis"), (titres[2], "Mme Salaün"))
    assert _rouges(tmp_path / "s.xlsx") == {"B4", "C2", "D6"}
    assert sorted(bilan.aspects) == ["Mme Costa", "Mme L’Hostis", "Mme Salaün"]


def test_des_personnes_dans_deux_colonnes_sans_titre_de_planning(tmp_path):
    source = _planning(tmp_path, ("Loïc", "Enora", "Yann"))
    _colorer(source, tmp_path / "s.xlsx", "Mme Costa en rouge", ("Loïc", "Mme Costa"))
    assert _rouges(tmp_path / "s.xlsx") == {"B4"}


def test_un_seul_nom_sur_un_planning_de_jours(tmp_path):
    source = _planning(tmp_path, ("Lundi", "Mardi", "Mercredi"))
    _colorer(source, tmp_path / "s.xlsx", "Mme Costa en rouge", ("Lundi", "Mme Costa"))
    assert _rouges(tmp_path / "s.xlsx") == {"B4"}


@pytest.mark.parametrize(("critere", "attendu"), [(("Réglé", "non"), {"A3", "B3", "C3"}), (("Client", "Mme L'Hostis"), {"A3", "B3", "C3"})])
def test_une_liste_ordinaire_colore_toute_la_ligne(tmp_path, critere, attendu):
    livre = Workbook()
    for ligne in (["Client", "Pneus", "Réglé"], ["M. Aubert", 4, "oui"], ["Mme L’Hostis", 2, "non"], ["M. Tison", 4, "oui"]):
        livre.active.append(ligne)
    livre.save(tmp_path / "liste.xlsx")
    _colorer(tmp_path / "liste.xlsx", tmp_path / "s.xlsx", "en rouge", critere)
    assert _rouges(tmp_path / "s.xlsx") == attendu


# --- L'en-tête et le pied que le modèle recopie dans son texte ---------------------------------------------------------------------

def _contrat(tmp_path, garde=""):
    """`garde` : le numéro que Word a laissé dans le champ en enregistrant."""
    d = Document()
    d.add_paragraph("Contrat d’entretien")
    d.add_paragraph("La révision est facturée 165,00 € HT par voiture.")
    d.add_paragraph("Fait à Riom, pour le cabinet Tallec.")
    s = d.sections[0]
    s.header.paragraphs[0].text = "12 route de Berrien, 29690 Huelgoat"
    s.header.add_paragraph("02 61 91 40 10, du lundi au vendredi")
    p = s.footer.paragraphs[0]
    p.add_run(PIED)
    laisse = ['<w:fldChar w:fldCharType="separate"/>', f"<w:t>{garde}</w:t>"] if garde else []
    for morceau in ('<w:fldChar w:fldCharType="begin"/>', "<w:instrText> PAGE </w:instrText>", *laisse, '<w:fldChar w:fldCharType="end"/>'):
        p._p.append(parse_xml(f"<w:r {nsdecls('w')}>{morceau}</w:r>"))
    d.save(tmp_path / "contrat.docx")
    return tmp_path / "contrat.docx"


def _bandeaux(chemin):
    s = Document(str(chemin)).sections[0]
    return ["".join(x.text or "" if x.tag == qn("w:t") else "{" + (x.text or "").strip() + "}" for x in p._p.iter(qn("w:t"), qn("w:instrText")))
            for p in [*s.header.paragraphs, *s.footer.paragraphs]]


CORPS = "Contrat d'entretien\n\nLa révision est facturée 178,00 € HT par voiture.\n\nFait à Riom, pour le cabinet Tallec.\n\n"


@pytest.mark.parametrize("garde", ["", "2"])
@pytest.mark.parametrize("message", ["révision à 178 au lieu de 165, touche à rien d'autre", "supprime la virgule en trop et passe la révision à 178 €"])
@pytest.mark.parametrize(("tete", "pied"), [
    ("12 route de Berrien, 29690 Huelgoat\n\n02 61 91 40 10, du lundi au vendredi\n\n", "Atelier Vial EI, SIRET 918 599 671 00012"),
    ("12 route de Berrien, 29690 Huelgoat — 02 61 91 40 10, du lundi au vendredi\n\n", "Atelier Vial EI, SIRET 918 599 671 00012, page"),
])
def test_une_recopie_de_travers_ne_change_ni_l_en_tete_ni_le_pied(tmp_path, message, tete, pied, garde):
    source = _contrat(tmp_path, garde)
    retoucher("docx", source, tete + CORPS + pied, tmp_path / "s.docx", message=message)
    assert _bandeaux(tmp_path / "s.docx") == _bandeaux(source) == ["12 route de Berrien, 29690 Huelgoat", "02 61 91 40 10, du lundi au vendredi", PIED + "{PAGE}" + garde]
    assert "178,00 €" in extract_text(tmp_path / "s.docx") and "165,00" not in extract_text(tmp_path / "s.docx")


@pytest.mark.parametrize("garde", ["", "2"])
@pytest.mark.parametrize("fin", ["", ", page", ", page 2", " - page 1"])
def test_un_pied_vraiment_change_garde_son_numero_de_page(tmp_path, garde, fin):
    source = _contrat(tmp_path, garde)
    retoucher("docx", source, CORPS.replace("178", "165") + "Atelier Vial EI, SIRET 918 599 671 00020" + fin, tmp_path / "s.docx", message="mon SIRET finit par 00020 maintenant")
    assert _bandeaux(tmp_path / "s.docx")[-1] == "Atelier Vial EI, SIRET 918 599 671 00020, page {PAGE}" + garde


@pytest.mark.parametrize(("message", "pied", "attendu"), [
    ("enlève « EI » du pied de page", "Atelier Vial, SIRET 918 599 671 00012", "Atelier Vial, SIRET 918 599 671 00012, page {PAGE}"),
    ("retire « EI » partout", "Atelier Vial, SIRET 918 599 671 00012, page", "Atelier Vial, SIRET 918 599 671 00012, page {PAGE}"),
])
def test_un_retrait_demande_dans_le_pied_se_fait(tmp_path, message, pied, attendu):
    source = _contrat(tmp_path)
    retoucher("docx", source, CORPS.replace("178", "165") + pied, tmp_path / "s.docx", message=message)
    assert _bandeaux(tmp_path / "s.docx")[-1] == attendu


# --- Une couleur demandée : aucun mot ne change ------------------------------------------------------------------------------------

def _feuille(tmp_path, couleur="5E8C1A"):
    d = Document()
    for dit in ("Ordre de réparation", "Travaux demandés", "À la livraison"):
        d.add_paragraph().add_run(dit).font.color.rgb = RGBColor.from_string(couleur)
    t = d.add_table(2, 2)
    t.cell(0, 0).text = "Renault Clio\nHK-418-RB\n87 420 km"
    t.cell(0, 1).text, t.cell(1, 0).text, t.cell(1, 1).text = "Mme Tallec", "Entrée", "8 décembre"
    chemin = tmp_path / f"ordre-{couleur}.docx"
    d.save(chemin)
    return chemin


def test_le_retour_a_la_ligne_d_une_case_n_est_pas_un_mot(tmp_path):
    source = _feuille(tmp_path)
    lu = extract_text(source)
    assert "<br>" in lu
    assert _memes_mots(source, lu.replace("<br>", " ")) and _memes_mots(source, lu) and not _memes_mots(source, lu.replace("<br>", " ") + "\nVidange")


@pytest.mark.parametrize("message", ["passe cette feuille en bleu", "essaie voir ma feuille en bleu"])
def test_une_feuille_est_un_fichier_a_recolorer(message):
    demande = demande_de_couleur(message, None, ["ordre.docx"])
    assert demande is not None and demande.seule


async def test_remets_mon_vert_rend_sa_feuille_a_elle(db_session, tmp_path, monkeypatch):
    from app.services.retouche import geste

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: x)
    sienne, bleue = _feuille(tmp_path), _feuille(tmp_path, "1F5FBF")

    async def du_fil(session, conversation_id, fmt):
        return [geste._Source(bleue, sienne.name, False, True), geste._Source(sienne, sienne.name)]

    monkeypatch.setattr(geste, "fichiers_du_fil", du_fil)
    db_session.add(Conversation(id="fil", title="Ordre"))
    db_session.add(Message(conversation_id="fil", role="user", content="raté, remets mon vert", created_at=datetime(2026, 12, 29, 12)))
    await db_session.commit()
    arguments = {"format": "docx", "title": "Ordre", "content": extract_text(sienne).replace("<br>", " "),
                 "_demande_comprise": {"reprise": "corriger", "couleur": "vert"}}
    await poser_la_retouche(arguments, db_session, "fil", "raté, remets mon vert")
    pose = arguments[CLE_RETOUCHE]
    assert pose["chemin"] == str(sienne) and pose[CLE_D_AVANT] == "ses couleurs d'origine" and not pose["contenu"]
    assert not arguments["_retouche_ecran"]["changements"] and not arguments["_retouche_ecran"]["ajouts"]


# --- Un mail qui promet une pièce --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("texte", "promise"), [
    ("Je te remets la facture au cas où.", True), ("Voici le devis de l’embrayage.", True), ("Je vous renvoie votre attestation.", True), ("Je te joins la facture.", True),
    ("Je vous remets les clés vendredi.", False), ("J’ai bien reçu la facture.", False), ("Voici où nous en sommes.", False), ("Je vous envoie un technicien mardi.", False),
])
def test_un_mail_qui_promet_une_piece_le_dit(texte, promise):
    assert _piece_annoncee({"subject": "Votre Clio", "body": texte}) is promise


# --- Le même papier pour un autre client : une case fusionnée, deux exemplaires -----------------------------------------------------

def _ordre(tmp_path):
    d = Document()
    for exemplaire in ("exemplaire du client", "exemplaire du garage"):
        d.add_paragraph(f"Ordre de réparation, {exemplaire}")
        t = d.add_table(4, 3)
        for r, (nom, valeur) in enumerate((("Client", "Infirmières du Fao, Soizic Tallec"), ("Téléphone", "02 61 91 40 21"), ("Entrée", "10 décembre 2026"),
                                           ("Sortie", "11 décembre 2026"))):
            t.cell(r, 1).text, t.cell(r, 2).text = nom, valeur
        t.cell(0, 0).merge(t.cell(3, 0)).text = "Renault Clio\nHK-418-RB\n87 420 km"
        d.add_paragraph()
        u = d.add_table(3, 4)
        for r, ligne in enumerate((("Travaux", "Quantité", "Prix HT", "Montant HT"), ("Révision annuelle avec vidange", "1", "165,00 €", "165,00 €"),
                                   ("Balais d’essuie-glace, la paire", "1", "24,00 €", "24,00 €"))):
            for c, dit in enumerate(ligne):
                u.cell(r, c).text = dit
        d.add_paragraph()
        v = d.add_table(1, 3)
        for c, dit in enumerate(("Total HT : 189,00 €", "TVA 20 % : 37,80 €", "Total TTC : 226,80 €")):
            v.cell(0, c).text = dit
        d.add_paragraph("Date et signature du client")
    d.save(tmp_path / "ordre.docx")
    return tmp_path / "ordre.docx"


VOITURE = {
    "fidèle": "| Citroën Jumpy<br>GM-207-ZD<br>142 300 km | Client | Loïc Berthou |\n|---|---|---|\n|  | Téléphone | 02 61 91 40 22 |\n|  | Entrée | 5 janvier 2027 |\n|  | Sortie | 6 janvier 2027 |",
    "une ligne de plus": "| Véhicule | Citroën Jumpy GM-207-ZD, 142 300 km |\n|---|---|\n| Client | Loïc Berthou |\n| Téléphone | 02 61 91 40 22 |\n| Entrée | 5 janvier 2027 |\n| Sortie | 6 janvier 2027 |",
}
TOTAUX = {
    "sur une ligne": "| Total HT : 148,00 € | TVA 20 % : 29,60 € | Total TTC : 177,60 € |\n|---|---|---|",
    "en tableau": "| Total HT | TVA 20 % | Total TTC |\n|---|---|---|\n| 148,00 € | 29,60 € | 177,60 € |",
}


@pytest.mark.parametrize("totaux", TOTAUX)
@pytest.mark.parametrize("voiture", VOITURE)
def test_le_meme_ordre_pour_un_autre_client_ne_garde_rien_du_premier(tmp_path, voiture, totaux):
    source = _ordre(tmp_path)
    contenu = "\n\n".join(
        f"Ordre de réparation, {x}\n\n{VOITURE[voiture]}\n\n| Travaux | Quantité | Prix HT | Montant HT |\n|---|---|---|---|\n| Batterie | 1 | 148,00 € | 148,00 € |\n\n"
        f"{TOTAUX[totaux]}\n\nDate et signature du client" for x in ("exemplaire du client", "exemplaire du garage"))
    retoucher("docx", source, contenu, tmp_path / "s.docx", message="le même ordre pour loïc berthou, une batterie à 148 € ht, c'est tout",
              comprise={"reprise": "autre_destinataire"})
    lu = extract_text(tmp_path / "s.docx")
    assert not [x for x in ("Infirmières", "Tallec", "Clio", "HK-418-RB", "87 420", "40 21", "décembre", "Révision", "essuie-glace", "226,80", "189,00", "37,80") if x in lu]
    assert lu.count("GM-207-ZD") == lu.count("177,60 €") == lu.count("Loïc Berthou") == lu.count("29,60 €") == 2
    assert len(Document(str(tmp_path / "s.docx")).tables) == 6
