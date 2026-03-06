"""Playbook IR → PowerShell 스크립트 (.ps1) 변환."""

from typing import Any

from .base import BaseExporter


class PowerShellExporter(BaseExporter):
    """Playbook IR을 PowerShell 스크립트로 변환."""

    def export(self, playbook_ir: dict[str, Any]) -> str:
        lines = []
        name = playbook_ir["playbook_name"]
        total = playbook_ir["total_steps"]
        severity = playbook_ir["severity"]
        generated = playbook_ir["generated_at"]

        # 헤더
        lines.append("# ============================================")
        lines.append(f"# Playbook: {name}")
        lines.append(f"# Severity: {severity}")
        lines.append(f"# Generated: {generated}")
        lines.append(f"# Platform: {playbook_ir['target_platform']}")
        lines.append(f"# Total Steps: {total}")
        lines.append(f"# Mapped: {playbook_ir['mapped_steps']}/{total}")
        lines.append("# ============================================")
        lines.append("")
        lines.append("$ErrorActionPreference = 'Continue'")
        lines.append("")

        # 각 step
        for step in playbook_ir["steps"]:
            step_num = step["step"]
            tid = step["technique_id"]
            tname = step["technique_name"]
            tactic = step["tactic"]
            executor = step["executor"]
            command = step["command"]
            cleanup = step["cleanup_command"]
            elevation = step["elevation_required"]

            lines.append(f"# {'='*50}")
            lines.append(f"# Step {step_num}/{total}: {tid} - {tname}")
            lines.append(f"# Tactic: {tactic}")
            if step.get("test_name"):
                lines.append(f"# Test: {step['test_name']}")
            if elevation:
                lines.append("# ** Elevation Required **")
            lines.append(f"# {'='*50}")
            lines.append("")
            lines.append(
                f'Write-Host "[Step {step_num}/{total}] ' f'{tid} - {tname}" -ForegroundColor Cyan'
            )
            lines.append("")

            if not step.get("mapped"):
                lines.append(
                    "Write-Host '[UNMAPPED] 템플릿 없음 - 수동 실행 필요' -ForegroundColor Yellow"
                )
            else:
                # executor가 powershell/command_prompt인 경우 직접 실행
                if executor in ("powershell", "command_prompt"):
                    for cmd_line in command.strip().split("\n"):
                        cmd_line = cmd_line.strip()
                        if cmd_line:
                            lines.append(cmd_line)
                else:
                    lines.append(f"# Executor: {executor}")
                    lines.append("# Command:")
                    for cmd_line in command.strip().split("\n"):
                        lines.append(f"#   {cmd_line.strip()}")

            lines.append("")

            # Cleanup
            if cleanup:
                lines.append(f"# Cleanup for Step {step_num}:")
                for cmd_line in cleanup.strip().split("\n"):
                    cmd_line = cmd_line.strip()
                    if cmd_line:
                        lines.append(f"# {cmd_line}")
                lines.append("")

            lines.append("")

        # 완료 메시지
        lines.append(f'Write-Host "Playbook 실행 완료: {name}" -ForegroundColor Green')
        lines.append("")

        return "\n".join(lines)
