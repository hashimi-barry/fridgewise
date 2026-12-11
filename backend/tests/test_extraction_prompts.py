from datetime import date

from app.services.dates import today
from app.services.extraction.prompts import SYSTEM_PROMPT, build_instruction


def test_instruction_contains_reference_date():
    assert build_instruction(date(2026, 12, 3)).startswith("Date du jour : 2026-12-03.")


def test_instruction_defaults_to_today():
    assert today().isoformat() in build_instruction()


def test_prompt_covers_date_unit_and_name_rules():
    assert "04DE" in SYSTEM_PROMPT  # mois abrégés bilingues
    assert "20271103" in SYSTEM_PROMPT  # format compact
    assert "454 g" in SYSTEM_PROMPT  # livres
    assert "1600 g" in SYSTEM_PROMPT  # lots N x V
    assert "sans marque" in SYSTEM_PROMPT
