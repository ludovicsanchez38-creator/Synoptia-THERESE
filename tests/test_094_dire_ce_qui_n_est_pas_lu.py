"""0.94, relecture du 28/12. Ce qui n'est pas lu d'un document joint se dit, à la personne et au modèle.

Un contrat dont la page signée est numérisée passait pour complet ; un classeur de huit feuilles perdait les trois dernières ;
un export de 1 200 clients s'arrêtait à 501, « 501+ rows total » ; « demande-moi les pages qui t'intéressent » menait à « ce
document a 100 pages » ; un mail enregistré était « vide ». Données inventées."""

import json
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.models.database import get_session_context
from app.models.entities import FileMetadata
from app.routers import chat
from app.services.file_parser import MAX_CSV_LIGNES, MAX_XLSX_LIGNES, avis_sans_texte, extract_text
from app.services.lecture_documents import avis_de_lecture, couper_document, marque_pour_le_modele
from openpyxl import Workbook
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

LOCAL = SimpleNamespace(provider=SimpleNamespace(value="ollama"), model="essai", context_window=8192, max_tokens=1024)


def pdf(chemin, pages, mot_de_passe=None):
    """« scan » : une page photographiée. « logo … » : du texte sous un petit logo."""
    toile = canvas.Canvas(str(chemin), encrypt=mot_de_passe)
    for page in pages:
        if page.startswith(("scan", "logo")):
            cote = (900, 1200) if page.startswith("scan") else (200, 80)
            image = Image.new("RGB", cote, "white")
            ImageDraw.Draw(image).text((20, 20), "Bon pour accord", fill="black")
            octets = BytesIO()
            image.save(octets, "PNG")
            octets.seek(0)
            toile.drawImage(ImageReader(octets), 50, 100, 450, 600)
        for rang, ligne in enumerate(page.removeprefix("scan").removeprefix("logo").split("\n")):
            toile.drawString(50, 800 - 14 * rang, ligne)
        toile.showPage()
    toile.save()
    return chemin


def lire(chemin, plafond=150_000):
    extrait = couper_document(extract_text(chemin) or "", plafond)
    return extrait, avis_de_lecture(extrait, chemin.name), marque_pour_le_modele(extrait, "f1")


def test_une_page_numerisee_se_dit(tmp_path):
    extrait, avis, marque = lire(pdf(tmp_path / "contrat.pdf", ["Contrat de pose\nPrix 2 400 EUR", "scan", "Conditions\nAcompte 30 %", "scanScanné avec MonAppli"]))
    assert extrait.pages_en_image == (2, 4) and extrait.pages_lues() == "1 à 4 sur 4"
    assert avis.startswith("Les pages 2 et 4 de « contrat.pdf » sont des images : je n'ai pas lu leur texte.")
    assert "les pages 2, 4" in marque and "sans rien en deviner" in marque


def test_un_devis_a_logo_ne_dit_rien(tmp_path):
    texte = "Devis 2026-012\nPose de parquet, 24 m2, 1 200 EUR hors taxe\nValable trente jours a compter de ce jour"
    _, avis, _ = lire(pdf(tmp_path / "devis.pdf", [f"logo{texte}", "Conditions generales de vente, en deux colonnes et six articles."]))
    assert avis is None


def test_un_texte_dessine_se_dit_une_page_blanche_non(tmp_path):
    toile = canvas.Canvas(str(tmp_path / "plan.pdf"))
    toile.drawString(50, 800, "Plan de la cuisine, cotes en centimetres")
    toile.showPage()
    toile.showPage()  # blanche
    for rang in range(300):
        toile.line(rang, rang * 2, rang + 40, rang * 2 + 7)
    toile.showPage()
    toile.save()
    extrait, avis, _ = lire(tmp_path / "plan.pdf")
    assert extrait.pages_en_image == (3,) and avis.startswith("La page 3 de « plan.pdf » est une image")


