"""0.93 (Plateau, passe 6) : « Un devis pour les vœux de la mairie, 2,80 € par personne » demandait combien de personnes,
en proposant 50, 100, 150 ou 200. Le mail de la mairie, reçu l'avant-veille, disait 120."""
import pytest
from app.services.tool_capabilities import capacites_outils


@pytest.mark.parametrize(("outils", "attendu"), [(["create_invoice", "read_emails"], True), (["create_invoice"], False), (["read_emails"], False)])
def test_un_devis_cherche_ce_qui_manque_dans_le_mail_du_client(outils, attendu):
    assert ("Lis d'abord le dernier mail de ce client" in capacites_outils(outils)) is attendu
