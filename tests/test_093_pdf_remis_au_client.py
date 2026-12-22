"""0.93 (chasse) : ce qui s'imprime sur la pièce que le client reçoit.

« Statut : Brouillon » sur le devis à signer, « Paiement à 30 jours » sous une échéance à 15 jours, un devis de
deux lignes remisées réparti sur deux pages : trois façons de devoir refaire la pièce. Données inventées.
"""

import pytest
from app.services import brouillon_facture
from app.services.invoice_pdf import InvoicePDFGenerator
from pypdf import PdfReader

PROFIL = {"name": "Ada Fictive", "company": "Électricité Inventée", "address": "1 rue des Essais, 04000 Digne", "legal_form": "SARL",
          "share_capital": "8000", "siret": "73282932000074", "tva_intra": "FR44732829320"}


async def _pdf(client, monkeypatch, tmp_path, *, modifier=None, statut=None, **piece):
    monkeypatch.setattr("app.routers.invoices._get_invoice_output_dir", lambda session: _dossier(tmp_path))
    assert (await client.post("/api/config/profile", json=PROFIL)).status_code == 200
    contact = (await client.post("/api/memory/contacts", json={"last_name": "Rolland", "address": "8 rue de la Mairie, Peipin"})).json()
    lignes = piece.pop("lines", [{"description": "Pose", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20}])
    cree = await client.post("/api/invoices", json={"contact_id": contact["id"], "lines": lignes, **piece})
    assert cree.status_code == 200, cree.text
    identifiant = cree.json()["id"]
    if modifier:
        identifiant = await modifier(identifiant)
    if statut:
        assert (await client.put(f"/api/invoices/{identifiant}", json={"status": statut})).status_code == 200
    rendu = await client.get(f"/api/invoices/{identifiant}/pdf")
    assert rendu.status_code == 200, rendu.text
    pages = PdfReader(rendu.json()["pdf_path"]).pages
    return len(pages), " ".join(" ".join((page.extract_text() or "").split()) for page in pages)


async def _dossier(chemin):
    return str(chemin)


async def test_un_devis_a_remettre_ne_dit_pas_brouillon(client, monkeypatch, tmp_path):
    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="devis")
    assert "DEVIS" in texte and "Brouillon" not in texte and "Statut" not in texte


async def test_une_facture_jamais_emise_le_dit_toujours(client, monkeypatch, tmp_path):
    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="facture")
    assert "Brouillon, numéro à l'émission" in texte


@pytest.mark.parametrize(("echeance", "attendu"), [
    ("2026-12-15", "Paiement au plus tard le 15/12/2026."), ("2027-02-01", "Paiement au plus tard le 01/02/2027."),
    ("2026-12-01", "Paiement à réception de la facture."), ("2026-12-31", "Paiement à 30 jours"),
])
async def test_le_reglement_suit_l_echeance(client, monkeypatch, tmp_path, echeance, attendu):
    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="facture", issue_date="2026-12-01", due_date=echeance)
    assert attendu in texte
    assert ("Paiement à 30 jours" in texte) == (echeance == "2026-12-31")


async def test_une_facture_convertie_dont_l_echeance_change_ne_se_contredit_pas(client, monkeypatch, tmp_path):
    async def convertir(devis):
        facture = (await client.post(f"/api/invoices/{devis}/convert-to-invoice", json={"payment_terms": "30 jours"})).json()
        assert (await client.put(f"/api/invoices/{facture['id']}", json={"due_date": "2028-01-10"})).status_code == 200
        return facture["id"]

    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="devis", modifier=convertir)
    assert "Paiement au plus tard le 10/01/2028, par Virement bancaire." in texte and "à 30 jours" not in texte


@pytest.mark.parametrize(("notes", "par_defaut"), [("Acompte de 30 % à la commande, solde à la fin du chantier.", False), ("Accès par la cour.", True)])
async def test_un_devis_qui_dit_son_reglement_ne_dit_pas_aussi_30_jours(client, monkeypatch, tmp_path, notes, par_defaut):
    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="devis", notes=notes)
    assert notes in texte and ("Paiement à 30 jours" in texte) == par_defaut


@pytest.mark.parametrize("note", ["", "Travaux prévus fin janvier."])
async def test_un_devis_remise_a_deux_taux_tient_sur_une_page(client, monkeypatch, tmp_path, note):
    prets, _ = brouillon_facture.preparer({"document_type": "devis", "lines": [
        {"description": "Pose d'une borne de recharge", "quantity": 1, "unit_price_ht": 1290, "tva_rate": 5.5},
        {"description": "Tirage de câble", "quantity": 1, "unit_price_ht": 380, "tva_rate": 20},
        {"description": "Remise de 10 % sur la pose et le câble", "quantity": 1, "unit_price_ht": -167, "tva_rate": 20}]})
    pages, texte = await _pdf(client, monkeypatch, tmp_path, document_type="devis", lines=prets["lines"], due_date="2027-01-31", notes=note)
    assert pages == 1 and "remise de 10 % : -129,00 €" in texte.replace("\xa0", " ") and "1 635,26 €" in texte.replace("\xa0", " ")


