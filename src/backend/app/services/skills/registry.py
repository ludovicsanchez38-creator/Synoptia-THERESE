"""
THÉRÈSE v2 - Skills Registry

Gestionnaire de skills avec découverte automatique et exécution.
"""

import logging
import re
from pathlib import Path

from app.config import settings
from app.services.skills.base import (
    BaseSkill,
    SkillExecuteRequest,
    SkillExecuteResponse,
    SkillParams,
    SkillResult,
)
from app.services.skills.markdown_table import sans_balises_de_retour
from app.services.skills.marques_document import remettre_au_propre

logger = logging.getLogger(__name__)


def contenu_du_modele(contenu: str, fmt: str) -> str:
    """Le Markdown tel que les gabarits l'attendent. Le code d'une mise en page reste tel quel ; « import de tissus » n'en est pas."""
    from app.services.skills.code_executor import contenu_ressemble_a_du_python, extract_python_code

    if extract_python_code(contenu) or contenu_ressemble_a_du_python(contenu):
        return contenu
    contenu = sans_balises_de_retour(contenu)
    # Un classeur lit ses cases une à une (`_valeur_de_cellule`).
    return contenu if fmt == "xlsx" else remettre_au_propre(contenu, fmt)


class SkillsRegistry:
    """
    Registre central des skills.

    Gère l'enregistrement, la découverte et l'exécution des skills.
    """

    def __init__(self):
        self._skills: dict[str, BaseSkill] = {}
        self._output_dir = Path(settings.data_dir) / "outputs"
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self.discover_installed_tools()

    def discover_installed_tools(self) -> int:
        """
        Découvre et enregistre les outils installés dans ~/.therese/tools/.

        Returns:
            Nombre d'outils découverts
        """
        from app.services.skills.installed_tool import InstalledToolSkill

        tools_dir = Path(settings.data_dir) / "tools"
        if not tools_dir.exists():
            tools_dir.mkdir(parents=True, exist_ok=True)
            return 0

        count = 0
        for tool_dir in sorted(tools_dir.iterdir()):
            if not tool_dir.is_dir():
                continue
            manifest_path = tool_dir / "manifest.json"
            tool_path = tool_dir / "tool.py"
            if manifest_path.exists() and tool_path.exists():
                try:
                    skill = InstalledToolSkill(tool_dir, self._output_dir)
                    self._skills[skill.skill_id] = skill
                    logger.info(f"Outil installé découvert : {skill.skill_id} ({skill.name})")
                    count += 1
                except Exception as e:
                    logger.warning(f"Erreur chargement outil {tool_dir.name} : {e}")

        if count > 0:
            logger.info(f"{count} outil(s) installé(s) chargé(s)")
        return count

    def register(self, skill: BaseSkill) -> None:
        """
        Enregistre un skill dans le registre.

        Args:
            skill: Instance du skill à enregistrer
        """
        if skill.skill_id in self._skills:
            logger.warning(f"Skill {skill.skill_id} already registered, overwriting")

        self._skills[skill.skill_id] = skill
        logger.info(f"Registered skill: {skill.skill_id} ({skill.name})")

    def get(self, skill_id: str) -> BaseSkill | None:
        """
        Récupère un skill par son ID.

        Args:
            skill_id: Identifiant du skill

        Returns:
            Instance du skill ou None si non trouvé
        """
        return self._skills.get(skill_id)

    def list_skills(self) -> list[dict]:
        """
        Liste tous les skills enregistrés.

        Returns:
            Liste des métadonnées des skills
        """
        return [
            {
                "skill_id": skill.skill_id,
                "name": skill.name,
                "description": skill.description,
                "format": skill.output_format.value,
            }
            for skill in self._skills.values()
        ]

    async def execute(
        self,
        skill_id: str,
        request: SkillExecuteRequest,
        llm_content: str,
    ) -> SkillExecuteResponse:
        """
        Exécute un skill et génère un fichier.

        Args:
            skill_id: Identifiant du skill
            request: Requête d'exécution
            llm_content: Contenu généré par le LLM

        Returns:
            Réponse avec URL de téléchargement ou erreur
        """
        skill = self.get(skill_id)
        if not skill:
            return SkillExecuteResponse(
                success=False,
                download_url="",
                error=f"Skill '{skill_id}' not found",
            )

        if skill_id in ("docx-pro", "xlsx-pro", "pptx-pro", "pdf-pro"):
            llm_content = contenu_du_modele(llm_content, skill.output_format.value)
        try:
            # Préparer les paramètres
            # Priorité : titre explicite > titre dans le contenu LLM > titre du prompt
            title = (
                request.title
                or self._extract_title_from_content(llm_content)
                or self._extract_title(request.prompt)
            )
            metadata = request.context
            if skill_id == "xlsx-pro" and "_graphiques_demandes" not in metadata:
                # 0.92 (défauts du 14/12) : la génération lancée depuis la
                # demande elle-même (prompt = message de l'utilisateur) n'a
                # pas l'indication posée par la carte ; on la lit ici.
                from app.services.skills.graphiques_classeur import graphiques_demandes

                metadata = {**metadata, "_graphiques_demandes": graphiques_demandes(request.prompt)}
            if skill_id in ("pptx-pro", "docx-pro", "xlsx-pro") and "_demande_lue" not in metadata:
                # 0.93 : lancé depuis le message lui-même (compétence, établi),
                # le style et le nombre demandés se lisent ici.
                from app.services.skills.demande_de_document import demande_lue

                metadata = {**metadata, **demande_lue([request.prompt], skill.output_format.value)}
            params = SkillParams(
                title=title,
                content=llm_content,
                template=request.template,
                metadata=metadata,
            )

            # Exécuter le skill
            result: SkillResult = await skill.execute(params)
            from app.services.marquage_ia import marquer_document
            marquer_document(result.file_path, request.context.get('_ai_provenance'))
            result.file_size = result.file_path.stat().st_size

            # Construire l'URL de téléchargement
            download_url = f"/api/skills/download/{result.file_id}"

            # Enregistrer le fichier dans le cache pour téléchargement
            self._file_cache[result.file_id] = result

            return SkillExecuteResponse(
                success=True,
                file_id=result.file_id,
                file_name=result.file_name,
                file_size=result.file_size,
                download_url=download_url,
                preview=llm_content[:500] + "..." if len(llm_content) > 500 else llm_content,
                gabarit_standard=result.gabarit_standard,
                rien_ne_manque=result.rien_ne_manque,
                avertissement=result.avertissement,
            )

        except Exception as e:
            from app.services.error_handler import ecriture_impossible

            logger.exception(f"Error executing skill {skill_id}")
            # « [Errno 28] No space left on device: '/Users/…' » s'affichait tel quel.
            cause = ecriture_impossible(e)
            return SkillExecuteResponse(
                success=False,
                download_url="",
                error=f"{cause}, puis redemande-le" if cause else str(e),
            )

    def get_file(self, file_id: str) -> SkillResult | None:
        """
        Récupère les informations d'un fichier généré.

        Args:
            file_id: Identifiant du fichier

        Returns:
            Résultat du skill ou None
        """
        return self._file_cache.get(file_id)

    def _extract_title_from_content(self, llm_content: str) -> str | None:
        """
        Extrait un titre depuis le contenu généré par le LLM.

        Cherche dans l'ordre :
        1. Un heading Markdown (# Titre)
        2. Un doc.add_heading("...", level=0) dans le code Python
        3. Une variable title = "..." dans le code Python

        Args:
            llm_content: Contenu généré par le LLM

        Returns:
            Titre extrait ou None
        """
        if not llm_content:
            return None

        # Titres génériques à ignorer
        generic_titles = {
            "document", "titre", "title", "données", "configuration",
            "couleurs", "couleurs synoptia", "mise en page",
            "configuration des marges", "configuration de la mise en page",
            "styles", "template", "imports", "constantes",
            "document word", "présentation", "tableur",
            "code", "script", "contenu", "création du document",
        }
        # Patterns regex à rejeter (commentaires de code, numérotation de slides/sections)
        generic_patterns = [
            r'^slide\s*\d',       # "Slide 1", "Slide 2 : Titre"
            r'^section\s*\d',     # "Section 1"
            r'^étape\s*\d',       # "Étape 1"
            r'^step\s*\d',        # "Step 1"
            r'^page\s*\d',        # "Page 1"
            r'^partie\s*\d',      # "Partie 1"
        ]

        def _is_good_title(t: str) -> bool:
            """Vérifie qu'un titre est exploitable (pas générique, pas une variable)."""
            if not t:
                return False
            # Nettoyer les séparateurs décoratifs (--- titre ---, === titre ===)
            t_clean = t.strip("-=_ ").strip()
            if not t_clean:
                return False
            if t_clean.lower() in generic_titles:
                return False
            if t_clean.startswith("{") or t_clean.startswith("f\"") or t_clean == "title":
                return False
            # Rejeter les lignes qui ne sont que des séparateurs (----, ====, etc.)
            if re.match(r'^[-=_#*\s]+$', t):
                return False
            # Rejeter les patterns génériques (Slide 1, Section 2, etc.)
            return all(not re.match(pat, t_clean, re.IGNORECASE) for pat in generic_patterns)

        def _clean_title(t: str) -> str:
            """Nettoie un titre brut (supprime séparateurs décoratifs)."""
            return t.strip("-=_ ").strip()[:50]

        # 1. Chercher doc.add_heading("...", level=0 ou 1) dans le code Python (DOCX)
        heading_code = re.search(
            r'add_heading\(\s*["\'](.+?)["\']\s*,\s*level\s*=\s*[01]\s*\)',
            llm_content,
        )
        if heading_code and _is_good_title(heading_code.group(1).strip()):
            return _clean_title(heading_code.group(1))

        # 2. Chercher prs.slide_layouts / add_slide titre (PPTX)
        # Pattern : tf.text = "Titre" ou shapes.title.text = "Titre"
        pptx_title = re.search(
            r'(?:title\.text|tf\.text)\s*=\s*["\'](.+?)["\']',
            llm_content,
        )
        if pptx_title and _is_good_title(pptx_title.group(1).strip()):
            return _clean_title(pptx_title.group(1))

        # 3. Chercher ws.title = "..." ou ws['A1'] = "..." (XLSX)
        xlsx_title = re.search(
            r'(?:ws\.title|ws\[.A1.\])\s*=\s*["\'](.+?)["\']',
            llm_content,
        )
        if xlsx_title and _is_good_title(xlsx_title.group(1).strip()):
            return _clean_title(xlsx_title.group(1))

        # 4. Chercher title = "..." dans le code Python
        title_var = re.search(
            r'\btitle\s*=\s*["\'](.+?)["\']',
            llm_content,
        )
        if title_var and _is_good_title(title_var.group(1).strip()):
            return _clean_title(title_var.group(1))

        # 5. Chercher le premier heading Markdown (# Titre)
        # EN DERNIER car ça matche aussi les commentaires Python
        heading_match = re.search(r'^#\s+(.+)$', llm_content, re.MULTILINE)
        if heading_match and _is_good_title(heading_match.group(1).strip()):
            return _clean_title(heading_match.group(1))

        return None

    def _extract_title(self, prompt: str) -> str:
        """
        Extrait un titre du prompt utilisateur.

        Args:
            prompt: Prompt utilisateur

        Returns:
            Titre extrait ou première ligne tronquée
        """
        lines = prompt.strip().split('\n')
        first_line = lines[0] if lines else prompt

        # Préfixes français courants
        prefixes_fr = [
            "Crée ", "Rédige ", "Génère ", "Conçois ",
            "Fais ", "Prépare ", "Produis ", "Écris ",
            "Compose ", "Élabore ", "Construis ", "Développe ",
            "Planifie ", "Organise ", "Analyse ",
        ]
        # Préfixes anglais courants
        prefixes_en = [
            "Create ", "Write ", "Generate ", "Make ", "Build ",
            "Prepare ", "Produce ", "Draft ", "Design ",
        ]

        for prefix in prefixes_fr + prefixes_en:
            if first_line.lower().startswith(prefix.lower()):
                subject = first_line[len(prefix):].strip()
                # Prendre jusqu'au premier point ou les 50 premiers caractères
                subject = subject.split('.')[0][:50]
                if subject:
                    return subject

        # Chercher un pattern "champ: valeur" (inputs dynamiques)
        # Ex: "sujet: Proposition commerciale" → "Proposition commerciale"
        # Ex: "prompt: Parle moi de X" → "Parle moi de X"
        field_match = re.match(r'^[\w]+\s*:\s*(.+)', first_line, re.IGNORECASE)
        if field_match:
            value = field_match.group(1).strip()[:50]
            if value:
                return value

        # Fallback : première ligne du prompt tronquée à 50 caractères
        fallback = first_line.strip()[:50]
        return fallback if fallback else "Document"

    @property
    def _file_cache(self) -> dict[str, SkillResult]:
        """Cache des fichiers générés (simple en mémoire pour le MVP)."""
        if not hasattr(self, "_cached_files"):
            self._cached_files: dict[str, SkillResult] = {}
        return self._cached_files

    @property
    def output_dir(self) -> Path:
        """Répertoire de sortie des fichiers.

        Restaurer une sauvegarde sans document produit efface ce dossier
        pendant que le registre vit : on le recrée à la demande.
        """
        self._output_dir.mkdir(parents=True, exist_ok=True)
        return self._output_dir


