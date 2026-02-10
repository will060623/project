# LLM Integration Handoff Document

**Date:** 2026-02-10
**Current Status:** Task 2.5.1 Complete, Tasks 2.5.2-2.5.7 Pending
**Context Budget Used:** 84.3k / 200k (42%)

---

## 🎯 Mission

Complete the LLM integration for the Scenario Generator to enable real attack scenario generation using local LLM models (Llama/Mistral).

---

## ✅ What Has Been Completed

### Task 2.5.1: LLM Dependencies ✓

**Status:** COMPLETE (Commit: 592deca)

**What was done:**
- Added LLM dependencies to `core-service/requirements.txt`:
  - `transformers==4.47.1` (Hugging Face Transformers)
  - `torch==2.10.0+cpu` (PyTorch CPU version)
  - `accelerate==1.2.1` (Model loading optimization)
  - `pytest-cov==4.1.0` (Test coverage)
- Created `core-service/tests/unit/test_dependencies.py` with 5 tests
- All dependencies successfully installed and verified
- All 25 tests passing (Collector 15 + Dependencies 5 + Generator 5)

**What worked:**
- Updated torch from 2.1.2 → 2.10.0 (compatibility fix)
- Used CPU-only torch version to keep dependencies lightweight
- Dependencies verified with import tests

**What didn't work:**
- `sentencepiece==0.2.0` failed to build (C++ compilation issue)
- Decision: Excluded sentencepiece as it's optional for most models

**Files modified:**
- `core-service/requirements.txt`
- `core-service/tests/unit/test_dependencies.py` (new)

---

## 🔄 What Needs To Be Done

### Task 2.5.2: Prompt Template System

**Goal:** Create a template system for LLM prompts with system instructions and few-shot examples.

**Implementation Steps:**

1. **Create template directory structure:**
   ```bash
   mkdir -p core-service/src/generator/templates
   ```

2. **Create `system_prompt.txt`:**
   ```
   core-service/src/generator/templates/system_prompt.txt
   ```

   Content should include:
   - Role: "You are a cybersecurity expert generating attack scenarios"
   - Task: "Generate realistic attack scenarios using MITRE ATT&CK techniques"
   - Constraints: "Follow the kill chain order, output YAML only"
   - Format specification: YAML schema for scenarios

3. **Create `few_shot_examples.yaml`:**
   ```
   core-service/src/generator/templates/few_shot_examples.yaml
   ```

   Include 2-3 example scenarios showing:
   - Ransomware attack (initial-access → execution → persistence → impact)
   - Data exfiltration (initial-access → execution → discovery → exfiltration)
   - Each with proper YAML format

4. **Implement `_load_templates()` method:**
   - Load system_prompt.txt
   - Load few_shot_examples.yaml
   - Return dictionary: `{'system_prompt': str, 'few_shot_examples': str}`
   - Add error handling for missing files

5. **Test:**
   - Create `test_generator_templates.py`
   - Test template loading
   - Test missing template file handling

**Reference:** Architecture doc lines 674-681, 729-757

---

### Task 2.5.3: LLM Loader Implementation

**Goal:** Implement `_load_local_llm()` to load Llama/Mistral models using transformers.

**Implementation Steps:**

1. **Update `__init__()` in scenario_generator.py:**
   ```python
   def __init__(self, model_path: Optional[str] = None, use_mock: bool = False):
       self.use_mock = use_mock
       self.model_path = model_path

       if not use_mock and model_path:
           self.llm = self._load_local_llm(model_path)
           self.templates = self._load_templates()
       else:
           self.llm = None
           self.templates = None
   ```

2. **Implement `_load_local_llm()`:**
   ```python
   def _load_local_llm(self, model_path: str):
       try:
           from transformers import AutoModelForCausalLM, AutoTokenizer
           import torch

           logger.info(f"Loading LLM from {model_path}")

           tokenizer = AutoTokenizer.from_pretrained(model_path)
           model = AutoModelForCausalLM.from_pretrained(
               model_path,
               device_map="auto",
               torch_dtype=torch.float16,
               low_cpu_mem_usage=True
           )

           logger.info(f"LLM loaded successfully: {model.config.model_type}")
           return {'model': model, 'tokenizer': tokenizer}

       except Exception as e:
           logger.error(f"Failed to load LLM: {e}")
           raise GenerationError(f"LLM loading failed: {e}")
   ```

