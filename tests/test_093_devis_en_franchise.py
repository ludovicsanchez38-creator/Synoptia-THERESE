"""0.93 (Plateau, passe 2) : le devis d'une traiteuse en micro-entreprise.

THÉRÈSE demandait « HT ou TTC ? quel taux de TVA ? » à chaque devis, réclamait une
adresse déjà écrite sur le devis précédent, et imprimait chez la cliente une note
interne (« adresse postale non renseignée à ce stade »). Personnes inventées.
"""

import json

import pytest
from app.models.entities import Contact
from app.models.schemas import CreateInvoiceRequest
from app.routers import invoices
from app.services import outils_metier, user_profile
from app.services.invoice_pdf import InvoicePDFGenerator
from app.services.memory_tools import CREATE_CONTACT_TOOL
from app.services.user_profile import UserProfile
from app.services.workspace_tools import execute_workspace_tool
from pypdf import PdfReader

LIGNES = [{"description": "Buffet", "quantity": 80, "unit_price_ht": 45, "tva_rate": 20}]


@pytest.fixture
def profil(monkeypatch):
    def poser(regime):
        fiche = UserProfile(name="Karima Benali", company="Les Tables de Karima", legal_form="micro entreprise", regime_tva=regime)

        async def lire(session, **_):
            return fiche

        monkeypatch.setattr(user_profile, "get_cached_profile", lambda: fiche)
        monkeypatch.setattr(user_profile, "get_user_profile", lire)
        return fiche
    return poser


async def _cliente(session, **champs):
    fiche = Contact(first_name="Claire", last_name="Lopez", **champs)
    session.add(fiche)
    await session.commit()
    return fiche.id


def test_le_modele_connait_le_regime_declare(profil):
    dit = profil("franchise").format_for_llm()
    assert "franchise en base" in dit and "tva_applicable=false" in dit
    assert "TVA" not in profil("normal").format_for_llm()


@pytest.mark.parametrize("regime", ["franchise", "exoneration_formation"])
def test_aucun_brouillon_ne_porte_une_tva_qui_n_est_pas_due(profil, regime):
    profil(regime)
    pret = outils_metier.regime_du_profil({"document_type": "devis", "tva_applicable": True, "lines": LIGNES})
    assert pret["tva_applicable"] is False and pret["lines"][0]["tva_rate"] == 0 and LIGNES[0]["tva_rate"] == 20


def test_une_entreprise_assujettie_garde_ses_taux(profil):
    profil("normal")
    demande = {"document_type": "devis", "lines": LIGNES}
    assert outils_metier.regime_du_profil(demande) is demande


@pytest.mark.parametrize(("regime", "tva", "attendu"), [("normal", False, True), ("franchise", False, False), ("normal", True, False)])
async def test_sans_regime_declare_le_recu_dit_ou_le_choisir(db_session, profil, regime, tva, attendu):
    profil(regime)
    recu = json.loads(await outils_metier.executer_outil_metier("create_invoice", {
        "document_type": "devis", "contact_id": await _cliente(db_session), "tva_applicable": tva, "lines": LIGNES}, db_session, None))
    assert recu["message"].startswith("Brouillon de devis créé dans Devis et factures.")
    assert ("Paramètres, rubrique Profil" in recu["message"]) is attendu


async def test_l_adresse_du_devis_vaut_pour_la_facture(db_session, profil):
    profil("franchise")
    cliente = await _cliente(db_session)
    await outils_metier.executer_outil_metier("create_invoice", {
        "document_type": "devis", "contact_id": cliente, "client_address": "12 rue des Lavandes, 04100 Manosque", "lines": LIGNES}, db_session, None)
    facture = await invoices.create_invoice(CreateInvoiceRequest(contact_id=cliente, document_type="facture", lines=LIGNES), db_session)
    assert facture.client_address == "12 rue des Lavandes, 04100 Manosque"
    assert "12 rue des Lavandes, 04100 Manosque" in await execute_workspace_tool("search_invoices", {"query": "Lopez"}, db_session)


async def test_l_adresse_de_la_fiche_passe_avant(db_session):
    cliente = await _cliente(db_session, address="1 place neuve")
    facture = await invoices.create_invoice(CreateInvoiceRequest(contact_id=cliente, lines=LIGNES), db_session)
    assert facture.client_address == "1 place neuve"


