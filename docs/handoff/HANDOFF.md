# LLM Integration Handoff Document

**Date:** 2026-02-10
**Current Status:** Tasks 2.5.1-2.5.5 Complete, Tasks 2.5.6-2.5.7 Pending
**Context Budget Used:** 141k / 200k (70%)
**Last Updated:** 2026-02-10 (Session 3)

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

**What worked:**
- Updated torch from 2.1.2 → 2.10.0 (compatibility fix)
- Used CPU-only torch version to keep dependencies lightweight
- Dependencies verified with import tests

**What didn't work:**
- `sentencepiece==0.2.0` failed to build (C++ compilation issue)
- Decision: Excluded sentencepiece as it's optional for most models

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
- Created `test_generator_templates.py` with 8 tests

**What worked:**
- Template-based prompt system allows easy iteration
- YAML format for examples is clean and maintainable
- Custom directory support enables testing without touching production templates
- UTF-8 encoding handles Korean comments in code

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

**What worked:**
- Mock-based testing allows full coverage without downloading models
- transformers library handles both local paths and HuggingFace model IDs
- device_map="auto" automatically selects best device (GPU/CPU)
- torch.float16 reduces memory usage significantly

**What didn't work (and how we fixed it):**
- Initial test failure: Had to patch `transformers.AutoTokenizer` instead of `src.generator.scenario_generator.AutoTokenizer`
  - **Solution:** Import happens inside function, so patch the original module

---

### Task 2.5.4: Prompt Builder Implementation ✓

**Status:** COMPLETE (Commit: dc70664)

**What was done:**
- Implemented `_build_prompt()` method (52 lines) with:
  - Combines system_prompt + few_shot_examples + objective + TTPs
  - Formats TTP list with technique ID, name, and tactics
  - Limits TTP list to top 20 to prevent prompt overflow
  - Includes clear YAML format instructions for LLM output
  - Proper error handling when templates not loaded
- Created `test_generator_prompt_builder.py` with 7 tests:
  - Basic prompt generation
  - TTP 20-item limit enforcement
  - Empty TTP list handling
  - Template validation and error handling
  - Multi-tactic TTP formatting
  - Prompt structure verification

**What worked:**
- Clean separation of prompt construction logic
- TTP limiting prevents token overflow
- Clear, testable prompt structure
- All tests passing with comprehensive coverage

**What didn't work:**
- N/A - Implementation went smoothly

**Files created:**
- `core-service/tests/unit/test_generator_prompt_builder.py` (161 lines)

**Files modified:**
- `core-service/src/generator/scenario_generator.py` (+52 lines, now 296 lines)

**Tests:** 49 total (42 existing + 7 new)

---

### Task 2.5.5: LLM Generator Implementation ✓

**Status:** COMPLETE (Commit: NOT YET COMMITTED - needs commit after this update)

**What was done:**
- Implemented `_generate_with_llm()` method (51 lines) with:
  - Input tokenization with `tokenizer(prompt, return_tensors="pt")`
  - Device placement with `.to(model.device)` for GPU/CPU compatibility
  - Text generation with `model.generate()` using:
    - max_new_tokens=1024 (sufficient for scenarios)
    - temperature=0.7 (balanced creativity)
    - top_p=0.9 (nucleus sampling)
    - do_sample=True (enable sampling)
    - pad_token_id fallback (uses eos_token_id if pad_token_id is None)
  - Response decoding with `tokenizer.decode()`
  - Prompt removal (extracts only generated content)
  - Comprehensive error handling and logging
- Implemented `_parse_llm_response()` stub:
  - Raises NotImplementedError with clear message
  - Ready for Task 2.5.6 implementation
- Updated `generate_scenario()` to use real LLM:
  - Flow: _build_prompt() → _generate_with_llm() → _parse_llm_response()
  - Scenario validation after generation
  - Maintains backward compatibility with mock mode
- Created `test_generator_llm_generator.py` with 7 tests:
  - LLM text generation success
  - LLM not loaded error handling
  - Generation parameter verification
  - pad_token/eos_token handling
  - Generation error handling
  - Device placement verification
  - Full LLM flow integration test

**What worked:**
- Mock-based testing with proper BatchEncoding simulation
- Device-agnostic implementation (works on CPU/GPU)
- Clean separation between generation and parsing
- All existing tests still passing
- Comprehensive error messages for debugging

