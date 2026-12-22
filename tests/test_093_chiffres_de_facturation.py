"""0.93 (chasse) : TVA, chiffre d'affaires, encaissements, retards et export, sur les montants enregistrés.

« Combien de TVA ai-je collectée ? » : 5 001 € annoncés pour 3 406,60 €, parce que la recherche ne donnait que le
TTC. Le classeur pour la comptable avait des colonnes HT et TVA vides, et une relance réclamait des factures qui
n'étaient pas échues. Données inventées.
"""

from datetime import datetime, timedelta

import pytest
from app.models.entities import Contact, Invoice, InvoiceLine
from app.services import tool_confirmations
from app.services.civil_time import date_civile_paris
from app.services.releve_facturation import correspond
from app.services.workspace_tools import execute_workspace_tool

AUJOURDHUI = datetime.combine(date_civile_paris(), datetime.min.time())


async def _client(session, prenom, nom, societe=None):
    contact = Contact(first_name=prenom, last_name=nom, company=societe)
    session.add(contact)
    await session.flush()
    return contact


async def _piece(session, contact, numero, emise, *lignes, genre="facture", statut="sent", echeance=None, payee=None):
    piece = Invoice(
        invoice_number=numero, contact_id=contact.id, client_name=contact.display_name, client_company=contact.company, document_type=genre,
        status=statut, issue_date=emise, due_date=echeance or emise + timedelta(days=30), payment_date=payee,
        subtotal_ht=round(sum(h for h, _, _ in lignes), 2), total_tax=round(sum(t - h for h, t, _ in lignes), 2), total_ttc=round(sum(t for _, t, _ in lignes), 2))
    session.add(piece)
    await session.flush()
    for ht, ttc, taux in lignes:
        session.add(InvoiceLine(invoice_id=piece.id, description="Prestation", quantity=1, unit_price_ht=ht, tva_rate=taux, total_ht=ht, total_ttc=ttc))
    await session.commit()
    return piece


async def _exercice(session):
    """Octobre à décembre 2026, trois taux, un avoir, un brouillon, un devis : 1 730 € HT nets et 171,50 € de TVA."""
    faure, roux = await _client(session, "Lucie", "Faure"), await _client(session, "Étienne", "Roux", "Roux Immobilier")
    await _piece(session, roux, "FACT-2026-001", datetime(2026, 10, 5), (1000, 1100, 10), statut="paid", payee=datetime(2026, 11, 3, 9))
    await _piece(session, faure, "FACT-2026-002", datetime(2026, 11, 12), (300, 360, 20), (100, 105.5, 5.5), statut="paid", payee=datetime(2026, 12, 2))
    await _piece(session, faure, "FACT-2026-003", datetime(2026, 11, 30), (380, 396, 20))
    await _piece(session, faure, "FACT-2026-004", datetime(2026, 12, 1), (50, 60, 20), genre="avoir")
    await _piece(session, roux, "PROV-abc", datetime(2026, 12, 3), (900, 1080, 20), statut="draft")
    await _piece(session, roux, "DEV-2026-001", datetime(2026, 12, 4), (5000, 6000, 20), genre="devis")
    return faure, roux


async def _chercher(session, **arguments):
    return await execute_workspace_tool("search_invoices", arguments, session, conversation_id=arguments.pop("fil", None))


async def test_la_tva_et_le_ht_d_une_periode_se_lisent(db_session):
    await _exercice(db_session)
    lu = await _chercher(db_session, du="2026-10-01", au="2026-12-31")
    net = next(ligne for ligne in lu.splitlines() if ligne.startswith("Facturé net"))
    assert "1901.50 EUR TTC (1730.00 HT, TVA 171.50)" in net
    assert "5,5 % : 5.50 sur 100.00 HT" in net and "10 % : 100.00 sur 1000.00 HT" in net and "20 % : 66.00 sur 630.00 HT" in net
    assert "2026-10 : 1 pièce, 1100.00 EUR TTC" in lu and "2026-11 : 2 pièces, 861.50 EUR TTC" in lu


async def test_l_avoir_se_deduit_meme_si_la_recherche_dit_facture(db_session):
    """Le modèle demande les « factures » du trimestre ; écarter l'avoir gonflait la TVA de 10 €."""
    await _exercice(db_session)
    lu = await _chercher(db_session, du="2026-10-01", au="2026-12-31", document_type="facture")
    assert "1901.50 EUR TTC (1730.00 HT, TVA 171.50)" in lu


async def test_un_mois_ne_compte_que_ce_mois(db_session):
    await _exercice(db_session)
    lu = await _chercher(db_session, du="2026-11-01", au="2026-11-30", document_type="facture")
    assert lu.startswith("2 document(s)") and "861.50 EUR TTC" in lu and "FACT-2026-001" not in lu


