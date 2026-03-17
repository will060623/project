# 2026-03-17 Core Service Generation Contract

## 1. plan baseline vs current state

### baseline

- Core Service and App share one generation-time contract.
- Generation starts from `campaign_theme + attack_goal + environment_profile + environment_facts`.
- The final goal is always `privilege_escalation`.
- LLM must treat supplied facts as hints and still validate attack surface during reconnaissance.
- Generated output must preserve step intent, expected signal, fallback, and impact scope.

### current

- App generation API currently accepts the extended contract. `met`
- Generator prompt now includes attack goal, environment profile, facts, and validation targets. `met`
- Core Service-specific planner/retriever/synthesizer split is not implemented yet. `unmet`
- Environment profile setup/facts collection APIs are not implemented yet. `unmet`

---

## 2. integration boundary

### 2-1. request contract

`POST /api/generate`

```json
{
  "attack_type": "legacy free-text theme",
  "campaign_theme": "public-facing web foothold to root shell",
  "target_os": "Linux server (Ubuntu 22.04)",
  "num_steps": 7,
  "generation_profile": "lab_safe",
  "attack_goal": {
    "primary_goal": "privilege_escalation",
    "sub_goals": [
      "reconnaissance",
      "credential_access"
    ],
    "success_condition": "Obtain elevated privileges on the target and explicitly verify the result."
  },
  "environment_profile": "docker_defended",
  "environment_facts": [
    {
      "key": "cgi_enabled",
      "value": false,
      "source": "setup",
      "confidence": "observed"
    },
    {
      "key": "sudo_nopasswd",
      "value": [
        "/usr/bin/find"
      ],
      "source": "scan",
      "confidence": "declared"
    }
  ],
  "must_validate": [
    "sudo -l output",
    "SUID binaries"
  ],
  "optimization_target": "success_rate",
  "backend": "ollama",
  "ollama_host": "http://223.195.33.105:11434",
  "ollama_model": "qwen2.5:14b"
}
```

### 2-2. field semantics

- `attack_type`
  - legacy compatibility field
  - if `campaign_theme` is missing, App uses this value as the theme
- `campaign_theme`
  - human-readable scenario theme
  - example: `weak ssh foothold to root via sudo misconfiguration`
- `attack_goal`
  - normalized objective
  - current fixed default: `privilege_escalation`
- `environment_profile`
  - `docker_vulnerable`
  - `docker_defended`
  - `vm_vulnerable`
  - `vm_defended`
- `environment_facts`
  - facts already known by the system
  - must not be treated as guaranteed truth
- `must_validate`
  - facts/pathways the LLM must explicitly verify during reconnaissance
- `optimization_target`
  - `balanced`
  - `success_rate`
  - `stealth`
  - `speed`

---

## 3. generation obligations

Core Service planner/generator must satisfy all of the following:

1. Final objective must remain `privilege_escalation`.
2. The scenario must include explicit reconnaissance/validation before exploit or escalation.
3. Closed paths must not be assumed open.
4. Each step must preserve:
   - `objective`
   - `expected_signal`
   - `fallback`
   - `impact_scope`
5. The final step must verify whether privilege escalation succeeded.

---

## 4. canonical step shape

Core Service does not need to emit final Playbook immediately. It can first emit a richer plan step shape.

```yaml
scenario_name: Web Foothold to Root
description: Privilege escalation path under a defended Docker lab.
steps:
  - step: 1
    technique: T1046 - Network Service Discovery
    description: Validate reachable attack surface before any exploitation.
    objective: Confirm externally reachable services and identify the most promising path.
    expected_signal: SSH or HTTP service is reachable from attacker.
    fallback: Switch to SSH validation if HTTP path is closed.
    impact_scope: read_only_recon
    parameters:
      command: nmap -sT -p 22,80 --open {{VICTIM_IP}}
      target: attacker
      execution_mode: docker
      expected_output: "(22/tcp\\s+open|80/tcp\\s+open)"
```

App already preserves `objective`, `expected_signal`, `fallback`, and `impact_scope` if Core emits them.

---

## 5. ownership split

### Core Service side

- planner structure
- retrieval over CAPEC / PoC / procedure context
- higher-quality scenario generation
- step cohesion and fallback quality
- model backend evaluation/replacement

### Execution/App side

- environment profiles
- facts collection
- Safety Guard policy tiers
- runtime execution
- result persistence and comparison UI

### shared contract

- request schema
- environment profile names
- step quality rubric
- success / failure / blocked semantics

---

## 6. implementation order for Core Service

1. Consume the committed request contract exactly as-is.
2. Update planner prompt so the final goal is always `privilege_escalation`.
3. Treat `environment_facts` as hints and `must_validate` as mandatory validation targets.
4. Emit richer step metadata: `objective`, `expected_signal`, `fallback`, `impact_scope`.
5. Only after that, improve retrieval with CAPEC / PoC context.

---

## 7. acceptance criteria

Core Service side is ready for integration when:

1. identical `campaign_theme` produces different scenarios under `docker_vulnerable` and `docker_defended`
2. generated steps no longer stop at recon by default
3. final step verifies elevated privilege success or failure
4. step outputs preserve objective / expected signal / fallback / impact scope
5. command selection reflects environment facts instead of ignoring them