**What didn't work (and how we fixed it):**
- **Problem:** Mock tokenizer returned plain dict, but real tokenizer returns BatchEncoding with `.to()` method
  - **Symptom:** `AttributeError: 'dict' object has no attribute 'to'`
  - **Solution:** Updated mocks to return Mock objects with `.to()` method that returns dict
  - **Learning:** When mocking transformers, simulate the BatchEncoding interface properly

- **Problem:** Tensor comparison in test assertions caused RuntimeError
  - **Symptom:** `RuntimeError: Boolean value of Tensor with more than one value is ambiguous`
  - **Solution:** Used `call_args` inspection instead of `assert_called_once_with` for tensor arguments
  - **Learning:** PyTorch tensors can't be directly compared in Mock assertions

**Files created:**
- `core-service/tests/unit/test_generator_llm_generator.py` (193 lines)

**Files modified:**
- `core-service/src/generator/scenario_generator.py` (+78 lines, now 374 lines)

**Tests:** 56 total (49 existing + 7 new), all passing in 2.31 seconds

**Code Structure:**
```python
# scenario_generator.py (374 lines)
class ScenarioGenerator:
    __init__()                          # Lines 18-32 ✓
    _load_local_llm()                   # Lines 34-89 ✓
    _load_templates()                   # Lines 91-149 ✓
    _build_prompt()                     # Lines 151-201 ✓ (NEW in 2.5.4)
    _generate_with_llm()                # Lines 203-253 ✓ (NEW in 2.5.5)
    _parse_llm_response()               # Lines 255-271 🚧 (STUB - Task 2.5.6)
    generate_scenario()                 # Lines 273-314 ✓ (UPDATED in 2.5.5)
    _generate_mock_scenario()           # Lines 316-343 ✓
    validate_scenario()                 # Lines 345-372 ✓
```

---

## 🔄 What Needs To Be Done

### Task 2.5.6: YAML Parser Implementation (NEXT) 🎯

**Goal:** Implement `_parse_llm_response()` to parse LLM YAML output into Scenario objects.

**Status:** NOT STARTED - Stub exists at lines 255-271

**Why this task:**
LLMs generate YAML text, but we need to convert it into structured Scenario objects. LLM output can be messy (markdown blocks, extra text), so we need robust parsing.

---

#### Implementation Guide for Task 2.5.6

**Step 1: Implement `_parse_llm_response()` method**

Location: `core-service/src/generator/scenario_generator.py` lines 255-271 (replace stub)

```python
def _parse_llm_response(self, response: str) -> Scenario:
    """
    LLM 응답을 파싱하여 Scenario 객체 생성

    Args:
        response: LLM이 생성한 YAML 텍스트

    Returns:
        파싱된 Scenario 객체

    Raises:
        GenerationError: 파싱 실패 시
    """
    try:
        import yaml

        logger.debug(f"Parsing response: {response[:100]}...")

        # YAML 추출 (마크다운 코드 블록 제거)
        yaml_content = response

        # ```yaml ... ``` 블록이 있으면 추출
        if '```yaml' in response:
            yaml_start = response.find('```yaml') + 7
            yaml_end = response.find('```', yaml_start)
            if yaml_end != -1:
                yaml_content = response[yaml_start:yaml_end].strip()
                logger.debug("Extracted YAML from markdown block")

        # ``` ... ``` 블록이 있으면 추출 (언어 지정 없는 경우)
        elif '```' in response:
            yaml_start = response.find('```') + 3
            yaml_end = response.find('```', yaml_start)
            if yaml_end != -1:
                yaml_content = response[yaml_start:yaml_end].strip()
                logger.debug("Extracted YAML from generic code block")

        # YAML 파싱
        data = yaml.safe_load(yaml_content)

        if not isinstance(data, dict):
            raise GenerationError(f"Invalid YAML structure: expected dict, got {type(data)}")

        # Steps 추출 및 검증
        steps_data = data.get('steps', [])
        if not steps_data:
            raise GenerationError("No steps found in generated scenario")

        steps = []
        for idx, step_dict in enumerate(steps_data):
            if not isinstance(step_dict, dict):
                logger.warning(f"Step {idx} is not a dict, skipping: {step_dict}")
                continue

            step = AttackStep(
                stage=step_dict.get('stage', 'execution'),
                ttp_id=step_dict.get('ttp', 'T0000'),
                description=step_dict.get('description', 'No description')
            )
            steps.append(step)

        if not steps:
            raise GenerationError("No valid steps found in generated scenario")

        # Scenario 객체 생성
        scenario = Scenario(
            name=data.get('name', 'Generated Scenario'),
            description=data.get('description', 'LLM-generated attack scenario'),
            objective=data.get('objective', ''),
            steps=steps
        )

        logger.info(f"Parsed scenario: '{scenario.name}' with {len(steps)} steps")
        return scenario

    except yaml.YAMLError as e:
        logger.error(f"YAML parsing failed: {e}")
        logger.debug(f"Failed YAML content: {response[:500]}")
        raise GenerationError(f"Invalid YAML: {e}")
    except Exception as e:
        logger.error(f"Response parsing failed: {e}")
        logger.debug(f"Failed response: {response[:500]}")
        raise GenerationError(f"Parsing failed: {e}")
