"""Create the extended sample: banking_requirements_v1.pdf, banking_requirements_v2.pdf and banking_catalog.yaml.

Run:  python samples/make_banking_samples.py      (needs reportlab and pyyaml)

The sample is a test oracle. 32 fictional user stories (English and German) contain planted errors of every kind
the toolkit should handle: requirement defects, PDF extraction pitfalls, test design difficulties and version
changes. One data structure below produces the PDFs AND the answer key (banking_catalog.yaml), so they always agree.

Catalog fields per story
  defects       planted requirement defects: type, and which layer is expected to find it
                (rules = rule check, mock = rule-based mock LLM, llm = a real model, rag = search across stories,
                 human = only a person)
  gate1         expected Gate 1 result: pass, fail or either (depends on the model)
  techniques    test techniques that fit
  boundaries    boundary values a good test design should contain (2-value BVA)
  pitfalls      extraction pitfalls built into the PDF
  v2            what happens to the story in version 2: unchanged, editorial, changed, deleted, split
"""

from __future__ import annotations

import copy
from pathlib import Path

import yaml
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = Path(__file__).parent


def S(
    key,
    section,
    title,
    lang,
    sentence,
    ac,
    rules=(),
    prio="",
    defects=(),
    gate1="pass",
    techniques=(),
    boundaries=(),
    pitfalls=(),
    v2="unchanged",
    **kw,
):
    return {
        "key": key,
        "section": section,
        "title": title,
        "lang": lang,
        "sentence": sentence,
        "ac": list(ac),
        "rules": list(rules),
        "priority": prio,
        "defects": [dict(d) for d in defects],
        "gate1": gate1,
        "techniques": list(techniques),
        "boundaries": list(boundaries),
        "pitfalls": list(pitfalls),
        "v2": v2,
        **kw,
    }


def D(type_, layer, note=""):
    return {"type": type_, "layer": layer, "note": note}


CHAPTERS = {
    "2": "Login and Security",
    "3": "Accounts",
    "4": "Überweisungen",
    "5": "Cards",
    "6": "Reporting and Other Requirements",
}

