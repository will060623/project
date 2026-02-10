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

## Manual Testing Checklist

After enabling the integration test:

```bash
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

## Notes

- Integration tests are **skipped by default** to prevent accidental model downloads
- Only run when explicitly enabled by changing the skip flag
- Suitable for manual testing and verification, not for CI/CD pipelines
- First run requires internet and time for model download
- Subsequent runs use cached models and are much faster
