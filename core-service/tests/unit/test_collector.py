import pytest
import tempfile
import json
from pathlib import Path
from unittest.mock import patch, Mock
from requests.exceptions import RequestException
from src.collector.attack_collector import AttackCollector
from shared.models import TTP
from shared.exceptions import CollectorError

def test_parse_technique():
    """TTP 파싱 테스트"""
    collector = AttackCollector()

    sample_technique = {
        'type': 'attack-pattern',
        'name': 'PowerShell',
        'description': 'Adversaries may abuse PowerShell...',
        'x_mitre_platforms': ['Windows', 'Linux'],
        'kill_chain_phases': [{'phase_name': 'execution'}],
        'external_references': [
            {'source_name': 'mitre-attack', 'external_id': 'T1059.001'}
        ]
    }

    ttp = collector._parse_single_technique(sample_technique)

    assert ttp.technique_id == 'T1059.001'
    assert ttp.name == 'PowerShell'
    assert 'execution' in ttp.tactics
    assert 'Windows' in ttp.platforms

def test_filter_by_tactic():
    """Tactic 필터링 테스트"""
    collector = AttackCollector()
    collector.ttps = [
        TTP('T1059.001', 'PowerShell', ['execution'], ['Windows'], 'desc'),
        TTP('T1071', 'Application Layer', ['command-and-control'], ['Linux'], 'desc'),
        TTP('T1059', 'Command', ['execution'], ['Linux'], 'desc')
    ]

    execution_ttps = collector.filter_by_tactic('execution')

    assert len(execution_ttps) == 2
    assert all('execution' in ttp.tactics for ttp in execution_ttps)


# Error Handling Tests

def test_invalid_source_parameter():
    """잘못된 source 파라미터 테스트"""
    collector = AttackCollector()

    with pytest.raises(CollectorError) as exc_info:
        collector.fetch_attack_data(source='invalid')

    assert "Invalid source" in str(exc_info.value)
    assert "invalid" in str(exc_info.value)


def test_missing_cache_file():
    """캐시 파일이 없을 때 오류 처리 테스트"""
    with tempfile.TemporaryDirectory() as tmpdir:
        collector = AttackCollector(cache_dir=tmpdir)

        with pytest.raises(CollectorError) as exc_info:
            collector.fetch_attack_data(source='local')

        assert "Cache file not found" in str(exc_info.value)


@patch('src.collector.attack_collector.requests.get')
def test_network_error_handling(mock_get):
    """네트워크 오류 처리 테스트"""
    collector = AttackCollector()

    # Simulate network error
    mock_get.side_effect = RequestException("Connection timeout")

    with pytest.raises(CollectorError) as exc_info:
        collector.fetch_attack_data(source='stix')

    assert "Failed to download ATT&CK data" in str(exc_info.value)


@patch('src.collector.attack_collector.requests.get')
def test_json_decode_error_handling(mock_get):
    """JSON 파싱 오류 처리 테스트"""
    collector = AttackCollector()

    # Simulate invalid JSON response
    mock_response = Mock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.side_effect = json.JSONDecodeError("Invalid JSON", "", 0)
    mock_get.return_value = mock_response

    with pytest.raises(CollectorError) as exc_info:
        collector.fetch_attack_data(source='stix')

    assert "Failed to parse ATT&CK data as JSON" in str(exc_info.value)


def test_parse_techniques_with_none():
    """None 데이터로 파싱 시도 테스트"""
    collector = AttackCollector()

    with pytest.raises(CollectorError) as exc_info:
        collector.parse_techniques(None)

    assert "raw_data cannot be None or empty" in str(exc_info.value)


def test_parse_techniques_with_empty_dict():
    """빈 딕셔너리로 파싱 시도 테스트"""
    collector = AttackCollector()

    with pytest.raises(CollectorError) as exc_info:
        collector.parse_techniques({})

    assert "raw_data must contain 'objects' key" in str(exc_info.value)


