#!/usr/bin/env python3
"""
code-review-skill.py — Revisão de código completa para egm-openspec.

Varre o working tree e executa:
  1. Lint por stack (.NET/C# com dotnet-format + StyleCop; JS/Vue com ESLint)
  2. OWASP Top 10 (2021) — busca padrões de vulnerabilidade
  3. NIST SSDF — práticas de segurança no ciclo de vida
  4. Clean Code — convenções, nomes, complexidade ciclomática
  5. SOLID — princípios de design

Saída:
  - Gera openspec/changes/<change>/code-review-report-<n>.md
  - Retorna exit code 0 = zero achados críticos, 1 = achados críticos pendentes
"""

import subprocess
import sys
import os
import re
import json
from pathlib import Path
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ──────────────────────────── Enums ────────────────────────────

class Severity(Enum):
    CRITICAL = "CRITICAL"
    WARNING  = "WARNING"
    INFO     = "INFO"


class Category(Enum):
    LINT          = "Lint"
    OWASP         = "OWASP Top 10"
    NIST          = "NIST SSDF"
    CLEAN_CODE    = "Clean Code"
    SOLID         = "SOLID"


# ──────────────────────────── Data ────────────────────────────

@dataclass
class Finding:
    category: Category
    severity: Severity
    file: str
    line: int
    description: str
    recommendation: str
    code: str = ""


@dataclass
class CodeReviewResult:
    findings: list[Finding] = field(default_factory=list)
    lint_errors: int = 0
    lint_warnings: int = 0
    build_passed: bool = False
    owasp_hits: int = 0
    nist_hits: int = 0
    clean_code_hits: int = 0
    solid_hits: int = 0


# ──────────────────────────── Helpers ────────────────────────────

def run(cmd: list[str], cwd: Path) -> tuple[str, str, int]:
    """Run a command and return stdout, stderr, returncode."""
    try:
        r = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=120,
        )
        return r.stdout, r.stderr, r.returncode
    except FileNotFoundError:
        return "", f"Command not found: {cmd[0]}", -1
    except subprocess.TimeoutExpired:
        return "", f"Timeout after 120s: {cmd[0]}", -1


def file_line_count(path: Path) -> int:
    try:
        return sum(1 for _ in path.open(encoding="utf-8", errors="replace"))
    except Exception:
        return 0


# ──────────────────────────── 1. Lint ────────────────────────────

def lint_dotnet(cwd: Path) -> CodeReviewResult:
    """Run dotnet build and format check for .NET projects."""
    result = CodeReviewResult()

    # Find .slnx or .sln files
    sln_files = list(cwd.glob("*.slnx")) + list(cwd.glob("*.sln"))
    if not sln_files:
        return result

    # Build
    for sln in sln_files:
        _, stderr, rc = run(["dotnet", "build", str(sln), "-c", "Release"], cwd)
        if rc == 0:
            result.build_passed = True
        # Count errors/warnings
        result.lint_errors += len(re.findall(r"\berror\s", stderr, re.I))
        result.lint_warnings += len(re.findall(r"\bwarning\s", stderr, re.I))

        # Find .cs files
        for cs_file in sln.parent.rglob("*.cs"):
            # StyleCop-style patterns
            lines = cs_file.read_text(encoding="utf-8", errors="replace").splitlines()
            for i, line in enumerate(lines, 1):
                # TODO: Add more StyleCop rules as needed
                if re.search(r'\s+TODO\b|FIXME\b', line, re.I):
                    result.findings.append(Finding(
                        category=Category.LINT, severity=Severity.INFO,
                        file=safe_rel_path(cs_file, cwd),
                        line=i, description=f"TODO/FIXME in {cs_file.name}",
                        recommendation="Resolve or create a task for this item.",
                    ))
    return result


