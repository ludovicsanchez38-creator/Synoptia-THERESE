"""0.93 (Plateau, passe 7) : « Combien d'heures par mécanicien ? Un Excel avec un graphique » traçait le relevé, ligne à ligne, parce que
« Heures totales » commence comme « Heures ». Données inventées."""
from app.services.skills.base import SkillParams
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

CONTENU = """## Heures
| Mécanicien | Client | Heures |
| --- | --- | --- |
| Ada | Lemoine | 1.5 |
| Ada | Ambulances | 6 |
| Léo | Rivière | 2.25 |

## Synthèse
| Mécanicien | Heures totales |
| --- | --- |
| Ada | =SUMIF(Heures!A2:A4,A2,Heures!C2:C4) |
| Léo | =SUMIF(Heures!A2:A4,A3,Heures!C2:C4) |

Graphique : barres ; X = Mécanicien ; Y = Heures totales
"""


async def test_le_graphique_trace_le_tableau_nomme(tmp_path):
    rendu = await XlsxSkill(tmp_path).execute(SkillParams(title="Heures par mécanicien", content=CONTENU))
    w = load_workbook(rendu.file_path)
    series = [s.val.numRef.f for f in w.worksheets for g in f._charts for s in g.series]
    assert len(series) == 1 and "Synthèse" in series[0]
