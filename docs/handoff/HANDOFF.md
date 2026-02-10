# LLM Integration Handoff Document

**Date:** 2026-02-10
**Current Status:** Tasks 2.5.1-2.5.3 Complete, Tasks 2.5.4-2.5.7 Pending
**Context Budget Used:** 55.7k / 200k (28%)
**Last Updated:** 2026-02-10 (Session 2)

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

### Task 2.5.2: Prompt Template System ✓

**Status:** COMPLETE (Commit: 18fde40)

**What was done:**
- Created template directory: `core-service/src/generator/templates/`
- Created `system_prompt.txt` with:
  - Role definition (cybersecurity expert)
  - Task description (MITRE ATT&CK scenario generation)
  - Format requirements (YAML only output)
  - Kill chain order specification
- Created `few_shot_examples.yaml` with 3 examples:
  - Example 1: Corporate Ransomware Campaign (7 steps)
  - Example 2: Sensitive Data Theft Operation (7 steps)
  - Example 3: Network Compromise and Lateral Spread (6 steps)
- Implemented `_load_templates()` method with:
  - YAML parsing using `yaml.safe_load()`
  - UTF-8 encoding support
  - Error handling for missing files, invalid YAML
  - Support for custom template directories
- Updated `__init__()` to load templates when model_path is provided
- Created `test_generator_templates.py` with 8 tests

**What worked:**
- Template-based prompt system allows easy iteration
- YAML format for examples is clean and maintainable
- Custom directory support enables testing without touching production templates
- UTF-8 encoding handles Korean comments in code

**What didn't work:**
- N/A - Implementation went smoothly

**Files created:**
- `core-service/src/generator/templates/system_prompt.txt`
- `core-service/src/generator/templates/few_shot_examples.yaml`
- `core-service/tests/unit/test_generator_templates.py`

**Files modified:**
- `core-service/src/generator/scenario_generator.py` (+59 lines)

**Tests:** 8 new tests, all passing (33 total)

---

### Task 2.5.3: LLM Loader Implementation ✓

**Status:** COMPLETE (Commit: 9a417dd)

**What was done:**
- Implemented `_load_local_llm()` method with:
  - `AutoTokenizer.from_pretrained()` for tokenizer loading
  - `AutoModelForCausalLM.from_pretrained()` for model loading
  - Automatic pad_token configuration (uses eos_token if missing)
  - Optimization settings: device_map="auto", torch.float16, low_cpu_mem_usage=True
  - Security: trust_remote_code=False (prevents arbitrary code execution)
- Error handling for:
  - ImportError (transformers not installed)
  - OSError (model file not found)
  - Generic exceptions (CUDA OOM, etc.)
- Created `test_generator_llm_loader.py` with 9 tests using mocks
- Updated `test_generator_templates.py` to expect GenerationError instead of NotImplementedError

**What worked:**
- Mock-based testing allows full coverage without downloading models
- transformers library handles both local paths and HuggingFace model IDs
- device_map="auto" automatically selects best device (GPU/CPU)
- torch.float16 reduces memory usage significantly
- Comprehensive error messages help debug issues

**What didn't work:**
- Initial test failure: Had to patch `transformers.AutoTokenizer` instead of `src.generator.scenario_generator.AutoTokenizer`
  - **Solution:** Import happens inside function, so patch the original module
- Test expected NotImplementedError but got GenerationError after implementation
  - **Solution:** Updated test to expect GenerationError with "not found" message

**Files created:**
- `core-service/tests/unit/test_generator_llm_loader.py`

**Files modified:**
- `core-service/src/generator/scenario_generator.py` (+54 lines)
- `core-service/tests/unit/test_generator_templates.py` (updated 1 test)

**Tests:** 9 new tests, all passing (42 total)

**Key learnings:**
- When mocking functions imported inside other functions, patch at the source module level
- Real model loading will be SLOW (minutes) and HEAVY (2-10+ GB)
- Always use mock mode for unit tests
- trust_remote_code=False is critical for security

---

## 🔄 What Needs To Be Done

### Task 2.5.4: Prompt Builder Implementation (NEXT)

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

