"""Dans une formule, le message destiné au lecteur reste mot pour mot."""

from app.services.skills.base import SkillParams
from app.services.skills.xlsx_generator import XlsxSkill


def test_alerte_de_stock_dans_un_classeur_a_deux_onglets(tmp_path):
    contenu = ('## Stocks\n| Article | Quantité |\n|---|---|\n| Bois | 0 |\n\n'
               '## Commandes\n| Article | Alerte |\n|---|---|\n| Bois | =IF(Stocks!B2=0,"Rupture de stock!","OK") |')
    livre = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Stocks", content=contenu))
    assert '"Rupture de stock!"' in livre["Commandes"]["B4"].value