```

**Key Features:**
- Extracts YAML from markdown blocks (```yaml or ```)
- Falls back to raw text if no code blocks
- Validates YAML structure (must be dict)
- Provides defaults for missing fields
- Skips invalid steps instead of failing
- Rich logging for debugging
- Clear error messages

---

**Step 2: Create test file**

Create: `core-service/tests/unit/test_generator_yaml_parser.py`

```python
"""
YAML Parser Tests - _parse_llm_response() 메서드 테스트
"""

import pytest
from src.generator.scenario_generator import ScenarioGenerator
from shared.models import Scenario, AttackStep
from shared.exceptions import GenerationError


class TestYAMLParser:
    """YAML 파싱 테스트"""

    def test_parse_valid_yaml(self):
        """유효한 YAML 파싱 테스트"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: Test Scenario
description: A test scenario
objective: Test objective
steps:
  - stage: initial-access
    ttp: T1566.001
    description: Phishing email
  - stage: execution
    ttp: T1059.001
    description: PowerShell execution
"""

        scenario = generator._parse_llm_response(response)

        assert scenario.name == "Test Scenario"
        assert scenario.description == "A test scenario"
        assert scenario.objective == "Test objective"
        assert len(scenario.steps) == 2
        assert scenario.steps[0].stage == "initial-access"
        assert scenario.steps[0].ttp_id == "T1566.001"
        assert scenario.steps[1].stage == "execution"

    def test_parse_yaml_with_markdown_block(self):
        """마크다운 코드 블록 내 YAML 파싱"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
Here is the scenario:

```yaml
name: Markdown Scenario
description: Test
objective: Test
steps:
  - stage: execution
    ttp: T1059
    description: Command execution
```

Hope this helps!
"""

        scenario = generator._parse_llm_response(response)

        assert scenario.name == "Markdown Scenario"
        assert len(scenario.steps) == 1

    def test_parse_yaml_with_generic_code_block(self):
        """언어 지정 없는 코드 블록 파싱"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
```
name: Generic Block
description: Test
objective: Test
steps:
  - stage: execution
    ttp: T1059
    description: Test
```
"""

        scenario = generator._parse_llm_response(response)

        assert scenario.name == "Generic Block"

    def test_parse_yaml_with_missing_fields(self):
        """필드가 누락된 YAML (기본값 사용)"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
steps:
  - stage: execution
    ttp: T1059
    description: Test step
"""

        scenario = generator._parse_llm_response(response)

        # 기본값 확인
        assert scenario.name == "Generated Scenario"
        assert scenario.description == "LLM-generated attack scenario"
        assert scenario.objective == ""
        assert len(scenario.steps) == 1

    def test_parse_yaml_with_invalid_step(self):
        """잘못된 step이 있어도 유효한 step만 파싱"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
steps:
  - stage: execution
    ttp: T1059
    description: Valid step
  - invalid_step_format
  - stage: persistence
    ttp: T1053
    description: Another valid step
"""

        scenario = generator._parse_llm_response(response)

        # 유효한 step만 파싱됨
        assert len(scenario.steps) == 2
        assert scenario.steps[0].ttp_id == "T1059"
        assert scenario.steps[1].ttp_id == "T1053"

    def test_parse_invalid_yaml_raises_error(self):
        """잘못된 YAML은 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: Test
steps:
  - stage: test
    ttp: T1059
    description: "unclosed quote
"""

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "Invalid YAML" in str(exc_info.value)

    def test_parse_non_dict_yaml_raises_error(self):
        """Dict가 아닌 YAML은 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = "- item1\n- item2\n- item3"  # List, not dict

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "Invalid YAML structure" in str(exc_info.value)

    def test_parse_yaml_with_no_steps_raises_error(self):
        """Steps가 없으면 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: No Steps Scenario
