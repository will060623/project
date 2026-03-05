"""Static ATT&CK technique-to-tactic mapping for dashboard heatmap."""

from __future__ import annotations

# NOTE:
# Keep this mapping static for Phase 4.
# When Core Service starts providing STIX-derived tactic metadata, this table
# can be replaced by dynamic data loading.
TECHNIQUE_TACTIC_MAP: dict[str, str] = {
    # Reconnaissance
    "T1592": "Reconnaissance",
    # Initial Access
    "T1190": "Initial Access",
    # Execution
    "T1059": "Execution",
    "T1059.001": "Execution",
    "T1059.004": "Execution",
    # Persistence
    "T1014": "Persistence",
    "T1078": "Persistence",
    "T1136.001": "Persistence",
    # Privilege Escalation
    "T1548": "Privilege Escalation",
    "T1068": "Privilege Escalation",
    # Defense Evasion
    "T1070": "Defense Evasion",
    "T1070.004": "Defense Evasion",
    "T1562.001": "Defense Evasion",
    # Credential Access
    "T1110": "Credential Access",
    "T1110.001": "Credential Access",
    "T1552.001": "Credential Access",
    # Discovery
    "T1016": "Discovery",
    "T1018": "Discovery",
    "T1046": "Discovery",
    "T1057": "Discovery",
    "T1082": "Discovery",
    "T1083": "Discovery",
    # Lateral Movement
    "T1021": "Lateral Movement",
    "T1021.004": "Lateral Movement",
    # Collection
    "T1005": "Collection",
    "T1560.001": "Collection",
    # Command and Control
    "T1071": "Command and Control",
    "T1071.001": "Command and Control",
    "T1105": "Command and Control",
    # Exfiltration
    "T1041": "Exfiltration",
    # Impact
    "T1486": "Impact",
    "T1490": "Impact",
}

TACTIC_ORDER: list[str] = [
    "Reconnaissance",
    "Initial Access",
    "Execution",
    "Persistence",
    "Privilege Escalation",
    "Defense Evasion",
    "Credential Access",
    "Discovery",
    "Lateral Movement",
    "Collection",
    "Command and Control",
    "Exfiltration",
    "Impact",
    "Unknown",
]
