"""Create the hold-out sample: body_requirements_v1.pdf, body_requirements_v2.pdf and body_catalog.yaml.

Run:  python samples/make_body_samples.py      (needs reportlab and pyyaml)

A second, UNSEEN sample (vehicle body functions of a fictional Body Control Module). The banking sample is used to
develop and tune the toolkit; this one is used ONLY to measure whether the tuned toolkit works on a document it has
never seen. Do not change code checks because of results on this sample; that would turn it into a tuning set.

Different on purpose: another domain, technical units (V, N, ms, km/h, m/s²), requirement IDs, a mix of user
stories and "shall" system requirements, English and German. The answer key says what a careful reviewer should
find; it was written without checking what the current code checks find. Same catalog fields as the banking sample
(see make_banking_samples.py).
"""

from __future__ import annotations

import copy

import yaml
from make_banking_samples import HERE, D, S, write_pdf

CHAPTERS = {
    "2": "Power windows",
    "3": "Zentralverriegelung",
    "4": "Exterior lights",
    "5": "Scheibenwischer",
    "6": "Diagnostics and interior",
}

STORIES = [
    # ------------------------------------------------------------------ 2 Power windows
    S(
        "V01",
        "2.1",
        "Express close",
        "en",
        "As a driver, I want to close the window with one long pull of the switch, so that I do not have to hold "
        "the switch.",
        [
            "Given the window is open, when the switch is pulled for longer than 0.5 s, then the window closes "
            "completely",
            "Given the window is closing, when the switch is pressed again, then the window stops",
        ],
        prio="High",
        techniques=["state_transition", "atdd"],
    ),
    S(
        "V02",
        "2.2",
        "Anti-pinch protection",
        "en",
        "As a passenger, I want the window to reverse when something is caught, so that nobody is injured.",
        [
            "Given the window is closing, when the closing force exceeds 150 N, then the window reverses",
            "After a reversal the window opens by 200 mm",
        ],
        prio="High",
        defects=[D("contradicts_domain", "rules", "150 N vs 100 N in body_control_spec.md")],
        gate1="fail",
        techniques=["boundary_value_analysis", "atdd"],
        v2="changed",
        v2_note="150 N becomes 100 N (now as in the specification)",
    ),
    S(
        "V03",
        "2.3",
        "Fensterheber bei Unterspannung",
        "de",
        "Als Fahrer möchte ich, dass die Fenster bei niedriger Batteriespannung nicht bewegt werden, damit die "
        "Batterie geschont wird.",
        [
            "Bei einer Versorgungsspannung unter 9 V werden Fensterbewegungen gesperrt",
            "Ab einer Versorgungsspannung von 9 V sind Fensterbewegungen wieder möglich",
        ],
        prio="Hoch",
        techniques=["equivalence_partitioning", "boundary_value_analysis"],
        boundaries=[8.9, 9],
        v2="editorial",
        v2_note="'geschont wird' becomes 'nicht unnötig belastet wird'",
    ),
    S(
        "V04",
        "2.4",
        "Window comfort",
        "en",
        "As a driver, I want the windows to move smoothly and quickly, so that operating them feels comfortable.",
        ["The window moves smoothly", "The window reaches the end position quickly"],
        defects=[D("vague_en", "rules", "smoothly, quickly")],
        gate1="fail",
    ),
    S(
        "V05",
        "2.5",
        "Rear window child safety",
        "en",
        "As a parent, I want the rear windows to be safe for children, so that my children cannot hurt themselves.",
        ["The rear windows are child-safe"],
        defects=[D("untestable", "llm", "no measurable criterion: what makes a window child-safe?")],
        gate1="fail",
        v2="deleted",
    ),
    S(
        "V06",
        "2.6",
        "Window reversal travel",
        "en",
        "The window lifter shall move the window back after an anti-pinch reversal.",
        ["The reversal travel is 200", "The reversal is completed within 1 s"],
        defects=[D("missing_unit", "llm", "200 without a unit (mm?)")],
        gate1="either",
        heading_id="BCM-WIN-07",
        pitfalls=["explicit_id_in_heading", "shall_requirement"],
        v2="changed",
        v2_note="'200' becomes '200 mm'",
    ),
    # ------------------------------------------------------------------ 3 Zentralverriegelung
    S(
        "V07",
        "3.1",
        "Automatic locking",
        "en",
        "As a driver, I want the doors to lock automatically while driving, so that nobody can open them from "
        "outside.",
        [
            "Given the vehicle speed exceeds 20 km/h, then all doors are locked",
            "Given the doors were locked automatically, when the vehicle stops and the ignition is off, then the "
            "doors are unlocked",
        ],
        prio="Medium",
        defects=[D("contradicts_domain", "rules", "20 km/h vs 15 km/h in body_control_spec.md")],
        gate1="fail",
        techniques=["boundary_value_analysis", "state_transition"],
        v2="changed",
        v2_note="20 km/h becomes 15 km/h",
    ),
    S(
        "V08",
        "3.2",
        "Unlock after crash",
        "en",
        "The central locking system shall unlock all doors after a crash.",
        ["Given a crash signal, then all doors are unlocked within 100 ms"],
        prio="High",
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[100, 101],
        pitfalls=["shall_requirement"],
    ),
    S(
        "V09",
        "3.3",
        "Funkschlüssel",
        "de",
        "Als Fahrer möchte ich das Fahrzeug mit dem Funkschlüssel ver- und entriegeln, damit ich den Schlüssel nicht "
        "ins Schloss stecken muss.",
        [
            "Bis zu einer Entfernung von 20 m reagiert das Fahrzeug auf den Funkschlüssel",
            "Bei einer Entfernung von mehr als 20 m reagiert das Fahrzeug nicht",
        ],
        techniques=["equivalence_partitioning", "boundary_value_analysis"],
        boundaries=[20, 21],
    ),
    S(
        "V10",
        "3.4",
        "Central lock button",
        "en",
        "As a driver, I want to lock and/or unlock all doors with the button in the driver door, so that I can "
        "secure the car from inside.",
        ["When the button is pressed, then all doors are locked and/or unlocked"],
        defects=[D("and_or", "rules", "and/or: which one, and when?")],
        gate1="either",
    ),
    S(
        "V11",
        "3.5",
        "Remote key",
        "en",
        "As a driver, I want to lock and unlock the car with the remote key, so that I do not need to use the key "
        "in the door lock.",
        ["The car reacts to the remote key up to a distance of 20 m"],
        defects=[D("duplicate", "rag", "same requirement as V09 'Funkschlüssel', English vs German")],
        gate1="either",
        v2="deleted",
    ),
    S(
        "V12",
        "3.6",
        "Comfort access",
        "en",
        "As a driver, I want keyless entry, mirror unfolding and seat memory to work together when I approach the "
        "car, so that the car is ready for me.",
        [
            "Doors unlock when the key is within 1.5 m of the car",
            "Both exterior mirrors unfold",
            "The driver seat moves to the stored position",
        ],
        defects=[D("compound", "llm", "three features in one story; should be split")],
        gate1="either",
        v2="split",
        v2_note="split into 'Keyless entry' (changed) and 'Seat memory' (added)",
    ),
    # ------------------------------------------------------------------ 4 Exterior lights
    S(
        "V13",
        "4.1",
        "Follow-me-home lighting",
        "en",
        "As a driver, I want the headlights to stay on after I leave the car, so that I can see my way to the door.",
        [
            "Given the driver door is closed, then the low beam stays on for 30 s",
            "Given the car is locked with the remote key, then the low beam switches off",
        ],
        prio="Medium",
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[30, 31],
        v2="unchanged",
        v2_note="moved to section 4.6 (same text)",
    ),
    S(
        "V14",
        "4.2",
        "Heimleuchten",
        "de",
        "Als Fahrer möchte ich, dass das Abblendlicht nach dem Aussteigen noch leuchtet, damit ich den Weg zur "
        "Haustür sehe.",
        ["Nach dem Schließen der Fahrertür leuchtet das Abblendlicht noch 30 s"],
        defects=[
            D("duplicate", "rag", "same requirement as V13 'Follow-me-home lighting', German vs English")
        ],
        gate1="either",
    ),
    S(
        "V15",
        "4.3",
        "Bulb failure warning",
        "en",
        "As a driver, I want to be warned about a defective bulb, so that I can replace it.",
        ["Given a defective bulb, then a warning is shown in the instrument cluster within TBD s"],
        defects=[D("placeholder", "rules", "TBD")],
        gate1="fail",
        v2="changed",
        v2_note="'TBD s' becomes '2 s'",
    ),
    S(
        "V16",
        "4.4",
        "Tagfahrlicht",
        "de",
        "Als Fahrer möchte ich, dass das Tagfahrlicht zeitnah und angemessen auf das Abblendlicht reagiert, damit "
        "andere Verkehrsteilnehmer mich gut sehen.",
        ["Das Tagfahrlicht schaltet zeitnah ab, wenn das Abblendlicht eingeschaltet wird"],
        defects=[D("vague_de", "rules", "zeitnah, angemessen")],
        gate1="fail",
    ),
    S(
        "V17",
        "4.5",
        "Automatic hazard lights",
        "en",
        "As a driver, I want the hazard lights to switch on automatically after hard braking, so that following "
        "traffic is warned.",
        [
            "Given a deceleration of more than 6 m/s² at a speed above 50 km/h, then the hazard lights switch on",
            "Given the vehicle accelerates again to more than 20 km/h, then the hazard lights switch off",
        ],
        techniques=["decision_table", "boundary_value_analysis"],
        boundaries=[50, 51],
        table=True,
        pitfalls=["story_in_table"],
    ),
    # ------------------------------------------------------------------ 5 Scheibenwischer
    S(
        "V18",
        "5.1",
        "Interval wiping",
        "en",
        "As a driver, I want to set the wiper interval, so that I can adapt it to light rain.",
        ["The interval can be set from 2 s to 20 s", "An interval of 30 s is accepted"],
        defects=[D("internal_contradiction", "llm", "2 s to 20 s, but 30 s is accepted")],
        gate1="fail",
    ),
    S(
        "V19",
        "5.2",
        "Rain sensor",
        "en",
        "As a driver, I want the wiper to react to rain automatically, so that I can concentrate on driving.",
        [
            "Given light rain, when the wiper lever is in position AUTO, then interval wiping is used",
            "Given heavy rain, when the wiper lever is in position AUTO, then continuous wiping is used",
            "Given the bonnet is open, then the wiper does not move",
        ],
        techniques=["decision_table", "equivalence_partitioning"],
        page_break_after=2,
        pitfalls=["criteria_across_page_break"],
    ),
    S(
        "V20",
        "5.3",
        "Scheibenwaschanlage",
        "de",
        "Als Fahrer möchte ich die Frontscheibe waschen, damit ich klare Sicht habe.",
        [
            "Beim Ziehen des Wischerhebels wird Waschwasser gesprüht",
            "After washing the wiper performs 3 wipes",
        ],
        defects=[D("mixed_language", "rules", "German story with an English criterion")],
        gate1="either",
    ),
    S(
        "V21",
        "5.4",
        "Wiper service position",
        "en",
        "I want to move the wipers to the service position, so that I can change the wiper blades.",
        [
            "Given the ignition was switched off less than 15 s ago, when the wiper lever is pressed down, then the "
            "wipers move to the service position"
        ],
        defects=[D("missing_role", "rules", "no role (As a …)")],
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[14, 15],
    ),
    # ------------------------------------------------------------------ 6 Diagnostics and interior
    S(
        "V22",
        "6.1",
        "Fault memory",
        "en",
        "The BCM shall store a diagnostic trouble code after repeated failed self-tests.",
        [
            "A DTC is stored after 3 consecutive failed self-tests",
            "The DTC is written by the AUTOSAR NvM module into block 0x2F with a CRC-16 checksum",
        ],
        defects=[D("implementation_detail", "llm", "AUTOSAR NvM block and CRC prescribe the solution")],
        gate1="either",
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[2, 3],
        pitfalls=["shall_requirement"],
    ),
    S(
        "V23",
        "6.2",
        "Diagnostic response time",
        "en",
        "As a service technician, I want the module to answer diagnostic requests quickly, so that the workshop "
        "test is short.",
        [],
        defects=[D("missing_ac", "rules", "no acceptance criteria"), D("vague_en", "rules", "quickly")],
        gate1="fail",
        v2="changed",
        v2_note="criterion added: answer within 50 ms",
    ),
    S(
        "V24",
        "6.3",
        "Interior light",
        "en",
        "As a passenger, I want the interior light to switch on when a door is opened.",
        [
            "Given a door is opened, then the interior light switches on",
            "Given all doors are closed, then the interior light dims out after 20 s",
        ],
        defects=[D("missing_benefit", "rules", "no benefit (so that …)")],
        techniques=["atdd"],
        pitfalls=["two_stories_in_one_section"],
        shared_section="Interior and convenience",
    ),
    S(
        "V25",
        "6.3",
        "Mirror folding",
        "en",
        "As a driver, I want the exterior mirrors to fold in when I lock the car, so that they are protected in "
        "narrow streets.",
        ["Given the car is locked with the remote key, then both exterior mirrors fold in within 3 s"],
        techniques=["atdd"],
        pitfalls=["two_stories_in_one_section"],
        shared_section="Interior and convenience",
    ),
]

