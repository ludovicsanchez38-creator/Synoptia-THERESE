"""B1 et j-factures-002. Seule la carte du mail peut émettre puis envoyer le PDF.

Le formulaire et la route directe ne valent jamais accord. Le téléchargement
reste disponible quand on préfère envoyer soi-même.
"""


class TestLeChatNOrientePlusVersUneVueQuiNEnvoiePas:
    def test_le_guidage_de_l_outil_ne_promet_pas_la_vue_facturation(self):
        from app.services.workspace_tools import SEARCH_INVOICES_TOOL

        description = SEARCH_INVOICES_TOOL["function"]["description"]
        assert "oriente vers la vue Facturation" not in description, (
            "la vue Facturation n'envoie pas non plus : l'orientation est un "
            "cul-de-sac de plus"
        )
        assert "impossible sans accord" in description
        assert "piece_facturation" in description and "send_email" in description
        assert "ne prouve pas l’envoi" in description

    def test_le_resultat_de_recherche_dit_le_vrai_repli(self):
        import inspect

        from app.services import workspace_tools

        source = inspect.getsource(workspace_tools._search_invoices)
        assert "ouvre la vue Facturation, sélectionne le" not in source, (
            "ce texte décrit un parcours d'envoi qui n'aboutit pas"
        )

    def test_la_route_d_envoi_dit_ce_qu_il_faut_faire(self):
        """Le 501 reste, mais son message doit être actionnable."""
        import inspect

        from app.routers import invoices

        source = inspect.getsource(invoices.send_invoice_by_email)
        assert "501" in source and "conversation" in source
        assert "Télécharge le PDF" in source or "telecharge" in source.lower()
