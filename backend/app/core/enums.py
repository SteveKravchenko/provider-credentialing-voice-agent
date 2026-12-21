"""Shared enumerations (stored as strings)."""

from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    SPECIALIST = "specialist"
    VIEWER = "viewer"
