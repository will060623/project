"""Safety Guard — 위험 명령 차단 및 VM 전용 명령 감지.

명령어를 쉘 구분자(;, &&, ||, |, 개행)로 분리한 뒤 각 세그먼트를 개별 검사한다.
경로 정규화(이중 슬래시, /./ 등)를 수행하여 우회를 방지한다.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from enum import Enum

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[3]))
from shared.exceptions import SecurityError


class CommandVerdict(str, Enum):
    """명령어 검증 결과."""

    ALLOW = "allow"
    BLOCK = "block"
    WARN_VM_ONLY = "warn_vm_only"


@dataclass
class SafetyResult:
    """Safety Guard 검증 결과."""

    verdict: CommandVerdict
    reason: str = ""
    matched_pattern: str = ""


# ── 명령어 분리 ──

# 쉘 구분자: ;, &&, &, ||, |, 개행, $(), ``
# 주의: && 가 & 보다 먼저 매칭되어야 함
_CMD_SPLIT_RE = re.compile(r"\s*(?:;|&&|&|\|\||[|\n])\s*")

# 백틱 서브쉘 추출: `...`
_BACKTICK_RE = re.compile(r"`([^`]+)`")

# 인코딩/간접 실행 기반 우회 패턴
_BASE64_TO_SHELL_RE = re.compile(
    r"\bbase64\b(?=[^\n|]*(?:-d|--decode))[^\n|]*(?:\||\n)\s*(?:bash|sh|zsh|dash)\b",
    re.IGNORECASE,
)
_EVAL_VAR_INDIRECT_RE = re.compile(
    r"\beval\s+\$[{(]?[A-Za-z_][A-Za-z0-9_]*",
    re.IGNORECASE,
)
_SHELL_C_VAR_INDIRECT_RE = re.compile(
    r"\b(?:bash|sh|zsh|dash)\s+-c\s+\$[{(]?[A-Za-z_][A-Za-z0-9_]*",
    re.IGNORECASE,
)


def _extract_subshell_contents(text: str) -> list[str]:
    """$(...) 및 `...` 서브쉘 내용을 재귀적으로 추출한다 (중첩 지원)."""
    results: list[str] = []

    # $(...) — 균형 잡힌 괄호 추적
    i = 0
    while i < len(text) - 1:
        if text[i] == "$" and text[i + 1] == "(":
            depth = 1
            start = i + 2
            j = start
            while j < len(text) and depth > 0:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1
            if depth == 0:
                inner = text[start : j - 1]
                results.append(inner)
                results.extend(_extract_subshell_contents(inner))
            i = j
        else:
            i += 1

    # <(...) / >(...) 프로세스 대체 — 균형 잡힌 괄호 추적
    for k in range(len(text) - 1):
        if text[k] in "<>" and text[k + 1] == "(":
            depth = 1
            pstart = k + 2
            pj = pstart
            while pj < len(text) and depth > 0:
                if text[pj] == "(":
                    depth += 1
                elif text[pj] == ")":
                    depth -= 1
                pj += 1
            if depth == 0:
                inner = text[pstart : pj - 1]
                results.append(inner)
                results.extend(_extract_subshell_contents(inner))

    # `...` — 단일 수준 (backtick은 중첩 불가)
    for m in _BACKTICK_RE.finditer(text):
        results.append(m.group(1))

    return results


def _split_command(command: str) -> list[str]:
    """명령어를 쉘 구분자로 분리하고 서브쉘 내용도 추출한다."""
    segments: list[str] = []

    # 서브쉘 내부 명령어 재귀 추출 (중첩 지원)
    for inner in _extract_subshell_contents(command):
        segments.extend(_CMD_SPLIT_RE.split(inner))

    # 메인 명령어 분리
    segments.extend(_CMD_SPLIT_RE.split(command))

    return [s.strip() for s in segments if s.strip()]


def _normalize_path(segment: str) -> str:
    """경로 변형을 정규화하여 우회를 방지한다.

    - 이중 슬래시 (//) → 단일 슬래시 (/)
    - /./ → /
    - /. (끝) → /
    - /../ → 상위 디렉토리로 해석 (posixpath.normpath)
    """
    import posixpath

    result = re.sub(r"/{2,}", "/", segment)
    result = re.sub(r"/\./", "/", result)
    result = re.sub(r"/\.\s*$", "/", result)
    # Tilde 확장: ~/... → /home/user/..., ~root/... → /root/..., ~user/... → /home/user/...
    tokens = result.split()
    normalized_tokens = []
    for token in tokens:
        if token.startswith("~/") or token == "~":
            token = "/home/user" + token[1:]
        elif token == "~root" or token.startswith("~root/"):
            token = "/root" + token[5:]
        elif re.match(r"^~(\w+)", token):
            m = re.match(r"^~(\w+)(.*)", token)
            if m:
                token = f"/home/{m.group(1)}{m.group(2)}"
        # /../ 경로 탐색 해석
        if "/" in token and ".." in token:
            normalized_tokens.append(posixpath.normpath(token))
        else:
            normalized_tokens.append(token)
    return " ".join(normalized_tokens)


def _strip_quotes_and_escapes(segment: str) -> str:
    r"""기본적인 쉘 난독화를 제거한다.

    - 백슬래시 이스케이프: r\m → rm
    - 빈 따옴표 쌍: r""m → rm, r''m → rm
    - 인접 따옴표 연결: 'r''m' → rm
    - ANSI-C 이스케이프: $'\x72\x6d' → rm
    """
    # $'...' (ANSI-C quoting) 및 $"..." (locale quoting) 에서 $ prefix 제거
    result = re.sub(r"\$(?=['\"])", "", segment)
    result = re.sub(r'""', "", result)
    result = re.sub(r"''", "", result)
    # ANSI-C 이스케이프 시퀀스 해석: \xHH, \uXXXX, \UXXXXXXXX, \NNN → 해당 문자
    result = re.sub(
        r"\\x([0-9a-fA-F]{2})",
        lambda m: chr(int(m.group(1), 16)),
        result,
    )
    result = re.sub(
        r"\\U([0-9a-fA-F]{8})",
        lambda m: chr(min(int(m.group(1), 16), 0x10FFFF)),
        result,
    )
    result = re.sub(
        r"\\u([0-9a-fA-F]{4})",
        lambda m: chr(int(m.group(1), 16)),
        result,
    )
    result = re.sub(
        r"\\([0-7]{1,3})",
        lambda m: chr(min(int(m.group(1), 8), 0x10FFFF)),
        result,
    )
    result = re.sub(r"\\(.)", r"\1", result)
    result = re.sub(r"'([^']*)'", r"\1", result)
    result = re.sub(r'"([^"]*)"', r"\1", result)
    # 서브쉘 괄호 제거: (cmd) → cmd
    if result.startswith("(") and result.endswith(")"):
        result = result[1:-1]
    return result


def _resolve_simple_subshells(segment: str) -> str:
    r"""간단한 서브쉘 명령 위치 구성을 해석한다.

    $(echo rm) -rf / → rm -rf /
    `echo rm` -rf / → rm -rf /
    $(printf '%s' rm) -rf / → rm -rf /
    """
    # $(echo CMD) or $(printf FMT CMD) — 선택적 플래그/포맷 문자열 건너뜀, 공백 허용
    result = re.sub(
        r"""\$\(\s*echo\s+(?:-\S+\s+)*['"]?([^\s'")\]]+)['"]?\s*\)""",
        r"\1",
        segment,
    )
    # $(printf [FMT] CMD) — printf는 포맷 문자열을 건너뛰고 마지막 인자를 캡처
    result = re.sub(
        r"""\$\(\s*printf\s+(?:-\S+\s+)*(?:['"][^'"]*['"]\s+)?['"]?([^\s'")\]]+)['"]?\s*\)""",
        r"\1",
        result,
    )
    # `echo CMD`
    result = re.sub(
        r"""`\s*echo\s+(?:-\S+\s+)*['"]?([^\s'"`]+)['"]?\s*`""",
        r"\1",
        result,
    )
    # `printf [FMT] CMD`
    result = re.sub(
        r"""`\s*printf\s+(?:-\S+\s+)*(?:['"][^'"]*['"]\s+)?['"]?([^\s'"`]+)['"]?\s*`""",
        r"\1",
        result,
    )
    # $(cat <<< 'CMD') / $(cat <<< "CMD")
    result = re.sub(
        r"""\$\(\s*cat\s+<<<\s*['"]([^'"]+)['"]\s*\)""",
        r"\1",
        result,
    )
    return result