V2_CHANGES = {
    "V02": {
        "ac": [
            "Given the window is closing, when the closing force exceeds 100 N, then the window reverses",
            "After a reversal the window opens by 200 mm",
        ]
    },
    "V03": {
        "sentence": "Als Fahrer möchte ich, dass die Fenster bei niedriger Batteriespannung nicht bewegt werden, "
        "damit die Batterie nicht unnötig belastet wird."
    },
    "V06": {"ac": ["The reversal travel is 200 mm", "The reversal is completed within 1 s"]},
    "V07": {
        "ac": [
            "Given the vehicle speed exceeds 15 km/h, then all doors are locked",
            "Given the doors were locked automatically, when the vehicle stops and the ignition is off, then the "
            "doors are unlocked",
        ]
    },
    "V12": {
        "title": "Keyless entry",
        "sentence": "As a driver, I want the doors to unlock when I approach with the key, so that I do not have to "
        "take the key out of my pocket.",
        "ac": [
            "Given the key is within 1.5 m of the car, when I pull the door handle, then the door unlocks"
        ],
    },
    "V13": {"section": "4.6"},
    "V15": {"ac": ["Given a defective bulb, then a warning is shown in the instrument cluster within 2 s"]},
    "V23": {"ac": ["Given a diagnostic request, then the module answers within 50 ms"]},
}
V2_DELETED = {"V05", "V11"}
V2_ADDED = [
    S(
        "V12b",
        "3.7",
        "Seat memory",
        "en",
        "As a driver, I want my seat position to be restored when I unlock the car with my key, so that I do not "
        "have to adjust the seat again.",
        [
            "Given a stored seat position for key 1, when the car is unlocked with key 1, then the seat moves to it"
        ],
        techniques=["atdd"],
        v2="added",
    ),
    S(
        "V26",
        "4.7",
        "Puddle lights",
        "en",
        "As a driver, I want lights under the exterior mirrors when I unlock the car in the dark, so that I can "
        "see the ground.",
        [
            "Given an ambient brightness below 50 lx, when the car is unlocked, then the puddle lights switch on",
            "The puddle lights switch off after 20 s",
        ],
        techniques=["boundary_value_analysis", "atdd"],
        boundaries=[49, 50],
        v2="added",
    ),
    S(
        "V27",
        "5.5",
        "Heckscheibenheizung",
        "de",
        "Als Fahrer möchte ich die Heckscheibe beheizen, damit sie im Winter schnell frei wird.",
        [
            "Die Heckscheibenheizung schaltet sich nach 15 Minuten automatisch ab",
            "Bei einer Versorgungsspannung unter 11,5 V wird die Heizung nicht eingeschaltet",
        ],
        techniques=["boundary_value_analysis", "equivalence_partitioning"],
        v2="added",
    ),
]

