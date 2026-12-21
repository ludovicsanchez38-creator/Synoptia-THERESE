"""0.93 : la voie code dans une conversation, et son retour au gabarit.

Décision du 21/12 : « Oui, pour les modèles qui réussissent le banc, avec
retour au gabarit si ça échoue ». Le modèle et le bac à sable sont doublés ;
le code, lui, s'exécute avec le vrai espace de noms et les vraies gardes.
"""
import asyncio
import queue
from types import SimpleNamespace

import pytest
from app.services.agents import bac_a_sable
from app.services.providers.base import LLMProvider
from app.services.skills import code_executor, get_skills_registry, init_skills, voie_code
from app.services.skills.model_capability import (
    MESURES,
    admis_en_conversation,
    get_model_capability,
)
from app.services.workspace_tools import _generate_document, start_generated_files_collection
from pptx import Presentation

CONTENU = (
    "## Garage\nBilan 2026\n\n---\n\n## Une année en hausse\n- **380 900 €** : chiffre d'affaires\n"
    "- **+11,7 %** : par rapport à 2025\n\n---\n\n## Nos objectifs\n- Une embauche en apprentissage\n- Zéro retour atelier"
)
TETE = """
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
def diapo(lignes, large=11):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid(); s.background.fill.fore_color.rgb = RGBColor.from_string(PALETTE["fond"])
    f = s.shapes.add_textbox(Inches(0.75), Inches(1), Inches(large), Inches(3)).text_frame
    for i, l in enumerate(lignes):
        p = f.paragraphs[0] if i == 0 else f.add_paragraph()
        p.text = l
"""
FIDELE = TETE + """
diapo(["Garage", "Bilan 2026", "Rédigé avec l’IA de THÉRÈSE"])
diapo(["Une année en hausse", "380 900 €", "chiffre d'affaires", "+11,7 %", "par rapport à 2025"])
diapo(["Nos objectifs", "Une embauche en apprentissage", "Zéro retour atelier"])
prs.save(output_path)
"""


class _Service:
    def __init__(self, code: str, modele: str = "mistral-large-4-0", erreur: Exception | None = None):
        self.config = SimpleNamespace(provider=LLMProvider.MISTRAL, model=modele)
        self.code, self.erreur, self.appels = code, erreur, []

    async def generate_content(self, **appel):
        self.appels.append(appel)
        if self.erreur:
            raise self.erreur
        return f"```python\n{self.code}\n```"


@pytest.fixture
def ouvrir(monkeypatch):
    """Un poste où le confinement existe, avec un bac à sable en mémoire."""
    async def libre():
        return None

    async def executer(code, output_path, title, format_type, nb_slides=10):
        ok, motif = code_executor.validate_code(code)
        assert ok, motif
        file: queue.Queue = queue.Queue()
        await asyncio.to_thread(
            code_executor._run_generation_in_subprocess, code, output_path, title, format_type, nb_slides, file)
        statut, detail = file.get_nowait()
        if statut != "ok":
            raise code_executor.CodeExecutionError(detail)

    monkeypatch.setattr(bac_a_sable, "confinement_indisponible", libre)
    monkeypatch.setattr(code_executor, "execute_sandboxed", executer)

    def poser(service: _Service) -> _Service:
        monkeypatch.setattr("app.services.llm.get_llm_service", lambda: service)
        return service
    return poser


async def _produire(contenu: str = CONTENU, *, modele: str = "mistral-large-4-0", **plus):
    await init_skills()
    start_generated_files_collection()
    arguments = {
        "format": "pptx", "title": "Garage", "content": contenu, "_demande_lue": True, "_provenance_documents": "sans_document",
        "_style_demande": {"fond": "FFFFFF", "accents": ["B8532F"]}, "_nb_diapositives": 3,
        "_ai_provenance": {"ia_generee": "oui", "systeme": "THÉRÈSE", "fournisseur_modele": f"mistral/{modele}"}, **plus}
    retour = await _generate_document(arguments, None)
    fichier = max(get_skills_registry().output_dir.glob("Garage_*.pptx"), key=lambda f: f.stat().st_mtime)
    return retour, Presentation(str(fichier))


def _du_code(prs) -> bool:
    # Le gabarit pose ses titres dans le modèle « Titre seul », ce code non.
    return prs.slides[1].shapes.title is None


@pytest.mark.asyncio
async def test_le_fichier_vient_du_code_aux_couleurs_demandees(ouvrir):
    service = ouvrir(_Service(FIDELE))
    retour, prs = await _produire()
    assert _du_code(prs) and "standard" not in retour
    assert str(prs.slides[0].background.fill.fore_color.rgb) == "FFFFFF"
    consigne = service.appels[0]["prompt"]
    assert "exactement 3 slides" in consigne and CONTENU in consigne
    assert service.appels[0]["contient_documents"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "cause"), [
    (FIDELE.replace("380 900", "390 800"), "un chiffre changé"),
    (FIDELE.replace('diapo(["Nos objectifs", "Une embauche en apprentissage", "Zéro retour atelier"])', ""), "une diapositive perdue"),
    (FIDELE.replace('"Nos objectifs",', '"Nos objectifs", "**en gras**",'), "des marques restées"),
    (FIDELE.replace('"Zéro retour atelier"])', '"Zéro retour atelier"], large=16)'), "un texte hors de la diapositive"),
    (FIDELE.replace("Presentation()", "Presentation(").replace("prs.save(output_path)", "1/0"), "un code en panne"),
    ("import os\nos.system('x')", "un code refusé"),
    ("", "pas de code"),
])
async def test_tout_echec_rend_le_gabarit_et_le_dit(ouvrir, code, cause):
    ouvrir(_Service(code))
    avant = set(get_skills_registry().output_dir.glob("Garage_*.pptx"))
    retour, prs = await _produire()
    assert not _du_code(prs), cause
    assert voie_code.PHRASE_DU_RETOUR_AU_GABARIT in retour
    assert len(prs.slides) == 3
    neufs = set(get_skills_registry().output_dir.glob("Garage_*.pptx")) - avant
    assert len(neufs) == 1, "le fichier écarté ne reste pas dans les documents"


