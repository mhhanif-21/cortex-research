"""Domain errors for the on-demand custom search capability."""

from __future__ import annotations


class CustomSearchError(ValueError):
    """Base error for an invalid or unavailable custom search operation."""


class InvalidCategoryError(CustomSearchError):
    """Raised when the requested category is not in the allowed catalog."""


class NoResultsError(CustomSearchError):
    """Raised when no candidate survives filtering for the requested category."""
