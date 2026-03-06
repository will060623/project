"""Playbook IR → Python 스크립트 (.py) 변환."""

from typing import Any

from .base import BaseExporter


class PythonExporter(BaseExporter):
    """Playbook IR을 Python 스크립트로 변환."""

    def export(self, playbook_ir: dict[str, Any]) -> str:
        lines = []
        name = playbook_ir["playbook_name"]
        total = playbook_ir["total_steps"]
        severity = playbook_ir["severity"]
        generated = playbook_ir["generated_at"]
        platform = playbook_ir["target_platform"]

        # 헤더
        lines.append('"""')
        lines.append(f"Playbook: {name}")
        lines.append(f"Severity: {severity}")
        lines.append(f"Generated: {generated}")
        lines.append(f"Platform: {platform}")
        lines.append(f"Total Steps: {total}")
        lines.append(f"Mapped: {playbook_ir['mapped_steps']}/{total}")
        lines.append('"""')
        lines.append("")
        lines.append("import subprocess")
        lines.append("import sys")
        lines.append("import os")
        lines.append("")
        lines.append("")
        lines.append(
            "def run_command(step_num, total, technique, name, command, executor='powershell', elevation=False):"
        )
        lines.append('    """단일 공격 step 실행."""')
        lines.append('    print(f"[Step {step_num}/{total}] {technique} - {name}")')
        lines.append("    if not command or command.startswith('#'):")
        lines.append("        print('  [SKIP] 수동 실행 필요')")
        lines.append("        return")
        lines.append("    try:")
        lines.append("        if executor in ('powershell', 'command_prompt'):")
        lines.append("            if sys.platform == 'win32':")
        lines.append("                if executor == 'powershell':")
        lines.append("                    result = subprocess.run(")
        lines.append(
            "                        ['powershell', '-ExecutionPolicy', 'Bypass', '-Command', command],"
        )
        lines.append("                        capture_output=True, text=True, timeout=120")
        lines.append("                    )")
        lines.append("                else:")
        lines.append("                    result = subprocess.run(")
        lines.append("                        ['cmd', '/c', command],")
        lines.append("                        capture_output=True, text=True, timeout=120")
        lines.append("                    )")
        lines.append("            else:")
        lines.append("                print(f'  [SKIP] {executor}는 Windows 전용')")
        lines.append("                return")
        lines.append("        elif executor in ('bash', 'sh'):")
        lines.append("            result = subprocess.run(")
        lines.append("                ['bash', '-c', command],")
        lines.append("                capture_output=True, text=True, timeout=120")
        lines.append("            )")
        lines.append("        else:")
        lines.append("            print(f'  [SKIP] 지원하지 않는 executor: {executor}')")
        lines.append("            return")
        lines.append("        if result.returncode == 0:")
        lines.append("            print('  [OK]')")
        lines.append("        else:")
        lines.append("            print(f'  [WARN] Return code: {result.returncode}')")
        lines.append("            if result.stderr:")
        lines.append("                print(f'  stderr: {result.stderr[:200]}')")
        lines.append("    except subprocess.TimeoutExpired:")
        lines.append("        print('  [TIMEOUT]')")
        lines.append("    except Exception as e:")
        lines.append("        print(f'  [ERROR] {e}')")
        lines.append("")
        lines.append("")
        lines.append("def main():")
        lines.append('    print("=" * 60)')
        lines.append(f'    print("Playbook: {name}")')
        lines.append(f'    print("Severity: {severity}")')
        lines.append(f'    print("Steps: {total}")')
        lines.append('    print("=" * 60)')
        lines.append("    print()")
        lines.append("")

        # 각 step
        for step in playbook_ir["steps"]:
            step_num = step["step"]
            tid = step["technique_id"]
            tname = step["technique_name"]
            executor = step["executor"]
            command = step["command"]
            elevation = step["elevation_required"]

            # 명령어를 이스케이프
            escaped_cmd = command.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

            lines.append(f"    # Step {step_num}: {tid} - {tname}")
            lines.append("    run_command(")
            lines.append(f"        step_num={step_num}, total={total},")
            lines.append(f'        technique="{tid}",')
            lines.append(f'        name="{tname}",')
            lines.append(f'        command="{escaped_cmd}",')
            lines.append(f'        executor="{executor}",')
            lines.append(f"        elevation={elevation},")
            lines.append("    )")
            lines.append("    print()")
            lines.append("")

        lines.append(f'    print("Playbook 실행 완료: {name}")')
        lines.append("")
        lines.append("")
        lines.append('if __name__ == "__main__":')
        lines.append("    main()")
        lines.append("")

        return "\n".join(lines)