@pytest.mark.asyncio
async def test_un_modele_en_panne_ou_sans_accord_rend_le_gabarit(ouvrir):
    ouvrir(_Service(FIDELE, erreur=RuntimeError("accord absent")))
    retour, prs = await _produire()
    assert not _du_code(prs) and voie_code.PHRASE_DU_RETOUR_AU_GABARIT in retour


@pytest.mark.asyncio
async def test_un_contenu_tire_d_un_document_demande_son_accord(ouvrir):
    service = ouvrir(_Service(FIDELE))
    await _produire(_provenance_documents="documents")
    assert service.appels[0]["contient_documents"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("cas", ["modèle non mesuré", "modèle changé depuis la carte", "sans confinement", "word"])
async def test_la_voie_reste_fermee_sans_appel_ni_phrase(ouvrir, monkeypatch, cas):
    service = ouvrir(_Service(FIDELE, modele="ministral-3b-2512" if cas == "modèle non mesuré" else "mistral-large-4-0"))
    plus = {}
    if cas == "modèle non mesuré":
        retour, prs = await _produire(modele="ministral-3b-2512")
    elif cas == "modèle changé depuis la carte":
        retour, prs = await _produire(modele="mistral-5-0-flash")
    elif cas == "sans confinement":
        async def ferme():
            return "Linux : confinement non disponible dans cette version"
        monkeypatch.setattr(bac_a_sable, "confinement_indisponible", ferme)
        retour, prs = await _produire()
    else:
        assert not admis_en_conversation(LLMProvider.MISTRAL, "mistral-large-4-0", "docx")
        retour, prs = await _produire(**plus)
        return
    assert not _du_code(prs) and service.appels == []
    assert "standard" not in retour, "le gabarit est ici la voie normale, il n'y a rien à dire"


def test_la_table_dit_ce_qui_a_ete_mesure():
    assert all(formats <= {"pptx", "docx", "xlsx"} for formats in MESURES.values())
    assert admis_en_conversation(LLMProvider.MISTRAL, "mistral-5-0-flash", "pptx")
    # Le nom ne suffit plus : « large » n'ouvre pas la conversation.
    assert not admis_en_conversation(LLMProvider.MISTRAL, "mistral-large-2512", "pptx")
    # Dans l'établi, un modèle mesuré suit sa mesure, les autres gardent l'accès d'avant.
    assert get_model_capability(LLMProvider.MISTRAL, "mistral-large-4-0", "xlsx") == "markdown"
    assert get_model_capability(LLMProvider.MISTRAL, "mistral-large-4-0", "pptx") == "code"
    assert get_model_capability(LLMProvider.ANTHROPIC, "claude-opus-5-5", "docx") == "code"
    assert get_model_capability(LLMProvider.OLLAMA, "qwen3:8b", "pptx") == "markdown"


def test_le_controle_compare_les_nombres_pas_leur_ecriture():
    assert voie_code._nombres("1 250,00 € et 38 %") == {"1250", "38"}
    assert voie_code._nombres("82 000 €") == voie_code._nombres("82000")
    assert voie_code._nombres("le 5") == set(), "un chiffre isolé ne prouve rien"


@pytest.mark.parametrize("teinte,defauts", [("FFFFFF", 1), ("1E4D37", 0)])
def test_une_part_de_la_couleur_du_fond_est_refusee(teinte, defauts):
    """Vu le 21/12 : « vert sapin et blanc », la seconde part du camembert était blanche sur blanc."""
    from app.services.skills.voie_code import _graphiques_illisibles
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    donnees = CategoryChartData()
    donnees.categories = ["Cotisations", "Tournoi"]
    donnees.add_series("Recettes", [31500, 7400])
    graphe = slide.shapes.add_chart(XL_CHART_TYPE.PIE, Inches(1), Inches(1), Inches(5), Inches(4), donnees).chart
    part = graphe.plots[0].series[0].points[1].format.fill
    part.solid()
    part.fore_color.rgb = RGBColor.from_string(teinte)
    assert len(_graphiques_illisibles(prs)) == defauts


def test_le_second_accent_ne_se_confond_pas_avec_le_fond():
    from app.services.style_document import contraste, palette_des_diapositives

    assert contraste(palette_des_diapositives({"accents": ["1E4D37", "FFFFFF"]}).accent2, "FFFFFF") > 3
    assert palette_des_diapositives({"fond": "FFFFFF", "accents": ["1E4D37", "C9A24A"]}).accent2 == "C9A24A"
