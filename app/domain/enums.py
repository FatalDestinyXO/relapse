from enum import Enum


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class OutcomeResult(str, Enum):
    HELD = "held"
    FAILED = "failed"


class FixGrade(str, Enum):
    PROVEN = "proven"                          # human-verified held AND verification window elapsed
    PENDING_VERIFICATION = "pending_verification"  # human-verified held, window not elapsed
    FAILED = "failed"                          # human-verified failed, or relapsed inside the window
    UNVERIFIED = "unverified"                  # no human-verified outcome
    CONTEXT = "context"                        # semantic-memory hit: context only, never proof


class EvidenceKind(str, Enum):
    INCIDENT = "incident"
    FIX = "fix"
    OUTCOME = "outcome"
    RELAPSE = "relapse"
    MEMORY = "memory"


class ClaimLevel(str, Enum):
    PROVEN = "proven"
    FAILED_BEFORE = "failed_before"
    HYPOTHESIS = "hypothesis"


class StepKind(str, Enum):
    FIX = "fix"
    INVESTIGATE = "investigate"


class AnalysisStatus(str, Enum):
    ANALYZED = "analyzed"
    NEEDS_INFO = "needs_info"


class Mode(str, Enum):
    OPERATIONAL = "operational"
    EXPERIMENTAL = "experimental_no_memory"


class ComponentStatus(str, Enum):
    OK = "ok"
    DISABLED = "disabled"
    DEGRADED = "degraded"