STORIES = [
    # ------------------------------------------------------------------ 2 Login and Security
    S(
        "S01",
        "2.1",
        "Account lockout",
        "en",
        "As a registered customer, I want my account to be locked after repeated failed logins, "
        "so that my account is protected from password guessing.",
        [
            "Given 3 failed login attempts within 10 minutes, when I try to log in again, then the account is locked "
            "for 15 minutes",
            "Given a locked account, when 15 minutes have passed, then I can log in again",
        ],
        ["Rule: The failed attempt counter resets after a successful login"],
        "High",
        techniques=["equivalence_partitioning", "boundary_value_analysis", "decision_table", "atdd"],
        boundaries=[2, 3],
        v2="changed",
        v2_note="3 failed attempts become 5 (now contradicts the security policy)",
    ),
    S(
        "S02",
        "2.2",
        "Password rules",
        "en",
        "As a new customer, I want to set a password, so that only I can access my account.",
        [
            "The password must have at least 8 and at most 64 characters",
            "If the password contains no digit, then an error message is shown",
            "If the password contains no uppercase letter and no special character, then an error message is shown",
        ],
        prio="High",
        techniques=["equivalence_partitioning", "boundary_value_analysis", "decision_table", "atdd"],
        boundaries=[7, 8, 64, 65],
        v2="editorial",
        v2_note="'set a password' becomes 'choose my own password'",
    ),
    S(
        "S03",
        "2.3",
        "Session timeout",
        "en",
        "As a customer, I want the session to end quickly when I am inactive, so that nobody else can use it.",
        ["The session ends after a reasonable time", "The user is informed in a user-friendly way"],
        defects=[D("vague_en", "rules", "quickly, reasonable, user-friendly")],
        gate1="fail",
    ),
    S(
        "S04",
        "2.4",
        "Two-factor authentication",
        "en",
        "As a customer, I want to confirm each login with a one-time code, so that a stolen password alone is not "
        "enough.",
        [
            "A one-time code has exactly 6 digits and is valid for at most 5 minutes",
            "Given a valid code entered within 5 minutes, when I confirm it, then I am logged in",
            "Given a code older than 5 minutes, when I enter it, then an error message is shown",
        ],
        prio="High",
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[5, 6],
    ),
    S(
        "S05",
        "2.5",
        "Password reset",
        "en",
        "As a customer, I want to reset my forgotten password by e-mail, so that I can access my account again.",
        [],
        defects=[D("missing_ac", "rules", "no acceptance criteria at all")],
        gate1="fail",
        v2="changed",
        v2_note="acceptance criteria added (the defect is fixed)",
    ),
    S(
        "S06",
        "2.6",
        "Business customer login",
        "en",
        "As a business customer, I want a temporary lock after failed logins, so that my company account is safe.",
        [
            "Given 5 failed login attempts within 10 minutes, then the business account is locked for 15 minutes"
        ],
        defects=[
            D("contradicts_domain", "rules", "the security policy says 3 failed attempts, the story says 5")
        ],
        gate1="either",
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[4, 5],
    ),
    S(
        "S07",
        "2.7",
        "Remember this device",
        "en",
        "As a customer, I want my browser to be remembered as a trusted device, so that I do not need a one-time "
        "code every time.",
        [
            "A trusted device is remembered for TBD days",
            "Given a trusted device, when I log in, then no one-time code is requested",
        ],
        defects=[D("placeholder", "rules", "TBD")],
        gate1="fail",
        v2="changed",
        v2_note="'TBD days' becomes '30 days'",
    ),
    # ------------------------------------------------------------------ 3 Accounts
    S(
        "S08",
        "3.1",
        "Account overview",
        "en",
        "As a customer, I want to see all my accounts on one page, so that I know my financial situation.",
        [
            "Given a customer with two accounts, when the overview is opened, then both accounts are listed with "
            "their balance",
            "Given a customer without accounts, when the overview is opened, then the message 'No accounts' is shown",
        ],
        techniques=["atdd"],
    ),
    S(
        "S09",
        "3.2",
        "Kontostand anzeigen",
        "de",
        "Als Kunde möchte ich den aktuellen Kontostand sehen, damit ich weiß, wie viel Geld ich habe.",
        [
            "Gegeben ein Konto mit 100 EUR Guthaben, wenn ich die Übersicht öffne, dann wird ein Kontostand von "
            "100 EUR angezeigt",
            "Gegeben ein überzogenes Konto, wenn ich die Übersicht öffne, dann wird der Kontostand rot angezeigt",
        ],
        techniques=["atdd"],
    ),
    S(
        "S10",
        "3.3",
        "Account nickname",
        "en",
        "As a customer, I want to give each account a nickname, so that I can recognise it at a glanse.",
        [
            "The nickname must have at least 1 and at most 30 characters",
            "If the nickname is longer than 30 characters, then an error message is shown",
        ],
        techniques=["equivalence_partitioning", "boundary_value_analysis"],
        boundaries=[0, 1, 30, 31],
        v2="editorial",
        v2_note="typo 'glanse' corrected",
    ),
    S(
        "S11",
        "3.4",
        "Close an account",
        "en",
        "As a customer, I want to close an account online, so that I do not have to visit a branch.",
        [
            "An active account can be closed by the customer",
            "After the request the state changes from active to pending",
            "After confirmation by the bank the state changes from pending to closed",
            "A closed account cannot become active again, then an error message is shown",
        ],
        techniques=["state_transition", "atdd"],
    ),
    S(
        "S12",
        "3.5",
        "Joint accounts",
        "en",
        "As a joint account holder, I want transfers above a limit to be confirmed, so that no holder acts alone.",
        ["Transfers above 1000 EUR must be confirmed by one holder and/or both holders"],
        defects=[D("and_or", "rules", "'and/or' leaves the rule open")],
        gate1="either",
        techniques=["decision_table"],
        boundaries=[1000],
    ),
    S(
        "S13",
        "3.6",
        "Account services",
        "en",
        "As a customer, I want to download statements, change my address and order a new card in one place, "
        "so that I save time.",
        ["Statements can be downloaded as PDF", "The address can be changed", "A new card can be ordered"],
        defects=[D("compound", "llm", "three features in one story; should be split")],
        gate1="either",
        v2="split",
        v2_note="split into 'Download statements' (changed) and 'Order a new card' (added)",
    ),
    # ------------------------------------------------------------------ 4 Überweisungen
    S(
        "S14",
        "4.1",
        "Überweisungslimit",
        "de",
        "Als Kunde möchte ich Überweisungen bis zu einem Tageslimit ausführen, damit mein Konto vor Missbrauch "
        "geschützt ist.",
        [
            "Gegeben ein Tageslimit von 5000 EUR, wenn ich eine Überweisung von höchstens 5000 EUR ausführe, dann wird "
            "die Überweisung ausgeführt",
            "Wenn der Betrag das Tageslimit überschreitet, dann wird die Überweisung mit einer Fehlermeldung abgelehnt",
            "Der Betrag muss mindestens 0,01 EUR betragen; Beträge mit mehr als 2 Nachkommastellen werden abgelehnt",
        ],
        prio="Hoch",
        gate1="either",
        defects=[
            D(
                "contradicts_domain",
                "rules",
                "payment policy: minimum 1 EUR, story: 0,01 EUR (found by the first evaluation, not planted on purpose)",
            )
        ],
        techniques=["equivalence_partitioning", "boundary_value_analysis", "atdd"],
        boundaries=[0, 0.01, 5000, 5000.01],
        pitfalls=["decimal_boundaries", "comma_decimal_separator"],
        v2="changed",
        v2_note="Tageslimit 5000 EUR becomes 10000 EUR (now contradicts the payment policy)",
    ),
    S(
        "S15",
        "4.2",
        "Überweisungsstatus",
        "de",
        "Als Kunde möchte ich den Status meiner Überweisung sehen, damit ich weiß, ob sie ausgeführt wurde.",
        [
            "Eine neue Überweisung hat den Status offen",
            "Nach der Freigabe wechselt der Status von offen zu genehmigt",
            "Nach der Ausführung wechselt der Status von genehmigt zu bezahlt",
            "Eine bezahlte Überweisung kann nicht wieder offen werden, dann wird eine Fehlermeldung angezeigt",
        ],
        techniques=["state_transition", "atdd"],
    ),
    S(
        "S16",
        "4.3",
        "Echtzeitüberweisung",
        "de",
        "Als Kunde möchte ich Geld in Echtzeit überweisen, damit der Empfänger es schnell erhält.",
        ["Die Überweisung wird schnell ausgeführt", "Die Gebühr ist angemessen"],
        defects=[D("vague_de", "rules", "schnell, angemessen")],
        gate1="fail",
    ),
    S(
        "S17",
        "4.4",
        "Terminüberweisung",
        "de",
        "Als Kunde möchte ich eine Überweisung für ein späteres Datum planen, damit ich Rechnungen pünktlich bezahle.",
        [
            "Das Ausführungsdatum liegt frühestens 1 Tag und höchstens 365 Tage in der Zukunft",
            "Wenn ein Datum in der Vergangenheit gewählt wird, dann wird eine Fehlermeldung angezeigt",
        ],
        techniques=["equivalence_partitioning", "boundary_value_analysis"],
        boundaries=[0, 1, 365, 366],
        pitfalls=["date_boundaries"],
    ),
    S(
        "S18",
        "4.5",
        "Auslandsüberweisung",
        "de",
        "Als Kunde möchte ich Geld ins Ausland überweisen, damit ich Rechnungen in anderen Ländern bezahlen kann.",
        ["The fee is 2 per transfer", "Transfers to countries outside the SEPA area are rejected"],
        defects=[
            D("missing_unit", "llm", "'2' has no currency"),
            D("mixed_language", "rules", "German story, English criteria"),
        ],
        gate1="either",
        pitfalls=["mixed_language"],
    ),
    S(
        "S19",
        "4.6",
        "Save payee",
        "en",
        "As a customer, I want to save a payee, so that I do not have to enter the IBAN again.",
        [
            "Given a valid IBAN, when I save the payee, then the payee appears in my list",
            "Given an invalid IBAN, when I save the payee, then an error message is shown",
        ],
        techniques=["atdd", "equivalence_partitioning"],
    ),
    S(
        "S20",
        "4.7",
        "Empfänger speichern",
        "de",
        "Als Kunde möchte ich einen Empfänger speichern, damit ich die IBAN nicht erneut eingeben muss.",
        [
            "Gegeben eine gültige IBAN, wenn ich den Empfänger speichere, dann erscheint er in meiner Liste",
            "Gegeben eine ungültige IBAN, wenn ich den Empfänger speichere, dann wird eine Fehlermeldung angezeigt",
        ],
        defects=[D("duplicate", "rag", "same requirement as S19 'Save payee', written in German")],
        gate1="either",
        v2="deleted",
        v2_note="duplicate removed",
    ),
    # ------------------------------------------------------------------ 5 Cards
    S(
        "S21",
        "5.1",
        "Card limits",
        "en",
        "As a card holder, I want different limits for different payments, so that misuse abroad is limited.",
        [
            "If the card is a credit card and the payment is abroad, then the limit is 2000 EUR",
            "If the card is a debit card and the payment is abroad, then the limit is 1000 EUR",
            "If the payment is online and not verified, then the payment is declined",
        ],
        techniques=["decision_table", "boundary_value_analysis"],
        boundaries=[1000, 2000],
        pitfalls=["page_break_inside_criteria"],
        page_break_after=2,
    ),
    S(
        "S22",
        "5.2",
        "Block a card",
        "en",
        "As a card holder, I want to block my card online, so that nobody can use a lost card.",
        [
            "An active card can be blocked at any time",
            "Given a blocked card, when I unblock it within 7 days, then the state changes from blocked to active",
            "Given a card that has been blocked for more than 7 days, then the state changes from blocked to cancelled",
        ],
        techniques=["state_transition", "boundary_value_analysis"],
        boundaries=[7, 8],
        pitfalls=["story_in_table"],
        table=True,
    ),
    S(
        "S23",
        "5.3",
        "PIN change",
        "en",
        "As a card holder, I want to change my PIN online, so that I can choose a PIN I remember.",
        ["The PIN must have exactly 4 digits", "A PIN with 6 digits is accepted"],
        defects=[D("internal_contradiction", "llm", "exactly 4 digits vs. 6 digits accepted")],
        gate1="either",
    ),
    S(
        "S24",
        "5.4",
        "Card replacement",
        "en",
        "The system shall use a MySQL trigger to create a replacement order when a card is cancelled.",
        ["A replacement order is created for every cancelled card"],
        defects=[
            D("implementation_detail", "llm", "prescribes a database trigger instead of a need"),
            D("missing_role", "rules", "no 'As a …'"),
        ],
        gate1="either",
    ),
    S(
        "S25",
        "5.5",
        "Contactless payments",
        "en",
        "As a card holder, I want to pay contactless, so that small payments are quick for me.",
        ["Payments of more than 50 EUR require the PIN", "Payments of up to 50 EUR do not require the PIN"],
        techniques=["boundary_value_analysis", "equivalence_partitioning"],
        boundaries=[50, 51],
        pitfalls=["exclusive_boundary"],
        defects=[
            D("vague_en", "rules", "'quick', only in the benefit: one major finding, the story still passes")
        ],
        gate1="pass",
    ),
    # ------------------------------------------------------------------ 6 Reporting and other
    S(
        "S26",
        "6.1",
        "Statement export",
        "en",
        "The system shall export account statements as PDF files.",
        [
            "Statements of at most 12 months can be exported in one file",
            "If more than 12 months are selected, then an error message is shown",
        ],
        defects=[D("missing_role", "rules", "no 'As a …'")],
        gate1="pass",
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[12, 13],
        v2="unchanged",
        v2_note="moves from chapter 6 to a new chapter 7 (same text)",
    ),
    S(
        "S27",
        "6.2",
        "Spending categories",
        "en",
        "The system shall sort card payments into spending categories.",
        ["Every card payment gets exactly one category", "The category 'Other' is used if no rule matches"],
        defects=[D("missing_role", "rules", "no 'As a …'"), D("missing_benefit", "rules", "no 'so that …'")],
        gate1="pass",
        techniques=["equivalence_partitioning", "atdd"],
    ),
    S(
        "S28",
        "6.3",
        "Accessibility",
        "en",
        "The portal must be accessible for all users.",
        ["All pages are accessible"],
        defects=[D("untestable", "llm", "no measurable criterion, e.g. no WCAG level")],
        gate1="fail",
        v2="deleted",
    ),
    S(
        "S29",
        "6.4",
        "Performance",
        "en",
        "As a customer, I want the portal to be fast, so that I can work with many accounts.",
        ["Pages load fast", "The portal supports many users at the same time"],
        defects=[D("vague_en", "rules", "fast, many")],
        gate1="fail",
    ),
    S(
        "S30",
        "6.6",
        "Change postal address",
        "en",
        "As a customer, I want to change my postal address online, so that letters reach me.",
        [
            "Given a valid address, when I save it, then the new address is shown in my profile",
            "Given a postal code with fewer than 5 digits, when I save it, then an error message is shown",
        ],
        heading_id="US-130",
        techniques=["atdd", "boundary_value_analysis"],
        boundaries=[4, 5],
        pitfalls=["explicit_id_in_heading"],
    ),
    S(
        "S31",
        "6.7",
        "View all accounts",
        "en",
        "As a customer, I want to see a list of all my accounts with their balances, so that I know how much money "
        "I have.",
        ["Given two accounts, when I open the list, then both accounts and their balances are shown"],
        defects=[D("duplicate", "rag", "same requirement as S08 'Account overview', different wording")],
        gate1="either",
        pitfalls=["two_stories_in_one_section"],
        shared_section="Overview and notifications",
    ),
    S(
        "S32",
        "6.7",
        "Notification settings",
        "en",
        "As a customer, I want to choose how I am notified, so that I receive messages on my preferred channel.",
        [
            "The customer can choose e-mail, SMS or push notification",
            "If no channel is chosen, then e-mail is used",
        ],
        techniques=["equivalence_partitioning", "atdd"],
        pitfalls=["two_stories_in_one_section"],
        shared_section="Overview and notifications",
    ),
]