def test_un_document_entierement_numerise_garde_son_avis(tmp_path):
    chemin = pdf(tmp_path / "scan.pdf", ["scan", "scan"])
    assert not extract_text(chemin) and "PDF scanné" in avis_sans_texte(chemin)


def test_un_pdf_protege_n_est_pas_un_scan(tmp_path):
    chemin = pdf(tmp_path / "releve.pdf", ["Releve de compte"], mot_de_passe="1234")
    avis = avis_sans_texte(chemin)
    assert "protégé par un mot de passe" in avis and "scanné" not in avis


def test_chaque_feuille_a_sa_part(tmp_path):
    classeur = Workbook()
    classeur.remove(classeur.active)
    for mois in range(1, 9):
        feuille = classeur.create_sheet(f"Mois {mois}")
        for rang in range(400 if mois != 3 else 20):
            feuille.append([f"Client {mois}-{rang}", rang])
    classeur.save(chemin := tmp_path / "ventes.xlsx")
    texte = extract_text(chemin)
    lues = [sum(f"Client {mois}-" in ligne for ligne in texte.splitlines()) for mois in range(1, 9)]
    assert lues[2] == 20 and min(lues[:2] + lues[3:]) >= 280 and sum(lues) == MAX_XLSX_LIGNES
    assert f"[Feuille « Mois 8 » : {lues[7]} lignes transmises sur 400.]" in texte and "« Mois 3 » :" not in texte
    _, avis, marque = lire(chemin)
    assert avis.startswith("« ventes.xlsx » a 2\u202f820 lignes : j'en ai lu 2\u202f000.") and "fichier entier" in avis
    assert "l'outil de comptage lit le fichier entier" in marque


@pytest.mark.parametrize(("combien", "coupe"), [(300, False), (MAX_CSV_LIGNES - 1, False), (MAX_CSV_LIGNES, True), (1200, True)])
def test_un_export_windows_se_lit_jusqu_au_bout_ou_le_dit(tmp_path, combien, coupe):
    chemin = tmp_path / "clients.csv"
    chemin.write_bytes(("Nom;Ville;Reste dû\r\n" + "".join(f"d’Hauteville {r};Gréoux;{r} €\r\n" for r in range(combien))).encode("cp1252"))
    texte = extract_text(chemin)
    assert "d’Hauteville 0 | Gréoux | 0 €" in texte and ("d’Hauteville " + str(combien - 1) + " |" in texte) is not coupe
    _, avis, _ = lire(chemin)
    assert (avis is None) is not coupe and "rows" not in texte
    if coupe:
        assert f"{combien:,}".replace(",", "\u202f") in avis


def test_un_tableur_coupe_aussi_par_le_modele_dit_les_deux(tmp_path):
    chemin = tmp_path / "clients.csv"
    chemin.write_text("Nom;Ville\n" + "\n".join(f"Client {r};Volx" for r in range(3000)), encoding="utf-8")
    _, avis, _ = lire(chemin, plafond=4_000)
    assert avis.startswith("J'ai lu le début de « clients.csv »") and "a 3\u202f000 lignes" in avis


async def test_les_pages_apres_la_centieme_se_lisent_vraiment(client, tmp_path):
    from app.services.memory_tools import execute_read_file

    chemin = pdf(tmp_path / "notice.pdf", [f"Couple de serrage numero {r}" for r in range(1, 131)])
    extrait, avis, marque = lire(chemin)
    assert "les pages 1 à 100 sur 130" in avis and extrait.suite() == {"page": 101} and "page 101" in marque
    async with get_session_context() as session:
        session.add(FileMetadata(id="f1", name="notice.pdf", path=str(chemin), extension=".pdf", size=1000, chunk_count=3, scope="global"))
        await session.commit()
        lue = await execute_read_file({"file_id": "f1", "page": 118}, session, scope="global", llm_config=LOCAL)
        assert "Couple de serrage numero 118" in lue and "Couple de serrage numero 130" in lue and "numero 117" not in lue
        trop = json.loads(await execute_read_file({"file_id": "f1", "page": 140}, session, scope="global", llm_config=LOCAL))
    assert "130 pages" in trop["message"] and "140" in trop["message"]