### Task 2.5.4: Prompt Builder Implementation ⏳ (NEXT)

**Goal:** Implement `_build_prompt()` to construct prompts from templates and TTPs.

**Status:** NOT STARTED

**Why this task:**
This method combines the system prompt, few-shot examples, and user input (objective + TTPs) into a complete LLM prompt. It's the bridge between our templates and the LLM.

**Implementation Steps:**

1. **Implement `_build_prompt()` in scenario_generator.py:**
   Add this method after `_load_templates()` (around line 150)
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

**Current Status:** 191 lines

**Implemented Methods:**
```python
__init__(model_path, use_mock)           # ✓ Complete (loads LLM + templates)
_load_local_llm(model_path)             # ✓ Complete (lines 34-89)
_load_templates(template_dir)           # ✓ Complete (lines 91-149)
generate_scenario(objective, ttps, num_steps)  # ⚠️ Mock only (lines 151-186)
_generate_mock_scenario(...)            # ✓ Complete (lines 188-215)
validate_scenario(scenario)             # ✓ Complete (lines 217-244)
```

**Missing Methods (Need Implementation):**
```python
_build_prompt(objective, ttps, num_steps)  # ❌ Not implemented (Task 2.5.4)
_generate_with_llm(prompt)              # ❌ Not implemented (Task 2.5.5)
_parse_llm_response(response)           # ❌ Not implemented (Task 2.5.6)
```

**Current Flow:**
1. `__init__()` → loads LLM and templates (if not mock mode)
2. `generate_scenario()` → currently only calls `_generate_mock_scenario()`
3. Need to add: prompt building → LLM generation → YAML parsing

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

- [x] Task 2.5.2: Prompt template system ✓
  - [x] Create templates directory
  - [x] Write system_prompt.txt
  - [x] Write few_shot_examples.yaml
  - [x] Implement _load_templates()
  - [x] Add tests (8 tests)

- [x] Task 2.5.3: LLM loader ✓
  - [x] Implement _load_local_llm()
  - [x] Add error handling
  - [x] Add tests (9 tests, mock only)

- [ ] Task 2.5.4: Prompt builder ⏳ NEXT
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

1. **Load this file:** You're reading it! This contains everything you need.

2. **Check current state:**
   ```bash
   cd /data/cddpt/lab_project
   python -m pytest core-service/tests/unit/ -v
   # Should see 42 tests passing (15 collector + 5 deps + 5 generator + 8 templates + 9 loader)
   ```

3. **Review what's been done:**
   ```bash
   git log --oneline -5
   # Should see:
   # 9a417dd feat(generator): implement LLM loader with transformers
   # 18fde40 feat(generator): implement prompt template system
   # 749159e docs: add LLM integration handoff document
   ```

4. **Start with Task 2.5.4 (Prompt Builder):**
   - Open `core-service/src/generator/scenario_generator.py`
   - Add `_build_prompt()` method after `_load_templates()` (around line 150)
   - Follow the implementation steps in Task 2.5.4 section above
   - Create tests in `test_generator_prompt_builder.py`

5. **Use TDD:** Write tests first, watch them fail, then implement.

6. **Commit after each task:** Keep git history clean with descriptive messages.

7. **Reference architecture doc:** Lines 666-823 have full spec.

8. **If stuck:** Check existing code patterns in `_load_templates()` and `_load_local_llm()` for style guidance.

---

## 💡 Tips for Success

1. **Keep mock mode working:** Don't break existing tests
2. **LLM calls are optional:** Code should work with `use_mock=True`
3. **Test incrementally:** Don't wait until the end
4. **YAML is tricky:** Add robust error handling
5. **Models are heavy:** Don't include in repo or tests
6. **Follow the architecture:** It's well-designed, stick to it

---

## 🔬 Lessons Learned (Session 2)

### What Worked Well ✅

1. **Template System Design**
   - Separating system prompt and few-shot examples into different files is clean
   - YAML format for examples is easy to read and maintain
   - Custom directory support makes testing easy

2. **Testing Strategy**
   - Mock-based testing allows 100% coverage without real models
   - Testing error paths (ImportError, OSError) caught edge cases
   - Patching at module level (`transformers.AutoTokenizer`) instead of function level works perfectly