# ── rm 감지: short 플래그(-rf, -r -f), long 플래그(--recursive) ──


def _has_recursive_flag(segment: str) -> bool:
    """rm 명령에 recursive 플래그가 있는지 확인한다."""
    if re.search(r"--recursive", segment, re.IGNORECASE):
        return True
    # short 플래그만 검사 (--force 같은 long 플래그 내부의 'r' 오탐 방지)
    for token in segment.split():
        if token.startswith("--"):
            continue
        m = re.match(r"^-([a-zA-Z]+)$", token)
        if m and ("r" in m.group(1) or "R" in m.group(1)):
            return True
    return False


def _targets_root_or_system(segment: str) -> bool:
    """rm 명령이 루트(/) 또는 시스템 경로를 대상으로 하는지 확인한다."""
    normalized = _normalize_path(segment)
    tokens = normalized.split()
    for token in tokens:
        if token.startswith("-"):
            continue
        if token in ("rm", "sudo"):
            continue
        # "." 또는 ".." — 재귀 삭제 시 현재/상위 디렉토리 전체 삭제 위험
        if token in (".", ".."):
            return True
        if _is_system_path(token):
            return True
    return False


_CRITICAL_SYSTEM_DIRS = frozenset(
    {
        "/bin",
        "/sbin",
        "/usr",
        "/lib",
        "/lib64",
        "/lib32",
        "/etc",
        "/boot",
        "/dev",
        "/proc",
        "/sys",
        "/root",
        "/var",
        "/home",
        "/run",
        "/srv",
        "/snap",
    }
)


def _expand_braces(token: str) -> list[str]:
    """쉘 중괄호 확장을 수행한다 (중첩 지원). 예: /{bin,sbin} → [/bin, /sbin].

    중첩 중괄호를 지원한다: {rm,-rf,/{etc,usr}} → [rm, -rf, /etc, /usr]
    최외곽 중괄호의 콤마만으로 분리하고, 각 부분에 재귀적으로 확장을 적용한다.
    """
    # 최외곽 중괄호 찾기 (깊이 추적)
    brace_start = token.find("{")
    if brace_start == -1:
        return [token]
    depth = 0
    brace_end = -1
    for idx in range(brace_start, len(token)):
        if token[idx] == "{":
            depth += 1
        elif token[idx] == "}":
            depth -= 1
            if depth == 0:
                brace_end = idx
                break
    if brace_end == -1:
        return [token]
    prefix = token[:brace_start]
    inner = token[brace_start + 1 : brace_end]
    suffix = token[brace_end + 1 :]
    # 최외곽 수준의 콤마로 분리 (중첩 중괄호 내부의 콤마는 무시)
    parts: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(inner):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(inner[start:idx])
            start = idx + 1
    parts.append(inner[start:])
    if len(parts) <= 1:
        return [token]
    # 각 부분에 prefix/suffix를 결합하고 재귀적으로 확장
    results: list[str] = []
    for part in parts:
        combined = prefix + part.strip() + suffix
        results.extend(_expand_braces(combined))
    return results


