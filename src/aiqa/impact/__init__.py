"""New requirements version → match stories, classify changes, mark affected tests (ISTQB FL v4.0, 2.3)."""

from .analysis import analyze, match_stories

__all__ = ["analyze", "match_stories"]
