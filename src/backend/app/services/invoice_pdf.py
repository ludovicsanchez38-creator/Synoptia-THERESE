"""
THERESE v2 - Invoice PDF Generator

Service de generation de factures PDF conformes a la reglementation francaise.
Phase 4 - Invoicing

Refonte visuelle : utilise PDFTheme pour un rendu professionnel
avec la palette Synoptia (primary #2451FF, cyan #22D3EE, dark #0B1226).
"""

import logging
import os
import tempfile
from base64 import b64decode
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

from app.services.iban import iban_sur_papier
from app.services.logo import sur_papier
from app.services.pdf_theme import SYNOPTIA_THEME, PDFTheme
from app.services.signes_pdf import signes_imprimables
from app.services.user_profile import forme_juridique
from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

logger = logging.getLogger(__name__)

# B-1615 : le jeton PROV- n'est pas un numéro de facture. Apostrophe ASCII,
# comme le libellé affiché à l'écran.
_MENTION_NUMERO_PROVISOIRE = "Brouillon, numéro à l'émission"


def _numero_imprime(numero: str) -> str:
    if str(numero).startswith("PROV-"):
        return _MENTION_NUMERO_PROVISOIRE
    return str(numero)

# Taux TVA francais
TVA_RATES = {
    20.0: "TVA normale 20%",
    10.0: "TVA intermédiaire 10%",
    5.5: "TVA réduite 5,5%",
    2.1: "TVA super réduite 2,1%",
    0.0: "TVA à 0%",
}

# Mapping devise vers symbole d'affichage
CURRENCY_SYMBOLS: dict[str, str] = {
    "EUR": "\u20ac",
    "CHF": "CHF",
    "GBP": "\u00a3",
    "USD": "$",
    "CAD": "CA$",
}

PENALITES_DEFAUT_EUR = (
    "En cas de retard de paiement, pénalités au taux de refinancement "
    "le plus récent de la Banque centrale européenne, majoré de 10 points "
    "(art. L441-10 du Code de commerce)."
)


def mention_penalite_taux(taux: float) -> str:
    """Formate un taux particulier déjà enregistré sur la pièce."""
    valeur = f"{taux:.2f}".replace(".", ",")
    return (
        f"En cas de retard de paiement, une pénalité de {valeur} % annuel sera appliquée "
        "(art. L441-10 du Code de commerce)."
    )

# Fallback par defaut (utilise uniquement si aucun dossier de travail configure)
_DEFAULT_INVOICE_DIR = "~/.therese/invoices"


STATUTS_PDF: dict[str, dict[str, str]] = {
    "facture": {
        "draft": "Brouillon",
        "sent": "Envoyée",
        "paid": "Payée",
        "partial": "Partiellement payée",
        "overdue": "En retard",
        "cancelled": "Annulée",
    },
    "devis": {
        "draft": "Brouillon",
        "sent": "Envoyé",
        "accepted": "Accepté",
        "refused": "Refusé",
        "expired": "Expiré",
        "converted": "Converti",
        "cancelled": "Annulé",
    },
    "avoir": {
        "draft": "Brouillon",
        "sent": "Émis",
        "paid": "Remboursé",
        "overdue": "En retard",
        "cancelled": "Annulé",
    },
}


def libelle_statut_pdf(statut: str, type_document: str) -> str:
    """Traduit un statut technique sans inventer un état métier inconnu."""
    cle = (statut or "").strip().lower()
    libelle = STATUTS_PDF.get(type_document, {}).get(cle)
    if libelle:
        return libelle
    return cle.replace("_", " ").capitalize() or "Non renseigné"


def chemin_pdf_a_ouvrir(dossier: str, numero: str) -> Path:
    """Portée d'ouverture : uniquement le PDF de cette facture, sans lien sortant."""
    if not numero or any(c in numero for c in ('/', '\\', '\x00')) or numero in ('.', '..'):
        raise ValueError("Le numéro de facture ne désigne pas un fichier valide.")
    racine = Path(dossier).expanduser().resolve()
    fichier = (racine / f"{numero}.pdf").resolve()
    if fichier.parent != racine:
        raise ValueError("Le PDF doit rester dans le dossier des factures.")
    if not fichier.is_file():
        raise FileNotFoundError("Génère le PDF de cette facture avant de l’ouvrir.")
    return fichier


def resolve_invoice_output_dir() -> str:
    """
    Resout le repertoire de sortie des PDFs factures depuis la base de donnees.

    Utilise le dossier de travail configure (Preference working_directory) + sous-dossier
    'factures'. Fallback sur ~/.therese/invoices si pas de dossier configure.

    Returns:
        Chemin absolu du repertoire de sortie
    """
    try:
        from app.models.database import get_sync_session
        from app.models.entities import Preference
        from sqlmodel import select

        with get_sync_session() as session:
            result = session.execute(
                select(Preference).where(Preference.key == "working_directory")
            )
            pref = result.scalar_one_or_none()
            if pref and pref.value:
                resolved = os.path.join(pref.value, "factures")
                logger.debug("Repertoire factures resolu depuis les preferences : %s", resolved)
                return resolved
    except Exception as exc:
        logger.warning("Impossible de resoudre le dossier de travail depuis la DB : %s", exc)

    # Le repli suit le DOSSIER DE DONNEES, pas le dossier personnel en dur.
    # Trouve par le controle d'integrite de la campagne du 29/08 : un persona
    # sur installation jetable a depose FACT-2026-001.pdf dans l'installation
    # REELLE. C'est le defaut O1 de la campagne precedente, sur un troisieme
    # chemin - le lot 4 avait balaye les journaux et THERESE.md, pas les PDF.
    #
    # Le dossier de travail configure ci-dessus reste prioritaire : c'est un
    # choix de l'utilisateur, pas une fuite.
    from app.config import settings

    base = settings.data_dir or os.path.expanduser("~/.therese")
    fallback = os.path.join(str(base), "invoices")
    logger.debug("Repertoire factures : repli dans le dossier de donnees %s", fallback)
    return fallback


