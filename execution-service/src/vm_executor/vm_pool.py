"""VM Pool — qcow2 backing file + overlay 관리.

Golden Image를 backing file로 사용하여 매 실행마다
가벼운 overlay를 생성/삭제한다. overlay 생성은 메타데이터 연산만
수행하므로 100ms 이내에 완료된다.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import structlog

from shared.exceptions import VMError, VMSnapshotError

logger = structlog.get_logger(__name__)

# 기본 경로
_VM_DIR = Path(__file__).resolve().parents[2] / "vm"
_GOLDEN_IMAGE_NAME = "victim-golden.qcow2"
_OVERLAY_DIR_NAME = "overlays"
_SEED_ISO_NAME = "seed.iso"
_USER_DATA_NAME = "user-data.yaml"
_GOLDEN_IMAGE_ENV = "ATTACK_SIM_VM_GOLDEN_IMAGE"
_EXEC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}\Z")


class VMPool:
    """qcow2 overlay 기반 VM 풀 관리자.

    Golden Image에서 overlay를 생성하여 일회성 VM 환경을 제공한다.
    overlay 삭제 시 모든 변경사항이 폐기되어 깨끗한 상태로 복원된다.
    """

    def __init__(self, vm_dir: Path | None = None) -> None:
        self._vm_dir = vm_dir or _VM_DIR
        self._overlay_dir = self._vm_dir / _OVERLAY_DIR_NAME
        self._seed_iso = self._vm_dir / _SEED_ISO_NAME
        self._user_data = self._vm_dir / _USER_DATA_NAME
        self._golden_image = self._resolve_golden_image()

    def _resolve_golden_image(self) -> Path:
        override = os.environ.get(_GOLDEN_IMAGE_ENV)
        if override:
            return Path(override).expanduser().resolve()

        local_golden = self._vm_dir / _GOLDEN_IMAGE_NAME
        if local_golden.is_file():
            return local_golden

        shared_golden = self._discover_shared_golden_image()
        if shared_golden is not None:
            logger.info(
                "vm_shared_golden_image_reused",
                local=str(local_golden),
                shared=str(shared_golden),
            )
            return shared_golden

        return local_golden

    def _discover_shared_golden_image(self) -> Path | None:
        repo_root = self._vm_dir.parents[1]
        try:
            result = subprocess.run(
                ["git", "-C", str(repo_root), "worktree", "list", "--porcelain"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None

        if result.returncode != 0:
            return None

        current_root = repo_root.resolve()
        for line in result.stdout.splitlines():
            if not line.startswith("worktree "):
                continue
            worktree_root = Path(line.removeprefix("worktree ").strip()).expanduser()
            try:
                resolved_root = worktree_root.resolve()
            except OSError:
                continue
            if resolved_root == current_root:
                continue
            candidate = resolved_root / "execution-service" / "vm" / _GOLDEN_IMAGE_NAME
            if candidate.is_file():
                return candidate
        return None

    @property
    def vm_dir(self) -> Path:
        return self._vm_dir

    @property
    def golden_image(self) -> Path:
        return self._golden_image

    @property
    def seed_iso(self) -> Path:
        return self._seed_iso

    @property
    def user_data(self) -> Path:
        return self._user_data

    def is_qemu_available(self) -> bool:
        """QEMU 바이너리가 설치되어 있는지 확인."""
        return shutil.which("qemu-system-x86_64") is not None

    def is_golden_image_ready(self) -> bool:
        """Golden Image가 존재하고 유효한지 확인."""
        return self._golden_image.is_file()

    def ensure_directories(self) -> None:
        """필요한 디렉토리를 생성한다."""
        self._vm_dir.mkdir(parents=True, exist_ok=True)
        self._overlay_dir.mkdir(parents=True, exist_ok=True)

    def create_overlay(self, exec_id: str) -> Path:
        """Golden Image 기반 overlay qcow2를 생성한다.

        Args:
            exec_id: 실행 ID (파일명에 사용).

        Returns:
            overlay 파일 경로.

        Raises:
            VMError: Golden Image가 없는 경우.
            VMSnapshotError: overlay 생성 실패.
        """
        if not _EXEC_ID_RE.match(exec_id):
            raise VMError(f"잘못된 exec_id 형식: {exec_id!r}")

        if not self.is_golden_image_ready():
            raise VMError(
                f"Golden Image가 없음: {self._golden_image}. " "먼저 Golden Image를 빌드하세요."
            )

        self._overlay_dir.mkdir(parents=True, exist_ok=True)
        overlay_path = self._overlay_dir / f"overlay-{exec_id}.qcow2"

        # 기존 overlay 파일이 있으면 삭제
        if overlay_path.exists():
            overlay_path.unlink()

        cmd = [
            "qemu-img",
            "create",
            "-f",
            "qcow2",
            "-b",
            str(self._golden_image),
            "-F",
            "qcow2",
            str(overlay_path),
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                raise VMSnapshotError(f"overlay 생성 실패: {result.stderr.strip()}")
        except subprocess.TimeoutExpired as e:
            raise VMSnapshotError(f"overlay 생성 타임아웃: {e}") from e
        except FileNotFoundError as e:
            raise VMError(
                "qemu-img 바이너리를 찾을 수 없음. " "qemu-utils가 설치되어 있는지 확인하세요."
            ) from e

        logger.info("overlay_created", path=str(overlay_path), exec_id=exec_id)
        return overlay_path

    def remove_overlay(self, overlay_path: Path) -> None:
        """overlay 파일을 삭제한다.

        Args:
            overlay_path: 삭제할 overlay 파일 경로.
        """
        try:
            if overlay_path.exists():
                overlay_path.unlink()
                logger.info("overlay_removed", path=str(overlay_path))
        except OSError as e:
            logger.warning("overlay_remove_failed", path=str(overlay_path), error=str(e))

    def list_overlays(self) -> list[Path]:
        """현재 존재하는 overlay 파일 목록을 반환한다."""
        if not self._overlay_dir.exists():
            return []
        return sorted(self._overlay_dir.glob("overlay-*.qcow2"))

    def cleanup_all_overlays(self) -> int:
        """모든 overlay 파일을 삭제한다.

        Returns:
            삭제된 파일 수.
        """
        overlays = self.list_overlays()
        count = 0
        for overlay in overlays:
            try:
                overlay.unlink()
                count += 1
            except OSError as e:
                logger.warning("overlay_cleanup_failed", path=str(overlay), error=str(e))
        if count > 0:
            logger.info("overlays_cleaned_up", count=count)
        return count

    def get_golden_image_info(self) -> dict | None:
        """Golden Image 정보를 반환한다.

        Returns:
            이미지 정보 dict 또는 None.
        """
        if not self.is_golden_image_ready():
            return None

        try:
            result = subprocess.run(
                ["qemu-img", "info", "--output=json", str(self._golden_image)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                import json

                info = json.loads(result.stdout)
                return info if isinstance(info, dict) else None
        except Exception:
            pass
        return None