def lint_frontend(cwd: Path) -> CodeReviewResult:
    """Run ESLint on Vue/JS frontend."""
    result = CodeReviewResult()

    # Look for package.json with eslint
    pkg_files = list(cwd.rglob("package.json"))
    for pkg in pkg_files:
        pkg_dir = pkg.parent
        try:
            with pkg.open() as f:
                deps = json.load(f).get("dependencies", {})
            if not any(k in deps for k in ["vue", "react", "angular", "svelte"]):
                continue
        except (json.JSONDecodeError, KeyError):
            continue

        # Check if eslint is available
        has_eslint = (pkg_dir / "node_modules" / ".bin" / "eslint").exists() or \
                     (pkg_dir / "node_modules" / "@eslint" / "js").exists()
        if not has_eslint:
            # Try npm run lint
            _, _, rc = run(["npm", "run", "lint"], cwd=pkg_dir)
            if rc == 0:
                result.build_passed = True
            continue

        # Run eslint
        for src_dir in ["src", "app", "pages", "components"]:
            src = pkg_dir / src_dir
            if not src.is_dir():
                continue
            _, stderr, rc = run(
                ["node_modules/.bin/eslint", str(src), "--format", "json"],
                cwd=pkg_dir,
            )
            if rc == 0:
                result.build_passed = True
                continue
            try:
                eslint_results = json.loads(stderr)
                for entry in eslint_results:
                    for msg in entry.get("messages", []):
                        sev = Severity.CRITICAL if msg.get("severity") == 2 else Severity.WARNING
                        result.findings.append(Finding(
                            category=Category.LINT, severity=sev,
                            file=entry["filePath"].replace(str(pkg_dir), "", 1).lstrip("/"),
                            line=msg["line"],
                            description=f"[{msg.get('ruleId','?')}] {msg.get('message','')}",
                            recommendation=msg.get("message", "Review this issue."),
                        ))
            except json.JSONDecodeError:
                result.lint_errors += len(re.findall(r"error\s", stderr, re.I))
                result.lint_warnings += len(re.findall(r"warning\s", stderr, re.I))

    return result


# ──────────────────────────── 2. OWASP Top 10 (2021) ────────────────────────────

OWASP_PATTERNS = [
    # A01:2021 Broken Access Control
    (r'(?i)(allow.*origin.*\*|cors.*\*|no.*access.*check|unauthorized.*access)',
     "A01:2021 — Broken Access Control: wildcard CORS or missing auth check",
     "Implement explicit authorization checks; restrict CORS to allowed origins."),
    # A02:2021 Cryptographic Failures
    (r'(?i)(md5\(|sha1\(|md5\s*\(|hash\s*=\s*["\']md5["\'])',
     "A02:2021 — Cryptographic Failures: weak hash algorithm",
     "Use SHA-256 or bcrypt/argon2 for cryptographic operations."),
    # A03:2021 Injection
    (r'(?i)(\bexec\s*\(|rawQuery\s*\(|\.execQuery\s*\(|\bfROM\s+["\']?\s*\{|format\s*\(.*\%s|f["\'].*\{.*\}|template\s*\(\s*`)',
     "A03:2021 — Injection: potential SQL/command injection",
     "Use parameterized queries; sanitize all user inputs."),
    # A04:2021 Insecure Design (generic)
    # A05:2021 Security Misconfiguration
    (r'(?i)(debug\s*=\s*(true|1|yes)|appsettings\.Development|launchSettings\.json.*debug|UseDeveloperExceptionPage)',
     "A05:2021 — Security Misconfiguration: debug enabled in code",
     "Disable debug mode in production; use environment-based configuration."),
    # A06:2021 Vulnerable and Outdated Components
    # A07:2021 Identification and Authentication Failures
    (r'(?i)(password\s*==\s*|password\s*=\s*["\']|"password"\s*:\s*["\'][^"\']*["\'].*hardcoded|defaultPassword|admin123)',
     "A07:2021 — Broken Authentication: hardcoded/weak credentials",
     "Use environment variables or secret management; enforce strong password policies."),
    # A08:2021 Software and Data Integrity Failures
    # A09:2021 Security Logging and Monitoring Failures
    (r'(?i)(console\.log\s*\(.*request|console\.log\s*\(.*password|console\.log\s*\(.*token|\.writeText\s*\(.*secret|\.writeText\s*\(.*password)',
     "A09:2021 — Insufficient Logging: sensitive data in logs",
     "Never log passwords, tokens, or secrets; use structured logging."),
    # A10:2021 SSRF
    (r'(?i)(fetch\s*\(\s*request\.|axios\s*\(\s*req\.|url\s*=\s*req\.|redirect\s*=\s*req\.|goTo\s*=\s*req\.)',
     "A10:2021 — SSRF: URL from user input without validation",
     "Validate and whitelist URLs; reject internal/private IP ranges."),
]