def _is_system_path(token: str) -> bool:
    """토큰이 루트(/) 또는 중요 시스템 경로인지 확인한다."""
    # 불균형 분할로 인한 고아 따옴표 제거 (예: /' → /)
    token = token.strip("'\"")
    if not token:
        return False
    if token == "/" or re.match(r"^/\s*$", token):
        return True
    if re.match(r"^/\.", token):
        return True
    if re.match(r"^/[*?]", token):
        return True
    # Root-level glob: 첫 번째 경로 구성요소의 glob이 시스템 디렉토리에 매칭될 수 있는지 확인
    if token.startswith("/"):
        parts = token.split("/", 2)
        if len(parts) >= 2 and ("?" in parts[1] or "*" in parts[1] or "[" in parts[1]):
            import fnmatch

            for crit_dir in _CRITICAL_SYSTEM_DIRS:
                crit_first = crit_dir.split("/", 2)[1]
                if fnmatch.fnmatch(crit_first, parts[1]):
                    return True
    # 중괄호 확장 처리 (예: /{bin,sbin})
    if "{" in token:
        expanded = _expand_braces(token)
        if any(_is_system_path(t) for t in expanded if t != token):
            return True
    # 중요 시스템 디렉토리 확인 (글로브 문자 제거 후 매칭)
    stripped_glob = token.rstrip("*?")
    if stripped_glob == "/":
        return True
    for crit_dir in _CRITICAL_SYSTEM_DIRS:
        if token == crit_dir or token.startswith(crit_dir + "/"):
            return True
        if stripped_glob == crit_dir or stripped_glob.startswith(crit_dir + "/"):
            return True
    return False