3. **Test:**
   - Mock test: verify method calls transformers correctly
   - Error handling: test with invalid model_path
   - Skip actual model loading in tests (too heavy)

**Reference:** Architecture doc lines 683-694

**Important Notes:**
- Real model loading will be SLOW (minutes) and HEAVY (GB of RAM)
- Use mock mode for tests
- Consider adding model caching

---

### Task 2.5.4: Prompt Builder Implementation

**Goal:** Implement `_build_prompt()` to construct prompts from templates and TTPs.

**Implementation Steps:**

1. **Implement `_build_prompt()`:**
   ```python
   def _build_prompt(self, objective: str, ttps: List[TTP], num_steps: int) -> str:
       system_prompt = self.templates['system_prompt']
       few_shot_examples = self.templates['few_shot_examples']

       # Format TTP list (limit to top 20)
       ttp_list = "\n".join([
           f"- {ttp.technique_id}: {ttp.name} (Tactic: {', '.join(ttp.tactics)})"
           for ttp in ttps[:20]
       ])

       return f"""{system_prompt}

{few_shot_examples}

## New Task

Objective: {objective}
Number of steps: {num_steps}

Available TTPs:
{ttp_list}

Generate a YAML scenario following the ATT&CK kill chain. Each step should include:
- stage: The attack stage (Initial Access, Execution, etc.)
- ttp: The technique ID (T1059.001)
- description: What happens in this step

Output only valid YAML, no additional text.
"""
   ```

2. **Test:**
   - Test prompt construction with sample TTPs
   - Verify TTP limit (20 max)
   - Check prompt format and structure

**Reference:** Architecture doc lines 729-757

---

### Task 2.5.5: LLM Generator Implementation

**Goal:** Implement `_generate_with_llm()` to generate text using the loaded model.

**Implementation Steps:**

1. **Implement `_generate_with_llm()`:**
   ```python
   def _generate_with_llm(self, prompt: str) -> str:
       if not self.llm:
           raise GenerationError("LLM not loaded")

       try:
           tokenizer = self.llm['tokenizer']
           model = self.llm['model']

           logger.debug(f"Generating with prompt length: {len(prompt)}")

           inputs = tokenizer(prompt, return_tensors="pt").to(model.device)

           outputs = model.generate(
               **inputs,
               max_new_tokens=1024,
               temperature=0.7,
               top_p=0.9,
               do_sample=True,
               pad_token_id=tokenizer.eos_token_id
           )

           response = tokenizer.decode(outputs[0], skip_special_tokens=True)

           # Extract only the generated part (after prompt)
           response = response[len(prompt):].strip()

           logger.info(f"Generated {len(response)} characters")
           return response

       except Exception as e:
           logger.error(f"LLM generation failed: {e}")
           raise GenerationError(f"Generation failed: {e}")
   ```

2. **Update `generate_scenario()` to use real LLM:**
   ```python
   if self.use_mock:
       return self._generate_mock_scenario(objective, ttps, num_steps)

   # Real LLM path
   prompt = self._build_prompt(objective, ttps, num_steps)
   response = self._generate_with_llm(prompt)
   scenario = self._parse_llm_response(response)

   if not self.validate_scenario(scenario):
       raise GenerationError("Generated scenario is invalid")

   return scenario
   ```

3. **Test:**
   - Mock the LLM generate call
   - Test error handling
   - Skip actual generation in tests

**Reference:** Architecture doc lines 759-777

---

### Task 2.5.6: YAML Parser Implementation

**Goal:** Implement `_parse_llm_response()` to parse LLM YAML output into Scenario objects.

**Implementation Steps:**