def test_parse_techniques_with_invalid_type():
    """잘못된 타입으로 파싱 시도 테스트"""
    collector = AttackCollector()

    with pytest.raises(CollectorError) as exc_info:
        collector.parse_techniques("not a dict")

    assert "raw_data must be a dict" in str(exc_info.value)


def test_filter_by_empty_tactic():
    """빈 tactic으로 필터링 시도 테스트"""
    collector = AttackCollector()
    collector.ttps = [TTP('T1059', 'Command', ['execution'], ['Linux'], 'desc')]

    with pytest.raises(CollectorError) as exc_info:
        collector.filter_by_tactic('')

    assert "tactic parameter cannot be empty" in str(exc_info.value)


def test_filter_by_empty_platform():
    """빈 platform으로 필터링 시도 테스트"""
    collector = AttackCollector()
    collector.ttps = [TTP('T1059', 'Command', ['execution'], ['Linux'], 'desc')]

    with pytest.raises(CollectorError) as exc_info:
        collector.filter_by_platform('')

    assert "platform parameter cannot be empty" in str(exc_info.value)


def test_export_to_json_with_empty_path():
    """빈 경로로 export 시도 테스트"""
    collector = AttackCollector()

    with pytest.raises(CollectorError) as exc_info:
        collector.export_to_json('')

    assert "output_path cannot be empty" in str(exc_info.value)


def test_export_includes_all_fields():
    """JSON export가 모든 필드를 포함하는지 테스트"""
    with tempfile.TemporaryDirectory() as tmpdir:
        collector = AttackCollector()
        collector.ttps = [
            TTP(
                'T1059.001',
                'PowerShell',
                ['execution'],
                ['Windows'],
                'Description text',
                data_sources=['Process monitoring'],
                detection='Detection info'
            )
        ]

        output_path = Path(tmpdir) / 'export.json'
        collector.export_to_json(str(output_path))

        with open(output_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        assert 'T1059.001' in data
        assert data['T1059.001']['name'] == 'PowerShell'
        assert data['T1059.001']['tactics'] == ['execution']
        assert data['T1059.001']['platforms'] == ['Windows']
        assert data['T1059.001']['description'] == 'Description text'
        assert data['T1059.001']['data_sources'] == ['Process monitoring']
        assert data['T1059.001']['detection'] == 'Detection info'


def test_parse_techniques_with_valid_data():
    """유효한 데이터로 파싱 성공 테스트"""
    collector = AttackCollector()

    raw_data = {
        'objects': [
            {
                'type': 'attack-pattern',
                'name': 'Test Technique',
                'description': 'Test description',
                'x_mitre_platforms': ['Windows', 'Linux'],
                'kill_chain_phases': [{'phase_name': 'execution'}],
                'external_references': [
                    {'source_name': 'mitre-attack', 'external_id': 'T9999'}
                ]
            },
            {
                'type': 'other-type',  # Should be skipped
                'name': 'Not a technique'
            }
        ]
    }

    ttps = collector.parse_techniques(raw_data)

    assert len(ttps) == 1
    assert ttps[0].technique_id == 'T9999'
    assert ttps[0].name == 'Test Technique'


def test_constants_are_used():
    """클래스 상수들이 올바르게 정의되었는지 테스트"""
    assert hasattr(AttackCollector, 'STIX_URL')
    assert hasattr(AttackCollector, 'CACHE_FILENAME')
    assert hasattr(AttackCollector, 'SOURCE_NAME_MITRE')
    assert hasattr(AttackCollector, 'TYPE_ATTACK_PATTERN')
    assert hasattr(AttackCollector, 'VALID_SOURCES')

    assert AttackCollector.STIX_URL.startswith('https://')
    assert AttackCollector.CACHE_FILENAME == 'enterprise-attack.json'
    assert AttackCollector.SOURCE_NAME_MITRE == 'mitre-attack'
    assert AttackCollector.TYPE_ATTACK_PATTERN == 'attack-pattern'
    assert 'stix' in AttackCollector.VALID_SOURCES
    assert 'local' in AttackCollector.VALID_SOURCES
