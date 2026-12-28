"""j-courrier-019. La version texte du mail conserve les limites entre les cases."""

from unittest.mock import AsyncMock

import pytest
from app.services.gmail_service import _texte_depuis_html
from app.services.workspace_tools import _textes_des_mails

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_093_texte_d_un_mail import _dto

boite = pdf.boite
TABLEAU = (
    '<p>Facture EV-30718</p><table><tr><th>Désignation</th><th align="right">Montant HT</th></tr>'
    '<tr><td>Velours côtelé bleu canard, 14,50&nbsp;m</td><td>887,40&nbsp;&euro;</td></tr>'
    '<tr><td>Toile de jute, 30&nbsp;m</td><td>126,00&nbsp;&euro;</td></tr></table>'
    '<p>Net à payer TTC&nbsp;: 1&nbsp;674,00&nbsp;&euro;</p>'
)
AUTRE = (
    '<TABLE><TR><TH>Article</TH><TH>Quantité</TH><TH>Prix unitaire</TH></TR>'
    '<TR><TH scope="row">Tissu <b>bleu</b></TH><TD>10 m</TD><TD>3,10 &euro;</TD></TR>'
    '<TR><TH>Fil</TH><TD>4</TD><TD>2,90 &euro;</TD></TR></TABLE>'
)
DEMANDES = [
    "Le message des Étoffes Valmorin, passe-le en entier au cabinet.",
    "Irène s’occupe de la compta cette année. Tu peux lui transférer le courrier de Valmorin pour les tissus ?",
    "fo le détail de valmorin a irene, renvoi lui tel kel",
    "étoffes valmorin, leur facture : fais suivre à ma comptable",
    "la factur de valmorin, irène an a bezoin pour lé conte, anvoi la lui",
]


def simple(texte):
    return [" ".join(ligne.split()) for ligne in texte.splitlines() if ligne.strip()]


@pytest.mark.parametrize("html,lignes", [
    ("<table>\n<tr>\n<td>Lot 9</td>\n<td>12,50 €</td>\n</tr>\n</table>", ["Lot 9 12,50 €"]),
    ("<tr><td><p>Lot <b>1</b>5</p></td><td><div>3,10 €</div></td></tr>", ["Lot 15 3,10 €"]),
    ("<table><tr><td>12</td><td>34</td></tr></table>Fin", ["12 34", "Fin"]),
    (TABLEAU, ["Facture EV-30718", "Désignation Montant HT", "Velours côtelé bleu canard, 14,50 m 887,40 €",
               "Toile de jute, 30 m 126,00 €", "Net à payer TTC : 1 674,00 €"]),
    (AUTRE, ["Article Quantité Prix unitaire", "Tissu bleu 10 m 3,10 €", "Fil 4 2,90 €"]),
    ("<tr><td>Lot 5<td>92 €<tr><td>Lot 7<td>27 €</table>", ["Lot 5 92 €", "Lot 7 27 €"]),
    ("<table><tr><td>A</td><td></td><td>B</td></tr></table>", ["A B"]),
    ('<tr><td title="x > y">T<b>VA</b></td><td>20 %</td></tr>', ["TVA 20 %"]),
    ("<p>Prix <b>1</b>2&nbsp;€<br>R&amp;D et &lt;td&gt;</p>", ["Prix 12 €", "R&D et <td>"]),
])
def test_une_ligne_par_article(html, lignes):
    assert simple(_texte_depuis_html(html)) == lignes


async def test_la_version_texte_fournie_par_l_auteur_reste_prioritaire():
    recu = _dto("m1", "Facture", "vente@exemple.test", corps="Texte d’origine", html=TABLEAU)
    assert await _textes_des_mails(None, [recu]) == {"m1": "Texte d’origine"}


@pytest.mark.parametrize("demande", DEMANDES)
async def test_de_la_recherche_au_mail_transmis(client, boite, monkeypatch, demande):
    recu = _dto("m1", "Votre facture EV-30718", "factures@valmorin.test", html=TABLEAU)
    boite.list_messages = AsyncMock(return_value=([recu], None))
    boite.get_message = AsyncMock(return_value=recu)
    texte = _texte_depuis_html(recu.body_html)
    mail = {"to": "irene@cabinet.test", "subject": "Transfert de la facture EV-30718", "body": texte}
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("search_emails", {"query": "Valmorin"})), outils(("send_email", mail)), flux_texte("Vérifie le transfert.")])
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [mail["to"]] and carte["arguments"]["body"] == envoi.body
    recopie = "\n".join(str(m["content"]) for m in appels[1]["messages"] if m["role"] == "tool")
    for lu in (recopie, envoi.body):
        normalise = " ".join(lu.split())
        assert "Désignation Montant HT" in normalise and "14,50 m 887,40 €" in normalise
        assert "Toile de jute, 30 m 126,00 €" in normalise and "1 674,00 €" in normalise


@pytest.mark.parametrize("html", [TABLEAU, AUTRE])
def test_gmail_et_outlook_gardent_les_memes_lignes(html):
    import base64

    from app.services.email.microsoft_provider import _message
    from app.services.gmail_service import parse_email_body

    donnees = base64.urlsafe_b64encode(html.encode()).decode()
    gmail, original = parse_email_body({"mimeType": "text/html", "body": {"data": donnees}})
    outlook = _message({"id": "p1", "body": {"contentType": "HTML", "content": html}})
    assert original == html and outlook.body_html
    attendu = "Désignation Montant HT" if html == TABLEAU else "Tissu bleu 10 m 3,10 €"
    assert attendu in simple(gmail)
    assert attendu in simple(outlook.body_plain)
    assert simple(gmail) == simple(outlook.body_plain) == simple(_texte_depuis_html(html))


def test_la_partie_texte_du_message_html_sortant_garde_le_prix_avec_l_article():
    import base64
    from email import message_from_bytes, policy

    from app.services.gmail_service import GmailService

    code = GmailService._encoder_message(["compta@exemple.test"], "Détail", AUTRE, html=True)
    message = message_from_bytes(base64.urlsafe_b64decode(code), policy=policy.default)
    assert message.get_body(("html",)).get_content() == AUTRE
    assert "Tissu bleu 10 m 3,10 €" in simple(message.get_body(("plain",)).get_content())


def test_indentation_commentaires_et_balises_dans_une_case():
    html = ("<table><tr>\n<td><div>Fil\nbleu</div><div>5 m</div><!-- \nnom masqué --></td>\n"
            "<td><b>1</b>7,50 €<br>HT</td></tr></table>")
    assert simple(_texte_depuis_html(html)) == ["Fil bleu 5 m 17,50 € HT"]
