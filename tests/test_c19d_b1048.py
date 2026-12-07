from app.services.skills.pptx_generator import PptxSkill
from pptx import Presentation


def test_signature_du_repli_accentuee(tmp_path):
    # 0.91 : plus de diapositive « Merci » ; la mention est sur la page de titre.
    presentation = Presentation()
    PptxSkill(output_dir=tmp_path)._add_title_slide(presentation, "Titre")
    assert any('Rédigé avec l’IA de THÉRÈSE' in shape.text
               for shape in presentation.slides[0].shapes if shape.has_text_frame)
