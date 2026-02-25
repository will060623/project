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
    False,  # Changed from True to enable test
    reason="Integration test requires real model download (2+ GB, slow)"
)


class TestRealLLM:
    """Real LLM integration tests"""

    def test_real_llm_generation(self):
        """Test with Ollama model"""

        model_name = "gemma2:9b"

        print(f"\nLoading Ollama model: {model_name}")

        generator = ScenarioGenerator(model_name=model_name)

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
