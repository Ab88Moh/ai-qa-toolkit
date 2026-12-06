"""Input adapters: requirements PDF or Excel sheet → list[Requirement] (requirements.json)."""

from .excel import read_excel
from .pdf import read_pdf

__all__ = ["read_excel", "read_pdf"]
