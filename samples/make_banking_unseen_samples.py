"""Create the UNSEEN banking sample: banking_unseen_requirements_v1.pdf and banking_unseen_catalog.yaml.

Run:  python samples/make_banking_unseen_samples.py      (needs reportlab and pyyaml)

The development sample (make_banking_samples.py) is used to develop and tune the toolkit. This second banking
sample is used ONLY to measure it: other banking topics (loans, overdraft, savings, securities, direct debits,
service), other wording, the same kinds of planted defects and PDF pitfalls. Never change a code check, prompt or
threshold because of a result on this sample; that would turn it into a second tuning set.

The answer key says what a careful reviewer should find; it was written without checking what the current code
checks find. The prompt examples (safe deposit boxes, student accounts, travel insurance) are on purpose from topics
that appear in neither sample. Same catalog fields as the development sample (see make_banking_samples.py).
"""

from __future__ import annotations

import yaml
from make_banking_samples import HERE, D, S, write_pdf

CHAPTERS = {
    "2": "Loans",
    "3": "Konto und Dispositionskredit",
    "4": "Savings and investments",
    "5": "Lastschriften und Zahlungen",
    "6": "Service",
}

STORIES = [
    # ------------------------------------------------------------------ 2 Loans
    S(
        "U01",
        "2.1",
        "Loan calculator",
        "en",
        "As a customer, I want to calculate the monthly instalment of a loan, so that I can plan my budget.",
        [
            "Given an amount between 1000 EUR and 50000 EUR and a term between 12 and 84 months, when I click "
            "calculate, then the monthly instalment is shown",
            "Given a term of more than 84 months, then an error message is shown",
        ],
        prio="High",
        techniques=["equivalence_partitioning", "boundary_value_analysis", "atdd"],
        boundaries=[11, 12, 84, 85],
    ),
    S(
        "U02",
        "2.2",
        "Loan application",
        "en",
        "As a customer, I want to apply for a consumer loan online, so that I do not have to visit a branch.",
        [
            "Given a loan amount of up to 75000 EUR, when I submit the application, then it is forwarded to the "
            "credit check",
            "Given a missing proof of income, then the application cannot be submitted",
        ],
        prio="High",
        defects=[D("contradicts_domain", "rules", "75000 EUR vs at most 50000 EUR in the product policy")],
        gate1="fail",
        techniques=["equivalence_partitioning", "decision_table"],
    ),
    S(
        "U03",
        "2.3",
        "Kreditstatus",
        "de",
        "Als Kunde möchte ich den Status meines Kreditantrags sehen, damit ich weiß, wie weit die Prüfung ist.",
        [
            "Ein neuer Antrag hat den Status eingereicht",
            "Nach der Prüfung wechselt der Status von eingereicht zu genehmigt oder abgelehnt",
            "Ein abgelehnter Antrag kann nicht erneut eingereicht werden, dann wird ein Hinweis angezeigt",
        ],
        techniques=["state_transition", "atdd"],
    ),
    S(
        "U04",
        "2.4",
        "Special repayment",
        "en",
        "As a borrower, I want to make special repayments, so that I pay less interest.",
        [
            "A special repayment of up to TBD % of the remaining debt per year is free of charge",
            "Given a special repayment, then the new repayment plan is shown",
        ],
        defects=[D("placeholder", "rules", "TBD")],
        gate1="fail",
    ),
    S(
        "U05",
        "2.5",
        "Loan offer",
        "en",
        "As a customer, I want to receive a loan offer promptly and in a form that is easy to understand, so that I "
        "can decide.",
        ["The loan offer is sent promptly", "The offer is easy to understand"],
        defects=[D("vague_en", "rules", "promptly, easy to understand")],
        gate1="fail",
    ),
    # ------------------------------------------------------------------ 3 Konto und Dispositionskredit
    S(
        "U06",
        "3.1",
        "Dispositionskredit",
        "de",
        "Als Kunde möchte ich einen Dispositionskredit baldmöglichst und in großzügiger Höhe erhalten, damit ich "
        "finanzielle Engpässe überbrücken kann.",
        ["Der Dispositionskredit wird baldmöglichst eingerichtet", "Die Höhe ist großzügig bemessen"],
        defects=[D("vague_de", "rules", "baldmöglichst, großzügig")],
        gate1="fail",
    ),
    S(
        "U07",
        "3.2",
        "Overdraft limit",
        "en",
        "As a customer, I want to know my overdraft limit, so that I do not exceed it.",
        [
            "The overdraft limit is at most 3 net monthly incomes",
            "An overdraft limit of 5 net monthly incomes is accepted",
        ],
        defects=[D("internal_contradiction", "llm", "at most 3, but 5 is accepted")],
        gate1="fail",
    ),
    S(
        "U08",
        "3.3",
        "Account switch",
        "en",
        "As a customer, I want to move my salary account, transfer all standing orders and close my old account at "
        "another bank in one step, so that I save time.",
        [
            "The salary payments are redirected to the new account",
            "All standing orders are created at the new account",
            "The old account is closed",
        ],
        defects=[D("compound", "llm", "three features in one story; should be split")],
        gate1="either",
    ),
    S(
        "U09",
        "3.4",
        "Document inbox",
        "en",
        "The portal shall store all account documents in the electronic inbox.",
        [
            "Documents are kept for 10 years",
            "Documents are stored as BLOBs in a PostgreSQL table partitioned by year",
        ],
        defects=[
            D("implementation_detail", "llm", "PostgreSQL BLOBs and partitioning prescribe the solution")
        ],
        gate1="either",
        pitfalls=["shall_requirement"],
    ),
    # ------------------------------------------------------------------ 4 Savings and investments
    S(
        "U10",
        "4.1",
        "Savings plan",
        "en",
        "As a customer, I want to set up a savings plan, so that I save money every month.",
        [
            "The monthly savings rate must be at least 25 EUR and at most 5000 EUR",
            "Given a savings rate below 25 EUR, when I save the plan, then an error message is shown",
            "Given a valid savings plan, then the first rate is debited on the chosen day",
        ],
        prio="Medium",
        techniques=["equivalence_partitioning", "boundary_value_analysis", "atdd"],
        boundaries=[24.99, 25, 5000, 5000.01],
        page_break_after=2,
        pitfalls=["criteria_across_page_break"],
    ),
    S(
        "U11",
        "4.2",
        "Festgeld",
        "de",
        "Als Kunde möchte ich Festgeld anlegen, damit mein Geld einen festen Zins bringt.",
        [
            "Die Laufzeit beträgt mindestens 3 und höchstens 60 Monate",
            "Bei einer Laufzeit außerhalb dieses Bereichs wird eine Fehlermeldung angezeigt",
        ],
        techniques=["equivalence_partitioning", "boundary_value_analysis"],
        boundaries=[2, 3, 60, 61],
    ),
    S(
        "U12",
        "4.3",
        "Securities order",
        "en",
        "As a customer, I want to buy securities online, so that I can invest without visiting a branch.",
        [
            "Orders of up to 100000 are executed immediately",
            "Given an order above the limit, then a second confirmation is required",
        ],
        defects=[D("missing_unit", "llm", "'100000' without a currency")],
        gate1="either",
        heading_id="INV-310",
        pitfalls=["explicit_id_in_heading"],
    ),
    S(
        "U13",
        "4.4",
        "Depot overview",
        "en",
        "The portal must show the securities depot to the customer.",
        ["The depot overview is clear and modern"],
        defects=[D("untestable", "llm", "no measurable criterion: what makes an overview clear and modern?")],
        gate1="fail",
    ),
    S(
        "U14",
        "4.5",
        "Wertpapiersparplan",
        "de",
        "Als Kunde möchte ich einen Wertpapiersparplan anlegen, damit ich monatlich in Fonds investiere.",
        ["Der Sparplan wird monatlich ausgeführt", "The minimum rate is 50 EUR per month"],
        defects=[D("mixed_language", "rules", "German story with an English criterion")],
        gate1="either",
    ),
    # ------------------------------------------------------------------ 5 Lastschriften und Zahlungen
    S(
        "U15",
        "5.1",
        "Direct debit return",
        "en",
        "As a customer, I want to return a direct debit, so that I get my money back after a wrong debit.",
        [
            "Given a direct debit, when I request a return within 6 weeks, then the amount is credited back",
            "Given a request after 6 weeks, then the return is rejected",
        ],
        defects=[D("contradicts_domain", "rules", "6 weeks vs 8 weeks in the product policy")],
        gate1="fail",
    ),
    S(
        "U16",
        "5.2",
        "Lastschriftmandate",
        "de",
        "Als Kunde möchte ich meine Lastschriftmandate verwalten, damit ich unberechtigte Abbuchungen verhindere.",
        [
            "Alle aktiven Mandate werden mit Gläubiger und Datum angezeigt",
            "Ein widerrufenes Mandat wird nicht mehr ausgeführt",
        ],
        techniques=["atdd", "state_transition"],
        table=True,
        pitfalls=["story_in_table"],
    ),
    S(
        "U17",
        "5.3",
        "Foreign currency",
        "en",
        "As a customer, I want to exchange and/or order foreign currency in the app, so that I am prepared for "
        "travelling.",
        ["The customer can exchange and/or order cash in 20 currencies"],
        defects=[D("and_or", "rules", "and/or: which one, and when?")],
        gate1="either",
    ),
    S(
        "U18",
        "5.4",
        "Payment limit for new payees",
        "en",
        "As a customer, I want a lower limit for payments to new payees, so that fraud is limited.",
        [
            "Payments to a payee added less than 24 hours ago are limited to 1000 EUR",
            "Given a payment of more than 1000 EUR to such a payee, then the payment is rejected with a message",
        ],
        techniques=["boundary_value_analysis", "decision_table"],
        boundaries=[1000, 1000.01],
    ),
    # ------------------------------------------------------------------ 6 Service
    S(
        "U19",
        "6.1",
        "Sparplan einrichten",
        "de",
        "Als Kunde möchte ich einen Sparplan einrichten, damit ich jeden Monat Geld spare.",
        ["Die monatliche Sparrate beträgt mindestens 25 EUR und höchstens 5000 EUR"],
        defects=[D("duplicate", "rag", "same requirement as U10 'Savings plan', German vs English")],
        gate1="either",
    ),
    S(
        "U20",
        "6.2",
        "Instalment preview",
        "en",
        "As a customer, I want to see what my monthly loan rate would be before I apply, so that I know whether I "
        "can afford it.",
        ["Given an amount and a term, then the monthly rate is displayed"],
        defects=[D("duplicate", "rag", "same requirement as U01 'Loan calculator', different wording")],
        gate1="either",
    ),
    S(
        "U21",
        "6.3",
        "Advisor appointment",
        "en",
        "I want to book an appointment with an advisor online, so that I do not have to call the branch.",
        ["Given a free slot, when I book it, then a confirmation e-mail is sent within 5 minutes"],
        defects=[D("missing_role", "rules", "no role (As a …)")],
    ),
    S(
        "U22",
        "6.4",
        "Freistellungsauftrag",
        "de",
        "Als Kunde möchte ich einen Freistellungsauftrag online erteilen, damit keine Steuern auf meine Zinsen "
        "abgezogen werden.",
        [],
        defects=[D("missing_ac", "rules", "no acceptance criteria")],
        gate1="fail",
    ),
    S(
        "U23",
        "6.5",
        "Instalment reminder",
        "en",
        "As a borrower, I want a reminder three days before each loan instalment is debited.",
        ["Given an instalment due in 3 days, then a push notification is sent"],
        defects=[D("missing_benefit", "rules", "no benefit (so that …)")],
        pitfalls=["two_stories_in_one_section"],
        shared_section="Reminders and consent",
    ),
    S(
        "U24",
        "6.5",
        "Paperless consent",
        "en",
        "As a customer, I want to give my consent to paperless communication, so that I receive all documents "
        "electronically.",
        [
            "Given I give my consent, then no paper letters are sent",
            "The consent can be withdrawn at any time",
        ],
        techniques=["atdd", "state_transition"],
        pitfalls=["two_stories_in_one_section"],
        shared_section="Reminders and consent",
    ),
]