# =====================================================================
# Fonctions utilitaires de mise en page
# =====================================================================


def _draw_header_band(
    canvas: Any,
    doc: Any,
    theme: PDFTheme,
    logo: ImageReader | None = None,
) -> None:
    """Dessine la bande de couleur en haut de page."""
    page_w, page_h = A4
    band_h = theme.header_height * mm
    canvas.saveState()
    canvas.setFillColor(theme.c_primary_dark)
    canvas.rect(0, page_h - band_h, page_w, band_h, fill=1, stroke=0)
    if logo and band_h > 8 * mm:
        # Aucune place prise au corps de la pièce, même sur plusieurs pages.
        largeur, hauteur = logo.getSize()
        facteur = min(50 * mm / largeur, (band_h - 8 * mm) / hauteur)
        largeur, hauteur = largeur * facteur, hauteur * facteur
        x, y = (theme.margin_left + 2) * mm, page_h - (band_h + hauteur) / 2
        canvas.setFillColor(colors.white)
        canvas.roundRect(x - 2 * mm, y - 2 * mm, largeur + 4 * mm, hauteur + 4 * mm, 2 * mm, fill=1, stroke=0)
        canvas.drawImage(logo, x, y, largeur, hauteur, mask="auto")
    canvas.restoreState()


def _draw_footer(
    canvas: Any,
    doc: Any,
    theme: PDFTheme,
    footer_lines: list[str],
) -> None:
    """Dessine le pied de page avec mentions legales et numero de page."""
    page_w, _page_h = A4
    canvas.saveState()

    # Ligne de separation
    y_line = 22 * mm
    canvas.setStrokeColor(theme.c_border)
    canvas.setLineWidth(0.5)
    canvas.line(
        theme.margin_left * mm,
        y_line,
        page_w - theme.margin_right * mm,
        y_line,
    )

    # Texte du footer
    canvas.setFont(theme.font_regular, 8)
    canvas.setFillColor(HexColor("#6B7280"))
    y = 18 * mm
    for line in footer_lines:
        canvas.drawCentredString(page_w / 2, y, line)
        y -= 9

    # Numero de page
    canvas.setFont(theme.font_regular, 8)
    canvas.drawRightString(
        page_w - theme.margin_right * mm,
        8 * mm,
        f"Page {canvas.getPageNumber()}",
    )

    canvas.restoreState()


def _make_header_footer(
    theme: PDFTheme,
    footer_lines: list[str],
    logo: ImageReader | None = None,
):
    """Fabrique les callbacks onFirstPage / onLaterPages pour SimpleDocTemplate."""

    def on_page(canvas: Any, doc: Any) -> None:
        _draw_header_band(canvas, doc, theme, logo)
        _draw_footer(canvas, doc, theme, footer_lines)

    return on_page, on_page


# =====================================================================
# InvoicePDFGenerator
# =====================================================================



def _tenir_sur_une_page(story: list[Any], largeur: float, hauteur: float) -> None:
    """0.93 (Plateau, passe 4) : deux lignes à deux taux de TVA envoyaient les conditions seules
    en page 2. Quand il manque peu, les blancs entre les blocs se resserrent ; sinon rien ne bouge."""
    blocs = [piece for bloc in story for piece in (bloc._content if isinstance(bloc, KeepTogether) else [bloc])]
    def besoin() -> float:
        return float(sum(piece.wrap(largeur, 100_000)[1] + piece.getSpaceBefore() + piece.getSpaceAfter() for piece in blocs))

    blancs = [piece for piece in blocs if isinstance(piece, Spacer) and piece.height > 2 * mm]
    trop = besoin() - hauteur + 6
    if trop <= 0:
        return
    tableaux: list[Any] = []
    if trop > 0.6 * sum(blanc.height for blanc in blancs):
        # Une remise ou trois taux de TVA : les cases des tableaux se resserrent aussi, si cela suffit.
        tableaux = [t for bloc in blocs for t in _tableaux(bloc)]
        if max((len(t._cellvalues) - 1 for t in tableaux if t._ncols == 6), default=0) > _PETITE_PIECE:
            return
    cases = [case for tableau in tableaux for rangee in tableau._cellStyles for case in rangee]
    avant = [(blanc, blanc.height) for blanc in blancs], [(case, case.topPadding, case.bottomPadding) for case in cases]
    for blanc in blancs:
        blanc.height *= 0.4
    for case in cases:
        case.topPadding, case.bottomPadding = max(1, case.topPadding - _RESSERRE), max(1, case.bottomPadding - _RESSERRE)
    _remesurer(tableaux)
    if besoin() - hauteur + 6 > 0:
        # Deux pages de toute façon : le dessin aéré revient, plutôt que resserré ET coupé.
        for blanc, haut in avant[0]:
            blanc.height = haut
        for case, dessus, dessous in avant[1]:
            case.topPadding, case.bottomPadding = dessus, dessous
        _remesurer(tableaux)


def _remesurer(tableaux: list[Any]) -> None:
    """La hauteur déjà mesurée d'un tableau ne vaut plus quand ses cases changent."""
    for tableau in tableaux:
        tableau._rowHeights = list(tableau._argH)


