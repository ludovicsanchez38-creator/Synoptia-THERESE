"""0.93, Plateau (passe 5) : « Ajoute 10 % de remise s'il prend l'année », devis à peine créé. THÉRÈSE dictait une
ligne « Remise » à −50,40 € à saisir dans Devis et factures, où un prix négatif est refusé."""
from app.services.tool_capabilities import capacites_outils


def test_changer_un_brouillon_sans_outil_de_modification_ne_cree_pas_de_double():
    dites = capacites_outils(["create_invoice", "search_invoices"])
    assert "se modifie dans Devis et factures" in dites and "Ne crée jamais de double" in dites
    assert "nouveau brouillon complet" not in dites and "reste à supprimer" not in dites
    assert "Ne fais jamais saisir une ligne à prix négatif" in dites


def test_sans_facturation_rien_n_est_dit():
    assert "brouillon complet" not in capacites_outils(["read_emails"])
    assert "remise_pourcent" not in capacites_outils(["read_emails"])