description: Test
objective: Test
"""

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "No steps found" in str(exc_info.value)

    def test_parse_yaml_with_empty_steps_raises_error(self):
        """빈 steps 배열은 에러 발생"""
        generator = ScenarioGenerator(use_mock=True)

        response = """
name: Empty Steps
description: Test
objective: Test
steps: []
"""

        with pytest.raises(GenerationError) as exc_info:
            generator._parse_llm_response(response)

        assert "No steps found" in str(exc_info.value)
```

**Test Coverage:**
- Valid YAML parsing (basic case)
- YAML in markdown blocks (```yaml)
- YAML in generic code blocks (```)
- Missing fields with defaults
- Invalid steps (partial parsing)
- Invalid YAML syntax (error)
- Non-dict YAML (error)
- No steps (error)
- Empty steps (error)

**Expected:** 9 new tests, 56 → 65 total tests

---

**Step 3: Run tests**

```bash
# Test new parser
python -m pytest core-service/tests/unit/test_generator_yaml_parser.py -v

# Test all
python -m pytest core-service/tests/unit/ -v

# Should see 65 tests passing
```

---

**Step 4: Test end-to-end flow**

After implementing _parse_llm_response(), the full generate_scenario() flow should work (but will still raise NotImplementedError because we don't have a real LLM loaded in tests).

Update the test in `test_generator_llm_generator.py`:

```python
def test_generate_scenario_with_real_llm_flow(self):
    """generate_scenario가 실제 LLM 플로우를 사용하는지 테스트"""
    from shared.models import TTP

    generator = ScenarioGenerator(use_mock=False)

    # Mock 설정
    generator.llm = self.mock_llm
    generator.templates = {
        'system_prompt': 'System prompt',
        'few_shot_examples': 'Examples'
    }

    # TTPs 준비
    ttps = [
        TTP(
            technique_id="T1059",
            name="Command Execution",
            description="Execute commands",
            tactics=["execution"],
            platforms=["windows"],
            data_sources=["process"]
        )
    ]

    # Mock LLM 생성 - 유효한 YAML 반환
    mock_inputs = Mock()
    mock_inputs_on_device = {'input_ids': torch.tensor([[1, 2, 3]])}
    mock_inputs.to.return_value = mock_inputs_on_device

    self.mock_tokenizer.return_value = mock_inputs
    self.mock_tokenizer.pad_token_id = 0
    self.mock_model.generate.return_value = torch.tensor([[1, 2, 3, 4, 5]])

    # LLM이 유효한 YAML을 반환한다고 가정
    yaml_response = """
name: Mock Generated Scenario
description: A test scenario
objective: test attack
steps:
  - stage: execution
    ttp: T1059
    description: Execute malicious code
"""
    self.mock_tokenizer.decode.return_value = "System promptExamples\n\n" + yaml_response

    # 실행 - 이제 성공해야 함
    scenario = generator.generate_scenario("test attack", ttps, num_steps=3)

    # 검증
    assert scenario.name == "Mock Generated Scenario"
    assert len(scenario.steps) == 1
    assert scenario.steps[0].ttp_id == "T1059"
    self.mock_model.generate.assert_called_once()
```

This test should now PASS instead of raising NotImplementedError.

---

**Common Issues & Solutions for Task 2.5.6:**

1. **Problem:** LLM adds extra text before/after YAML
   - **Solution:** Extract YAML from code blocks first, fallback to raw text
   - **Test:** `test_parse_yaml_with_markdown_block`

2. **Problem:** YAML syntax errors from LLM
   - **Solution:** Catch yaml.YAMLError, provide clear error message
   - **Test:** `test_parse_invalid_yaml_raises_error`

3. **Problem:** Missing fields in YAML
   - **Solution:** Use `.get()` with defaults
   - **Test:** `test_parse_yaml_with_missing_fields`

4. **Problem:** Some steps are invalid
   - **Solution:** Skip invalid steps, continue parsing
   - **Test:** `test_parse_yaml_with_invalid_step`

5. **Problem:** No steps in scenario
   - **Solution:** Raise GenerationError (can't create empty scenario)
   - **Test:** `test_parse_yaml_with_no_steps_raises_error`

---

### Task 2.5.7: Integration Testing (OPTIONAL)

**Goal:** End-to-end test with a real (small) LLM model.

**Status:** NOT STARTED

**Why optional:**
- Requires downloading 2+ GB model
- Takes minutes to run (too slow for CI)
- Unit tests with mocks provide good coverage
- Real testing can be done manually

---

#### Implementation Guide for Task 2.5.7 (OPTIONAL)

**Step 1: Create integration test script**

Create: `core-service/tests/integration/test_llm_real_model.py`

```python
"""
Real LLM Integration Test - MANUAL ONLY