def test_un_long_devis_garde_son_dessin(tmp_path):
    """Resserrer ne sert qu'à éviter une seconde page presque vide."""
    lignes = [{"description": f"Prestation {r}", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20, "total_ht": 100, "total_ttc": 120} for r in range(25)]
    chemin = InvoicePDFGenerator(output_dir=str(tmp_path)).generate_invoice_pdf(
        invoice_data={"invoice_number": "DEV-1", "document_type": "devis", "issue_date": "2026-12-22", "due_date": "2027-01-21", "status": "sent",
                      "tva_applicable": True, "subtotal_ht": 2500, "total_tax": 500, "total_ttc": 3000, "notes": "", "lines": lignes},
        contact_data={"name": "Bob"}, user_profile=PROFIL)
    assert len(PdfReader(chemin).pages) == 2


async def test_une_note_de_reglement_ne_cotoie_pas_30_jours_sur_une_facture(client, monkeypatch, tmp_path):
    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="facture", notes="Payable à réception.", issue_date="2026-12-01", due_date="2026-12-31")
    assert "Paiement à 30 jours" not in texte and "Paiement au plus tard le 31/12/2026." in texte


def _hauteurs(chemin):
    """Position des « Total TTC » et « CONDITIONS » : la page où ils tombent."""
    return [page.extract_text() or "" for page in PdfReader(chemin).pages]


@pytest.mark.parametrize("mots", [0, 12, 25, 40, 60, 90])
def test_une_piece_tient_sur_une_page_ou_garde_son_dessin(tmp_path, mots):
    """Une facture finale longue se resserrait ET partait en page 2. On compare au même dessin sans resserrement."""
    from app.services import invoice_pdf

    texte = "Pose d'une borne " + "avec toutes ses fournitures " * (mots // 4)
    lignes = [{"description": texte, "quantity": 1, "unit_price_ht": 100, "tva_rate": t, "total_ht": 100, "total_ttc": 100 + t} for t in (5.5, 20)]
    donnees = {"invoice_number": f"FACT-{mots}", "document_type": "facture", "issue_date": "2026-12-22", "due_date": "2027-01-21", "status": "sent",
               "tva_applicable": True, "subtotal_ht": 200, "total_tax": 25.5, "total_ttc": 225.5, "notes": "Facture finale, acompte déduit.", "lines": lignes}

    def sortir(dossier):
        return InvoicePDFGenerator(output_dir=str(tmp_path / dossier)).generate_invoice_pdf(invoice_data=donnees, contact_data={"name": "Bob"}, user_profile=PROFIL)

    pages = _hauteurs(sortir("resserre"))
    ordinaire, invoice_pdf._tenir_sur_une_page = invoice_pdf._tenir_sur_une_page, lambda *a: None
    try:
        aerees = _hauteurs(sortir("aere"))
    finally:
        invoice_pdf._tenir_sur_une_page = ordinaire
    assert len(pages) == 1 or pages == aerees


@pytest.mark.parametrize(("note", "neant"), [("Escompte de 3 % en cas de paiement comptant.", False), ("Accès par la cour.", True)])
@pytest.mark.parametrize("converti", [False, True])
async def test_un_escompte_accorde_n_est_pas_dementi(client, monkeypatch, tmp_path, note, neant, converti):
    async def convertir(devis):
        return (await client.post(f"/api/invoices/{devis}/convert-to-invoice")).json()["id"]

    _, texte = await _pdf(client, monkeypatch, tmp_path, document_type="devis", notes=note, modifier=convertir if converti else None)
    assert note in texte and ("Escompte pour paiement anticipé : néant" in texte) == neant


@pytest.mark.parametrize(("genre", "attendu"), [("avoir", False), ("facture", True)])
def test_un_avoir_n_a_pas_d_echeance(tmp_path, genre, attendu):
    chemin = InvoicePDFGenerator(output_dir=str(tmp_path)).generate_invoice_pdf(
        invoice_data={"invoice_number": "FACT-1", "document_type": genre, "issue_date": "2026-12-22", "due_date": "2027-01-21", "status": "sent",
                      "tva_applicable": True, "subtotal_ht": 100, "total_tax": 20, "total_ttc": 120, "notes": "", "lines": [
                          {"description": "Geste commercial", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20, "total_ht": 100, "total_ttc": 120}]},
        contact_data={"name": "Bob"}, user_profile=PROFIL)
    texte = PdfReader(chemin).pages[0].extract_text() or ""
    assert ("échéance" in texte) == attendu and ("21/01/2027" in texte) == attendu
