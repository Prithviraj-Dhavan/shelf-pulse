"""Base classes and types for Data Quality checks."""
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List

@dataclass
class CheckResult:
    day: str
    store_id: str
    keyword: str
    verdict: str  # "trusted" | "partial" | "untrusted"
    check_name: str
    severity: str  # "info" | "warning" | "critical"
    reason: str
    details: Dict[str, Any] = field(default_factory=dict)

class BaseCheck:
    """Base interface for a named data quality check."""
    name: str = "base_check"

    def run(self, conn) -> List[CheckResult]:
        raise NotImplementedError