#: Points retirés en haut et en bas d'une case quand la pièce déborde de peu.
_RESSERRE = 3
#: Au-delà, deux pages sont attendues : la pièce garde son dessin aéré.
_PETITE_PIECE = 5


def _tableaux(bloc: Any) -> list[Any]:
    """Un tableau et ceux qu'il porte (le cadre des totaux en contient un)."""
    if not isinstance(bloc, Table):
        return []
    dedans = [t for rangee in bloc._cellvalues for case in rangee for piece in (case if isinstance(case, (list, tuple)) else [case])
              for t in _tableaux(piece)]
    return [*dedans, bloc]


def _texte_pdf(texte: str) -> str:
    """Échappe un texte libre pour Paragraph (B-507) : « Réf <ABC-12> » est
    un texte, pas une balise. Les retours à la ligne deviennent <br/> APRÈS
    l'échappement."""
    from xml.sax.saxutils import escape

    imprimable: str = signes_imprimables(escape(str(texte)).replace("\n", "<br/>"), SYNOPTIA_THEME.font_regular)
    return imprimable


def _montant_fr(valeur: float) -> str:
    """Un montant a la francaise : deux decimales, separateur virgule.

    B-267 : le document imprimait « 22.00 EUR » a cote de « TVA reduite 5,5% »
    et d'un « 0,00 » ecrit a la main. Deux signes decimaux dans une meme piece
    comptable, et le lecteur ne sait plus lequel separe les decimales.
    """
    # B-570 : l'écran groupe les milliers (Intl fr-FR) ; le PDF écrivait
    # « 1490,00 ». L'espace insécable (U+00A0) est dans Latin-1, donc sûre
    # avec les polices de base de ReportLab.
    formate = f"{abs(valeur):,.2f}"
    entier, decimales = formate.split(".")
    signe = "-" if valeur < 0 and formate != "0.00" else ""
    return f"{signe}{entier.replace(',', chr(0xA0))},{decimales}"


def _taux_fr(valeur: float) -> str:
    """Garder la décimale usuelle et les centièmes des taux particuliers."""
    taux = format(Decimal(str(valeur)).normalize(), "f")
    return taux.replace(".", ",") if "." in taux else taux + ",0"


def _quantite_fr(valeur: Any) -> str:
    """Une quantite : entiere quand elle l'est, virgule sinon.

    `str(3.0)` imprimait « 3.0 » - un point decimal de plus dans la meme page,
    et une quantite entiere ecrite comme une mesure.
    """
    try:
        nombre = float(valeur)
    except (TypeError, ValueError):
        return str(valeur)
    if nombre.is_integer():
        return str(int(nombre))
    # `:g` arrondirait a six chiffres significatifs (12345.75 -> 12345,8) ;
    # `str()` rend le plus court aller-retour exact.
    return str(nombre).replace(".", ",")