async def test_ce_qui_est_encaisse_se_lit_a_la_date_du_paiement(db_session):
    await _exercice(db_session)
    lu = await _chercher(db_session, du="2026-11-01", au="2026-11-30", date_de="paiement")
    assert lu.startswith("1 document(s)") and "FACT-2026-001" in lu and "payée le 2026-11-03" in lu


async def test_le_retard_se_lit_a_l_echeance_et_pas_au_mot_garde_en_base(db_session):
    faure = await _client(db_session, "Lucie", "Faure")
    await _piece(db_session, faure, "FACT-A", AUJOURDHUI - timedelta(days=40), (100, 120, 20), echeance=AUJOURDHUI - timedelta(days=10))
    await _piece(db_session, faure, "FACT-B", AUJOURDHUI, (200, 240, 20), echeance=AUJOURDHUI + timedelta(days=30))
    await _piece(db_session, faure, "FACT-C", AUJOURDHUI - timedelta(days=30), (300, 360, 20), echeance=AUJOURDHUI)
    en_retard = await _chercher(db_session, statut="en_retard")
    assert "FACT-A" in en_retard and "FACT-B" not in en_retard and "FACT-C" not in en_retard
    toutes = await _chercher(db_session, query="Mme Faure")
    assert "statut : en retard" in toutes and "10 jours de retard" in toutes and toutes.count("(pas encore échue)") == 2
    encours = await execute_workspace_tool("invoice_totals", {}, db_session)
    assert '"nombre_en_retard": 1' in encours, "une facture due aujourd’hui n’est pas en retard"
    assert '"par_client": [{"client": "Lucie Faure", "devise": "EUR", "reste_du_ttc": 720.0, "dont_en_retard_ttc": 120.0}]' in encours


async def test_un_devis_retrouve_donne_ses_lignes_et_son_taux(db_session):
    """« Fais une facture d'acompte de 30 % sur le devis de Mme Rolland » redemandait le taux de TVA."""
    await _exercice(db_session)
    lu = await _chercher(db_session, query="DEV-2026-001")
    assert "Prestation : 1 × 5000 HT, TVA 20 %, 5000.00 HT, 6000.00 TTC" in lu and "valable jusqu’au 2027-01-03" in lu


async def test_un_brouillon_n_est_pas_dit_emis(db_session):
    await _exercice(db_session)
    lu = await _chercher(db_session, statut="brouillon")
    assert "jamais émise" in lu and "émise le" not in lu and "à ne jamais citer" in lu


@pytest.mark.parametrize("demande", ["etienne roux", "Roux Étienne", "M. Roux", "la facture 7", "roux immobilier", "FACT-2026-007", "2026-007"])
async def test_un_client_se_retrouve_avec_ses_mots(db_session, demande):
    roux = await _client(db_session, "Étienne", "Roux", "Roux Immobilier")
    piece = await _piece(db_session, roux, "FACT-2026-007", datetime(2026, 11, 1), (100, 120, 20))
    assert correspond(piece, roux, demande)
    assert not correspond(piece, roux, "Faure") and not correspond(piece, roux, "facture 17") and not correspond(piece, roux, "%")


async def test_une_date_illisible_se_dit(db_session):
    assert "AAAA-MM-JJ" in await _chercher(db_session, du="novembre")


async def test_l_export_porte_toutes_les_pieces_sans_les_recopier(db_session):
    _, roux = await _exercice(db_session)
    for rang in range(15):
        await _piece(db_session, roux, f"FACT-2026-1{rang:02d}", datetime(2026, 12, 10), (100, 120, 20))
    lu = await _chercher(db_session, du="2026-10-01", au="2026-12-31", document_type="facture", fil="fil-export")
    assert lu.startswith("20 document(s)") and "dont 1 avoir à déduire" in lu
    assert "ces 19 factures et avoirs émis" in lu and "[[pieces:1]]" in lu and "[[pieces:2]]" in lu, "le brouillon attend à part"
    appel = {"format": "xlsx", "title": "Factures", "content": "## Factures\n[[pieces:1]]"}
    assert tool_confirmations.refus_de_document(appel, conversation_id="fil-export") is None
    contenu = tool_confirmations.canoniser_arguments("generate_document", appel, conversation_id="fil-export")["content"]
    assert "| 05/10/2026 | FACT-2026-001 | Facture | Étienne Roux | 1000.00 |" in contenu and contenu.count("FACT-2026-") == 19
    assert "| 01/12/2026 | FACT-2026-004 | Avoir | Lucie Faure | -50.00 |" in contenu
    assert "=SUM(E2:E20)" in contenu and "TVA 5,5 %" in contenu and "PROV-" not in contenu
    assert "search_invoices" in str(tool_confirmations.refus_de_document(appel, conversation_id="autre-fil"))