1. **Implement `_parse_llm_response()`:**
   ```python
   def _parse_llm_response(self, response: str) -> Scenario:
       try:
           import yaml

           logger.debug(f"Parsing response: {response[:100]}...")

           # Extract YAML from response (in case there's extra text)
           # Look for YAML block markers
           if '```yaml' in response:
               yaml_start = response.find('```yaml') + 7
               yaml_end = response.find('```', yaml_start)
               response = response[yaml_start:yaml_end].strip()

           # Parse YAML
           data = yaml.safe_load(response)

           if not isinstance(data, dict):
               raise GenerationError("Invalid YAML structure")

           # Extract steps
           steps = []
           for step in data.get('steps', []):
               steps.append(AttackStep(
                   stage=step.get('stage', 'execution'),
                   ttp_id=step.get('ttp', 'T0000'),
                   description=step.get('description', '')
               ))

           scenario = Scenario(
               name=data.get('name', 'Generated Scenario'),
               description=data.get('description', ''),
               objective=data.get('objective', ''),
               steps=steps
           )

           logger.info(f"Parsed scenario with {len(steps)} steps")
           return scenario

       except yaml.YAMLError as e:
           logger.error(f"YAML parsing failed: {e}")
           raise GenerationError(f"Invalid YAML: {e}")
       except Exception as e:
           logger.error(f"Response parsing failed: {e}")
           raise GenerationError(f"Parsing failed: {e}")
   ```

2. **Test:**
   - Test valid YAML parsing
   - Test YAML with code blocks (```yaml)
   - Test invalid YAML
   - Test missing fields (should use defaults)

**Reference:** Architecture doc lines 779-798

---

### Task 2.5.7: LLM Integration Testing

**Goal:** End-to-end test with a real (small) LLM model.

**Implementation Steps:**

1. **Create integration test script:**
   ```python
   # test_llm_integration.py
   ```

   This should:
   - Download a small model (e.g., `TinyLlama-1.1B`)
   - Initialize ScenarioGenerator with real model
   - Generate a simple scenario
   - Verify output structure
   - NOT be part of unit tests (too slow)

2. **Test without real model (optional):**
   - Create a test that verifies the full pipeline with mock LLM
   - Use mock responses that look like real LLM output

3. **Documentation:**
   - Document how to run with real models
   - Document model requirements (size, format)
   - Document expected performance (timing, quality)

**Reference:** Architecture doc lines 696-823

---

## 📚 Key Files & References

### Current Implementation
- **Generator:** `core-service/src/generator/scenario_generator.py` (131 lines)
- **Tests:** `core-service/tests/unit/test_generator.py` (140 lines)
- **Models:** `shared/models.py` (Scenario, AttackStep defined)

### Architecture Reference
- **Design Doc:** `docs/plans/2026-02-06-attack-simulator-architecture-design.md`
  - Lines 666-823: Complete ScenarioGenerator specification
  - Lines 812-822: Kill chain order and validation logic

### Dependencies
- **Requirements:** `core-service/requirements.txt`
- **Installed:** transformers 4.47.1, torch 2.10.0+cpu, accelerate 1.2.1

---

## 🔍 Current Code Structure

### ScenarioGenerator Class (scenario_generator.py)

**Current Methods:**
```python
__init__(model_path, use_mock)           # ✓ Basic implementation
_load_local_llm(model_path)             # ⚠️ TODO: Real implementation
generate_scenario(objective, ttps, num_steps)  # ✓ Mock only
_generate_mock_scenario(...)            # ✓ Complete
validate_scenario(scenario)             # ✓ Complete (basic)
```

**Missing Methods:**
```python
_load_templates(template_dir)           # ❌ Not implemented
_build_prompt(objective, ttps, num_steps)  # ❌ Not implemented
_generate_with_llm(prompt)              # ❌ Not implemented
_parse_llm_response(response)           # ❌ Not implemented
```

---

## ⚠️ Known Issues & Gotchas