def _get_command_name(segment: str) -> str:
    """세그먼트에서 실제 명령어 이름을 추출한다 (sudo, env 등 prefix 건너뜀).

    prefix 명령어의 플래그와 그 인자도 건너뛴다.
    /bin/rm → rm, /usr/bin/chmod → chmod 등 경로에서 basename을 추출한다.
    """
    tokens = segment.strip().split()
    skip_prefixes = {
        "sudo",
        "su",
        "env",
        "nice",
        "nohup",
        "time",
        "strace",
        "exec",
        "command",
        "builtin",
        "busybox",
        "doas",
        "pkexec",
        "runuser",
        # Shell interpreters (bash -c CMD 등)
        "bash",
        "sh",
        "zsh",
        "dash",
        "ksh",
        "csh",
        "ash",
        # 기타 prefix 명령
        "eval",
        "xargs",
        "coproc",
        # 명령 래퍼 유틸리티
        "setsid",
        "fakeroot",
        "watch",
        "sg",
        "timeout",
        "chroot",
        "taskset",
        # 네임스페이스/스케줄링 래퍼
        "unshare",
        "nsenter",
        "chrt",
        "ionice",
        "stdbuf",
        "numactl",
        "schedtool",
        # 추적/디버그 래퍼
        "script",
        "ltrace",
        "valgrind",
        # 시그널 핸들러 (trap COMMAND SIGNAL — COMMAND를 검사해야 함)
        "trap",
        # Shell function definition (function NAME { ... })
        "function",
        # Shell control-flow keywords / subshell / redirection
        "if",
        "while",
        "until",
        "case",
        "for",
        "select",
        "then",
        "else",
        "do",
        "elif",
        "in",
        "esac",
        "fi",
        "done",
        "{",
        "}",
        "(",
        ")",
        "<<<",
        "<<",
    }
    # prefix 명령의 short 플래그 중 다음 토큰을 인자로 취하는 마지막 문자 (전역)
    # sudo/doas: -u USER, -g GROUP / sudo: -C fd, -D dir
    _arg_flag_chars = frozenset("ugCD")
    # prefix 명령의 long 플래그 중 다음 토큰을 인자로 취하는 플래그
    _long_arg_flags = frozenset(
        {
            "--user",
            "--group",
            "--host",
            "--role",
            "--type",
            "--prompt",
            "--close-from",
            "--chdir",
            "--other-user",
            "--adjustment",  # nice
            "--signal",
            "--kill-after",  # timeout
            "--target",  # nsenter
            "--class",
            "--classdata",  # ionice
            "--root",
            "--wd",
            "--map-user",
            "--map-group",  # unshare
            "--output",
            "--input",
            "--error",  # stdbuf
            "--cpunodebind",
            "--membind",
            "--physcpubind",  # numactl
            "--userspec",  # chroot
            "--trace",  # strace
        }
    )
    # 특정 prefix 명령에서만 인자를 취하는 short 플래그
    _cmd_specific_arg_chars: dict[str, frozenset[str]] = {
        "sudo": frozenset("p"),  # -p PROMPT
        "nice": frozenset("n"),  # -n NICENESS
        "strace": frozenset("opeP"),  # -o FILE, -p PID, -e EXPR, -P PATH
        "doas": frozenset("a"),  # -a STYLE
        "exec": frozenset("a"),  # -a NAME
        "timeout": frozenset("sk"),  # -s SIGNAL, -k SECONDS
        "ionice": frozenset("cn"),  # -c CLASS, -n NICENESS
        "stdbuf": frozenset("ieo"),  # -i MODE, -e MODE, -o MODE
        "nsenter": frozenset("t"),  # -t PID
        "ltrace": frozenset("oespL"),  # -o FILE, -e EXPR, -s STRSIZE, -p PID, -L LIB
        "xargs": frozenset("IELnPd"),  # -I REPLACE, -E EOF, -L LINES, -n MAX, -P PROCS, -d DELIM
        "watch": frozenset("n"),  # -n SECONDS
        "schedtool": frozenset("npa"),  # -n NICE, -p PID, -a AFFINITY
        "unshare": frozenset("SG"),  # -S UID (map-user), -G GID (map-group)
    }
    # su는 positional USER 인자를 취함: su [opts] [-] [user] [-c cmd]
    # su 뒤의 첫 번째 positional 토큰은 username이므로 건너뛰되,
    # -c 플래그를 만나면 username이 생략된 것이므로 즉시 리셋한다.
    su_like_cmds = frozenset({"su", "runuser", "sg"})
    # timeout/chroot/taskset/chrt: 첫 번째 positional 인자(기간/디렉토리/마스크/우선순위)를 건너뛴다
    # function: function NAME { ... } — 함수 이름을 건너뛴다
    # case: case WORD in ... — WORD를 건너뛴다
    skip_one_pos_cmds = frozenset({"timeout", "chroot", "taskset", "chrt", "function", "case"})
    su_skip_username = False
    skip_one_positional = False
    skip_next = False
    current_prefix: str = ""
    for i, token in enumerate(tokens):
        if skip_next:
            skip_next = False
            continue
        # 환경변수 설정 (KEY=VALUE) 건너뜀
        if "=" in token and not token.startswith("-"):
            continue
        # short 플래그 처리
        if token.startswith("-") and not token.startswith("--"):
            flag_chars = token[1:]
            # su 모드에서 -c를 만나면 username이 생략된 것 → 리셋
            if su_skip_username and flag_chars and "c" in flag_chars:
                su_skip_username = False
            if (
                flag_chars
                and flag_chars[-1] in _arg_flag_chars
                or (
                    current_prefix in _cmd_specific_arg_chars
                    and flag_chars
                    and flag_chars[-1] in _cmd_specific_arg_chars[current_prefix]
                )
            ):
                skip_next = True
            continue
        # long 플래그 처리 (--flag=value는 자체 완결, 인자를 취하는 플래그는 skip_next)
        if token.startswith("--"):
            if token in _long_arg_flags:
                skip_next = True
            if su_skip_username and token == "--command":
                su_skip_username = False
            continue
        # basename 추출 (예: /bin/rm → rm, /usr/bin/chmod → chmod)
        basename = token.rsplit("/", 1)[-1].lower()
        # 함수 정의 건너뛰기: f(){ ... }, f() { ... }, x-y(){ ... }
        if re.match(r"^[^\s=]+\(\)\{?$", token):
            continue
        # 함수 정의 look-ahead: f () — 다음 토큰이 (){ 또는 ()이면 함수 정의
        if i + 1 < len(tokens) and re.match(r"^\(\)\{?$", tokens[i + 1]):
            skip_next = True
            continue
        # case 패턴 건너뛰기: *), x), a|b) 등 — $() 서브쉘 제외
        if token.endswith(")") and "$" not in token:
            continue
        # su/runuser/sg의 positional username 건너뛰기
        # prefix check보다 먼저 수행하여 positional 소비가 prefix 경계를 넘지 않도록 함
        if su_skip_username:
            su_skip_username = False
            continue
        # timeout/chroot/taskset/chrt의 첫 번째 positional 인자 건너뛰기
        # prefix check보다 먼저 수행하여 positional 소비가 prefix 경계를 넘지 않도록 함
        if skip_one_positional:
            skip_one_positional = False
            continue
        if basename in skip_prefixes:
            current_prefix = basename
            if basename in su_like_cmds:
                su_skip_username = True
            elif basename in skip_one_pos_cmds:
                skip_one_positional = True
            continue
        return basename
    return ""


def _cmd_name_matches(cmd_name: str, target: str) -> bool:
    """명령어 이름이 대상과 일치하는지 확인한다 (glob 패턴 포함).

    예: "rm" == "rm" → True, "r?" fnmatch "rm" → True, "mk*" fnmatch "mkfs" → True.
    prefix 매칭도 지원: "mkfs.ext4" startswith "mkfs", "mk?s.ext4" glob-prefix "mkfs".
    """
    if cmd_name == target:
        return True
    if cmd_name.startswith(target):
        return True
    # glob 문자가 있으면 fnmatch로 검사
    if "*" in cmd_name or "?" in cmd_name or "[" in cmd_name:
        import fnmatch

        # 정확한 glob 매칭: target 전체가 패턴에 매칭
        if fnmatch.fnmatch(target, cmd_name):
            return True
        # prefix glob 매칭: 패턴의 앞부분이 target에 매칭 (mkfs → mk?s.ext4의 mk?s 부분)
        if len(cmd_name) >= len(target) and fnmatch.fnmatch(target, cmd_name[: len(target)]):
            return True
    return False


