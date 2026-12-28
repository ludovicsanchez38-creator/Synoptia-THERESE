"""L'addition du modèle est refaite avant la carte, dans un Word, un PDF, un Excel ou un PowerPoint. Données inventées.

Avant : « Total HT 560,50 € » sous trois lignes qui font 550,50 €, la carte se posait et le fichier partait, sans un mot."""
import random
from decimal import ROUND_HALF_UP, Decimal

import pytest
from app.services.skills import init_skills
from app.services.skills.additions import addition_a_revoir, additions_fausses

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils

JUSTES = {
    "devis": "| Poste | Qté | PU HT | Total HT |\n|---|---|---|---|\n| Prise | 12 | 8,50 € | 102,00 € |\n| Câble | 85 m | 1,42 € | 120,70 € |\n| Total HT | | | 222,70 € |\n| TVA 10 % | | | 22,27 € |\n| **Total TTC** | | | **244,97 €** |",
    "deux TVA": "| Poste | Montant |\n|---|---|\n| Pose | 1 000 € |\n| Benne | 200 € |\n| Total HT | 1 200 € |\n| TVA 10 % | 100 € |\n| TVA 20 % | 40 € |\n| Total TTC | 1 340 € |",
    "remise et acompte": "| Poste | Montant |\n|---|---|\n| Site | 2 400 € |\n| Logo | 650 € |\n| Total HT | 3 050 € |\n| Remise 10 % | - 305 € |\n| Net HT | 2 745 € |\n| TVA 20 % | 549 € |\n| Total TTC | 3 294 € |\n| Acompte 30 % | 988,20 € |\n| Net à payer | 2 305,80 € |",
    "remise sans signe": "| Poste | Montant |\n|---|---|\n| Site | 2 400 € |\n| Logo | 650 € |\n| Total HT | 3 050 € |\n| Remise | 305 € |\n| Net HT | 2 745 € |",
    "sous-totaux": "| Mois | CA |\n|---|---|\n| Janvier | 100 |\n| Février | 200 |\n| Sous-total T1 | 300 |\n| Mars | 50 |\n| Avril | 60 |\n| Sous-total T2 | 110 |\n| Total | 410 |",
    "ce n'est pas une somme": "| Élément | Valeur |\n|---|---|\n| Capital emprunté | 18 000 € |\n| Mensualité | 1 539,29 € |\n| Total remboursé | 18 471,43 € |",
    "fiche verticale": "| | |\n|---|---|\n| Quantité | 12 |\n| Prix unitaire | 8,50 |\n| Total | 102 |",
    "une moyenne au pied": "| Mois | Courses | Panier moyen |\n|---|---|---|\n| Mai | 10 | 12 € |\n| Juin | 20 | 9 € |\n| Total | 30 | 10 € |",
    "un prix en mots": "| Coupe | Prix |\n|---|---|\n| Femme | 38 € |\n| Mèches | à partir de 85 € |\n| Total | 200 € |",
    "dont TVA": "| Poste | Prix TTC |\n|---|---|\n| Soin | 62 € |\n| Massage | 55 € |\n| Total TTC | 117 € |\n| Dont TVA 20 % | 19,50 € |",
    "une chute": "| Poste | Quantité | Chute | Prix | Total |\n|---|---|---|---|---|\n| Tuiles | 145 | 8 % | 28,50 | 4 463,10 |\n| Total | | | | 4 463,10 |",
    "trois colonnes": "| Poste | HT | TVA | TTC |\n|---|---|---|---|\n| A | 100,00 € | 20,00 € | 120,00 € |\n| B | 33,33 € | 6,67 € | 40,00 € |\n| Total | 133,33 € | 26,67 € | 160,00 € |",
    "un résultat négatif": "| Mois | Ventes | Achats | Résultat |\n|---|---|---|---|\n| Mai | 9 800 | 4 300 | 5 500 |\n| Août | 2 800 | 3 100 | -300 |\n| Total | 12 600 | 7 400 | 5 200 |",
    "une liste": "- Bois : 120 €\n- Colle : 30,50 €\n- Pose : 400 €\n\n**Total : 550,50 €**",
    "un forfait": "- Coupe : 38 €\n- Couleur : 65 €\n- Brushing : 25 €\n\nForfait total : 120 €",
    "un total de deux cases": "| Poste | Quantité | Prix | Total |\n|---|---|---|---|\n| Camion | 1 | 380 | 380 |\n| Cartons | 40 | 2 | 80 |\n| Total | 460 |",
    "des formules": "| Poste | Prix |\n|---|---|\n| A | 12 |\n| B | 3 |\n| Total | =SUM(B2:B3) |",
}
LIGNES = "| Poste | Montant HT |\n|---|---|\n| Bois | 120,00 € |\n| Colle | 30,50 € |\n| Pose | 400,00 € |\n"
FAUX = {
    "total": (LIGNES + "| Total HT | 560,50 € |\n| TVA 20 % | 112,10 € |\n| Total TTC | 672,60 € |", "« Total HT » dit 560,50, ses lignes font 550,50"),
    "TVA": (LIGNES + "| Total HT | 550,50 € |\n| TVA 20 % | 101,10 € |\n| Total TTC | 651,60 € |", "« TVA 20 % » dit 101,10, 20 % de 550,50 font 110,10"),
    "TTC": (LIGNES + "| Total HT | 550,50 € |\n| TVA 20 % | 110,10 € |\n| Total TTC | 670,60 € |", "« Total TTC » dit 670,60, ses lignes font 660,60"),
    "produit": ("| Poste | Quantité | Prix unitaire (€) | Total (€) |\n|---|---|---|---|\n| Prise | 12 | 8,50 | 102,00 |\n| Câble | 85 | 1,42 | 122,70 |\n| Total | | | 224,70 |", "85 × 1,42 font 120,70, « Câble » dit 122,70"),
    "total de deux cases": ("| Poste | Quantité | Prix | Total |\n|---|---|---|---|\n| Camion | 1 | 380 | 380 |\n| Cartons | 40 | 2 | 80 |\n| Total | 470 |", "« Total » dit 470, ses lignes font 460"),
    "liste": ("- Bois : 120 €\n- Colle : 30,50 €\n- Pose : 400 €\n\n**Total : 560,50 €**", "« Total » dit 560,50, ses lignes font 550,50"),
}