async def test_le_meme_tableau_se_lit_dans_un_pdf(db_session, tmp_path):
    """Dans un PDF, le tableau du classeur sortait en barres et en « =SUM(E2:E8) »."""
    from app.services.skills.base import SkillParams
    from app.services.skills.pdf_generator import PdfSkill
    from pypdf import PdfReader

    await _exercice(db_session)
    await _chercher(db_session, du="2026-10-01", au="2026-12-31", fil="fil-pdf")
    appel = {"format": "pdf", "title": "Factures du trimestre", "content": "[[pieces:1]]"}
    contenu = tool_confirmations.canoniser_arguments("generate_document", appel, conversation_id="fil-pdf")["content"]
    assert "=SUM" not in contenu
    rendu = await PdfSkill(tmp_path).execute(SkillParams(title="Factures du trimestre", content=contenu))
    texte = " ".join((PdfReader(rendu.file_path).pages[0].extract_text() or "").split())
    assert "|" not in texte and "1 730,00 €" in texte and "1 901,50 €" in texte and "FACT-2026-004 (avoir)" in texte
    assert "5,5 % 100,00 € 5,50 €" in texte


@pytest.mark.parametrize(("formule", "attendu"), [
    ("=MAX(0,Paramètres!$B$2-C2)", "#,##0"), ("=MAX(0,TODAY()-C2)", "#,##0"), ("=MAX(C2-B2,0)", "#,##0"), ("=MAX(B2,C2)", "DD/MM/YYYY"), ("=MIN(B2:C2)", "DD/MM/YYYY"),
])
async def test_des_jours_de_retard_ne_s_affichent_pas_en_date(tmp_path, formule, attendu):
    from app.services.skills.base import SkillParams
    from app.services.skills.xlsx_generator import XlsxSkill
    from openpyxl import load_workbook

    rendu = await XlsxSkill(tmp_path).execute(SkillParams(title="Impayés", content=(
        f"## Impayés\n| Client | Émise | Échéance | Montant TTC (€) | Calcul |\n|---|---|---|---|---|\n| Faure | 18/10/2026 | 17/11/2026 | 696 | {formule} |\n\n"
        "## Paramètres\n| Nom | Valeur |\n|---|---|\n| Date de référence | 22/12/2026 |\n")))
    feuille = load_workbook(rendu.file_path).worksheets[0]
    assert [c.number_format for rangee in feuille.iter_rows() for c in rangee if c.data_type == "f"] == [attendu]


async def test_rien_encaisse_se_dit_avec_ce_qui_attend(db_session):
    """« Combien j'ai gagné cette année ? » : « je n'ai trouvé aucune facture », alors que deux brouillons attendaient."""
    from app.routers.chat import _message_recherche_vide

    faure = await _client(db_session, "Lucie", "Faure")
    await _piece(db_session, faure, "PROV-1", datetime(2026, 12, 3), (437.5, 437.5, 0), statut="draft")
    await _piece(db_session, faure, "PROV-2", datetime(2026, 12, 4), (500, 500, 0), statut="draft")
    lu = await _chercher(db_session, du="2026-01-01", au="2026-12-31", date_de="paiement")
    assert "0,00" in lu and "2 factures (brouillon), 937.50 EUR TTC" in lu
    assert _message_recherche_vide("search_invoices", lu) is None, "la réponse reste au modèle, chiffres en main"
    assert _message_recherche_vide("search_invoices", await _chercher(db_session, query="Dupont")), "un nom introuvable garde sa phrase"


async def test_ce_qui_reste_a_encaisser_signale_les_factures_jamais_emises(db_session):
    faure = await _client(db_session, "Lucie", "Faure")
    await _piece(db_session, faure, "PROV-1", datetime(2026, 12, 3), (437.5, 437.5, 0), statut="draft")
    encours = await execute_workspace_tool("invoice_totals", {}, db_session)
    assert '"encours_ttc": 0' in encours and '"factures_en_brouillon": {"nombre": 1, "total_ttc_par_devise": {"EUR": 437.5}' in encours


async def test_un_tableau_de_devis_parle_de_validite(db_session):
    faure = await _client(db_session, "Lucie", "Faure")
    for rang in range(2):
        await _piece(db_session, faure, f"DEV-2026-00{rang}", datetime(2026, 12, 3), (400, 480, 20), genre="devis")
    await _chercher(db_session, document_type="devis", fil="fil-devis")
    contenu = tool_confirmations.canoniser_arguments(
        "generate_document", {"format": "xlsx", "title": "Devis", "content": "[[pieces:1]]"}, conversation_id="fil-devis")["content"]
    lignes = [ligne for ligne in contenu.splitlines() if ligne.startswith("|")]
    assert "Valable jusqu’au" in lignes[0] and "Payée le" not in contenu and len({ligne.count("|") for ligne in lignes}) == 1
