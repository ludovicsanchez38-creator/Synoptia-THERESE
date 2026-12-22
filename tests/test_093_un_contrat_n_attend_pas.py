"""0.93 (Plateau, passe 6) : « Prépare le contrat de prêt de machine », puis une clause, puis une caution : trois fois les mêmes
questions, et jamais de contrat."""
from app.services.llm import LLMService


def test_un_document_part_avec_ses_blancs_et_une_question_ne_se_repose_pas():
    bloc = LLMService.QUESTIONS_BLOCK
    assert "blancs à remplir" in bloc and "Ne repose jamais une question laissée sans réponse" in bloc