class InvoicePDFGenerator:
    """Generateur de factures PDF conformes France avec theming Synoptia."""

    def __init__(
        self,
        output_dir: str | None = None,
        theme: PDFTheme | None = None,
        *, creer_dossier: bool = True,
    ):
        """
        Initialise le generateur.

        Args:
            output_dir: Repertoire de sortie des PDFs. Si None, resolu automatiquement
                        depuis le dossier de travail configure (BUG-094).
            theme: Theme PDF a utiliser. Si None, theme Synoptia par defaut.
        """
        if output_dir is None:
            output_dir = resolve_invoice_output_dir()
        self.output_dir = Path(output_dir).expanduser()
        if creer_dossier:
            self.output_dir.mkdir(parents=True, exist_ok=True)
        self.theme = theme or SYNOPTIA_THEME
        self.styles = self.theme.get_styles()
        logger.info("InvoicePDFGenerator initialise : output_dir=%s", self.output_dir)

    # -----------------------------------------------------------------
    # Construction des blocs
    # -----------------------------------------------------------------

    def _build_doc_title_block(
        self,
        document_type: str,
        invoice_number: str,
    ) -> list[Any]:
        """Construit le bloc titre du document, sous la bande d'en-tête."""
        title_map = {
            "devis": "DEVIS",
            "facture": "FACTURE",
            "avoir": "AVOIR",
        }
        doc_title = title_map.get(document_type, "FACTURE")

        # Le flowable vit sous la bande dessinée par le canvas. En blanc, il
        # était donc blanc sur blanc et « FACTURE » disparaissait du PDF.
        title_style = ParagraphStyle(
            "DocTitle",
            fontName=self.theme.font_bold,
            fontSize=22,
            textColor=self.theme.c_primary_dark,
            leading=26,
        )
        number_style = ParagraphStyle(
            "DocNumber",
            fontName=self.theme.font_regular,
            fontSize=11,
            textColor=HexColor("#93A3C0"),
            leading=14,
        )

        elements: list[Any] = []
        elements.append(Paragraph(doc_title, title_style))
        elements.append(Spacer(1, 1 * mm))
        elements.append(Paragraph(f"N° {invoice_number}", number_style))
        elements.append(Spacer(1, 8 * mm))
        return elements

    def _build_parties_block(
        self,
        user_profile: dict[str, Any],
        contact_data: dict[str, Any],
    ) -> list[Any]:
        """Construit le bloc emetteur / destinataire cote a cote."""
        s = self.styles
        theme = self.theme

        # -- Emetteur --
        # B-507 (05/09/2026) : tout texte libre passe par _texte_pdf, sinon un
        # chevron devient une balise ReportLab (perte silencieuse ou 500).
        user_profile = {k: _texte_pdf(v) if isinstance(v, str) else v for k, v in user_profile.items()}
        contact_data = {k: _texte_pdf(v) if isinstance(v, str) else v for k, v in contact_data.items()}
        emetteur_parts: list[str] = []
        company = user_profile.get("company") or user_profile.get("name", "")
        if company:
            emetteur_parts.append(
                f'<font name="{theme.font_bold}" size="10">{company}</font>'
            )
        name = user_profile.get("name", "")
        forme = forme_juridique(user_profile.get("legal_form"))
        if forme.upper() == 'EI':
            emetteur_parts.append(f"{name} EI")
            name = ''
        elif forme:
            emetteur_parts.append(forme)
        capital = user_profile.get('share_capital', '')
        if capital:
            from app.services.user_profile import montant_du_capital
            montant = montant_du_capital(capital)
            if montant is not None:
                capital = f'{montant:,.2f}'.replace(',', ' ').replace('.', ',')
            emetteur_parts.append(f"Capital social : {capital} €")
        if name and name != company:
            emetteur_parts.append(name)
        address = user_profile.get("address", "")
        if address:
            emetteur_parts.append(address)
        if user_profile.get('billing_address'):
            emetteur_parts.append(f"Adresse de facturation : {user_profile['billing_address']}")
        siret = user_profile.get("siret") or user_profile.get("siren", "")
        if siret:
            emetteur_parts.append(f"SIRET : {siret}")
        code_ape = user_profile.get("code_ape", "")
        if code_ape:
            emetteur_parts.append(f"Code APE : {code_ape}")
        tva_intra = user_profile.get("tva_intra", "")
        if tva_intra:
            emetteur_parts.append(f"TVA intra : {tva_intra}")

        # -- Destinataire --
        dest_parts: list[str] = []
        dest_company = contact_data.get("company") or contact_data.get("name", "")
        if dest_company:
            dest_parts.append(
                f'<font name="{theme.font_bold}" size="10">{dest_company}</font>'
            )
        dest_name = contact_data.get("name", "")
        if dest_name and dest_name != dest_company:
            dest_parts.append(dest_name)
        dest_address = contact_data.get("address", "")
        if dest_address:
            dest_parts.append(dest_address)
        if contact_data.get('billing_address'):
            dest_parts.append(f"Adresse de facturation : {contact_data['billing_address']}")
        if contact_data.get("email"):
            dest_parts.append(contact_data["email"])
        if contact_data.get("phone"):
            dest_parts.append(contact_data["phone"])

        # Label
        label_style = ParagraphStyle(
            "PartyLabel",
            fontName=theme.font_bold,
            fontSize=8,
            textColor=theme.c_primary,
            spaceAfter=2,
        )

        header_data = [
            [
                Paragraph("ÉMETTEUR", label_style),
                Paragraph("DESTINATAIRE", label_style),
            ],
            [
                Paragraph("<br/>".join(emetteur_parts), s["normal"]),
                Paragraph("<br/>".join(dest_parts), s["normal"]),
            ],
        ]

        t = Table(header_data, colWidths=[85 * mm, 85 * mm])
        t.setStyle(
            TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ])
        )

        return [t, Spacer(1, 6 * mm)]

    def _build_info_block(
        self,
        invoice_data: dict[str, Any],
        document_type: str,
    ) -> list[Any]:
        """Construit le bloc d'informations (dates, statut) sous forme de pastilles."""
        theme = self.theme

        numero_label_map = {
            "devis": "Devis N.",
            "facture": "Facture N.",
            "avoir": "Avoir N.",
        }
        numero_label = numero_label_map.get(document_type, "Facture N.")

        issue_date = datetime.fromisoformat(
            invoice_data["issue_date"].replace("Z", "")
        ).strftime("%d/%m/%Y")
        due_date = datetime.fromisoformat(
            invoice_data["due_date"].replace("Z", "")
        ).strftime("%d/%m/%Y")

        status_label = libelle_statut_pdf(invoice_data["status"], document_type)
        if invoice_data.get("envoi_non_confirme") and invoice_data["status"] == "sent":
            status_label = "Émis" if document_type == "devis" else "Émise"

        info_data = [
            [numero_label, invoice_data["invoice_number"]],
            ["Date d’émission", issue_date],
            # Un avoir ne réclame rien : une échéance y faisait croire à une somme due.
            *([] if document_type == "avoir" else [["Valable jusqu’au" if document_type == "devis" else "Date d’échéance", due_date]]),
            # 0.93 : le PDF d'un devis se remet au client avant d'être marqué « Envoyé » ;
            # « Statut : Brouillon » s'imprimait donc sur la pièce qu'il signe.
            *([] if document_type == "devis" and invoice_data["status"] == "draft" else [["Statut", status_label]]),
        ]
        if invoice_data.get('service_date'):
            service_date = datetime.fromisoformat(invoice_data['service_date'].replace('Z', '')).strftime('%d/%m/%Y')
            info_data.append(['Date de livraison ou prestation', service_date])
        if invoice_data.get('purchase_order'):
            info_data.append(['Bon de commande', _texte_pdf(invoice_data['purchase_order'])])

        # Ajouter la duree de validite pour les devis
        validite = invoice_data.get("validite_jours")
        if document_type == "devis" and validite:
            info_data.insert(3, ["Validité", f"{validite} jour{'s' if validite > 1 else ''}"])

        cell_label = ParagraphStyle(
            "InfoLabel",
            fontName=theme.font_bold,
            fontSize=8.5,
            textColor=theme.c_text_dark,
        )
        cell_value = ParagraphStyle(
            "InfoValue",
            fontName=theme.font_regular,
            fontSize=8.5,
            textColor=theme.c_text_dark,
        )

        rows = []
        for label, value in info_data:
            rows.append([
                Paragraph(label, cell_label),
                Paragraph(str(value), cell_value),
            ])

        t = Table(rows, colWidths=[45 * mm, 125 * mm])
        t.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), theme.c_bg_light),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("LINEBELOW", (0, 0), (-1, -2), 0.4, theme.c_border),
                ("LINEBELOW", (0, -1), (-1, -1), 0.4, theme.c_border),
                ("LINEBEFORE", (0, 0), (0, -1), 0.4, theme.c_border),
                ("LINEAFTER", (-1, 0), (-1, -1), 0.4, theme.c_border),
                ("LINEABOVE", (0, 0), (-1, 0), 0.4, theme.c_border),
            ])
        )

        return [t, Spacer(1, 8 * mm)]

    def _build_lines_table(
        self,
        lines: list[dict[str, Any]],
        tva_applicable: bool,
        currency_symbol: str,
    ) -> list[Any]:
        """Construit le tableau des lignes de facturation."""
        theme = self.theme
        s = self.styles

        # Section heading
        heading = Paragraph(
            "DÉTAIL DES PRESTATIONS",
            ParagraphStyle(
                "LinesHeading",
                fontName=theme.font_bold,
                fontSize=9,
                textColor=theme.c_primary,
                spaceBefore=0,
                spaceAfter=4,
            ),
        )

        # Header row
        headers = ["Description", "Qté", "Prix unit. HT", "TVA", "Total HT", "Total TTC"]
        header_cells = [Paragraph(h, s["cell_header"]) for h in headers]

        table_data = [header_cells]

        for line in lines:
            if tva_applicable:
                tva_display = f"{_taux_fr(line['tva_rate'])}%"
                ttc_display = f"{_montant_fr(line['total_ttc'])} {currency_symbol}"
            else:
                tva_display = "0,0%"
                ttc_display = f"{_montant_fr(line['total_ht'])} {currency_symbol}"

            row = [
                Paragraph(_texte_pdf(line["description"]), s["cell"]),
                Paragraph(_quantite_fr(line["quantity"]), s["cell"]),
                Paragraph(f"{_montant_fr(line['unit_price_ht'])} {currency_symbol}", s["cell"]),
                Paragraph(tva_display, s["cell"]),
                Paragraph(f"{_montant_fr(line['total_ht'])} {currency_symbol}", s["cell"]),
                Paragraph(ttc_display, s["cell_bold"]),
            ]
            table_data.append(row)

        col_widths = [62 * mm, 14 * mm, 24 * mm, 18 * mm, 24 * mm, 28 * mm]
        t = Table(table_data, colWidths=col_widths)

        style_cmds: list[Any] = [
            # Header
            ("BACKGROUND", (0, 0), (-1, 0), theme.c_primary),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ALIGN", (0, 0), (-1, 0), "CENTER"),
            # Body alignment
            ("ALIGN", (0, 1), (0, -1), "LEFT"),
            ("ALIGN", (1, 1), (-1, -1), "CENTER"),
            # Padding
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            # Borders
            ("LINEBELOW", (0, 0), (-1, 0), 1, theme.c_primary),
            ("LINEBELOW", (0, 1), (-1, -1), 0.3, theme.c_border),
            # Zebra striping
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, theme.c_bg_stripe]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]
        t.setStyle(TableStyle(style_cmds))

        return [heading, Spacer(1, 2 * mm), t, Spacer(1, 8 * mm)]

    def _build_totals_block(
        self,
        invoice_data: dict[str, Any],
        tva_applicable: bool,
        currency_symbol: str,
        iban: str | None = None,
    ) -> list[Any]:
        """Construit le bloc des totaux, aligne a droite."""
        theme = self.theme
        s = self.styles

        if tva_applicable:
            rows_data = [
                ("Total HT", f"{_montant_fr(invoice_data['subtotal_ht'])} {currency_symbol}"),
                ("Total TVA", f"{_montant_fr(invoice_data['total_tax'])} {currency_symbol}"),
                ("Total TTC", f"{_montant_fr(invoice_data['total_ttc'])} {currency_symbol}"),
            ]
        else:
            rows_data = [
                ("Total HT", f"{_montant_fr(invoice_data['subtotal_ht'])} {currency_symbol}"),
                ("Total TVA", f"{_montant_fr(0.0)} {currency_symbol}"),
                ("Total TTC", f"{_montant_fr(invoice_data['subtotal_ht'])} {currency_symbol}"),
            ]

        if tva_applicable:
            # Ventiler les montants STOCKÉS, sans recalculer une pièce émise.
            # Les anciennes factures gardent donc leur arrondi historique.
            groupes: dict[Decimal, tuple[Decimal, Decimal]] = {}
            for line in invoice_data.get("lines", []):
                taux = Decimal(str(line["tva_rate"]))
                base, taxe = groupes.get(taux, (Decimal(0), Decimal(0)))
                ht = Decimal(str(line["total_ht"]))
                groupes[taux] = (base + ht, taxe + Decimal(str(line["total_ttc"])) - ht)
            if len(groupes) > 1:
                ventilation = []
                for taux, (base, taxe) in sorted(groupes.items()):
                    libelle_taux = _taux_fr(float(taux))
                    ventilation.extend([
                        (f"Base HT à {libelle_taux} %", f"{_montant_fr(float(base))} {currency_symbol}"),
                        (f"TVA à {libelle_taux} %", f"{_montant_fr(float(taxe))} {currency_symbol}"),
                    ])
                rows_data = ventilation + rows_data

        if paiement := invoice_data.get("paiement"):
            if avoir := paiement.get("avoir"):
                rows_data.append(("Avoir déduit", f"-{_montant_fr(avoir)} {currency_symbol}"))
            rows_data.extend([
                ("Déjà réglé", f"{_montant_fr(paiement['recu'])} {currency_symbol}"),
                ("Trop réglé", f"{_montant_fr(paiement['trop'])} {currency_symbol}") if paiement.get("trop")
                else ("Reste dû", f"{_montant_fr(paiement['reste'])} {currency_symbol}"),
            ])

        table_rows = []
        for i, (label, value) in enumerate(rows_data):
            is_ttc = i == len(rows_data) - 1
            if is_ttc:
                table_rows.append([
                    Paragraph(label, s["total_ttc_label"]),
                    Paragraph(value, s["total_ttc_value"]),
                ])
            else:
                table_rows.append([
                    Paragraph(label, s["total_label"]),
                    Paragraph(value, s["total_value"]),
                ])

        largeur_libelle = 40 if len(rows_data) > 3 else 30
        t = Table(table_rows, colWidths=[largeur_libelle * mm, 35 * mm])
        t.setStyle(
            TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                # Ligne de separation sous les lignes HT/TVA
                ("LINEBELOW", (0, 0), (-1, -2), 0.3, theme.c_border),
                # Fond colore pour la ligne TTC
                ("BACKGROUND", (0, -1), (-1, -1), theme.c_primary),
                ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
                # Bordure arrondie simulee par un contour
                ("BOX", (0, 0), (-1, -1), 0.5, theme.c_border),
            ])
        )

        # Le compte tient à gauche des totaux sans repousser les conditions en page suivante.
        if self._current_document_type == "facture" and iban:
            compte = [
                Paragraph("Règlement · IBAN", ParagraphStyle(
                    "TitreCompte", parent=s["normal_bold"], textColor=theme.c_primary, spaceAfter=3,
                )),
                Paragraph(iban_sur_papier(iban), ParagraphStyle("Compte", parent=s["normal"], fontSize=10)),
            ]
            largeur_totaux = (largeur_libelle + 35) * mm
            wrapper = Table([[compte, t]], colWidths=[170 * mm - largeur_totaux, largeur_totaux])
        else:
            wrapper = Table([[t]], colWidths=[170 * mm])
        wrapper.setStyle(
            TableStyle([
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ])
        )

        return [wrapper, Spacer(1, 6 * mm)]

    def _build_notes_block(
        self,
        notes: str,
    ) -> list[Any]:
        """Construit le bloc notes si present."""
        if not notes:
            return []
        s = self.styles
        theme = self.theme

        heading = Paragraph(
            "NOTES",
            ParagraphStyle(
                "NotesHeading",
                fontName=theme.font_bold,
                fontSize=9,
                textColor=theme.c_primary,
                spaceAfter=3,
            ),
        )
        body = Paragraph(_texte_pdf(notes), s["normal"])
        return [heading, body, Spacer(1, 4 * mm)]

    def _build_conditions_block(
        self,
        tva_applicable: bool,
        currency_symbol: str,
        currency: str = "EUR",
        invoice_data: dict[str, Any] | None = None,
        regime_tva: str = "normal",
    ) -> list[Any]:
        """Construit le bloc conditions de paiement et mentions legales.

        Les mentions de droit francais (penalites de retard L441-10, escompte,
        indemnite forfaitaire de 40 EUR art. L441-10) ne s'appliquent qu'a une
        facture en EUR / droit FR : sur une facture en devise etrangere (CAD,
        CHF...), on imprime une ligne neutre, comme generate_legal_mentions cote
        routeur. Sans ce garde-fou, le PDF affichait "40 CA$" + droit FR.
        """
        s = self.styles
        theme = self.theme

        # B-1357 : « TVA incluse » s'imprimait aussi quand toutes les lignes
        # sont à 0 %, ce qui est faux. Le motif d'une exonération (franchise,
        # formation...) n'est pas connu ici : la mention se borne au constat.
        lignes = (invoice_data or {}).get("lines") or []
        sans_tva = bool(lignes) and all(
            not float(ligne.get("tva_rate") or 0) for ligne in lignes
        )
        # P-119 : le régime déclaré au profil donne le motif. Textes relevés
        # le 25/09/2026 : service-public F31808 (franchise) ; CGI annexe II
        # art. 242 nonies A, I, 12° et art. 261, 4, 4° a (formation).
        if (not tva_applicable or sans_tva) and regime_tva == "exoneration_formation":
            tva_mention = "Exonération de TVA, art. 261, 4, 4° a du code général des impôts."
        elif (not tva_applicable or sans_tva) and regime_tva == "franchise":
            tva_mention = "TVA non applicable, art. 293 B du code général des impôts."
        elif not tva_applicable:
            tva_mention = "Aucune TVA facturée."
        elif sans_tva:
            tva_mention = "Aucune TVA facturée (taux de 0 % sur toutes les lignes)."
        else:
            tva_mention = "TVA incluse selon les taux en vigueur."

        heading = Paragraph(
            "CONDITIONS" if self._current_document_type in ("devis", "avoir") else "CONDITIONS DE PAIEMENT",
            ParagraphStyle(
                "ConditionsHeading",
                fontName=theme.font_bold,
                fontSize=9,
                textColor=theme.c_primary,
                spaceAfter=3,
            ),
        )

        donnees = invoice_data or {}
        if currency == "EUR":
            # B-1338 : « au taux légal » était sous le plancher de L441-10
            # (trois fois le taux d'intérêt légal) et l'escompte manquait
            # (L441-9). Taux supplétif de L441-10, sans chiffre qui vieillit.
            taux_particulier = donnees.get("late_penalty_rate")
            mention_penalite = (
                mention_penalite_taux(taux_particulier)
                if taux_particulier is not None else PENALITES_DEFAUT_EUR
            )
            penalty_lines = (
                f"{mention_penalite}<br/>"
                f"Indemnité forfaitaire pour frais de recouvrement : 40 {currency_symbol}.<br/>"
                # Une note qui accorde un escompte ne se fait pas démentir deux lignes plus bas.
                + ("" if "escompte" in str(donnees.get("notes") or "").casefold() else "Escompte pour paiement anticipé : néant.<br/>")
            )
        else:
            penalty_lines = (
                "En cas de retard de paiement, des pénalités pourront être appliquées "
                "selon les conditions convenues entre les parties.<br/>"
            )

        # B-339 (05/09/2026) : « net à 30 jours » était écrit en dur, sous une
        # échéance à 90 jours négociée à la conversion du devis. Les conditions
        # de la pièce, quand elle en porte, remplacent le texte par défaut ; les
        # mentions calculées à la conversion remplacent les pénalités génériques.
        payment_terms = (donnees.get("payment_terms") or "").strip()
        payment_method = (donnees.get("payment_method") or "").strip()
        convenu = donnees.get("reglement")
        legal_mentions = (donnees.get("legal_mentions") or "").strip()
        if convenu is not None:
            # 0.93 : « Paiement à 30 jours » s'imprimait sous une échéance à 15 ou 60 jours.
            reglement = f"{_texte_pdf(convenu)}<br/>" if convenu else ""
        elif payment_terms:
            # Revue COCO 0.67 : textes libres, donc échappés comme les autres (B-507).
            reglement = f"Paiement à {_texte_pdf(payment_terms)}"
            if payment_method:
                reglement += f", par {_texte_pdf(payment_method)}"
            reglement += ".<br/>"
        else:
            # B-1357 : « à réception de facture, net à 30 jours » se contredisait.
            reglement = "Paiement à 30 jours à compter de la réception de la facture.<br/>"
        if legal_mentions:
            if "escompte" in str(donnees.get("notes") or "").casefold():
                legal_mentions = legal_mentions.replace("Escompte pour paiement anticipé : néant.", "").strip()
            penalty_lines = _texte_pdf(legal_mentions) + "<br/>"

        if self._current_document_type == "avoir":
            # P-154 : un avoir ne réclame rien : ni délai de paiement, ni
            # pénalités de retard, ni indemnité de recouvrement. Il cite la
            # facture qu'il corrige quand elle est connue.
            origine = donnees.get("facture_origine") or {}
            numero_origine = origine.get("numero")
            # Un jeton PROV- n'est pas la référence de la facture initiale (§ 220).
            if isinstance(numero_origine, str) and numero_origine.startswith("PROV-"):
                numero_origine = ""
            reference = (
                f"Avoir sur la facture n° {_texte_pdf(numero_origine)} du {_texte_pdf(origine['date'])}.<br/>"
                if numero_origine and origine.get("date")
                else ""
            )
            reglement = f"{reference}Montant à déduire du solde dû ou à rembourser au client.<br/>"
            penalty_lines = ""

        conditions_text = f"{reglement}{penalty_lines}<b>Mentions légales :</b> {tva_mention}"
        body = Paragraph(conditions_text, s["small"])

        # 0.93 (Plateau, passe 2) : sur un devis de deux lignes avec une note, la
        # mention légale partait seule en page 2. Le bloc ne se coupe plus.
        if self._current_document_type == "devis":
            return self._avec_place_pour_signer([heading, body])
        return [KeepTogether([heading, body])]

    def _avec_place_pour_signer(self, conditions: list[Any]) -> list[Any]:
        """0.93 (décision de Ludo du 22/12) : au bas du devis, la place où le client donne son accord.

        Elle se pose à droite des conditions, pour ne pas envoyer un petit devis sur deux pages.
        Des conditions très longues gardent toute la largeur : la case passe dessous.
        """
        theme = self.theme
        # 6 points de marge intérieure de chaque côté : la page de ReportLab les retire au texte.
        largeur = A4[0] - (theme.margin_left + theme.margin_right) * mm - 12
        case = Table(
            [[Paragraph("Bon pour accord, date et signature", ParagraphStyle(
                "PlacePourSigner", fontName=theme.font_bold, fontSize=9, leading=11, textColor=theme.c_primary,
            ))]],
            colWidths=[66 * mm], rowHeights=[28 * mm],
        )
        case.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOX", (0, 0), (-1, -1), 0.6, HexColor("#93A3C0")),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
        ]))
        gauche = largeur - 72 * mm
        hauteur = sum(bloc.wrap(gauche, 100_000)[1] for bloc in conditions)
        if hauteur > 80 * mm:
            return [*conditions, Spacer(1, 4 * mm), case]
        cote_a_cote = Table([[conditions, case]], colWidths=[gauche, 72 * mm])
        cote_a_cote.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        return [cote_a_cote]

    # -----------------------------------------------------------------
    # Generation principale
    # -----------------------------------------------------------------

    def generate_invoice_pdf(
        self,
        invoice_data: dict[str, Any],
        contact_data: dict[str, Any],
        user_profile: dict[str, Any],
        currency: str = "EUR",
        *,
        conserver_existant: bool = False,
        numero_fichier: str | None = None,
        empreinte_archive: str | None = None,
    ) -> str:
        """
        Genere une facture PDF avec le theme Synoptia.

        Args:
            invoice_data: Donnees de la facture (invoice_number, lines, totals, etc.)
            contact_data: Donnees du client (name, email, company, address, etc.)
            user_profile: Donnees du profil utilisateur (nom, entreprise, SIREN, adresse)
            currency: Code devise (EUR, CHF, USD, GBP)

        Returns:
            Chemin absolu du fichier PDF genere
        """
        numero = numero_fichier or invoice_data["invoice_number"]
        contenu = self.composer_pdf(invoice_data, contact_data, user_profile, currency, empreinte_archive)
        if conserver_existant:
            return self.publier_pdf(numero, contenu)
        filepath = self.output_dir / f"{numero}.pdf"
        filepath.write_bytes(contenu)
        logger.info("Invoice PDF generated: %s", filepath)
        return str(filepath.absolute())

    def publier_pdf(self, numero: str, contenu: bytes) -> str:
        """Publication atomique sans remplacement, y compris depuis la carte d'un mail."""
        with tempfile.NamedTemporaryFile(dir=self.output_dir) as provisoire:
            provisoire.write(contenu)
            provisoire.flush()
            os.link(provisoire.name, self.output_dir / f"{numero}.pdf")
        return str(chemin_pdf_a_ouvrir(str(self.output_dir), numero))

    def composer_pdf(
        self, invoice_data: dict[str, Any], contact_data: dict[str, Any],
        user_profile: dict[str, Any], currency: str, empreinte_archive: str | None = None,
    ) -> bytes:
        """Le même rendu en mémoire pour l'aperçu du mail et l'export sur disque."""
        theme = self.theme
        currency_symbol = CURRENCY_SYMBOLS.get(currency, currency)
        invoice_number = invoice_data["invoice_number"]
        numero_affiche = _numero_imprime(invoice_number)
        donnees_imprimees = {**invoice_data, "invoice_number": numero_affiche}

        document_type = invoice_data.get("document_type", "facture")
        tva_applicable = invoice_data.get("tva_applicable", True)

        # Footer lines
        company = user_profile.get("company", "")
        siret = user_profile.get("siret") or user_profile.get("siren", "")
        tva_intra = user_profile.get("tva_intra", "")
        footer_parts = [p for p in [company, f"SIRET {siret}" if siret else "", f"TVA {tva_intra}" if tva_intra else ""] if p]
        footer_lines = [" - ".join(footer_parts)] if footer_parts else []
        footer_lines.append(f"Document généré par THÉRÈSE - {datetime.now().strftime('%d/%m/%Y')}")

        user_profile = dict(user_profile)
        image = user_profile.pop("logo_png", None)
        logo = ImageReader(BytesIO(sur_papier(b64decode(image, validate=True)))) if image else None
        on_first, on_later = _make_header_footer(theme, footer_lines, logo)

        # Document
        contenu = BytesIO()
        doc = SimpleDocTemplate(
            contenu,
            pagesize=A4,
            rightMargin=theme.margin_right * mm,
            leftMargin=theme.margin_left * mm,
            topMargin=(theme.margin_top + theme.header_height) * mm,
            bottomMargin=(theme.margin_bottom + 10) * mm,
            subject=f"THERESE-ARCHIVE-SHA256:{empreinte_archive}" if empreinte_archive else None,
        )

        # Store document_type for use in conditions block
        self._current_document_type = document_type

        # Story
        story: list[Any] = []

        # 1. Titre du document (dans l'espace sous la bande d'en-tête)
        story.extend(self._build_doc_title_block(document_type, numero_affiche))

        # 2. Emetteur / Destinataire
        story.extend(self._build_parties_block(user_profile, contact_data))

        # 3. Informations facture
        story.extend(self._build_info_block(donnees_imprimees, document_type))

        # 4. Lignes de facturation
        story.extend(
            self._build_lines_table(
                invoice_data["lines"],
                tva_applicable,
                currency_symbol,
            )
        )

        # 5. Totaux
        story.extend(
            self._build_totals_block(invoice_data, tva_applicable, currency_symbol, user_profile.get("iban"))
        )

        # 6. Notes
        story.extend(self._build_notes_block(invoice_data.get("notes", "")))

        # 7. Conditions de paiement
        story.extend(
            self._build_conditions_block(
                tva_applicable, currency_symbol, currency, invoice_data,
                regime_tva=str(user_profile.get("regime_tva") or "normal"),
            )
        )

        # Build PDF
        _tenir_sur_une_page(story, doc.width, doc.height)
        doc.build(story, onFirstPage=on_first, onLaterPages=on_later)
        return contenu.getvalue()

    def delete_invoice_pdf(self, invoice_number: str) -> bool:
        """
        Supprime un fichier PDF de facture.

        Args:
            invoice_number: Numero de facture

        Returns:
            True si supprime, False sinon
        """
        filename = f"{invoice_number}.pdf"
        filepath = self.output_dir / filename

        if filepath.exists():
            filepath.unlink()
            logger.info("Invoice PDF deleted: %s", filepath)
            return True

        logger.warning("Invoice PDF not found: %s", filepath)
        return False
