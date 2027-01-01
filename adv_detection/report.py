"""Local analyst report. Draw plain text only, without loading external resources."""

from io import BytesIO
from pathlib import Path
from textwrap import wrap

from fastapi import HTTPException
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from .exports import final_rule
from .history import summary
from .reviews import read_reviews

INK = "#141414"
GRAY = "#525252"
RED = "#b52225"


def _text(value: str) -> str:
    # PDF core fonts lack full Unicode. Preserve non-ASCII code points as escapes.
    return "".join(c if " " <= c <= "~" else ascii(c)[1:-1] for c in value)


def scores(counts: dict) -> list[str]:
    tp, fp, fn = counts["detected"], counts["flagged"], counts["missed"]

    def percent(n, d):
        return f"{100 * n / d:.1f}%" if d else "n/a"

    return [percent(tp, tp + fp), percent(tp, tp + fn), percent(2 * tp, 2 * tp + fp + fn)]


def pdf(folder: Path) -> bytes:
    rule = final_rule(folder)
    report = summary(folder, None)
    held = report["held_out"]
    out = BytesIO()
    doc = Canvas(out, pagesize=A4)
    doc.setTitle("Detection assessment / " + folder.name)
    doc.setAuthor("adv-detection")

    def line(x, y, text, size=10, color=INK, font="Helvetica"):
        doc.setFillColor(color)
        doc.setFont(font, size)
        doc.drawString(x, y, str(text))

    def heading(y, title):
        line(44, y, title, 11, INK, "Helvetica-Bold")
        doc.setStrokeColor("#cbcbcb")
        doc.line(44, y - 9, 550, y - 9)

    def page(title):
        line(44, 796, "///  ADV-DETECTION", 10, RED, "Courier-Bold")
        line(348, 796, folder.name, 10, GRAY, "Courier")
        line(44, 744, title, 26, INK, "Helvetica-Bold")
        line(44, 34, "PRIVATE   /   LOCAL EVALUATION", 9, GRAY, "Courier")
        line(486, 34, f"PAGE  {doc.getPageNumber():02}", 9, GRAY, "Courier")

    page("Detection assessment")
    for i, text in enumerate(wrap(_text(rule.title), 80)[:2]):
        line(44, 716 - 14 * i, text, 10, GRAY, "Courier")
    line(
        44,
        667,
        f"Started {_text(report['started'][:19].replace('T', ' '))[:19]} UTC    /    Selected attempt {report['selected_attempt']} of {len(report['attempts'])}",
        10,
    )
    heading(630, "01    Held-out performance")
    for i, (label, value) in enumerate(
        zip(["Precision", "Recall", "F1 score"], scores(held), strict=True)
    ):
        line(44 + 172 * i, 591, label, 10, GRAY)
        line(44 + 172 * i, 559, value, 21, INK, "Courier-Bold")
    line(
        44,
        533,
        "Undefined ratios are shown as n/a. Counts below refer to individual labelled events.",
        10,
        GRAY,
    )
    heading(493, "02    Event outcomes")
    for i, name in enumerate(["Split", "Detected", "Missed", "False positives", "Benign clear"]):
        line(44 + 104 * i, 459, name, 10, GRAY)
    for j, (name, c) in enumerate([("Training", report["training"]), ("Held-out", held)]):
        line(44, 436 - 22 * j, name)
        for i, key in enumerate(["detected", "missed", "flagged", "benign_clear"], 1):
            line(
                44 + 104 * i,
                436 - 22 * j,
                c[key],
                11,
                RED if c[key] and i in (2, 3) else INK,
                "Courier-Bold",
            )
    try:
        reviews = read_reviews(folder)
        closed = sum(r.status != "investigating" for r in reviews.values())
        exceptions = sum(r.status == "exception" for r in reviews.values())
        review = f"Held-out false positives reviewed  {closed} of {held['flagged']}    /    Business exceptions  {exceptions}"
    except HTTPException:
        review = "Review records unavailable."
    line(44, 382, review, 10, GRAY)
    heading(342, "03    Findings and recommendations")
    findings = []
    attacks = held["detected"] + held["missed"]
    benign = held["flagged"] + held["benign_clear"]
    if not attacks:
        findings.append(
            "No malicious events were held out. Add labelled malicious events before assessing recall."
        )
    elif held["missed"]:
        findings.append(
            f"The rule missed {held['missed']} of {attacks} malicious events. Check failed conditions and missing fields in the event inspector."
        )
    else:
        findings.append(
            "The rule detected every malicious event in this sample. Validate coverage on a separate sample with different event patterns."
        )
    if not benign:
        findings.append(
            "No benign events were held out. Add routine activity to estimate false positives."
        )
    elif held["flagged"]:
        findings.append(
            f"{held['flagged']} of {benign} benign events triggered alerts. Verify business approvals and document the reasons for exceptions."
        )
    else:
        findings.append(
            f"No alerts on {benign} benign events. Include approved but uncommon changes in the next test."
        )
    findings.append(
        "Use training data for revisions. If these results inform changes, reserve a fresh held-out set for independent validation."
    )
    y = 308
    for i, finding in enumerate(findings, 1):
        line(44, y, f"{i:02}", 10, RED, "Courier-Bold")
        for text in wrap(finding, 78):
            line(74, y, text, 10, font="Courier")
            y -= 15
        y -= 13
    line(
        44,
        87,
        "Offline pySigma and Zircolite evaluation. No live SIEM validation.",
        10,
        GRAY,
    )
    line(
        44,
        69,
        "The appendix includes the rule and may contain sensitive values. Review before sharing.",
        10,
        GRAY,
    )
    doc.showPage()
    page("Selected Sigma rule")
    line(
        44,
        711,
        "Display copy / long lines wrap and non-ASCII characters are escaped. Use rule.yml for import.",
        10,
        GRAY,
    )
    y = 671
    for raw in rule.yaml().splitlines():
        for text in wrap(_text(raw), 90, replace_whitespace=False, drop_whitespace=False) or [""]:
            if y < 70:
                doc.showPage()
                page("Selected Sigma rule / continued")
                y = 702
            line(44, y, text, 9, INK, "Courier")
            y -= 13
    doc.save()
    return out.getvalue()