def _mail(tmp_path, html=False):
    mail = EmailMessage()
    mail["From"], mail["To"], mail["Subject"] = "Zoé Le Goff <zoe@exemple.test>", "atelier@exemple.test", "Cuisine : c'est d'accord"
    mail["Date"] = "Mon, 28 Dec 2026 09:12:00 +0100"
    if html:
        mail.set_content("<p>Oui pour <b>mardi</b> &agrave; 14&nbsp;h</p><style>p{color:red}</style>", subtype="html")
    else:
        mail.set_content("Bonjour,\n\nC'est d'accord pour 3 200 €, mardi à 14 h.\n\nZoé\n")
        mail.add_attachment(pdf(tmp_path / "x.pdf", ["Devis accepte", "scan"]).read_bytes(), maintype="application", subtype="pdf", filename="devis signé.pdf")
        mail.add_attachment(b"\xd0\xcf\x11\xe0", maintype="application", subtype="msword", filename="vieux.doc")
    chemin = tmp_path / "message.eml"
    chemin.write_bytes(bytes(mail))
    return chemin


async def test_un_mail_enregistre_se_lit_avec_ses_pieces(client, tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "validate_file_path", lambda c: Path(c))
    async with get_session_context() as session:
        bloc, erreur = await chat._get_file_context(str(_mail(tmp_path)), session, autoriser_indexation=False)
    assert erreur is None and all(x in bloc for x in (
        "De : Zoé Le Goff <zoe@exemple.test>", "Objet : Cuisine : c'est d'accord", "3 200 €, mardi à 14 h", "[Pièce jointe : devis signé.pdf]", "Devis accepte"))
    assert "[Pièce jointe : vieux.doc]\n[Son contenu n'a pas été lu" in bloc
    assert "Une pièce jointe de « message.eml » contient des pages en image" in bloc.avis_lecture


def test_un_mail_en_html_se_lit_sans_ses_balises(tmp_path):
    texte = extract_text(_mail(tmp_path, html=True))
    assert "Oui pour mardi à 14" in texte and "<b>" not in texte and "color" not in texte


@pytest.mark.parametrize("encodage", ["windows-1252", "iso-8859-1", "x-inconnu"])
def test_un_vieux_mail_garde_ses_accents(tmp_path, encodage):
    chemin = tmp_path / "vieux.eml"
    chemin.write_bytes((f"From: zoe@exemple.test\r\nSubject: =?utf-8?q?R=C3=A9ponse?=\r\nContent-Type: text/plain; charset={encodage}\r\n"
                        "Content-Transfer-Encoding: 8bit\r\n\r\nD'accord, à bientôt.\r\n").encode("cp1252"))
    texte = extract_text(chemin)
    assert "Objet : Réponse" in texte and "D'accord, à bientôt." in texte


def test_un_message_outlook_dit_comment_faire(tmp_path):
    avis = avis_sans_texte(tmp_path / "message.msg")
    assert "Enregistrer sous" in avis and "vide" not in avis


def test_la_photo_d_un_iphone_n_est_pas_un_document_vide(tmp_path):
    avis = avis_sans_texte(tmp_path / "IMG_4521.HEIC")
    assert "JPEG" in avis and "vide" not in avis and "texte brut" not in avis


def test_ce_qui_a_ete_dit_ne_se_repete_pas_a_chaque_message():
    lu, coupe = (chat.ContexteFichier("x", nom="a.pdf", avis_lecture=a) for a in ("La page 2 de « a.pdf » est une image", "J'ai lu les pages 1 à 3 sur 9"))
    chat.taire_l_avis_deja_dit(lu)
    chat.taire_l_avis_deja_dit(coupe)
    assert lu.avis_lecture is None and coupe.avis_lecture is not None