def test_l_outil_ne_reclame_pas_l_adresse_et_dit_ou_vont_les_notes():
    champs = next(o for o in outils_metier.OUTILS_METIER if o["function"]["name"] == "create_invoice")["function"]["parameters"]["properties"]
    assert "quand même le brouillon" in champs["client_address"]["description"] and "client" in champs["notes"]["description"]
    assert "Indispensable" not in CREATE_CONTACT_TOOL["function"]["parameters"]["properties"]["address"]["description"]


@pytest.mark.parametrize(("saisie", "forme"), [
    ("micro entreprise", "EI"), ("Micro-entrepreneur", "EI"), ("auto-entrepreneur", "EI"), ("Entreprise individuelle", "EI"),
    ("ei", "EI"), ("SARL", "SARL"), ("Microtech SAS", "Microtech SAS"), (None, ""),
])
def test_une_micro_entreprise_s_imprime_ei(saisie, forme):
    assert user_profile.forme_juridique(saisie) == forme


def test_le_pdf_porte_ei_et_la_mention_de_franchise(tmp_path, profil):
    chemin = InvoicePDFGenerator(output_dir=str(tmp_path)).generate_invoice_pdf(
        invoice_data={"invoice_number": "DEV-1", "document_type": "devis", "tva_applicable": False, "validite_jours": 30,
                      "issue_date": "2026-12-22T00:00:00", "due_date": "2027-01-21T00:00:00", "status": "draft", "subtotal_ht": 3600.0,
                      "total_tax": 0.0, "total_ttc": 3600.0, "notes": "",
                      "lines": [{"description": "Buffet", "quantity": 80, "unit_price_ht": 45.0, "tva_rate": 0.0, "total_ht": 3600.0, "total_ttc": 3600.0}]},
        contact_data={"name": "Claire Lopez", "company": "", "email": "", "phone": "", "address": "Manosque"},
        user_profile=profil("franchise").__dict__)
    texte = " ".join("".join(page.extract_text() for page in PdfReader(chemin).pages).split())
    assert "Karima Benali EI" in texte and "micro entreprise" not in texte and "art. 293 B" in texte


def _pages(tmp_path, notes, lignes=2):
    detail = [{"description": f"Prestation {i}", "quantity": 2, "unit_price_ht": 180.0, "tva_rate": 0.0, "total_ht": 360.0, "total_ttc": 360.0} for i in range(lignes)]
    chemin = InvoicePDFGenerator(output_dir=str(tmp_path)).generate_invoice_pdf(
        invoice_data={"invoice_number": "DEV-2", "document_type": "devis", "tva_applicable": False, "validite_jours": 30,
                      "issue_date": "2026-12-22T00:00:00", "due_date": "2027-01-21T00:00:00", "status": "draft", "subtotal_ht": 720.0,
                      "total_tax": 0.0, "total_ttc": 720.0, "notes": notes, "lines": detail},
        contact_data={"name": "Claire Lopez", "company": "", "email": "c@clients.test", "phone": "", "address": "Manosque"},
        user_profile={"name": "Karima Benali", "company": "Les Tables de Karima", "legal_form": "EI", "address": "Oraison",
                      "siret": "99988877900009", "regime_tva": "franchise"})
    return ["".join(page.extract_text().split()) for page in PdfReader(chemin).pages]


def test_un_devis_de_deux_lignes_avec_note_tient_sur_une_page(tmp_path):
    assert len(_pages(tmp_path, "Acompte de 30 % à la commande, solde le jour de la prestation, livraison comprise dans un rayon de vingt kilomètres.")) == 1


@pytest.mark.parametrize("lignes", [3, 4, 5, 6, 7])
def test_la_mention_legale_n_est_jamais_seule_en_page_deux(tmp_path, lignes):
    page = next(page for page in _pages(tmp_path, "Acompte à la commande.", lignes) if "Mentionslégales" in page)
    assert "CONDITIONS" in page


async def test_le_premier_message_apres_un_demarrage_connait_le_profil(client):
    """Le profil chiffré n'est pas lu au démarrage : le premier devis partait à 10 % de TVA."""
    from app.models.database import get_session_context

    async with get_session_context() as session:
        await user_profile.set_user_profile(session, UserProfile(name="Karima Benali", regime_tva="franchise"), embed_in_qdrant=False)
    user_profile.set_cached_profile(None)
    try:
        await client.post("/api/chat/send", json={"message": "Aide-moi", "stream": False, "locale_seulement": True})
        lu = user_profile.get_cached_profile()
        assert lu is not None and lu.sans_tva()
    finally:
        user_profile.set_cached_profile(None)