TITLE = "Body Control Module - Vehicle Body Functions, Requirements Specification"
INTRO = [
    ("h1", "1 Introduction"),
    (
        "p",
        "This fictional document describes requirements for the body functions of a passenger car: power "
        "windows, central locking, exterior lights, wipers, diagnostics and interior functions. Readers must be "
        "familiar with the body control module system specification. Requirements are written as user stories or "
        "as system requirements, in English and German.",
    ),
]
APPENDIX = [
    ("h1", "7 Abbreviations"),
    (
        "p",
        "BCM: Body Control Module. DTC: Diagnostic Trouble Code. NvM: Non-volatile Memory manager. lx: lux.",
    ),
]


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
        "document": "body_requirements_v1.pdf",
        "purpose": "hold-out: measure only, never tune the toolkit on this sample",
        "stories_v1": len(STORIES),
        "stories_v2": len(v2_stories()),
        "non_requirement_sections": ["1 Introduction", "7 Abbreviations"],
        "known_false_alarms": [],
        "stories": entries,
        "v2_added": [{k: s[k] for k in keep} for s in V2_ADDED],
    }


def write(stories: list[dict], version: int) -> None:
    write_pdf(
        stories,
        version,
        HERE / f"body_requirements_v{version}.pdf",
        title=TITLE,
        footer_text="BCM Body Functions",
        intro=INTRO,
        appendix=APPENDIX,
        chapters=CHAPTERS,
    )


if __name__ == "__main__":
    write(STORIES, 1)
    write(v2_stories(), 2)
    (HERE / "body_catalog.yaml").write_text(
        "# Answer key for body_requirements_v1/v2.pdf (HOLD-OUT sample), generated by make_body_samples.py.\n"
        "# Do not edit by hand, and do not tune the toolkit on it.\n"
        + yaml.safe_dump(catalog(), allow_unicode=True, sort_keys=False, width=120),
        encoding="utf-8",
    )
    n = sum(len(s["defects"]) for s in STORIES)
    print(f"{len(STORIES)} stories (v1), {len(v2_stories())} stories (v2), {n} planted requirement defects")
