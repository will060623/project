# Playbook Format Migration Design

**Date:** 2026-02-24
**Author:** Core Service Team (김가경/김민석)
**Reference:** docs/core-service-integration-guide.md (최동진)

## Goal

Change scenario generator output from JSON (description/parameters) to Playbook YAML (command/target/expected_output) as required by Execution Service.

## Approach

Method B: Replace `generate_scenario()` flow end-to-end.

- LLM generates Playbook YAML directly (최동진 guide Method A)
- Internal `Scenario`/`AttackStep` models unchanged
- `shared/models.py` unchanged

## Files Changed

| File | Change |
|------|--------|
| `system_prompt.txt` | Rewrite for Playbook format + Docker constraints + template variables |
| `few_shot_examples.yaml` | Replace with Linux Playbook examples |
| `scenario_generator.py` | Update `_parse_llm_response()` to parse `tests` array |
| `run_generator.py` | Save as YAML in Playbook structure, `.json` → `.yaml` |

## Output Format

```yaml
scenario: "Linux Privilege Escalation"
tests:
  - technique: T1190
    command: "curl -s 'http://{{VICTIM_IP}}/cgi-bin/cmd.sh?cmd=id'"
    target: attacker
    expected_output: "uid="
  - technique: T1082
    command: "uname -a && cat /etc/os-release"
    target: victim
    expected_output: "Linux"
```

## Internal Mapping (AttackStep)

LLM output `tests[i]` → `AttackStep`:
- `technique` → `technique` (T-ID only, e.g. "T1190")
- `command` → `description` (stored for reference)
- `{target, expected_output, command}` → `parameters`

## Template Variables

Must use `{{VARIABLE}}` — never hardcode IPs/passwords:
- Network: `{{VICTIM_IP}}`, `{{ATTACKER_IP}}`, `{{SUBNET}}`
- Ports: `{{SSH_PORT}}`, `{{HTTP_PORT}}`, `{{ATTACKER_HTTP_PORT}}`
- Auth: `{{VICTIM_USER}}`, `{{VICTIM_PASSWORD}}`, `{{ROOT_PASSWORD}}`
- Path: `{{LOOT_DIR}}`

## Docker Constraints

- Use `service` not `systemctl`
- No external URLs (isolated network)
- No `|| echo` / `; echo` failure hiding
- Idempotent commands