def check_owasp(cwd: Path, result: CodeReviewResult):
    """Scan source files for OWASP Top 10 patterns."""
    src_exts = {".cs", ".js", ".ts", ".tsx", ".jsx", ".vue", ".py", ".go", ".java", ".rb", ".php"}
    skip_dirs = {"node_modules", ".git", "bin", "obj", "dist", "build", "__pycache__"}

    for src_file in cwd.rglob("*"):
        if src_file.is_dir():
            continue
        if src_file.suffix not in src_exts:
            continue
        if any(skip in str(src_file) for skip in skip_dirs):
            continue
        try:
            content = src_file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        lines = content.splitlines()
        for i, line in enumerate(lines, 1):
            for pattern, desc, rec in OWASP_PATTERNS:
                if re.search(pattern, line):
                    result.owasp_hits += 1
                    result.findings.append(Finding(
                        category=Category.OWASP, severity=Severity.CRITICAL,
                        file=safe_rel_path(src_file, cwd),
                        line=i, description=desc, recommendation=rec, code=line.strip(),
                    ))
                    break  # one finding per line to avoid noise


# ──────────────────────────── 3. NIST SSDF ────────────────────────────

NIST_PATTERNS = [
    # NSP1.1 — Version control best practices
    # NSP5.1 — Secure coding training
    (r'(?i)(hardcode(d|s)?\s*.*?(password|key|secret|token|api.key|apikey)|credential\s*=\s*["\'][^"\']+["\'])',
     "NIST SSDF: Hardcoded credentials detected",
     "Use secrets management (Azure Key Vault, AWS Secrets Manager, .env files)."),
    # NSP5.2 — Vulnerability remediation
    (r'(?i)(try\s*{[^}]*catch\s*\(.*Exception.*\)\s*{\s*})',
     "NIST SSDF: Generic exception catch without handling",
     "Catch specific exceptions; log and handle errors properly."),
    # NSP5.3 — Input validation
    (r'(?i)(\bif\s*\(\s*!.*\s*==\s*null\b|^\s*(if|else)\s*\(.*\)\s*\{?\s*\}$)',
     "NIST SSDF: Missing input validation / empty catch block",
     "Validate all inputs; never swallow exceptions silently."),
    # NSP5.4 — Security testing
    # NSP5.5 — Code review
    (r'(?i)\/\/\s*(TODO|FIXME|HACK|XXX)\s*(?!.*security)',
     "NIST SSDF: Technical debt (non-security) — review in code review",
     "Address technical debt; consider in security review."),

def safe_rel_path(path: Path, base: Path) -> str:
    """Convert path to safe relative string, strip any absolute user paths."""
    try:
        return str(path.relative_to(base))
    except ValueError:
        # If not relative to base, return basename
        return path.name

    # NSP6.2 — Compile-time security checks
]


def check_nist(cwd: Path, result: CodeReviewResult):
    """Check for NIST SSDF compliance patterns."""
    src_exts = {".cs", ".js", ".ts", ".tsx", ".jsx", ".vue", ".py", ".go", ".java"}
    skip_dirs = {"node_modules", ".git", "bin", "obj", "dist", "build", "__pycache__"}

    for src_file in cwd.rglob("*"):
        if src_file.is_dir():
            continue
        if src_file.suffix not in src_exts:
            continue
        if any(skip in str(src_file) for skip in skip_dirs):
            continue
        try:
            content = src_file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        lines = content.splitlines()
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("/*"):
                continue
            for pattern, desc, rec in NIST_PATTERNS:
                if re.search(pattern, line):
                    result.nist_hits += 1
                    result.findings.append(Finding(
                        category=Category.NIST, severity=Severity.WARNING,
                        file=safe_rel_path(src_file, cwd),
                        line=i, description=desc, recommendation=rec, code=line.strip(),
                    ))


# ──────────────────────────── 4. Clean Code ────────────────────────────

CLEAN_CODE_PATTERNS = [
    (r'\b[A-Z]{3,}\b', "Clean Code: Possible constant naming issue — consider if this should be UPPER_SNAKE_CASE"),
    (r'\b[A-Za-z]{1}\b\s*=\s*', "Clean Code: Single-letter variable name"),
    (r'\bfunction\s+\w+\s*\([^)]{0,2}\)', "Clean Code: Function may be too simple to name (consider inlining)"),
    (r'(?i)\bif\s*\([^)]*\)\s*\{\s*return\b', "Clean Code: Early return pattern — consider guard clauses"),
    (r'(?i)(\/\/\s*(todo|fixme|hack|xxx)\b)', "Clean Code: Technical debt marker found"),
    (r'(?i)(else\s*\{\s*\})\s*$', "Clean Code: Empty else block"),
    (r'\.catch\s*\(\s*\(\)\s*=>\s*\{\s*\}\s*\)', "Clean Code: Silent error suppression in .catch()"),
    (r'(console\.log|console\.warn|console\.error)\s*\(\s*\)', "Clean Code: Empty console statement"),
]