# Singleton registry
_registry: SkillsRegistry | None = None


def get_skills_registry() -> SkillsRegistry:
    """
    Récupère l'instance singleton du registre de skills.

    Returns:
        Instance du SkillsRegistry
    """
    global _registry
    if _registry is None:
        _registry = SkillsRegistry()
    return _registry


async def init_skills() -> None:
    """
    Initialise le système de skills.

    Charge et enregistre tous les skills disponibles.
    """
    from app.services.skills.analysis_skills import (
        AnalyzeAIToolSkill,
        AnalyzePdfSkill,
        AnalyzeWebsiteSkill,
        AnalyzeXlsxSkill,
        BestPracticesSkill,
        ExplainConceptSkill,
        MarketResearchSkill,
    )
    from app.services.skills.docx_generator import DocxSkill
    from app.services.skills.html_generator import HtmlSkill
    from app.services.skills.pdf_generator import PdfSkill
    from app.services.skills.planning_skills import (
        PlanGoalsSkill,
        PlanMeetingSkill,
        PlanProjectSkill,
        PlanWeekSkill,
        WorkflowSkill,
    )
    from app.services.skills.pptx_generator import PptxSkill
    from app.services.skills.text_skills import EmailProSkill, LinkedInPostSkill, ProposalSkill
    from app.services.skills.xlsx_generator import XlsxSkill

    registry = get_skills_registry()

    # Enregistrer les skills FILE (génération de documents)
    registry.register(DocxSkill(registry.output_dir))
    registry.register(PptxSkill(registry.output_dir))
    registry.register(XlsxSkill(registry.output_dir))
    registry.register(HtmlSkill(registry.output_dir))
    registry.register(PdfSkill(registry.output_dir))

    # Enregistrer les skills TEXT (génération de contenu textuel)
    registry.register(EmailProSkill(registry.output_dir))
    registry.register(LinkedInPostSkill(registry.output_dir))
    registry.register(ProposalSkill(registry.output_dir))

    # Enregistrer les skills ANALYSIS (compréhension)
    registry.register(AnalyzeXlsxSkill(registry.output_dir))
    registry.register(AnalyzePdfSkill(registry.output_dir))
    registry.register(AnalyzeWebsiteSkill(registry.output_dir))
    registry.register(MarketResearchSkill(registry.output_dir))
    registry.register(AnalyzeAIToolSkill(registry.output_dir))
    registry.register(ExplainConceptSkill(registry.output_dir))
    registry.register(BestPracticesSkill(registry.output_dir))

    # Enregistrer les skills PLANNING (organisation)
    registry.register(PlanMeetingSkill(registry.output_dir))
    registry.register(PlanProjectSkill(registry.output_dir))
    registry.register(PlanWeekSkill(registry.output_dir))
    registry.register(PlanGoalsSkill(registry.output_dir))
    registry.register(WorkflowSkill(registry.output_dir))

    logger.info(f"Initialized {len(registry.list_skills())} skills")


async def close_skills() -> None:
    """Ferme proprement le système de skills."""
    global _registry
    _registry = None
    logger.info("Skills system closed")