TITLE = "Online Banking Portal - Loans, Savings and Payments, Requirements Specification"
INTRO = [
    ("h1", "1 Introduction"),
    (
        "p",
        "This fictional document describes further user requirements of an online banking portal: loans, the "
        "overdraft facility, savings, securities, direct debits and service functions. Readers must be familiar "
        "with the product policy. The requirements are written in English and German.",
    ),
]
APPENDIX = [
    ("h1", "7 Abbreviations"),
    ("p", "SEPA: Single Euro Payments Area. BLOB: binary large object. EUR: euro."),
]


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
        if st.get("heading_id"):
            e["id"] = st["heading_id"]
        entries.append(e)
    return {
        "document": "banking_unseen_requirements_v1.pdf",
        "purpose": "unseen: measure only, never tune the toolkit on this sample",
        "stories_v1": len(STORIES),
        "non_requirement_sections": ["1 Introduction", "7 Abbreviations"],
        "known_false_alarms": [],
        "stories": entries,
        "v2_added": [],
    }


if __name__ == "__main__":
    write_pdf(
        STORIES,
        1,
        HERE / "banking_unseen_requirements_v1.pdf",
        title=TITLE,
        footer_text="Online Banking Portal (Loans, Savings, Payments)",
        intro=INTRO,
        appendix=APPENDIX,
        chapters=CHAPTERS,
    )
    (HERE / "banking_unseen_catalog.yaml").write_text(
        "# Answer key for banking_unseen_requirements_v1.pdf (UNSEEN sample), generated by "
        "make_banking_unseen_samples.py.\n# Do not edit by hand, and do not tune the toolkit on it.\n"
        + yaml.safe_dump(catalog(), allow_unicode=True, sort_keys=False, width=120),
        encoding="utf-8",
    )
    n = sum(len(s["defects"]) for s in STORIES)
    print(f"{len(STORIES)} stories, {n} planted requirement defects")