@pytest.mark.parametrize("cas", JUSTES)
def test_un_tableau_juste_n_est_jamais_accuse(cas):
    assert additions_fausses(JUSTES[cas]) == []


@pytest.mark.parametrize("cas", FAUX)
def test_une_erreur_se_dit_avec_le_bon_chiffre(cas):
    contenu, dit = FAUX[cas]
    assert additions_fausses(contenu)[0] == dit
    assert addition_a_revoir(contenu).startswith("DOCUMENT À REVOIR : " + dit)


def _cent(x):
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _fr(x):
    return f"{x:,.2f}".replace(",", " ").replace(".", ",") + " €"


def test_six_cents_devis_au_hasard():
    r = random.Random(28)
    for _ in range(600):
        lignes = [(Decimal(r.choice(["1", "2", "3", "8", "12", "1.5", "7.25"])), _cent(Decimal(r.randint(100, 90000)) / 100)) for _ in range(r.randint(2, 9))]
        ht = sum(_cent(q * p) for q, p in lignes)
        remise, taux = r.choice([0, 0, 5, 10]), Decimal(r.choice(["20", "10", "5.5"]))
        net = ht - _cent(ht * remise / 100)
        tva = _cent(net * taux / 100)
        v = {"ht": ht, "net": net, "tva": tva, "ttc": net + tva}
        if faux := r.random() < .5:
            v[r.choice([k for k in v if k != "net" or remise])] += r.choice([1, -1]) * Decimal(r.choice(["0.10", "1", "9.90", "100"]))
        contenu = "| Désignation | Quantité | Prix unitaire HT | Montant HT |\n|---|---|---|---|\n" + "".join(
            f"| Poste {i} | {str(q).replace('.', ',')} | {_fr(p)} | {_fr(_cent(q * p))} |\n" for i, (q, p) in enumerate(lignes))
        contenu += f"| Total HT | | | {_fr(v['ht'])} |\n" + (f"| Remise {remise} % | | | -{_fr(_cent(ht * remise / 100))} |\n| Net HT | | | {_fr(v['net'])} |\n" if remise else "")
        contenu += f"| TVA {str(taux).replace('.', ',')} % | | | {_fr(v['tva'])} |\n| Total TTC | | | {_fr(v['ttc'])} |"
        assert bool(additions_fausses(contenu)) is faux, contenu


@pytest.mark.parametrize("fmt", ["docx", "pdf", "xlsx", "pptx"])
async def test_le_modele_refait_son_addition_avant_la_carte(client, monkeypatch, fmt):
    await init_skills()

    def appel(tableau):
        contenu = f"## Atelier\nAchats\n\n---\n\n## Achats\n\n{tableau}" if fmt == "pptx" else tableau if fmt == "xlsx" else f"# Achats\n\n{tableau}"
        return outils(("generate_document", {"format": fmt, "title": "Achats", "content": contenu}))
    juste = FAUX["total"][0].replace("560,50", "550,50").replace("112,10", "110,10").replace("672,60", "660,60")
    appels, cartes, _ = await _jouer(client, monkeypatch, f"Fais-moi un {fmt} de mes achats, un word, un excel, un pdf ou un powerpoint", [
        appel(FAUX["total"][0]), appel(juste), flux_texte("La carte est prête.")])
    rendu = [m["content"] for m in appels[1]["messages"] if m.get("role") == "tool"][-1]
    assert "« Total HT » dit 560,50, ses lignes font 550,50" in rendu
    arguments = cartes["generate_document"]["confirmation"]["arguments"]
    assert "550,50" in arguments["content"] and "a_savoir" not in arguments


async def test_des_montants_de_la_personne_se_gardent_et_se_disent(client, monkeypatch):
    """Le modèle les garde : la carte se pose à la seconde fois, et la personne lit l'écart avant son oui, puis sur le reçu."""
    await init_skills()
    appel = outils(("generate_document", {"format": "docx", "title": "Achats", "content": f"# Achats\n\n{FAUX['total'][0]}"}))
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais-moi un word de mes achats, total 560,50", [appel, appel, flux_texte("La carte est prête.")])
    carte = cartes["generate_document"]
    assert carte["confirmation"]["arguments"]["a_savoir"] == "À vérifier : « Total HT » dit 560,50, ses lignes font 550,50."
    oui = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": carte["conversation_id"]})
    assert "Document DOCX créé" in oui.json()["result"] and "ses lignes font 550,50" in oui.json()["result"]
