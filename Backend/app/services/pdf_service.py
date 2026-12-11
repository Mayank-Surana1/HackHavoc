import io
import json
import unicodedata
from html import escape
from uuid import UUID

def _safe_text(value: object) -> str:
    """Prepare setter-provided text for ReportLab's paragraph markup and fonts."""
    text = str(value)
    replacements = {
        "×": "x",
        "÷": "/",
        "−": "-",
        "–": "-",
        "—": "-",
        "≤": "<=",
        "≥": ">=",
        "²": "^2",
        "³": "^3",
        "μ": "micro",
        "µ": "micro",
        "°": " degrees",
        "→": "->",
        "←": "<-",
        "α": "alpha",
        "β": "beta",
        "γ": "gamma",
        "Δ": "Delta ",
        "δ": "delta ",
    }
    for source, replacement in replacements.items():
        text = text.replace(source, replacement)
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return escape(ascii_text).replace("\n", "<br/>")


def render_question_paper_pdf(
    serialized_content: str,
    *,
    paper_id: UUID,
    version: int,
    centre_name: str,
    watermark_code: str,
) -> bytes:
    # Keep ReportLab out of FastAPI's startup path; API access remains available
    # if the PDF dependency has not yet been installed in the active environment.
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    paper = json.loads(serialized_content)
    questions = paper.get("questions")
    if not isinstance(questions, list) or not questions:
        raise ValueError("Paper content does not contain a question list")

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=24 * mm,
        bottomMargin=22 * mm,
        title="Ghost Paper Examination",
        author="Ghost Paper Administration",
    )

    base_styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "PaperTitle",
        parent=base_styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#111827"),
        spaceAfter=5 * mm,
    )
    meta_style = ParagraphStyle(
        "PaperMeta",
        parent=base_styles["Normal"],
        fontName="Helvetica",
        fontSize=9,
        leading=13,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#475569"),
        spaceAfter=8 * mm,
    )
    question_style = ParagraphStyle(
        "Question",
        parent=base_styles["BodyText"],
        fontName="Helvetica-Bold",
        fontSize=10,
        leading=15,
        textColor=colors.HexColor("#111827"),
        spaceBefore=3 * mm,
        spaceAfter=1.5 * mm,
    )
    option_style = ParagraphStyle(
        "Option",
        parent=base_styles["BodyText"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        leftIndent=5 * mm,
        textColor=colors.HexColor("#1f2937"),
        spaceAfter=1 * mm,
    )
    story = [
        Paragraph(_safe_text(paper.get("title", "Examination Paper")), title_style),
        Paragraph(
            f"Paper ID: {_safe_text(paper_id)} &nbsp;&nbsp; | &nbsp;&nbsp; Version {version}"
            f" &nbsp;&nbsp; | &nbsp;&nbsp; {len(questions)} questions",
            meta_style,
        ),
    ]

    for index, question in enumerate(questions, start=1):
        if not isinstance(question, dict):
            continue
        topic = _safe_text(question.get("topic", ""))
        difficulty = _safe_text(question.get("difficulty", ""))
        body = _safe_text(question.get("body", ""))
        story.append(
            Paragraph(
                f"{index}. {body} &nbsp; "
                f"<font color='#64748b'>[{topic} - Level {difficulty}]</font>",
                question_style,
            )
        )
        options = question.get("options", [])
        if isinstance(options, list):
            for option_index, option in enumerate(options):
                label = chr(ord("A") + option_index) if option_index < 26 else str(option_index + 1)
                story.append(Paragraph(f"{label}. {_safe_text(option)}", option_style))
        story.append(Spacer(1, 2 * mm))

    def draw_footer(canvas, _document):
        canvas.saveState()
        printable_watermark = unicodedata.normalize(
            "NFKD", f"{centre_name}  |  COPY {watermark_code}"
        ).encode("ascii", "ignore").decode()
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#e2e8f0"))
        canvas.setFont("Helvetica-Bold", 16)
        canvas.translate(A4[0] / 2, A4[1] / 2)
        canvas.rotate(35)
        canvas.drawCentredString(0, 0, printable_watermark[:72])
        canvas.restoreState()
        canvas.setStrokeColor(colors.HexColor("#cbd5e1"))
        canvas.line(20 * mm, 16 * mm, A4[0] - 20 * mm, 16 * mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(20 * mm, 11 * mm, f"CONFIDENTIAL - COPY {watermark_code}")
        canvas.drawRightString(A4[0] - 20 * mm, 11 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()