### Issue 1: Model Size
- **Problem:** Real LLM models are 2-10+ GB
- **Impact:** Long download times, high memory usage
- **Solution:** Use small models for testing (TinyLlama-1.1B ~2GB)

### Issue 2: Generation Speed
- **Problem:** CPU inference is SLOW (10-60 seconds per scenario)
- **Impact:** Tests will timeout
- **Solution:** Keep unit tests with mock, separate integration tests

### Issue 3: YAML Reliability
- **Problem:** LLMs don't always output perfect YAML
- **Impact:** Parsing failures
- **Solution:** Robust parsing with fallbacks, extract YAML from markdown

### Issue 4: Template Quality
- **Problem:** Poor prompts = poor scenarios
- **Impact:** Generated scenarios may be unrealistic
- **Solution:** Iterate on templates, add more few-shot examples

---

## 🧪 Testing Strategy

### Unit Tests (Fast)
- Use `use_mock=True` for all tests
- Test individual methods in isolation
- Mock LLM calls, test logic only
- Target: All tests run in <5 seconds

### Integration Tests (Slow)
- Optional real model tests
- Run manually or in CI with long timeout
- Test with small model (TinyLlama)
- Document in README how to run

### Test Coverage Goals
- Unit: 100% of logic paths
- Integration: 1-2 end-to-end scenarios
- Current: 25/25 tests passing

---

## 📋 TODO Checklist

- [ ] Task 2.5.2: Prompt template system
  - [ ] Create templates directory
  - [ ] Write system_prompt.txt
  - [ ] Write few_shot_examples.yaml
  - [ ] Implement _load_templates()
  - [ ] Add tests

- [ ] Task 2.5.3: LLM loader
  - [ ] Implement _load_local_llm()
  - [ ] Add error handling
  - [ ] Add tests (mock only)

- [ ] Task 2.5.4: Prompt builder
  - [ ] Implement _build_prompt()
  - [ ] Add TTP formatting
  - [ ] Add tests

- [ ] Task 2.5.5: LLM generator
  - [ ] Implement _generate_with_llm()
  - [ ] Update generate_scenario() for real LLM
  - [ ] Add tests (mock only)

- [ ] Task 2.5.6: YAML parser
  - [ ] Implement _parse_llm_response()
  - [ ] Add robust parsing
  - [ ] Add tests

- [ ] Task 2.5.7: Integration test
  - [ ] Create test script
  - [ ] Document usage
  - [ ] Test with real model (optional)

- [ ] Final: Commit and move to Task 3
  - [ ] All tests passing
  - [ ] Documentation updated
  - [ ] Commit with detailed message

---

## 🚀 Quick Start for Next Agent

1. **Load this file:** You're reading it! This is all you need.

2. **Check current state:**
   ```bash
   cd /data/cddpt/lab_project
   python -m pytest core-service/tests/unit/ -v
   # Should see 25 tests passing
   ```

3. **Start with Task 2.5.2:**
   ```bash
   mkdir -p core-service/src/generator/templates
   # Follow Task 2.5.2 steps above
   ```

4. **Use TDD:** Write tests first, watch them fail, then implement.

5. **Commit after each task:** Keep git history clean.

6. **Reference architecture doc:** Lines 666-823 have full spec.

---

## 💡 Tips for Success

1. **Keep mock mode working:** Don't break existing tests
2. **LLM calls are optional:** Code should work with `use_mock=True`
3. **Test incrementally:** Don't wait until the end
4. **YAML is tricky:** Add robust error handling
5. **Models are heavy:** Don't include in repo or tests
6. **Follow the architecture:** It's well-designed, stick to it

---

## 📞 Questions?

If anything is unclear:
1. Read the architecture doc (lines 666-823)
2. Check existing Mock implementation for patterns
3. Look at test_collector.py for testing examples
4. Run `git log --oneline` to see commit history

---

**Last Updated:** 2026-02-10
**Next Task:** 2.5.2 - Prompt Template System
**Estimated Time:** 2-3 hours for all remaining tasks
**Good luck! 🎯**