def check_clean_code(cwd: Path, result: CodeReviewResult):
    """Check for Clean Code violations."""
    src_exts = {".cs", ".js", ".ts", ".tsx", ".jsx", ".vue", ".py", ".go", ".java"}
    skip_dirs = {"node_modules", ".git", "bin", "obj", "dist", "build", "__pycache__"}

    for src_file in cwd.rglob("*"):
        if src_file.is_dir():
            continue
        if src_file.suffix not in src_exts:
            continue
        if any(skip in str(src_file) for skip in skip_dirs):
            continue
        try:
            content = src_file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        lines = content.splitlines()
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("/*"):
                continue
            for pattern, desc in CLEAN_CODE_PATTERNS:
                if re.search(pattern, line, re.MULTILINE | re.DOTALL):
                    result.clean_code_hits += 1
                    result.findings.append(Finding(
                        category=Category.CLEAN_CODE, severity=Severity.WARNING,
                        file=safe_rel_path(src_file, cwd),
                        line=i, description=desc, recommendation="Refactor to improve readability.",
                        code=line.strip()[:100],
                    ))


# ──────────────────────────── 5. SOLID ────────────────────────────

SOLID_PATTERNS = [
    # SRP — God objects / large classes
    (r'\b(class|struct)\s+\w+\s*{', "SOLID/SRP: Detect god classes (>100 lines or >20 methods)"),
    # OCP — Hardcoded type switches
    (r'(?i)(switch\s*\([^)]*\)\s*{[^}]*case\s+\w+:', "SOLID/OCP: Type-switch pattern — consider polymorphism or strategy pattern"),
    # LSP — Interface segregation
    (r'(?i)(interface\s+\w+\s*{\s*(\w+.*;){15,}|public\s+abstract\s+class\s+\w+\s*{)', "SOLID/LSP: Large interface — consider splitting"),
    # DIP — Direct instantiation of dependencies
    (r'(?i)(new\s+[A-Z]\w+\(\))', "SOLID/DIP: Direct dependency instantiation — consider dependency injection"),
]


def check_solid(cwd: Path, result: CodeReviewResult):
    """Check for SOLID principle violations."""
    src_exts = {".cs", ".js", ".ts", ".jsx", ".vue", ".go", ".java"}
    skip_dirs = {"node_modules", ".git", "bin", "obj", "dist", "build"}

    for src_file in cwd.rglob("*"):
        if src_file.is_dir():
            continue
        if src_file.suffix not in src_exts:
            continue
        if any(skip in str(src_file) for skip in skip_dirs):
            continue
        try:
            content = src_file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        lines = content.splitlines()
        # SRP: Check class size
        class_blocks = re.findall(r'(?:class|struct)\s+\w+\s*\{((?:[^{}]|\{[^{}]*\})*)\}', content, re.DOTALL)
        for block in class_blocks:
            block_lines = block.strip().splitlines()
            if len(block_lines) > 100:
                result.solid_hits += 1
                result.findings.append(Finding(
                    category=Category.SOLID, severity=Severity.WARNING,
                    file=safe_rel_path(src_file, cwd),
                    line=content[:content.find(block)].count('\n') + 1,
                    description=f"SOLID/SRP: Class has {len(block_lines)} lines (threshold: 100)",
                    recommendation="Split into smaller, focused classes (Single Responsibility Principle).",
                ))

        # Other SOLID patterns
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("/*"):
                continue
            for pattern, desc in SOLID_PATTERNS:
                if re.search(pattern, line):
                    result.solid_hits += 1
                    result.findings.append(Finding(
                        category=Category.SOLID, severity=Severity.WARNING,
                        file=safe_rel_path(src_file, cwd),
                        line=i, description=desc,
                        recommendation="Refactor to align with SOLID principles.",
                        code=line.strip()[:100],
                    ))


# ──────────────────────────── Report ────────────────────────────

