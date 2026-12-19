"""Hamvasileh - student-to-student item sharing platform (phase-1 core)."""
from .app import Platform
from .config import Settings
from .container import build_platform

__version__ = "0.2.0"
__all__ = ["Platform", "Settings", "build_platform"]
