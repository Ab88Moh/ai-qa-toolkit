"""Create the sample files in samples/. Run:  python samples/make_samples.py   (needs reportlab, openpyxl)

The requirements are fictional (an online banking portal) and written as free text,
in English and German, to demonstrate PDF extraction, review, test design and versioning.
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).parent

LOCKOUT = [
    ("h2", "2.1 Account lockout"),
    (
        "p",
        "Customers reported attacks that try many passwords. "
        "As a registered customer, I want my account to be locked after repeated failed logins, "
        "so that my account is protected from password guessing.",
    ),
    ("p", "Acceptance criteria:"),
    (
        "li",
        "Given {n} failed login attempts within 10 minutes, when I try to log in again, then the account is locked for 15 minutes",
    ),
    ("li", "Given a locked account, when 15 minutes have passed, then I can log in again"),
    ("p", "Business rules:"),
    ("li", "Rule: The failed attempt counter resets after a successful login"),
    ("p", "Priority: High"),
]
PASSWORD = [
    ("h2", "2.2 Password rules"),
    ("p", "As a new customer, I want to {verb} password, so that only I can access my account."),
    ("p", "Acceptance criteria:"),
    ("li", "The password must have at least 8 and at most 64 characters"),
    ("li", "If the password contains no digit, then an error message is shown"),
    (
        "li",
        "If the password contains no uppercase letter and no special character, then an error message is shown",
    ),
    ("p", "Priority: High"),
]
SESSION = [
    ("h2", "2.3 Session timeout"),
    (
        "p",
        "As a customer, I want the session to end quickly when I am inactive, so that nobody else can use it.",
    ),
    ("p", "Acceptance criteria:"),
    ("li", "The session ends after a reasonable time"),
    ("li", "The user is informed in a user-friendly way"),
]
TWO_FA = [
    ("h2", "2.4 Two-factor authentication"),
    (
        "p",
        "As a customer, I want to confirm each login with a one-time code, so that a stolen password alone is not enough.",
    ),
    ("p", "Acceptance criteria:"),
    (
        "li",
        "Given a correct password, when I enter a valid 6-digit code within 5 minutes, then I am logged in",
    ),
    ("li", "Given an expired code, when I enter it, then an error message is shown"),
    ("p", "Priority: High"),
]
GERMAN = [
    ("h1", "3 Überweisungen"),
    ("p", "Dieses Kapitel beschreibt Überweisungen im Online-Banking."),
    ("h2", "3.1 Überweisungslimit"),
    (
        "p",
        "Als Kunde möchte ich Überweisungen bis zu einem Tageslimit ausführen, damit mein Konto vor Missbrauch geschützt ist.",
    ),
    ("p", "Akzeptanzkriterien:"),
    (
        "li",
        "Gegeben ein Tageslimit von 5000 EUR, wenn ich eine Überweisung von höchstens 5000 EUR ausführe, dann wird die Überweisung ausgeführt",
    ),
    (
        "li",
        "Wenn der Betrag das Tageslimit überschreitet, dann wird die Überweisung mit einer Fehlermeldung abgelehnt",
    ),
    ("li", "Der Betrag muss mindestens 1 EUR betragen"),
    ("p", "Priorität: Hoch"),
    ("h2", "3.2 Überweisungsstatus"),
    (
        "p",
        "Als Kunde möchte ich den Status meiner Überweisung sehen, damit ich weiß, ob sie ausgeführt wurde.",
    ),
    ("p", "Akzeptanzkriterien:"),
    ("li", "Eine neue Überweisung hat den Status offen"),
    ("li", "Nach der Freigabe wechselt der Status von offen zu genehmigt"),
    ("li", "Nach der Ausführung wechselt der Status von genehmigt zu bezahlt"),
    (
        "li",
        "Eine bezahlte Überweisung kann nicht wieder offen werden, dann wird eine Fehlermeldung angezeigt",
    ),
]
REPORTING = [
    ("h1", "4 Reporting"),
    ("p", "The system shall export account statements as PDF files."),
    ("p", "Acceptance criteria:"),
    ("li", "Statements of at most 12 months can be exported in one file"),
    ("li", "If more than 12 months are selected, then an error message is shown"),
]


def fill(blocks, **kw):
    return [(k, t.format(**kw) if kw else t) for k, t in blocks]


def build(version: int):
    intro = [
        ("title", f"Online Banking Portal - Requirements Specification v{version}.0"),
        (
            "p",
            "Fictional sample document for the AI QA Toolkit. It mixes English and German requirements written as free text.",
        ),
        ("h1", "1 Introduction"),
        (
            "p",
            "The portal lets private customers manage accounts and transfers. This document lists the user requirements "
            "agreed with the business department. Technical requirements are described elsewhere.",
        ),
        ("h1", "2 Login and Security"),
    ]
    if version == 1:
        body = fill(LOCKOUT, n=3) + fill(PASSWORD, verb="set a") + SESSION
    else:  # v2: lockout changed (3 -> 5), password wording only, session deleted, two-factor added
        body = fill(LOCKOUT, n=5) + fill(PASSWORD, verb="choose my own") + TWO_FA
    return intro + body + GERMAN + REPORTING


def write_pdf(blocks, path: Path):
    ss = getSampleStyleSheet()
    style = {
        "title": ss["Title"],
        "h1": ss["Heading1"],
        "h2": ss["Heading2"],
        "p": ss["BodyText"],
        "li": ss["BodyText"],
    }
    flow = []
    for kind, text in blocks:
        flow.append(Paragraph(("- " if kind == "li" else "") + text, style[kind]))
        if kind in ("p", "title"):
            flow.append(Spacer(1, 4))
    SimpleDocTemplate(str(path), pagesize=A4, title=path.stem).build(flow)


def write_excel(path: Path, with_rows: bool):
    wb = Workbook()
    ws = wb.active
    ws.title = "Backlog"
    head = [
        "Story ID",
        "Title",
        "As a (role)",
        "I want (goal)",
        "So that (benefit)",
        "Acceptance criteria",
        "Business rules / notes",
        "Priority",
    ]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    if with_rows:
        ws.append(
            [
                "US-101",
                "Change e-mail address",
                "registered customer",
                "change my e-mail address",
                "I receive notifications at my new address",
                "Given a valid new address, when I confirm the link within 24 hours, then the address is changed\n"
                "If the link is older than 24 hours, then an error message is shown",
                "",
                "Medium",
            ]
        )
        ws.append(
            [
                "US-102",
                "Kontoauszug herunterladen",
                "Kunde",
                "meinen Kontoauszug herunterladen",
                "ich meine Ausgaben prüfen kann",
                "Der Download startet schnell",
                "",
                "Niedrig",
            ]
        )
    for col, w in zip("ABCDEFGH", [10, 28, 20, 34, 34, 70, 30, 10], strict=True):
        ws.column_dimensions[col].width = w
    wb.save(path)


if __name__ == "__main__":
    write_pdf(build(1), HERE / "requirements_v1.pdf")
    write_pdf(build(2), HERE / "requirements_v2.pdf")
    write_excel(HERE / "template.xlsx", with_rows=False)
    write_excel(HERE / "stories.xlsx", with_rows=True)
    print("samples written to", HERE)