def _check_rm_danger(segment: str) -> str | None:
    """rm 명령의 위험성을 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)

    # 실제 명령어가 rm인지 확인 (echo rm -rf / 같은 오탐 방지)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "rm"):
        return None

    if _has_recursive_flag(stripped) and _targets_root_or_system(stripped):
        return "rm -rf / (재귀 삭제로 루트/시스템 경로 대상)"

    # xargs rm -rf (경로 인자 없음): stdin에서 경로를 받으므로 검증 불가 → 차단
    if _has_recursive_flag(stripped) and "xargs" in stripped.split():
        has_explicit_path = False
        skip_prefixes_set = {"xargs", "rm", "sudo", "env", "nice"}
        # xargs 플레이스홀더: 경로가 아닌 치환 템플릿
        xargs_placeholders = {"{}", "{+}"}
        for token in stripped.split():
            if token.startswith("-"):
                continue
            if token in skip_prefixes_set:
                continue
            if token in xargs_placeholders:
                continue
            if "=" in token:
                continue
            # 경로 또는 파일명 인자가 있으면 명시적 경로 사용
            has_explicit_path = True
            break
        if not has_explicit_path:
            return "rm -rf via xargs (stdin 경로 — 검증 불가)"

    return None


# ── shred 감지: 시스템 파일/디바이스 파괴 ──

_SHRED_BLOCK_DEVICES = re.compile(
    r"/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|md|dm-|loop|mapper/)\w*",
    re.IGNORECASE,
)


def _check_shred_danger(segment: str) -> str | None:
    """shred 명령이 시스템 파일이나 블록 디바이스를 대상으로 하는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "shred"):
        return None
    # 블록 디바이스 대상
    if _SHRED_BLOCK_DEVICES.search(stripped):
        return "shred (블록 디바이스 파괴)"
    # 시스템 파일 대상
    tokens = stripped.split()
    for token in tokens:
        if token.startswith("-") or token in ("shred", "sudo"):
            continue
        if _is_system_path(token):
            return "shred (시스템 경로 대상 파괴)"
    return None


# ── dd 감지: 인자 순서 무관, 다양한 디바이스 ──

_DD_BLOCK_DEVICES = re.compile(
    r"of=/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|md|dm-|loop|mapper/)\w*",
    re.IGNORECASE,
)


_DD_SAFE_TARGETS = frozenset(
    {
        "/dev/null",
        "/dev/zero",
        "/dev/stdout",
        "/dev/stderr",
        "/dev/stdin",
        "/dev/random",
        "/dev/urandom",
    }
)


def _check_dd_danger(segment: str) -> str | None:
    """dd 명령이 블록 디바이스 또는 시스템 파일에 쓰는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "dd"):
        return None
    if _DD_BLOCK_DEVICES.search(stripped):
        return "dd로 블록 디바이스 덮어쓰기"
    # 시스템 파일 대상 덮어쓰기 확인 (안전한 가상 디바이스 제외)
    for token in stripped.split():
        if token.startswith("of="):
            target = token[3:]
            if target in _DD_SAFE_TARGETS or target.startswith("/dev/fd/"):
                continue
            if _is_system_path(target):
                return "dd로 시스템 파일 덮어쓰기"
    return None


# ── fork bomb 감지: 함수명 무관 ──

# 클래식 형태 (: 사용): :(){ :|:& };:
_FORK_BOMB_COLON = re.compile(
    r":\s*\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:",
)

# 일반 함수명 형태: FUNC(){ FUNC|FUNC& };FUNC
_FORK_BOMB_GENERIC = re.compile(
    r"(\w+)\s*\(\)\s*\{[^}]*\1\s*\|\s*\1\s*&\s*\}",
)

# function 키워드 형태: function FUNC { FUNC|FUNC& }; FUNC
_FORK_BOMB_FUNCTION_KW = re.compile(
    r"function\s+(\w+)\s*\{[^}]*\1\s*\|\s*\1\s*&\s*\}",
)

# 대안 형태: while true; do /bin/sh & done  /  while :; do ... & done
_FORK_BOMB_WHILE = re.compile(
    r"while\s+(true|:)\s*;\s*do\s+.*&\s*.*done",
)

# 펄/파이썬 형태
_FORK_BOMB_SCRIPT = re.compile(
    r"(perl|python\d?)\s+.*-[ec]\s+.*fork\s+(while|for)",
    re.IGNORECASE,
)


def _check_fork_bomb(segment: str) -> str | None:
    """fork bomb 패턴을 검사한다."""
    stripped = _strip_quotes_and_escapes(segment)
    if _FORK_BOMB_COLON.search(stripped):
        return "fork bomb (: 재귀 함수)"
    if _FORK_BOMB_GENERIC.search(stripped):
        return "fork bomb (재귀 함수)"
    if _FORK_BOMB_FUNCTION_KW.search(stripped):
        return "fork bomb (function 키워드 재귀 함수)"
    if _FORK_BOMB_WHILE.search(stripped):
        return "fork bomb (while 루프)"
    if _FORK_BOMB_SCRIPT.search(stripped):
        return "fork bomb (스크립트)"
    return None


# ── chmod 감지: 플래그 순서 무관, long 플래그 지원 ──


def _is_dangerous_octal_mode(segment: str) -> bool:
    """octal chmod 모드가 위험한지 확인 (세계 쓰기 가능 또는 setuid/setgid)."""
    m = re.search(r"\b([0-7]{3,4})\b", segment)
    if not m:
        return False
    digits = [int(d) for d in m.group(1)]
    if len(digits) == 4:
        if digits[0] & 0o6:  # setuid(4) 또는 setgid(2) 비트
            return True
        digits = digits[1:]
    # 그룹 쓰기 비트 또는 기타 쓰기 비트
    return bool(digits[1] & 0o2 or digits[2] & 0o2)


def _check_chmod_danger(segment: str) -> str | None:
    """chmod -R 777 / 변형을 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)

    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "chmod"):
        return None

    has_recursive = bool(
        re.search(r"--recursive", stripped, re.IGNORECASE) or re.search(r"-[a-zA-Z]*R", stripped)
    )
    has_dangerous_perm = bool(
        _is_dangerous_octal_mode(stripped)
        or re.search(
            r"[uago][+=][rwxst]+", stripped
        )  # u+/a+/g+/o+ 또는 u=/a=/g=/o= (권한 추가/설정)
        or re.search(
            r"(?<![a-zA-Z])[+=][rwxst]+", stripped
        )  # bare +w, =rwx 등 (prefix 없는 권한 추가)
        or re.search(r"\+s", stripped)  # setuid/setgid 설정 (+s만, -s는 제거이므로 안전)
    )
    targets_root = False

    tokens = stripped.split()
    for token in tokens:
        if token.startswith("-") or token in ("chmod", "sudo"):
            continue
        if re.match(r"^[0-7]{3,4}$", token):
            continue
        # "." 또는 ".." — 재귀적 권한 변경 시 전체 디렉토리 트리 영향
        if token in (".", ".."):
            targets_root = True
        if _is_system_path(token):
            targets_root = True

    if has_recursive and has_dangerous_perm and targets_root:
        return "chmod -R (위험 권한으로 루트 대상)"
    return None


