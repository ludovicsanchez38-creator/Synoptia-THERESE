"""0.93 (Plateau, passe 8) : « Fais suivre la facture du verrier à ma comptable » : « ouvre-le dans Mail », pour un message sans pièce jointe."""
from app.services.tool_capabilities import capacites_outils


def test_un_mail_sans_piece_jointe_se_fait_suivre_par_l_outil():
    lu = capacites_outils(["read_emails", "send_email"])
    consigne = next(ligne for ligne in lu.splitlines() if "fais suivre la facture" in ligne)
    assert "send_email" in consigne and "Pièces jointes" in consigne and "mot pour mot" in consigne
