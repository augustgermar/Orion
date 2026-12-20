from dataclasses import dataclass

@dataclass(frozen=True)
class GapAdmission:
    kind: str
    message: str
    framework_inference: bool = False

def admit(*, evidence_count: int, query: str, allow_framework_inference: bool = False) -> GapAdmission | None:
    if evidence_count:
        return None
    # Framework terms can be named by the caller, but must never become a sourced position.
    if allow_framework_inference and any(word in query.casefold().split() for word in ("why", "how", "framework")):
        return GapAdmission("framework_inference", "This is a framework inference, not a documented position.", True)
    return GapAdmission("not_in_record", "The record does not contain enough documented material to answer that.")