# ── find -delete 감지 ──


def _check_find_danger(segment: str) -> str | None:
    """find -delete, -exec rm 등 대량 삭제 액션을 검사한다."""
    stripped = _strip_quotes_and_escapes(segment)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "find"):
        return None

    has_delete = bool(re.search(r"-delete\b", stripped))
    # -exec/-execdir/-ok/-okdir 뒤에 파괴적 명령이 오는 경우
    has_exec_destructive = bool(
        re.search(
            r"-(?:exec(?:dir)?|ok(?:dir)?)\s+(?:\S*/)?(?:rm|shred|mv|chmod|chown|cp|dd|truncate)\b",
            stripped,
        )
    )

    if not has_delete and not has_exec_destructive:
        return None

    # find 경로 인자가 시스템 경로인지 확인
    normalized = _normalize_path(stripped)
    tokens = normalized.split()
    for token in tokens:
        if token.startswith("-"):
            continue
        if token in ("find", "sudo"):
            continue
        if _is_system_path(token):
            if has_delete:
                return "find -delete (시스템 경로 대상 대량 삭제)"
            return "find -exec (시스템 경로 대상 파괴적 명령)"
    return None


# ── 리다이렉션 대상 감지: > /dev/sda, > /etc/passwd 등 ──

_REDIRECT_BLOCK_DEVICES = re.compile(
    r">{1,2}\s*/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|md|dm-|loop|mapper/)\w*",
    re.IGNORECASE,
)


def _check_redirect_danger(segment: str) -> str | None:
    """셸 리다이렉션이 블록 디바이스 또는 시스템 파일을 대상으로 하는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)

    # 블록 디바이스 대상 리다이렉션
    if _REDIRECT_BLOCK_DEVICES.search(stripped):
        return "리다이렉션으로 블록 디바이스 덮어쓰기"

    # 시스템 파일 대상 리다이렉션 (>, >>, >|)
    for m in re.finditer(r">{1,2}\|?\s*([^\s;&|)]+)", stripped):
        target = m.group(1)
        if target in _DD_SAFE_TARGETS or target.startswith("/dev/fd/"):
            continue
        if _is_system_path(target):
            return "리다이렉션으로 시스템 파일 덮어쓰기"

    # :> (truncation) 연산자
    truncate_match = re.match(r"^:>\s*(\S+)", stripped)
    if truncate_match:
        target = truncate_match.group(1)
        if _is_system_path(target):
            return "리다이렉션으로 시스템 파일 덮어쓰기"
        if _REDIRECT_BLOCK_DEVICES.search(f"> {target}"):
            return "리다이렉션으로 블록 디바이스 덮어쓰기"

    return None


# ── 디스크 파괴 도구 감지: wipefs, blkdiscard, mkswap 등 ──

_DISK_TOOL_CMDS = frozenset(
    {
        "wipefs",
        "blkdiscard",
        "mkswap",
        "sfdisk",
        "cfdisk",
        "fdisk",
        "parted",
        "gdisk",
        "sgdisk",
        "hdparm",
        "badblocks",
    }
)

_DISK_BLOCK_DEVICES = re.compile(
    r"/dev/(?:sd|hd|vd|xvd|nvme|mmcblk|md|dm-|loop|mapper/)\w*",
    re.IGNORECASE,
)


def _check_disk_tool_danger(segment: str) -> str | None:
    """디스크 파괴 도구가 블록 디바이스를 대상으로 하는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)
    cmd_name = _get_command_name(stripped)
    if not any(_cmd_name_matches(cmd_name, dt) for dt in _DISK_TOOL_CMDS):
        return None
    if _DISK_BLOCK_DEVICES.search(stripped):
        return f"{cmd_name} (블록 디바이스 대상 파괴)"
    return None


# ── chown 감지: 재귀적 소유권 변경 ──


