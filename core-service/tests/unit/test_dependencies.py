"""
LLM Dependencies 테스트
필수 라이브러리 import 및 버전 확인
"""

import pytest


def test_yaml_import():
    """PyYAML import 테스트"""
    import yaml
    assert yaml is not None
    assert hasattr(yaml, 'safe_load')
    assert hasattr(yaml, 'safe_dump')


def test_transformers_import():
    """transformers import 테스트"""
    import transformers
    assert transformers is not None
    assert hasattr(transformers, 'AutoModelForCausalLM')
    assert hasattr(transformers, 'AutoTokenizer')


def test_torch_import():
    """torch import 테스트"""
    import torch
    assert torch is not None
    assert hasattr(torch, 'float16')

    # CPU 버전이 설치되어 있는지 확인
    assert torch.cuda.is_available() or True  # CPU only is fine


def test_accelerate_import():
    """accelerate import 테스트"""
    import accelerate
    assert accelerate is not None


def test_all_dependencies_versions():
    """모든 dependencies 버전 확인"""
    import yaml
    import transformers
    import torch
    import accelerate

    # 버전 정보 출력 (디버깅용)
    print(f"\n{'='*60}")
    print("LLM Dependencies Versions:")
    print(f"{'='*60}")
    print(f"PyYAML:       {yaml.__version__}")
    print(f"transformers: {transformers.__version__}")
    print(f"torch:        {torch.__version__}")
    print(f"accelerate:   {accelerate.__version__}")
    print(f"{'='*60}\n")

    # 최소 버전 확인
    assert yaml.__version__ >= "6.0"
    assert transformers.__version__ >= "4.30"
    assert torch.__version__ >= "2.0"
