"""
Tool 7 — render_pdf

Renders the application package into three PDFs using reportlab.

  render_resume(markdown, out_path)
  render_cover_letter(markdown, out_path)
  render_fit_report(fit, role, company, out_path)

Markdown handled: # / ## / ### headings, - bullets, **bold**, blank-line paras.
This is a small intentional subset — enough for resumes and letters.
"""
import re
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                ListFlowable, ListItem, HRFlowable)


def _styles():
    s = getSampleStyleSheet()
    s.add(ParagraphStyle("JADocTitle", parent=s["Title"], fontSize=20,
                         spaceAfter=4, textColor=HexColor("#1a1a1a")))
    s.add(ParagraphStyle("JAH1", parent=s["Heading1"], fontSize=13,
                         spaceBefore=12, spaceAfter=4, textColor=HexColor("#2c3e50")))
    s.add(ParagraphStyle("JAH2", parent=s["Heading2"], fontSize=11,
                         spaceBefore=8, spaceAfter=2, textColor=HexColor("#34495e")))
    s.add(ParagraphStyle("JABody", parent=s["Normal"], fontSize=10,
                         leading=14, spaceAfter=6))
    s.add(ParagraphStyle("JABullet", parent=s["Normal"], fontSize=10, leading=13))
    return s


def _inline(text):
    """Convert **bold** to reportlab markup and escape stray XML chars."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", text)
    return text


def _markdown_to_flowables(md, styles):
    flow = []
    bullet_buffer = []

    def flush_bullets():
        if bullet_buffer:
            flow.append(ListFlowable(
                [ListItem(Paragraph(_inline(b), styles["JABullet"]), leftIndent=12)
                 for b in bullet_buffer],
                bulletType="bullet", start="•", leftIndent=14))
            flow.append(Spacer(1, 4))
            bullet_buffer.clear()

    for raw in md.splitlines():
        line = raw.rstrip()
        if not line.strip():
            flush_bullets()
            continue
        if line.startswith("### "):
            flush_bullets(); flow.append(Paragraph(_inline(line[4:]), styles["JAH2"]))
        elif line.startswith("## "):
            flush_bullets(); flow.append(Paragraph(_inline(line[3:]), styles["JAH1"]))
        elif line.startswith("# "):
            flush_bullets()
            flow.append(Paragraph(_inline(line[2:]), styles["JADocTitle"]))
            flow.append(HRFlowable(width="100%", thickness=0.6,
                                   color=HexColor("#cccccc"), spaceAfter=6))
        elif line.lstrip().startswith(("- ", "* ", "• ")):
            bullet_buffer.append(line.lstrip()[2:])
        else:
            flush_bullets()
            flow.append(Paragraph(_inline(line), styles["JABody"]))
    flush_bullets()
    return flow


def _build(out_path, flowables):
    doc = SimpleDocTemplate(out_path, pagesize=letter,
                            topMargin=0.8 * inch, bottomMargin=0.8 * inch,
                            leftMargin=0.9 * inch, rightMargin=0.9 * inch)
    doc.build(flowables)
    return out_path


def render_resume(markdown, out_path):
    styles = _styles()
    return _build(out_path, _markdown_to_flowables(markdown, styles))


def render_cover_letter(markdown, out_path):
    styles = _styles()
    return _build(out_path, _markdown_to_flowables(markdown, styles))


def render_fit_report(fit, role, company, out_path):
    """Fit report is structured, not free markdown — built explicitly."""
    styles = _styles()
    score = fit.get("score", 0)
    color = ("#27ae60" if score >= 75 else
             "#f39c12" if score >= 50 else "#e74c3c")

    flow = [
        Paragraph("Fit Report", styles["JADocTitle"]),
        HRFlowable(width="100%", thickness=0.6, color=HexColor("#cccccc"), spaceAfter=8),
        Paragraph(f"{role.get('job_title','Role')} &mdash; "
                  f"{company.get('company_name','Company')}", styles["JABody"]),
        Paragraph(f'<font size="32" color="{color}"><b>{score}</b></font>'
                  f'<font size="14" color="#888888">/100</font>', styles["JABody"]),
        Spacer(1, 6),
        Paragraph(_inline(fit.get("summary", "")), styles["JABody"]),
    ]

    def section(title, items):
        if not items:
            return
        flow.append(Paragraph(title, styles["JAH1"]))
        flow.append(ListFlowable(
            [ListItem(Paragraph(_inline(str(i)), styles["JABullet"]), leftIndent=12)
             for i in items],
            bulletType="bullet", start="•", leftIndent=14))

    section("What's strong", fit.get("strengths", []))
    section("What's missing", fit.get("gaps", []))
    section("What to address", fit.get("to_address", []))

    overlap = fit.get("_keyword_overlap")
    if overlap:
        flow.append(Paragraph("Keyword match", styles["JAH1"]))
        flow.append(Paragraph(
            f"{overlap['match_pct']}% of required skills evidenced in resume. "
            f"Matched: {', '.join(overlap['matched']) or 'none'}. "
            f"Missing: {', '.join(overlap['missing']) or 'none'}.",
            styles["JABody"]))

    return _build(out_path, flow)