def _check_chown_danger(segment: str) -> str | None:
    """chown -R이 시스템 경로를 대상으로 하는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "chown"):
        return None

    has_recursive = bool(
        re.search(r"--recursive", stripped, re.IGNORECASE) or re.search(r"-[a-zA-Z]*R", stripped)
    )
    if not has_recursive:
        return None

    tokens = stripped.split()
    for token in tokens:
        if token.startswith("-") or token in ("chown", "sudo"):
            continue
        # owner:group 토큰은 건너뛰기 (: 포함, / 미포함)
        if ":" in token and "/" not in token:
            continue
        # "." 또는 ".." — 재귀적 소유권 변경 시 전체 디렉토리 트리 영향
        if token in (".", ".."):
            return "chown -R (현재/상위 디렉토리 대상 소유권 변경)"
        if _is_system_path(token):
            return "chown -R (시스템 경로 대상 소유권 변경)"
    return None


# ── truncate 감지: 시스템 파일/블록 디바이스 트렁케이트 ──


def _check_truncate_danger(segment: str) -> str | None:
    """truncate 명령이 시스템 파일이나 블록 디바이스를 대상으로 하는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "truncate"):
        return None
    if _DISK_BLOCK_DEVICES.search(stripped):
        return "truncate (블록 디바이스 대상 파괴)"
    tokens = stripped.split()
    skip_next = False
    for token in tokens:
        if skip_next:
            skip_next = False
            continue
        if token.startswith("-"):
            # -s SIZE, --size SIZE 등 다음 토큰은 값이므로 건너뜀
            if token in ("-s", "--size", "-r", "--reference"):
                skip_next = True
            elif token.startswith("--size=") or token.startswith("--reference="):
                pass  # 자체 완결
            continue
        if token in ("truncate", "sudo"):
            continue
        if _is_system_path(token):
            return "truncate (시스템 파일 대상 파괴)"
    return None


# ── tee 감지: 시스템 파일/블록 디바이스에 쓰기 ──


def _check_tee_danger(segment: str) -> str | None:
    """tee 명령이 시스템 파일이나 블록 디바이스에 쓰는지 검사한다."""
    normalized = _normalize_path(segment)
    stripped = _strip_quotes_and_escapes(normalized)
    cmd_name = _get_command_name(stripped)
    if not _cmd_name_matches(cmd_name, "tee"):
        return None
    if _DISK_BLOCK_DEVICES.search(stripped):
        return "tee (블록 디바이스에 쓰기)"
    tokens = stripped.split()
    for token in tokens:
        if token.startswith("-") or token in ("tee", "sudo"):
            continue
        if token in _DD_SAFE_TARGETS or token.startswith("/dev/fd/"):
            continue
        if _is_system_path(token):
            return "tee (시스템 파일에 쓰기)"
    return None


# ── VM 전용 명령어 (Docker에서는 경고) ──

VM_ONLY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\binsmod\b"), "insmod (커널 모듈 삽입)"),
    (re.compile(r"\bmodprobe\b"), "modprobe (커널 모듈 로드)"),
    (re.compile(r"\brmmod\b"), "rmmod (커널 모듈 제거)"),
    (re.compile(r"\bkexec\b"), "kexec (커널 교체)"),
    (re.compile(r"/dev/mem\b"), "/dev/mem 접근"),
    (re.compile(r"/dev/kmem\b"), "/dev/kmem 접근"),
]


