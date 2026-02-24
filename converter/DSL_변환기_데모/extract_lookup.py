"""Extract lightweight technique lookup JSONs from MITRE ATT&CK STIX bundles."""
import json
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Tactic phase_name → ID/display name mapping
TACTIC_MAP = {
    "reconnaissance": {"id": "TA0043", "name": "Reconnaissance"},
    "resource-development": {"id": "TA0042", "name": "Resource Development"},
    "initial-access": {"id": "TA0001", "name": "Initial Access"},
    "execution": {"id": "TA0002", "name": "Execution"},
    "persistence": {"id": "TA0003", "name": "Persistence"},
    "privilege-escalation": {"id": "TA0004", "name": "Privilege Escalation"},
    "defense-evasion": {"id": "TA0005", "name": "Defense Evasion"},
    "credential-access": {"id": "TA0006", "name": "Credential Access"},
    "discovery": {"id": "TA0007", "name": "Discovery"},
    "lateral-movement": {"id": "TA0008", "name": "Lateral Movement"},
    "collection": {"id": "TA0009", "name": "Collection"},
    "command-and-control": {"id": "TA0011", "name": "Command and Control"},
    "exfiltration": {"id": "TA0010", "name": "Exfiltration"},
    "impact": {"id": "TA0040", "name": "Impact"},
    # ICS-specific tactics
    "inhibit-response-function": {"id": "TA0107", "name": "Inhibit Response Function"},
    "impair-process-control": {"id": "TA0106", "name": "Impair Process Control"},
    "evasion": {"id": "TA0103", "name": "Evasion"},
    "lateral-movement-ics": {"id": "TA0109", "name": "Lateral Movement"},
}

SOURCES = [
    ("enterprise-attack.json", "enterprise_technique_lookup.json", "Enterprise"),
    ("ics-attack.json", "ics_technique_lookup.json", "ICS"),
    ("mobile-attack.json", "mobile_technique_lookup.json", "Mobile"),
]


def extract_technique_id(obj):
    """Get the MITRE technique ID (e.g. T1055, T1055.011) from external_references."""
    for ref in obj.get("external_references", []):
        if ref.get("source_name") == "mitre-attack":
            return ref.get("external_id")
    return None


def extract_tactics(obj):
    """Extract tactic info from kill_chain_phases."""
    tactics = []
    for phase in obj.get("kill_chain_phases", []):
        phase_name = phase.get("phase_name", "")
        info = TACTIC_MAP.get(phase_name)
        if info:
            tactics.append({"id": info["id"], "name": info["name"]})
        else:
            tactics.append({"id": "unknown", "name": phase_name})
    return tactics


def build_lookup(stix_path):
    """Parse a STIX bundle and build a technique lookup dict."""
    with open(stix_path, "r", encoding="utf-8") as f:
        bundle = json.load(f)

    techniques = {}
    sub_techniques = {}

    for obj in bundle.get("objects", []):
        if obj.get("type") != "attack-pattern":
            continue
        if obj.get("revoked", False) or obj.get("x_mitre_deprecated", False):
            continue

        tid = extract_technique_id(obj)
        if not tid:
            continue

        entry = {
            "name": obj.get("name", ""),
            "tactics": extract_tactics(obj),
            "platforms": obj.get("x_mitre_platforms", []),
            "description": (obj.get("description", "")[:300] + "...")
                if len(obj.get("description", "")) > 300
                else obj.get("description", ""),
        }

        if "." in tid:
            sub_techniques[tid] = entry
        else:
            techniques[tid] = entry

    # Attach sub-techniques to their parents
    for sub_id, sub_entry in sub_techniques.items():
        parent_id = sub_id.split(".")[0]
        if parent_id in techniques:
            techniques[parent_id].setdefault("sub_techniques", {})[sub_id] = sub_entry
        else:
            # Parent not found (possibly revoked); keep as standalone
            techniques[sub_id] = sub_entry

    return techniques


def main():
    for src_file, out_file, domain in SOURCES:
        src_path = os.path.join(SCRIPT_DIR, src_file)
        out_path = os.path.join(SCRIPT_DIR, "data", out_file)

        if not os.path.exists(src_path):
            print(f"[SKIP] {src_file} not found")
            continue

        print(f"[{domain}] Parsing {src_file}...")
        lookup = build_lookup(src_path)

        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(lookup, f, ensure_ascii=False, indent=2)

        tech_count = len(lookup)
        sub_count = sum(len(v.get("sub_techniques", {})) for v in lookup.values())
        size_kb = os.path.getsize(out_path) / 1024
        print(f"  -> {out_file}: {tech_count} techniques, {sub_count} sub-techniques ({size_kb:.0f} KB)")

    print("\nDone.")


if __name__ == "__main__":
    main()
