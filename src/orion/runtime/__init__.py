"""Offline, deterministic runtime primitives for Orion M2."""

from .engine import Runtime, RuntimeConfig
from .gaps import GapAdmission
from .safety import SafetyDecision, SafetyGate

__all__ = ["Runtime", "RuntimeConfig", "GapAdmission", "SafetyDecision", "SafetyGate"]
