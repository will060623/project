"""핵심 파이프라인: ATT&CK + Atomic Red Team → 기법 템플릿 생성."""
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

from config import SCHEMA_VERSION, TARGET_TECHNIQUES
from data_sources.attack_lookup import get_attack_metadata
from data_sources.atomic_fetcher import fetch_atomic_yaml
from data_sources.atomic_parser import parse_atomic_yaml
from generator.schema import validate_template
from llm.base import BaseLLMAdapter
from storage.sqlite_store import SQLiteStore


class TemplateBuilder:
    """ATT&CK 메타데이터와 Atomic Red Team 데이터를 결합하여 기법 템플릿을 생성."""

    def __init__(self, llm_adapter: BaseLLMAdapter, store: SQLiteStore):
        self.llm = llm_adapter
        self.store = store

    def build_one(
        self, technique_id: str, no_cache: bool = False
    ) -> Optional[Dict[str, Any]]:
        """단일 기법 템플릿 생성.

        Returns:
            생성된 템플릿 dict, 또는 None (ATT&CK에 해당 기법이 없는 경우)
        """
        # 1. ATT&CK 메타데이터 조회
        attack_meta = get_attack_metadata(technique_id)
        if attack_meta is None:
            print(f"  [SKIP] {technique_id}: ATT&CK 데이터 없음")
            return None

        # 2. Atomic Red Team YAML 다운로드
        atomic_path = fetch_atomic_yaml(technique_id, no_cache=no_cache)

        # 3. Atomic YAML 파싱
        atomic_data = None
        if atomic_path:
            try:
                atomic_data = parse_atomic_yaml(atomic_path)
            except Exception as e:
                print(f"  [WARN] {technique_id}: Atomic YAML 파싱 실패: {e}")

        atomic_tests = (
            atomic_data["atomic_tests"] if atomic_data else []
        )

        # 4. LLM 처리 (또는 직접 병합)
        llm_result = self.llm.enhance_template(attack_meta, atomic_data)

        # 5. 템플릿 조립
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        template = {
            "schema_version": SCHEMA_VERSION,
            "technique_id": technique_id,
            "technique_name": attack_meta["technique_name"],
            "tactic": attack_meta["tactic"],
            "platforms": attack_meta["platforms"],
            "description": attack_meta["description"],
            "atomic_tests": atomic_tests,
            "execution_summary": _compute_summary(atomic_tests),
            "generated_at": now,
            "generation_mode": llm_result.get(
                "generation_mode", "direct_merge"
            ),
        }

        # LLM 향상 필드 추가 (있는 경우)
        for key in ("llm_enhanced_description", "llm_execution_notes"):
            if key in llm_result:
                template[key] = llm_result[key]

        # 6. 검증
        errors = validate_template(template)
        if errors:
            print(f"  [ERROR] {technique_id}: 검증 실패: {errors}")
            return None

        # 7. DB 저장
        self.store.upsert_template(template)
        return template

    def build_all(
        self,
        technique_ids: Optional[List[str]] = None,
        no_cache: bool = False,
    ) -> Dict[str, Any]:
        """여러 기법 템플릿 일괄 생성.

        Returns:
            {"success": int, "skipped": int, "failed": int, "total": int}
        """
        if technique_ids is None:
            technique_ids = TARGET_TECHNIQUES

        total = len(technique_ids)
        success = 0
        skipped = 0
        failed = 0

        for i, tid in enumerate(technique_ids, 1):
            print(f"[{i}/{total}] {tid} 처리 중...")
            try:
                result = self.build_one(tid, no_cache=no_cache)
                if result:
                    name = result["technique_name"]
                    tests = len(result["atomic_tests"])
                    print(f"  -> OK ({name}, atomic tests: {tests})")
                    success += 1
                else:
                    skipped += 1
            except Exception as e:
                print(f"  -> FAIL: {e}")
                failed += 1

        return {
            "total": total,
            "success": success,
            "skipped": skipped,
            "failed": failed,
        }


def _compute_summary(atomic_tests: List[Dict[str, Any]]) -> Dict[str, Any]:
    """atomic_tests에서 execution_summary를 계산."""
    executor_types = set()
    has_cleanup = False
    requires_elevation = False
    total_args = 0

    for test in atomic_tests:
        executor = test.get("executor", {})
        name = executor.get("name", "")
        if name:
            executor_types.add(name)
        if executor.get("cleanup_command"):
            has_cleanup = True
        if executor.get("elevation_required"):
            requires_elevation = True
        total_args += len(test.get("input_arguments", {}))

    return {
        "executor_types": sorted(executor_types),
        "has_cleanup": has_cleanup,
        "requires_elevation": requires_elevation,
        "total_tests": len(atomic_tests),
        "argument_count": total_args,
    }