V2_CHANGES = {
    "S01": {
        "ac": [
            "Given 5 failed login attempts within 10 minutes, when I try to log in again, then the account is "
            "locked for 15 minutes",
            "Given a locked account, when 15 minutes have passed, then I can log in again",
        ]
    },
    "S02": {
        "sentence": "As a new customer, I want to choose my own password, so that only I can access my account."
    },
    "S05": {
        "ac": [
            "Given a registered e-mail address, when I request a reset, then a reset link valid for 30 minutes "
            "is sent",
            "Given an expired reset link, when I open it, then an error message is shown",
        ]
    },
    "S07": {
        "ac": [
            "A trusted device is remembered for 30 days",
            "Given a trusted device, when I log in, then no one-time code is requested",
        ]
    },
    "S10": {
        "sentence": "As a customer, I want to give each account a nickname, so that I can recognise it at a "
        "glance."
    },
    "S13": {
        "title": "Download statements",
        "sentence": "As a customer, I want to download my statements as PDF, so that I can keep them offline.",
        "ac": ["Given a statement period, when I click download, then a PDF file is created"],
    },
    "S14": {
        "ac": [
            "Gegeben ein Tageslimit von 10000 EUR, wenn ich eine Überweisung von höchstens 10000 EUR ausführe, "
            "dann wird die Überweisung ausgeführt",
            "Wenn der Betrag das Tageslimit überschreitet, dann wird die Überweisung mit einer Fehlermeldung "
            "abgelehnt",
            "Der Betrag muss mindestens 0,01 EUR betragen; Beträge mit mehr als 2 Nachkommastellen werden "
            "abgelehnt",
        ]
    },
    "S26": {"section": "7.1"},
}
V2_DELETED = {"S20", "S28"}
V2_ADDED = [
    S(
        "S13b",
        "3.7",
        "Order a new card",
        "en",
        "As a customer, I want to order a new card online, so that I do not have to call the bank.",
        ["Given an active account, when I order a card, then a confirmation with the delivery date is shown"],
        techniques=["atdd"],
        v2="added",
    ),
    S(
        "S33",
        "6.8",
        "Spending alerts",
        "en",
        "As a customer, I want an alert when a single card payment exceeds 500 EUR, so that I notice misuse early.",
        [
            "Given a card payment of more than 500 EUR, then an alert is sent within 1 minute",
            "Given a card payment of up to 500 EUR, then no alert is sent",
        ],
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[500, 501],
        v2="added",
    ),
    S(
        "S34",
        "4.8",
        "Daueraufträge",
        "de",
        "Als Kunde möchte ich Daueraufträge anlegen, damit regelmäßige Zahlungen automatisch ausgeführt werden.",
        [
            "Ein Dauerauftrag wird monatlich, vierteljährlich oder jährlich ausgeführt",
            "Wenn das Konto nicht gedeckt ist, dann wird der Dauerauftrag nicht ausgeführt und der Kunde informiert",
        ],
        techniques=["equivalence_partitioning", "decision_table"],
        v2="added",
    ),
]

