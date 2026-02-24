import json
import logging
import requests
from pathlib import Path
from typing import List, Optional
from requests.exceptions import RequestException
from shared.models import TTP
from shared.exceptions import CollectorError

logger = logging.getLogger(__name__)

class AttackCollector:
    """MITRE ATT&CK 데이터 수집 및 파싱"""

    # Constants
    STIX_URL = "https://raw.githubusercontent.com/mitre-attack/attack-stix-data/master/enterprise-attack/enterprise-attack.json"
    CACHE_FILENAME = 'enterprise-attack.json'
    SOURCE_NAME_MITRE = 'mitre-attack'
    TYPE_ATTACK_PATTERN = 'attack-pattern'
    VALID_SOURCES = ['stix', 'local']

    def __init__(self, cache_dir: str = "data/attack"):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttps: List[TTP] = []
        logger.info(f"AttackCollector initialized with cache_dir: {cache_dir}")

    def fetch_attack_data(self, source: str = 'stix') -> dict:
        """ATT&CK STIX 데이터를 다운로드"""
        # Input validation
        if source not in self.VALID_SOURCES:
            raise CollectorError(f"Invalid source: {source}. Must be one of {self.VALID_SOURCES}")

        if source == 'stix':
            logger.info(f"Fetching ATT&CK data from remote URL: {self.STIX_URL}")
            try:
                response = requests.get(self.STIX_URL, timeout=30)
                response.raise_for_status()
                data = response.json()
                logger.info(f"Successfully fetched ATT&CK data ({len(data.get('objects', []))} objects)")
            except RequestException as e:
                logger.error(f"Failed to fetch ATT&CK data from remote: {e}")
                raise CollectorError(f"Failed to download ATT&CK data: {e}") from e
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse JSON response: {e}")
                raise CollectorError(f"Failed to parse ATT&CK data as JSON: {e}") from e

            # Save to cache
            try:
                cache_file = self.cache_dir / self.CACHE_FILENAME
                with open(cache_file, 'w', encoding='utf-8') as f:
                    json.dump(data, f)
                logger.info(f"Cached ATT&CK data to {cache_file}")
            except IOError as e:
                logger.warning(f"Failed to cache ATT&CK data: {e}")
                # Don't raise - we still have the data in memory

            return data
        else:  # source == 'local'
            cache_file = self.cache_dir / self.CACHE_FILENAME
            logger.info(f"Loading ATT&CK data from local cache: {cache_file}")

            if not cache_file.exists():
                raise CollectorError(f"Cache file not found: {cache_file}. Run with source='stix' first to download data.")

            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                logger.info(f"Successfully loaded ATT&CK data from cache ({len(data.get('objects', []))} objects)")
                return data
            except IOError as e:
                logger.error(f"Failed to read cache file: {e}")
                raise CollectorError(f"Failed to read cached ATT&CK data: {e}") from e
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse cached JSON: {e}")
                raise CollectorError(f"Cached ATT&CK data is corrupted: {e}") from e

    def parse_techniques(self, raw_data: dict) -> List[TTP]:
        """STIX JSON을 TTP 객체로 파싱"""
        # Input validation
        if raw_data is None:
            raise CollectorError("raw_data cannot be None or empty")

        if not isinstance(raw_data, dict):
            raise CollectorError(f"raw_data must be a dict, got {type(raw_data).__name__}")

        if 'objects' not in raw_data:
            raise CollectorError("raw_data must contain 'objects' key")

        logger.info(f"Parsing techniques from raw data with {len(raw_data.get('objects', []))} objects")
        ttps = []

        for obj in raw_data.get('objects', []):
            if obj.get('type') == self.TYPE_ATTACK_PATTERN:
                ttp = self._parse_single_technique(obj)
                if ttp:
                    ttps.append(ttp)

        self.ttps = ttps
        logger.info(f"Successfully parsed {len(ttps)} techniques")
        return ttps

    def _parse_single_technique(self, obj: dict) -> Optional[TTP]:
        """단일 technique 파싱 (Linux 플랫폼만, deprecated/revoked 제외)"""
        technique_id = self._extract_id(obj)
        if not technique_id:
            logger.debug(f"Skipping technique without ID: {obj.get('name', 'unknown')}")
            return None

        # deprecated 또는 revoked 기술 제외
        if obj.get('x_mitre_deprecated') or obj.get('revoked'):
            logger.debug(f"Skipping deprecated/revoked technique: {technique_id}")
            return None

        # Linux 플랫폼 필터링
        platforms = obj.get('x_mitre_platforms', [])
        if 'Linux' not in platforms:
            logger.debug(f"Skipping technique {technique_id} - not for Linux platform (platforms: {platforms})")
            return None

        try:
            return TTP(
                technique_id=technique_id,
                name=obj.get('name', ''),
                tactics=self._extract_tactics(obj),
                platforms=platforms,
                description=obj.get('description', ''),
                data_sources=obj.get('x_mitre_data_sources'),
                detection=obj.get('x_mitre_detection')
            )
        except Exception as e:
            logger.warning(f"Failed to parse technique {technique_id}: {e}")
            return None

    def _extract_id(self, obj: dict) -> str:
        """Technique ID 추출"""
        for ref in obj.get('external_references', []):
            if ref.get('source_name') == self.SOURCE_NAME_MITRE:
                return ref.get('external_id', '')
        return ''

    def _extract_tactics(self, obj: dict) -> List[str]:
        """Tactic 목록 추출"""
        kill_chain = obj.get('kill_chain_phases', [])
        return [phase['phase_name'] for phase in kill_chain]

    def filter_by_tactic(self, tactic: str) -> List[TTP]:
        """특정 전술에 해당하는 TTP 필터링"""
        if not tactic:
            raise CollectorError("tactic parameter cannot be empty")

        logger.debug(f"Filtering {len(self.ttps)} TTPs by tactic: {tactic}")
        filtered = [ttp for ttp in self.ttps if tactic in ttp.tactics]
        logger.debug(f"Found {len(filtered)} TTPs matching tactic '{tactic}'")
        return filtered

    def filter_by_platform(self, platform: str) -> List[TTP]:
        """특정 플랫폼의 TTP 필터링"""
        if not platform:
            raise CollectorError("platform parameter cannot be empty")

        logger.debug(f"Filtering {len(self.ttps)} TTPs by platform: {platform}")
        filtered = [ttp for ttp in self.ttps if platform in ttp.platforms]
        logger.debug(f"Found {len(filtered)} TTPs matching platform '{platform}'")
        return filtered

    def export_to_json(self, output_path: str):
        """TTP 데이터베이스를 JSON으로 저장"""
        if not output_path:
            raise CollectorError("output_path cannot be empty")

        logger.info(f"Exporting {len(self.ttps)} TTPs to JSON: {output_path}")

        data = {
            ttp.technique_id: {
                'name': ttp.name,
                'tactics': ttp.tactics,
                'platforms': ttp.platforms,
                'description': ttp.description,
                'data_sources': ttp.data_sources,
                'detection': ttp.detection
            }
            for ttp in self.ttps
        }

        try:
            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
            logger.info(f"Successfully exported TTPs to {output_path}")
        except IOError as e:
            logger.error(f"Failed to write JSON export: {e}")
            raise CollectorError(f"Failed to export TTPs to JSON: {e}") from e