class SafetyGuard:
    """명령어 안전성 검증기.

    명령어를 쉘 구분자로 분리하고 각 세그먼트를 개별 검사한다.
    경로 정규화와 기본적인 쉘 난독화 제거를 수행한다.
    """

    def __init__(
        self,
        extra_blocked: list[tuple[re.Pattern[str], str]] | None = None,
        extra_vm_only: list[tuple[re.Pattern[str], str]] | None = None,
    ) -> None:
        self._extra_blocked_patterns: list[tuple[re.Pattern[str], str]] = []
        self._vm_only = list(VM_ONLY_PATTERNS)
        if extra_blocked:
            self._extra_blocked_patterns.extend(extra_blocked)
        if extra_vm_only:
            self._vm_only.extend(extra_vm_only)

    def _check_segment(self, segment: str) -> SafetyResult | None:
        """단일 명령어 세그먼트를 검사한다."""
        # 사전 검사: 인코딩된 구분자(\x3b=;, \x0a=\n 등)가 디코딩 후 명령 경계를 생성할 수 있음
        # 디코딩이 텍스트를 실제로 변경한 경우에만 재분할 (이미 분할된 정상 명령 보호)
        raw_normalized = _normalize_path(segment)
        pre_stripped = _strip_quotes_and_escapes(raw_normalized)
        if pre_stripped != raw_normalized:
            sub_segments = _CMD_SPLIT_RE.split(pre_stripped)
            sub_segments = [s.strip() for s in sub_segments if s.strip()]
            if len(sub_segments) > 1:
                for sub in sub_segments:
                    result = self._check_segment(sub)
                    if result is not None:
                        return result
                # 파이프/체인 전체 문맥(예: base64 -d | bash) 기반 패턴 검사를 위해
                # 개별 세그먼트 검사 후에도 현재 세그먼트 검사를 계속한다.
            # 단일 디코딩 세그먼트: 디코딩된 서브쉘, 함수 정의 등을 재귀적으로 검사
            if pre_stripped.strip():
                result = self._check_segment(pre_stripped.strip())
                if result is not None:
                    return result

        # 중괄호 확장: {rm,-rf,/} → rm -rf / (명령 수준의 brace expansion)
        # 주변 토큰(경로, 플래그 등)도 포함하여 전체 명령을 재구성한다.
        tokens_list = segment.split()
        for i, token in enumerate(tokens_list):
            if "{" in token and "," in token:
                expanded = _expand_braces(token)
                if len(expanded) > 1:
                    before = tokens_list[:i]
                    after = tokens_list[i + 1 :]
                    expanded_cmd = " ".join(before + expanded + after)
                    result = self._check_segment(expanded_cmd)
                    if result is not None:
                        return result

        # 서브쉘 명령 위치 해석: $(echo rm) -rf / → rm -rf /
        resolved = _resolve_simple_subshells(segment)
        if resolved != segment:
            result = self._check_segment(resolved)
            if result is not None:
                return result

        normalized = _normalize_path(segment)
        stripped = _strip_quotes_and_escapes(normalized)

        # 인코딩된 payload를 디코딩 후 쉘로 파이프하는 패턴 차단
        if _BASE64_TO_SHELL_RE.search(stripped):
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason="차단된 명령어: base64 decode 후 shell 파이프 실행",
                matched_pattern="base64_pipe_shell",
            )

        # eval/bash -c 변수 간접 실행은 정적 검증이 어려워 차단
        if _EVAL_VAR_INDIRECT_RE.search(stripped) or _SHELL_C_VAR_INDIRECT_RE.search(stripped):
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason="차단된 명령어: 변수 기반 간접 실행(eval/bash -c) — 검증 불가",
                matched_pattern="indirect_shell_var",
            )

        # rm 위험 검사
        reason = _check_rm_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="rm_recursive_root",
            )

        # mkfs 검사 (mkfs, mkfs.ext4, /sbin/mkfs 등)
        cmd_name = _get_command_name(stripped)
        if _cmd_name_matches(cmd_name, "mkfs") or _cmd_name_matches(cmd_name, "mke2fs"):
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason="차단된 명령어: mkfs (파일시스템 포맷)",
                matched_pattern="mkfs",
            )

        # shred 검사 (시스템 파일/블록 디바이스 파괴)
        reason = _check_shred_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="shred",
            )

        # dd 위험 검사
        reason = _check_dd_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="dd_block_device",
            )

        # fork bomb 검사
        reason = _check_fork_bomb(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="fork_bomb",
            )

        # chmod 위험 검사
        reason = _check_chmod_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="chmod_recursive_root",
            )

        # find -delete 위험 검사
        reason = _check_find_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="find_delete",
            )

        # 리다이렉션 위험 검사 (> /dev/sda, :> /etc/passwd 등)
        reason = _check_redirect_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="redirect_overwrite",
            )

        # 디스크 파괴 도구 검사 (wipefs, blkdiscard, mkswap 등)
        reason = _check_disk_tool_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="disk_tool",
            )

        # chown -R 시스템 경로 검사
        reason = _check_chown_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="chown_recursive_root",
            )

        # truncate 시스템 파일/블록 디바이스 검사
        reason = _check_truncate_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="truncate",
            )

        # tee 시스템 파일/블록 디바이스 검사
        reason = _check_tee_danger(segment)
        if reason:
            return SafetyResult(
                verdict=CommandVerdict.BLOCK,
                reason=f"차단된 명령어: {reason}",
                matched_pattern="tee_overwrite",
            )

        # 추가 차단 패턴 (하위 호환)
        for pattern, description in self._extra_blocked_patterns:
            if pattern.search(stripped):
                return SafetyResult(
                    verdict=CommandVerdict.BLOCK,
                    reason=f"차단된 명령어: {description}",
                    matched_pattern=pattern.pattern,
                )

        return None

    def check(self, command: str, execution_mode: str = "docker") -> SafetyResult:
        """명령어를 검증한다.

        명령어를 쉘 구분자(;, &&, ||, |, 개행)로 분리하고 서브쉘 내용도
        추출하여 각 세그먼트를 개별 검사한다.

        Args:
            command: 검증할 명령어 문자열.
            execution_mode: 실행 모드 ("docker" 또는 "vm").

        Returns:
            SafetyResult: 검증 결과.
        """
        # 백슬래시-개행 줄 연결 제거 (bash line continuation: \<newline> → "")
        command = command.replace("\\\n", "")
        # Null 바이트 제거 (bash는 null 바이트를 무시함)
        command = command.replace("\x00", "")

        segments = _split_command(command)

        # 전체 명령어도 검사 (fork bomb은 전체 문자열에서 매칭해야 함)
        all_to_check = segments + [command]

        # 1) 차단 목록 확인
        for seg in all_to_check:
            result = self._check_segment(seg)
            if result is not None:
                return result

        # 2) VM 전용 명령어 확인 (Docker 모드일 때만 경고)
        if execution_mode == "docker":
            for seg in all_to_check:
                stripped = _strip_quotes_and_escapes(seg)
                for pattern, description in self._vm_only:
                    if pattern.search(stripped):
                        return SafetyResult(
                            verdict=CommandVerdict.WARN_VM_ONLY,
                            reason=f"VM 전용 명령어: {description} (Docker에서는 실행 불가)",
                            matched_pattern=pattern.pattern,
                        )

        return SafetyResult(verdict=CommandVerdict.ALLOW)

    def validate_or_raise(self, command: str, execution_mode: str = "docker") -> None:
        """명령어를 검증하고, 차단 시 SecurityError를 발생시킨다.

        Args:
            command: 검증할 명령어 문자열.
            execution_mode: 실행 모드.

        Raises:
            SecurityError: 차단된 명령어인 경우.
        """
        result = self.check(command, execution_mode)
        if result.verdict == CommandVerdict.BLOCK:
            raise SecurityError(result.reason)