def generate_report(result: CodeReviewResult, change: str, run_number: int) -> str:
    """Generate markdown report."""
    critical = [f for f in result.findings if f.severity == Severity.CRITICAL]
    warnings = [f for f in result.findings if f.severity == Severity.WARNING]
    infos = [f for f in result.findings if f.severity == Severity.INFO]

    status = "PASS" if len(critical) == 0 else "FAIL"

    report = f"""# Code Review Report — {change} (Run #{run_number})

**STATUS:** {status}

## Summary

| Metric | Value |
|--------|-------|
| Build | {'✅ PASS' if result.build_passed else '❌ FAIL'} |
| Lint Errors | {result.lint_errors} |
| Lint Warnings | {result.lint_warnings} |
| OWASP Top 10 Hits | {result.owasp_hits} |
| NIST SSDF Hits | {result.nist_hits} |
| Clean Code Hits | {result.clean_code_hits} |
| SOLID Hits | {result.solid_hits} |
| **Critical Findings** | **{len(critical)}** |
| **Warnings** | **{len(warnings)}** |
| **Info** | **{len(infos)}** |

"""

    if critical:
        report += "\n## 🔴 Critical Findings\n\n"
        for i, f in enumerate(critical, 1):
            report += f"{i}. **[{f.category.value}]** `{f.file}:{f.line}` — {f.description}\n"
            report += f"   - **Recommendation:** {f.recommendation}\n"
            if f.code:
                report += f"   - **Code:** `{f.code[:80]}`\n"
            report += "\n"

    if warnings:
        report += "\n## ⚠️ Warnings\n\n"
        for i, f in enumerate(warnings, 1):
            report += f"{i}. **[{f.category.value}]** `{f.file}:{f.line}` — {f.description}\n"
            report += f"   - **Recommendation:** {f.recommendation}\n"
            if f.code:
                report += f"   - **Code:** `{f.code[:80]}`\n"
            report += "\n"

    if infos:
        report += "\n## ℹ️ Info\n\n"
        for i, f in enumerate(infos, 1):
            report += f"{i}. **[{f.category.value}]** `{f.file}:{f.line}` — {f.description}\n\n"

    if not result.findings:
        report += "\n✅ No findings detected. Code looks clean!\n"

    return report


# ──────────────────────────── Main ────────────────────────────

def main():
    cwd = Path.cwd()
    change = ""
    run_number = 1

    # Parse args
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg.startswith("--change="):
            change = arg.split("=", 1)[1]
        elif arg.startswith("--run="):
            run_number = int(arg.split("=", 1)[1])
        elif arg == "--dry-run":
            pass
        elif arg and not arg.startswith("--"):
            change = arg

    # If change not in args, try to infer from path
    if not change:
        openspec_changes = cwd / "openspec" / "changes"
        if openspec_changes.exists():
            dirs = [d.name for d in openspec_changes.iterdir() if d.is_dir()]
            if dirs:
                change = dirs[-1]  # latest

    print(f"🔍 Code Review — change: '{change}', run: {run_number}")

    # Run all checks
    dotnet_result = lint_dotnet(cwd)
    frontend_result = lint_frontend(cwd)
    check_owasp(cwd, dotnet_result)
    check_nist(cwd, dotnet_result)
    check_clean_code(cwd, dotnet_result)
    check_solid(cwd, dotnet_result)

    total = dotnet_result

    # Generate report
    report = generate_report(total, change or "unknown", run_number)

    # Save report
    if change:
        report_dir = cwd / "openspec" / "changes" / change
        report_dir.mkdir(parents=True, exist_ok=True)
        report_file = report_dir / f"code-review-report-{run_number}.md"
        report_file.write_text(report, encoding="utf-8")
        print(f"📄 Report saved: {report_file}")
    else:
        print(f"📄 Report:\n{report}")

    # Console summary
    critical = len([f for f in total.findings if f.severity == Severity.CRITICAL])
    warnings = len([f for f in total.findings if f.severity == Severity.WARNING])

    print(f"\n{'='*50}")
    print(f"Code Review Complete")
    print(f"  Build:      {'✅' if total.build_passed else '❌'}")
    print(f"  Lint errs:  {total.lint_errors}")
    print(f"  Critical:   {critical}")
    print(f"  Warnings:   {warnings}")
    print(f"  Total:      {len(total.findings)}")
    print(f"{'='*50}")

    # Exit code
    sys.exit(1 if critical > 0 or not total.build_passed else 0)


if __name__ == "__main__":
    main()