INTRO = [
    ("h1", "1 Introduction"),
    (
        "p",
        "This fictional document describes the user requirements of an online banking portal. Readers must be "
        "familiar with the security policy and the payment policy. The requirements are written in English and "
        "German, as agreed with the business departments.",
    ),
]
APPENDIX = [
    ("h1", "8 Abbreviations"),
    (
        "p",
        "IBAN: International Bank Account Number. PIN: personal identification number. SEPA: Single Euro "
        "Payments Area.",
    ),
]


def section_key(st: dict) -> tuple[int, int]:
    a, b = st["section"].split(".")
    return int(a), int(b)


def blocks_for(stories: list[dict], chapters: dict[str, str] | None = None) -> list:
    chapters = CHAPTERS if chapters is None else chapters
    out: list = []
    chapter = None
    shared_done: set[str] = set()
    for st in sorted(stories, key=section_key):
        ch = st["section"].split(".")[0]
        if ch != chapter:
            chapter = ch
            out.append(("h1", f"{ch} {chapters.get(ch, 'Documents')}"))
        if st.get("shared_section"):
            if st["shared_section"] not in shared_done:
                shared_done.add(st["shared_section"])
                out.append(("h2", f"{st['section']} {st['shared_section']}"))
        else:
            heading = f"{st['section']} {st['heading_id'] + ' ' if st.get('heading_id') else ''}{st['title']}"
            out.append(("h2", heading))
        if st.get("table"):
            out.append(("table", st))
            continue
        out.append(("p", st["sentence"]))
        if st["ac"]:
            out.append(
                (
                    "p",
                    "Akzeptanzkriterien:"
                    if st["lang"] == "de" and not st["ac"][0].startswith("The")
                    else "Acceptance criteria:",
                )
            )
            bullets = ["- ", "• ", "* "]
            for i, c in enumerate(st["ac"]):
                if st.get("page_break_after") == i:
                    out.append(("pagebreak", None))
                out.append(("li", bullets[i % 3] + c))
        if st["rules"]:
            out.append(("p", "Business rules:"))
            out += [("li", "- " + r) for r in st["rules"]]
        if st["priority"]:
            out.append(("p", ("Priorität: " if st["lang"] == "de" else "Priority: ") + st["priority"]))
    return out


