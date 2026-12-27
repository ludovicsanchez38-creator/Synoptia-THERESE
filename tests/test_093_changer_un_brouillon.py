"""0.93, Plateau (passe 5) : « Ajoute 10 % de remise s'il prend l'année », devis à peine créé. THÉRÈSE dictait une
ligne « Remise » à −50,40 € à saisir dans Devis et factures, où un prix négatif est refusé."""
from app.services.tool_capabilities import capacites_outils


def test_changer_un_brouillon_prepare_un_nouveau_brouillon():
    dites = capacites_outils(["create_invoice", "search_invoices"])
    assert "nouveau brouillon complet" in dites and "l'ancien, par sa référence, reste à supprimer" in dites
    assert "Ne fais jamais saisir une ligne à prix négatif" in dites


def test_sans_facturation_rien_n_est_dit():
    assert "brouillon complet" not in capacites_outils(["read_emails"])
