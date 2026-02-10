import json
import requests
from pathlib import Path
from typing import List
from shared.models import TTP

class AttackCollector:
    """MITRE ATT&CK 데이터 수집 및 파싱"""

    def __init__(self, cache_dir: str = "data/attack"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttps: List[TTP] = []

    def fetch_attack_data(self, source: str = 'stix') -> dict:
        """ATT&CK STIX 데이터를 다운로드"""
        if source == 'stix':
            url = "https://raw.githubusercontent.com/mitre/cti/master/enterprise-attack/enterprise-attack.json"
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            data = response.json()

            # 캐시 저장
            cache_file = self.cache_dir / 'enterprise-attack.json'
            with open(cache_file, 'w') as f:
                json.dump(data, f)

            return data
        else:
            cache_file = self.cache_dir / 'enterprise-attack.json'
            with open(cache_file, 'r') as f:
                return json.load(f)

    def parse_techniques(self, raw_data: dict) -> List[TTP]:
        """STIX JSON을 TTP 객체로 파싱"""
        ttps = []

        for obj in raw_data.get('objects', []):
            if obj.get('type') == 'attack-pattern':
                ttp = self._parse_single_technique(obj)
                if ttp:
                    ttps.append(ttp)

        self.ttps = ttps
        return ttps

    def _parse_single_technique(self, obj: dict) -> TTP:
        """단일 technique 파싱"""
        technique_id = self._extract_id(obj)
        if not technique_id:
            return None

        return TTP(
            technique_id=technique_id,
            name=obj.get('name', ''),
            tactics=self._extract_tactics(obj),
            platforms=obj.get('x_mitre_platforms', []),
            description=obj.get('description', ''),
            data_sources=obj.get('x_mitre_data_sources'),
            detection=obj.get('x_mitre_detection')
        )

    def _extract_id(self, obj: dict) -> str:
        """Technique ID 추출"""
        for ref in obj.get('external_references', []):
            if ref.get('source_name') == 'mitre-attack':
                return ref.get('external_id', '')
        return ''

    def _extract_tactics(self, obj: dict) -> List[str]:
        """Tactic 목록 추출"""
        kill_chain = obj.get('kill_chain_phases', [])
        return [phase['phase_name'] for phase in kill_chain]

    def filter_by_tactic(self, tactic: str) -> List[TTP]:
        """특정 전술에 해당하는 TTP 필터링"""
        return [ttp for ttp in self.ttps if tactic in ttp.tactics]

    def filter_by_platform(self, platform: str) -> List[TTP]:
        """특정 플랫폼의 TTP 필터링"""
        return [ttp for ttp in self.ttps if platform in ttp.platforms]

    def export_to_json(self, output_path: str):
        """TTP 데이터베이스를 JSON으로 저장"""
        data = {
            ttp.technique_id: {
                'name': ttp.name,
                'tactics': ttp.tactics,
                'platforms': ttp.platforms,
                'description': ttp.description
            }
            for ttp in self.ttps
        }

        with open(output_path, 'w') as f:
            json.dump(data, f, indent=2)
