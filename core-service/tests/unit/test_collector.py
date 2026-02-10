import pytest
from src.collector.attack_collector import AttackCollector
from shared.models import TTP

def test_parse_technique():
    """TTP 파싱 테스트"""
    collector = AttackCollector()

    sample_technique = {
        'type': 'attack-pattern',
        'name': 'PowerShell',
        'description': 'Adversaries may abuse PowerShell...',
        'x_mitre_platforms': ['Windows'],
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