def write_pdf(
    stories: list[dict],
    version: int,
    path: Path,
    title: str = "Online Banking Portal - Extended Requirements Specification",
    footer_text: str = "Online Banking Portal",
    intro: list | None = None,
    appendix: list | None = None,
    chapters: dict[str, str] | None = None,
) -> None:
    ss = getSampleStyleSheet()
    style = {
        "title": ss["Title"],
        "h1": ss["Heading1"],
        "h2": ss["Heading2"],
        "p": ss["BodyText"],
        "li": ss["BodyText"],
    }
    flow: list = [Paragraph(f"{title} v{version}.0", ss["Title"])]
    parts = (INTRO if intro is None else intro) + blocks_for(stories, chapters)
    for kind, val in parts + (APPENDIX if appendix is None else appendix):
        if kind == "pagebreak":
            flow.append(PageBreak())
        elif kind == "table":
            st = val
            rows = [
                ["Story", Paragraph(st["sentence"], ss["BodyText"])],
                ["Acceptance criteria", Paragraph("<br/>".join("- " + c for c in st["ac"]), ss["BodyText"])],
            ]
            t = Table(rows, colWidths=[110, 340])
            t.setStyle(
                TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "#888888"), ("VALIGN", (0, 0), (-1, -1), "TOP")])
            )
            flow.append(t)
        else:
            flow.append(Paragraph(val, style[kind]))
            if kind == "p":
                flow.append(Spacer(1, 3))

    def footer(canvas, doc):  # header/footer pitfall: these lines must not end up in a criterion
        canvas.setFont("Helvetica", 8)
        canvas.drawString(40, 20, f"{footer_text} - Page {doc.page}")
        canvas.drawRightString(555, 820, "CONFIDENTIAL - fictional sample")

    SimpleDocTemplate(str(path), pagesize=A4, title=path.stem).build(
        flow, onFirstPage=footer, onLaterPages=footer
    )