This test downloads and uses a real LLM model.
DO NOT run in CI or automated tests.

Usage:
    python -m pytest core-service/tests/integration/test_llm_real_model.py -v -s
"""

import pytest
from pathlib import Path
from src.generator.scenario_generator import ScenarioGenerator
from shared.models import TTP

# Skip by default
pytestmark = pytest.mark.skipif(
    True,  # Change to False to enable
    reason="Integration test requires real model download (2+ GB, slow)"
)


class TestRealLLM:
    """Real LLM integration tests"""

    def test_real_llm_generation(self):
        """Test with TinyLlama-1.1B (smallest viable model)"""

        # Model will be downloaded to ~/.cache/huggingface/
        model_name = "TinyLlama/TinyLlama-1.1B-Chat-v1.0"

        print(f"\nDownloading/loading model: {model_name}")
        print("This may take 2-10 minutes on first run...")

        generator = ScenarioGenerator(
            model_path=model_name,
            use_mock=False
        )

        # Simple test scenario
        ttps = [
            TTP(
                technique_id="T1566.001",
                name="Spearphishing Attachment",
                description="Send phishing email with malicious attachment",
                tactics=["initial-access"],
                platforms=["windows", "linux"],
                data_sources=["email"]
            ),
            TTP(
                technique_id="T1059.001",
                name="PowerShell",
                description="Execute PowerShell commands",
                tactics=["execution"],
                platforms=["windows"],
                data_sources=["process"]
            ),
            TTP(
                technique_id="T1053",
                name="Scheduled Task/Job",
                description="Create scheduled task for persistence",
                tactics=["persistence", "execution"],
                platforms=["windows"],
                data_sources=["process", "file"]
            )
        ]

        print("\nGenerating scenario...")
        scenario = generator.generate_scenario(
            objective="ransomware attack",
            ttps=ttps,
            num_steps=3
        )

        print(f"\nGenerated scenario:")
        print(f"  Name: {scenario.name}")
        print(f"  Description: {scenario.description}")
        print(f"  Steps: {len(scenario.steps)}")
        for i, step in enumerate(scenario.steps):
            print(f"    {i+1}. [{step.stage}] {step.ttp_id}: {step.description[:50]}...")

        # Basic validation
        assert scenario is not None
        assert len(scenario.steps) > 0
        assert scenario.name
        assert scenario.objective

        print("\n✅ Real LLM test passed!")
```

---

**Step 2: Create integration test README**

Create: `core-service/tests/integration/README.md`

```markdown
# Integration Tests

## Real LLM Tests

These tests use real LLM models and are **NOT** run automatically.

### Requirements

- 5+ GB free disk space
- 4+ GB RAM
- 10+ minutes for first run (model download)
- Internet connection (first run only)

### Running Tests

1. **Enable the test:**
   Edit `test_llm_real_model.py`, change:
   ```python
   pytestmark = pytest.mark.skipif(
       False,  # Changed from True
       reason="..."
   )
   ```

2. **Run:**
   ```bash
   python -m pytest core-service/tests/integration/test_llm_real_model.py -v -s
   ```

3. **First run:** Model downloads to `~/.cache/huggingface/`
4. **Subsequent runs:** Uses cached model (much faster)

### Expected Output

```
Downloading/loading model: TinyLlama/TinyLlama-1.1B-Chat-v1.0
This may take 2-10 minutes on first run...

Generating scenario...

Generated scenario:
  Name: Corporate Network Ransomware Attack
  Description: Multi-stage attack targeting corporate network
  Steps: 3
    1. [initial-access] T1566.001: Phishing email with malicious attachment...
    2. [execution] T1059.001: Execute PowerShell to download ransomware...
    3. [persistence] T1053: Create scheduled task for ransomware execution...

✅ Real LLM test passed!
```

### Troubleshooting

**Out of memory:**
- Use smaller model
- Close other applications
- Reduce max_new_tokens in _generate_with_llm()

**Slow generation:**
- Normal on CPU (10-60 seconds)
- Use GPU for faster generation
- Reduce temperature for faster sampling

**Poor quality output:**
- Improve prompt templates
- Add more few-shot examples
- Try different model (Mistral, Llama)

**YAML parsing errors:**
- Check logs for raw LLM output
- Improve system prompt instructions
- Add more format examples
```

---

**Step 3: Manual testing checklist**

```bash
# After Task 2.5.6 is complete:

# 1. All unit tests pass
python -m pytest core-service/tests/unit/ -v
# Expected: 65 tests passing

# 2. (Optional) Real model test
# Edit test_llm_real_model.py to enable
python -m pytest core-service/tests/integration/test_llm_real_model.py -v -s

# 3. Code coverage check
python -m pytest core-service/tests/unit/ --cov=core-service/src/generator --cov-report=term

# Expected: 90%+ coverage on scenario_generator.py
```

---

## 📚 Key Files & References

### Current Implementation
- **Generator:** `core-service/src/generator/scenario_generator.py` (374 lines)
- **Tests:**
  - `test_generator.py` (5 tests)
  - `test_generator_templates.py` (8 tests)
  - `test_generator_llm_loader.py` (9 tests)
  - `test_generator_prompt_builder.py` (7 tests)
  - `test_generator_llm_generator.py` (7 tests)
  - **TODO:** `test_generator_yaml_parser.py` (9 tests - Task 2.5.6)
- **Models:** `shared/models.py` (Scenario, AttackStep defined)
- **Templates:**
  - `core-service/src/generator/templates/system_prompt.txt`
  - `core-service/src/generator/templates/few_shot_examples.yaml`

### Architecture Reference
- **Design Doc:** `docs/plans/2026-02-06-attack-simulator-architecture-design.md`
  - Lines 666-823: Complete ScenarioGenerator specification
  - Lines 779-798: YAML parsing specification
  - Lines 812-822: Kill chain order and validation logic

### Dependencies
- **Requirements:** `core-service/requirements.txt`
- **Installed:** transformers 4.47.1, torch 2.10.0+cpu, accelerate 1.2.1

---

## 🔍 Current Code Structure

### ScenarioGenerator Class (scenario_generator.py) - 374 lines

```python
class ScenarioGenerator:
    __init__(model_path, use_mock)                      # Lines 18-32   ✓
    _load_local_llm(model_path)                         # Lines 34-89   ✓
    _load_templates(template_dir)                       # Lines 91-149  ✓
    _build_prompt(objective, ttps, num_steps)           # Lines 151-201 ✓
    _generate_with_llm(prompt)                          # Lines 203-253 ✓
    _parse_llm_response(response)                       # Lines 255-271 🚧 STUB
    generate_scenario(objective, ttps, num_steps)       # Lines 273-314 ✓
    _generate_mock_scenario(objective, ttps, num_steps) # Lines 316-343 ✓
    validate_scenario(scenario)                         # Lines 345-372 ✓
```

**Status:**
- ✅ Mock mode: Fully working
- ✅ LLM loading: Fully working
- ✅ Template system: Fully working
- ✅ Prompt building: Fully working
- ✅ LLM generation: Fully working
- 🚧 YAML parsing: Stub only (Task 2.5.6)
- ⏸️ Integration test: Optional (Task 2.5.7)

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
- **Status:** ✅ SOLVED - All tests use mocks

### Issue 3: YAML Reliability
- **Problem:** LLMs don't always output perfect YAML
- **Impact:** Parsing failures
- **Solution:** Robust parsing with fallbacks, extract YAML from markdown
- **Status:** 🚧 Task 2.5.6 will implement this

### Issue 4: Template Quality
- **Problem:** Poor prompts = poor scenarios
- **Impact:** Generated scenarios may be unrealistic
- **Solution:** Iterate on templates, add more few-shot examples
- **Status:** ✅ Good starting templates created

### Issue 5: Mock Tokenizer Testing (SOLVED)
- **Problem:** transformers tokenizer returns BatchEncoding with .to() method, not plain dict
- **Impact:** Tests failed with AttributeError
- **Solution:** Mock objects must simulate BatchEncoding interface with .to() method
- **Status:** ✅ SOLVED in Task 2.5.5

### Issue 6: Tensor Comparison in Tests (SOLVED)
- **Problem:** PyTorch tensors can't be directly compared in mock assertions
- **Impact:** RuntimeError: "Boolean value of Tensor with more than one value is ambiguous"
- **Solution:** Use call_args inspection instead of assert_called_once_with for tensor arguments
- **Status:** ✅ SOLVED in Task 2.5.5

---

## 🧪 Testing Strategy

### Unit Tests (Fast)
- Use `use_mock=True` for all tests
- Test individual methods in isolation
- Mock LLM calls, test logic only
- Target: All tests run in <3 seconds
- **Current:** 56 tests in 2.31 seconds ✅

### Integration Tests (Slow)
- Optional real model tests
- Run manually or in CI with long timeout
- Test with small model (TinyLlama)
- Document in README how to run
- **Status:** Not yet implemented (Task 2.5.7)

### Test Coverage Goals
- Unit: 90%+ of logic paths
- Integration: 1-2 end-to-end scenarios
- **Current:** 56/56 tests passing (100%)

---

## 📋 TODO Checklist

- [x] Task 2.5.1: LLM Dependencies ✓ (Commit: 592deca)
- [x] Task 2.5.2: Prompt template system ✓ (Commit: 18fde40)
- [x] Task 2.5.3: LLM loader ✓ (Commit: 9a417dd)
- [x] Task 2.5.4: Prompt builder ✓ (Commit: dc70664)
- [x] Task 2.5.5: LLM generator ✓ (NOT YET COMMITTED)
- [ ] Task 2.5.6: YAML parser 🎯 NEXT
  - [ ] Implement _parse_llm_response()
  - [ ] Add YAML extraction from markdown
  - [ ] Add error handling
  - [ ] Add tests (9 tests)
  - [ ] Update integration test in test_generator_llm_generator.py
  - **Estimated time:** 45 minutes
- [ ] Task 2.5.7: Integration test ⏸️ OPTIONAL
  - [ ] Create test_llm_real_model.py
  - [ ] Create integration README
  - [ ] Document usage
  - **Estimated time:** 30 minutes

- [ ] Final: Commit and complete
  - [ ] All tests passing (65 expected)
  - [ ] Documentation updated
  - [ ] Commit Task 2.5.5 and 2.5.6 together
  - [ ] Update this HANDOFF.md

---

## 🚀 Quick Start for Next Agent

### Step 1: Verify current state

```bash
cd /data/cddpt/lab_project

# Run all tests - should see 56 passing
python -m pytest core-service/tests/unit/ -v

# Check git status
git status
# Should show modified: scenario_generator.py, test_generator_llm_generator.py
# Should show untracked: (none - Task 2.5.5 not yet committed)

# Check recent commits
git log --oneline -5
# Should see dc70664 feat(generator): implement prompt builder for LLM scenarios
```

### Step 2: Commit Task 2.5.5 first

```bash
# Add files
git add core-service/src/generator/scenario_generator.py
git add core-service/tests/unit/test_generator_llm_generator.py

# Commit
git commit -m "feat(generator): implement LLM text generation

Implemented _generate_with_llm() method for LLM-based text generation:
- Input tokenization with device placement
- Text generation with model.generate()
- Generation parameters: max_new_tokens=1024, temperature=0.7, top_p=0.9
- Prompt removal to extract only generated content
- Comprehensive error handling and logging

Implemented _parse_llm_response() stub for Task 2.5.6
Updated generate_scenario() to use real LLM flow

Created test_generator_llm_generator.py with 7 comprehensive tests:
- LLM generation success with proper mocking
- Error handling for missing LLM
- Generation parameter verification
- pad_token/eos_token fallback handling
- Device placement verification
- Full LLM flow integration test

All 56 tests passing (49 existing + 7 new)

Task 2.5.5 complete. Next: Task 2.5.6 (YAML parser).

Co-Authored-By: Claude Sonnet 4.5 <noreply@anthropic.com>"
```

### Step 3: Start Task 2.5.6

Follow the detailed implementation guide above for Task 2.5.6.

**File to create:**
- `core-service/tests/unit/test_generator_yaml_parser.py`

**File to modify:**
- `core-service/src/generator/scenario_generator.py` (lines 255-271, replace stub)

**Expected outcome:**
- 9 new tests
- 56 → 65 total tests
- All tests passing
- Full LLM flow working (with mocks)

---

## 💡 Tips for Success

1. **Keep mock mode working:** Don't break existing tests
2. **LLM calls are optional:** Code should work with `use_mock=True`
3. **Test incrementally:** Don't wait until the end
4. **YAML is tricky:** Add robust error handling for malformed output
5. **Models are heavy:** Don't include in repo or tests
6. **Follow the architecture:** It's well-designed, stick to it
7. **Use TDD:** Write tests first, watch them fail, then implement
8. **Check logs:** Add debug logging to understand what's happening
9. **Handle edge cases:** LLMs are unpredictable, plan for weird output

---

## 🔬 Lessons Learned

### Session 1-2: Tasks 2.5.1-2.5.3 ✅

1. **Template System Design**
   - Separating system prompt and few-shot examples works well
   - YAML format for examples is clean and maintainable
   - Custom directory support makes testing easy

2. **Mock Patching**
   - Always patch at source module level for dynamic imports
   - Patch `transformers.AutoTokenizer`, not `src.generator.scenario_generator.AutoTokenizer`

3. **Testing Strategy**
   - Mock-based testing allows 100% coverage without real models
   - Testing error paths catches edge cases early

### Session 3: Tasks 2.5.4-2.5.5 ✅

1. **Prompt Building**
   - TTP limiting (20 max) prevents token overflow
   - Clear format instructions help LLM generate valid YAML
   - Separating prompt construction from generation is clean

2. **LLM Generation with Mocks**
   - **Critical:** Mock tokenizer must simulate BatchEncoding interface
   - Real tokenizer returns object with `.to()` method, not plain dict
   - Solution: Use Mock objects with `.to()` method that returns dict

3. **Tensor Comparisons in Tests**
   - **Critical:** PyTorch tensors can't be compared in mock assertions
   - Causes: `RuntimeError: Boolean value of Tensor with more than one value is ambiguous`
   - Solution: Use `call_args` inspection instead of `assert_called_once_with`

4. **Device Compatibility**
   - `.to(model.device)` makes code work on both CPU and GPU
   - Mock tests must verify device placement
   - Real models will auto-select best device with device_map="auto"

5. **Error Messages**
   - Rich logging helps debug generation issues
   - Clear GenerationError messages guide troubleshooting
   - Response preview in logs (first 200 chars) aids debugging

### What to Watch Out For 🚨

1. **YAML Parsing (Task 2.5.6)**
   - LLMs add markdown blocks (```yaml)
   - LLMs add extra text before/after YAML
   - YAML syntax errors are common
   - Missing fields need defaults
   - Some steps may be invalid (skip them)

2. **Real Model Testing (Task 2.5.7)**
   - First run is SLOW (model download)
   - Requires 2-10 GB disk space
   - CPU generation is slow (10-60 seconds)
   - GPU speeds up generation significantly
   - Use TinyLlama-1.1B for testing (smallest viable)

3. **Prompt Engineering**
   - Quality depends heavily on prompt quality
   - Few-shot examples teach format
   - May need iteration to get good results

---

## 📊 Progress Summary

**Completed:** 5/7 tasks (71%)
- ✅ Task 2.5.1: LLM Dependencies (Commit: 592deca)
- ✅ Task 2.5.2: Prompt Template System (Commit: 18fde40)
- ✅ Task 2.5.3: LLM Loader (Commit: 9a417dd)
- ✅ Task 2.5.4: Prompt Builder (Commit: dc70664)
- ✅ Task 2.5.5: LLM Generator (Commit: PENDING)

**Remaining:** 2/7 tasks (29%)
- 🎯 Task 2.5.6: YAML Parser (~45 min) - CRITICAL
- ⏸️ Task 2.5.7: Integration Testing (~30 min) - OPTIONAL

**Total Time Estimate:** 45 minutes for critical work, 75 minutes for complete finish

**Test Coverage:**
- Current: 56/56 tests passing (100%)
- After Task 2.5.6: ~65 tests (add 9 for YAML parser)
- After Task 2.5.7: ~66 tests (add 1 integration test, optional)

**Code Size:**
- scenario_generator.py: 245 → 374 lines (+129 lines across tasks 2.5.4-2.5.5)
- After Task 2.5.6: ~440 lines (+66 lines for _parse_llm_response)

---

## 🎯 Critical Success Factors

1. **YAML Parsing is Key** - Task 2.5.6 is critical for real LLM usage
2. **Robust Error Handling** - LLMs are unpredictable, handle failures gracefully
3. **Keep Mock Mode Working** - Backward compatibility is essential
4. **Test Coverage** - Unit tests must cover all logic paths
5. **Clear Documentation** - Next agent should understand what was done and why

---

## 📞 Questions?

If anything is unclear:
1. Read this HANDOFF.md (you're reading it!)
2. Check architecture doc (lines 666-823 for generator spec, 779-798 for YAML parsing)
3. Look at existing code patterns in scenario_generator.py
4. Review test files for examples
5. Check git log for commit messages and history

---

**Last Updated:** 2026-02-10 (Session 3)
**Next Task:** 2.5.6 - YAML Parser Implementation (CRITICAL)
**Estimated Time:** 45 minutes
**Good luck! 🎯**