3. **Code Organization**
   - Keeping all LLM logic in ScenarioGenerator is clean
   - Error handling with GenerationError provides clear error messages
   - Logging at INFO level helps track what's happening

4. **Documentation**
   - Three example scenarios cover different attack types well
   - System prompt clearly defines expectations and format
   - Comments in code explain non-obvious decisions (e.g., pad_token handling)

### What Didn't Work (And How We Fixed It) ⚠️

1. **Problem: Mock Patching Failed**
   - **Issue:** Initial tests tried to patch `src.generator.scenario_generator.AutoTokenizer`
   - **Root Cause:** Import happens inside function, not at module level
   - **Solution:** Patch `transformers.AutoTokenizer` directly
   - **Lesson:** Always patch at the source module when dealing with dynamic imports

2. **Problem: Test Expected Wrong Exception**
   - **Issue:** `test_templates_loaded_on_init_with_model` expected NotImplementedError but got GenerationError
   - **Root Cause:** We implemented `_load_local_llm()`, changing behavior
   - **Solution:** Updated test to expect GenerationError with "not found" message
   - **Lesson:** Update tests when implementation changes behavior

3. **Problem: Understanding Template Loading Flow**
   - **Issue:** Initially unclear when templates should be loaded
   - **Solution:** Load templates in `__init__()` only when `not use_mock and model_path`
   - **Lesson:** Templates are only needed for real LLM, not mock mode

### What to Watch Out For ⚡

1. **Real Model Loading**
   - Will be VERY slow (2-10 minutes first time)
   - Requires 2-10+ GB disk space
   - May need GPU for reasonable performance
   - Use TinyLlama-1.1B for testing (smallest viable option)

2. **YAML Parsing**
   - LLMs don't always output perfect YAML
   - May include markdown code blocks (```yaml)
   - May add extra text before/after YAML
   - Need robust extraction and error handling

3. **Prompt Engineering**
   - Quality of generated scenarios depends heavily on prompt quality
   - May need iteration to get good results
   - Few-shot examples are critical for teaching format

4. **Device Compatibility**
   - device_map="auto" works but may fail on some systems
   - torch.float16 may not work on CPU (need fallback to float32)
   - Some models require specific transformers versions

---

## 📞 Questions?

If anything is unclear:
1. Read the architecture doc (lines 666-823)
2. Check existing Mock implementation for patterns
3. Look at test_collector.py for testing examples
4. Run `git log --oneline` to see commit history

---

## 📊 Progress Summary

**Completed:** 3/6 tasks (50%)
- ✅ Task 2.5.1: LLM Dependencies (Commit: 592deca)
- ✅ Task 2.5.2: Prompt Template System (Commit: 18fde40)
- ✅ Task 2.5.3: LLM Loader (Commit: 9a417dd)

**Remaining:** 3/6 tasks (50%)
- ⏳ Task 2.5.4: Prompt Builder (~30 min)
- ⏳ Task 2.5.5: LLM Generator (~45 min)
- ⏳ Task 2.5.6: YAML Parser (~30 min)
- ⏳ Task 2.5.7: Integration Testing (~30 min, optional)

**Total Time Estimate:** 2-3 hours for remaining tasks

**Test Coverage:**
- Current: 42/42 tests passing
- After Task 2.5.4: ~48 tests (add ~6 for prompt builder)
- After Task 2.5.5: ~54 tests (add ~6 for LLM generator)
- After Task 2.5.6: ~60 tests (add ~6 for YAML parser)

---

## 🎯 Critical Success Factors

1. **Keep mock mode working** - Don't break existing tests
2. **Test with mocks only** - Real LLM is too slow for unit tests
3. **Follow existing patterns** - Look at `_load_templates()` for style
4. **Commit after each task** - Keep git history clean
5. **TDD approach** - Write tests first, then implementation

---

**Last Updated:** 2026-02-10 (Session 2)
**Next Task:** 2.5.4 - Prompt Builder Implementation
**Estimated Time:** 2-3 hours for all remaining tasks
**Good luck! 🎯**