def v2_stories() -> list[dict]:
    out = []
    for st in STORIES:
        if st["key"] in V2_DELETED:
            continue
        s2 = copy.deepcopy(st)
        s2.update(V2_CHANGES.get(st["key"], {}))
        out.append(s2)
    return out + copy.deepcopy(V2_ADDED)


def catalog() -> dict:
    keep = (
        "key",
        "section",
        "title",
        "lang",
        "sentence",
        "ac",
        "defects",
        "gate1",
        "techniques",
        "boundaries",
        "pitfalls",
        "v2",
    )
    entries = []
    for st in STORIES:
        e = {k: st[k] for k in keep}
        if st.get("v2_note"):
            e["v2_note"] = st["v2_note"]
        if st.get("heading_id"):
            e["id"] = st["heading_id"]
        entries.append(e)
    return {
        "document": "banking_requirements_v1.pdf",
        "stories_v1": len(STORIES),
        "stories_v2": len(v2_stories()),
        "non_requirement_sections": ["1 Introduction", "8 Abbreviations"],
        "known_false_alarms": [
            {
                "story": "S30",
                "check": "number conflict rule",
                "note": "postal code with 5 digits vs one-time code with 6 digits in the security policy: "
                "both mention a 'code'. Reported as 'possible conflict, please check'.",
            }
        ],
        "stories": entries,
        "v2_added": [{k: s[k] for k in keep} for s in V2_ADDED],
    }


if __name__ == "__main__":
    write_pdf(STORIES, 1, HERE / "banking_requirements_v1.pdf")
    write_pdf(v2_stories(), 2, HERE / "banking_requirements_v2.pdf")
    (HERE / "banking_catalog.yaml").write_text(
        "# Answer key for banking_requirements_v1/v2.pdf, generated by make_banking_samples.py. Do not edit by hand.\n"
        + yaml.safe_dump(catalog(), allow_unicode=True, sort_keys=False, width=120),
        encoding="utf-8",
    )
    n = sum(len(s["defects"]) for s in STORIES)
    print(f"{len(STORIES)} stories (v1), {len(v2_stories())} stories (v2), {n} planted requirement defects")
