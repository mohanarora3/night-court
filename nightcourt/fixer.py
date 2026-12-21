"""Fixer: propose and apply the smallest honest correction.

Three deterministic strategies ship in this build. Each one is a real code
change, not a test-disable:

  wait_for_condition   replaces a fixed `sleep` with a bounded poll on the very
                       condition the next assertion checks.
  reset_shared_state   calls the module's own `reset()` on a shared object at the
                       start of the test that depends on it.
  seed_random          seeds the RNG a test reads without seeding.

Anything else returns "no applicable strategy" and the test is quarantined. A
live LLM patch path (Tirion headless) is an adapter, off by default; see
docs/integrations.md.

Every patch is rejected if it removes assertions or adds skip/xfail markers.
"""

from __future__ import annotations

import ast
import difflib
import os

from . import patch as gitops
from .config import Config
from .models import (
    DISP_ENVIRONMENT_FLAGGED,
    DISP_QUARANTINED,
    DISP_REAL_BUG_FLAGGED,
    DISP_UNCERTAIN_FLAGGED,
    LABEL_ENVIRONMENT,
    LABEL_REAL_BUG,
    LABEL_UNCERTAIN,
    PatchProposal,
)

SKIP_MARKERS = ("pytest.mark.skip", "pytest.mark.xfail", "pytest.skip(", "unittest.skip",
                "@skip", "xfail")


def split_test_id(test_id: str) -> tuple[str, list[str]]:
    path, *parts = test_id.split("::")
    return path, parts


def find_function(tree: ast.Module, parts: list[str]) -> ast.AST | None:
    name = parts[-1]
    cls = parts[-2] if len(parts) > 1 else None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            if cls is None:
                return node
            # inside the named class
            for parent in ast.walk(tree):
                if isinstance(parent, ast.ClassDef) and parent.name == cls:
                    if any(child is node for child in parent.body):
                        return node
    return None


def _replace_lines(lines: list[str], start: int, end: int, new_lines: list[str]) -> list[str]:
    """Replace 1-based inclusive line range (lines carry no newlines; the join adds them)."""
    return lines[: start - 1] + list(new_lines) + lines[end:]


def _insert_lines(lines: list[str], at: int, new_lines: list[str]) -> list[str]:
    """Insert before 1-based line `at` (lines carry no newlines; the join adds them)."""
    return lines[: at - 1] + list(new_lines) + lines[at - 1:]


def _indent_of(node: ast.AST) -> str:
    return " " * getattr(node, "col_offset", 0)


def _sleep_statements(func: ast.AST) -> list[ast.Expr]:
    out = []
    for stmt in getattr(func, "body", []):
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            fn = stmt.value.func
            if isinstance(fn, ast.Attribute) and fn.attr in ("sleep",):
                out.append(stmt)
    return out


def _next_assert_after(func: ast.AST, line: int) -> ast.Assert | None:
    candidates = [
        stmt for stmt in getattr(func, "body", [])
        if isinstance(stmt, ast.Assert) and stmt.lineno >= line
    ]
    return candidates[0] if candidates else None


def _imports_time(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name == "time" for a in node.names):
            return True
    return False


def _imports_random(tree: ast.Module) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name == "random" for a in node.names):
            return True
    return False


def _from_imports(tree: ast.Module) -> list[tuple[str, str]]:
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                out.append((node.module, alias.asname or alias.name))
    return out


def _names_used(func: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(func) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def _resolve_module_file(repo: str, dotted: str) -> str | None:
    rel = dotted.replace(".", "/") + ".py"
    for base, dirs, _files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", ".nightcourt", "node_modules")]
        candidate = os.path.join(base, rel)
        if os.path.exists(candidate):
            return candidate
    return None


def _module_has_reset_object(path: str, name: str) -> bool:
    """True when the module defines `name = <Class>()` and Class has reset()."""
    try:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError):
        return False
    classes_with_reset = {
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and any(isinstance(b, ast.FunctionDef) and b.name == "reset" for b in node.body)
    }
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            target_names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if name in target_names:
                fn = node.value.func
                cls_name = fn.id if isinstance(fn, ast.Name) else (
                    fn.attr if isinstance(fn, ast.Attribute) else None
                )
                if cls_name in classes_with_reset:
                    return True
    return False


class Fixer:
    def __init__(self, store, logger, config: Config, repo_path: str):
        self.store = store
        self.log = logger
        self.config = config
        self.repo_path = repo_path

    # ------------------------------------------------------------------ entry
    def handle(self, job_id: str, item: dict) -> dict:
        test_id = item["test_id"]
        cls = next(
            (c for c in self.store.classifications(job_id) if c["test_id"] == test_id), None
        )
        if cls is None:
            raise RuntimeError(f"no classification recorded for {test_id}")

        label = cls["label"]
        if label == LABEL_REAL_BUG and not self.config.raw.get("allow_real_bug_fixes"):
            result = {
                "disposition": DISP_REAL_BUG_FLAGGED,
                "reason": (
                    "Judge classified this as a real defect, not flakiness. "
                    "allow_real_bug_fixes is disabled, so Night Court leaves the code alone "
                    "and reports it."
                ),
                "label": label,
                "confidence": cls["confidence"],
            }
            self.log.warn("fixer.skipped", phase="fix", item_id=item["id"], test_id=test_id,
                          outcome=DISP_REAL_BUG_FLAGGED, detail=result)
            return result

        if label in (LABEL_ENVIRONMENT, LABEL_UNCERTAIN):
            disposition = DISP_ENVIRONMENT_FLAGGED if label == LABEL_ENVIRONMENT else DISP_UNCERTAIN_FLAGGED
            result = {
                "disposition": disposition,
                "reason": "No patch attempted: the evidence does not support a test fix.",
                "label": label,
                "confidence": cls["confidence"],
            }
            self.log.warn("fixer.skipped", phase="fix", item_id=item["id"], test_id=test_id,
                          outcome=disposition, detail=result)
            return result

        if label == LABEL_REAL_BUG and self.config.raw.get("allow_real_bug_fixes"):
            result = {
                "disposition": DISP_REAL_BUG_FLAGGED,
                "reason": (
                    "allow_real_bug_fixes is enabled but this build has no source-fix strategy "
                    "for product code; only test-level fixes are implemented."
                ),
                "label": label,
                "confidence": cls["confidence"],
            }
            self.log.warn("fixer.skipped", phase="fix", item_id=item["id"], test_id=test_id,
                          outcome=DISP_REAL_BUG_FLAGGED, detail=result)
            return result

        proposal, reason = self.propose(test_id)
        if proposal is None:
            result = {
                "disposition": DISP_QUARANTINED,
                "reason": reason,
                "label": label,
                "confidence": cls["confidence"],
            }
            self.log.warn("fixer.no_patch", phase="fix", item_id=item["id"], test_id=test_id,
                          outcome=DISP_QUARANTINED, detail=result)
            return result

        applied_diff = gitops.apply_content(self.repo_path, proposal.file_path, proposal.new_content)
        recorded = proposal.to_dict()
        recorded["head_before"] = gitops.git(["rev-parse", "HEAD"], self.repo_path)
        recorded["file_sha_after"] = gitops.file_sha(
            os.path.join(self.repo_path, proposal.file_path)
        )
        patch_id = self.store.add_patch(job_id, item["id"], recorded, status="applied")
        result = {
            "disposition": "patch_applied",
            "patch_id": patch_id,
            "strategy": proposal.strategy,
            "file": proposal.file_path,
            "rationale": proposal.rationale,
            "diff": applied_diff or proposal.diff,
            "label": label,
            "confidence": cls["confidence"],
        }
        self.log.info("fixer.patched", phase="fix", item_id=item["id"], test_id=test_id,
                      outcome="applied",
                      detail={k: v for k, v in result.items() if k != "diff"} |
                             {"diff_preview": (applied_diff or proposal.diff)[:2000]})
        return result

    # -------------------------------------------------------------- proposal
    def propose(self, test_id: str) -> tuple[PatchProposal | None, str]:
        rel_path, parts = split_test_id(test_id)
        abs_path = os.path.join(self.repo_path, rel_path)
        if not os.path.exists(abs_path):
            return None, f"test file not found: {rel_path}"
        with open(abs_path, encoding="utf-8") as fh:
            source = fh.read()
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            return None, f"could not parse {rel_path}: {exc}"
        func = find_function(tree, parts)
        if func is None:
            return None, f"test function not found in {rel_path}: {parts}"

        strategies = list(self.config.get("fixer.strategies") or [])
        seed = (self.config.raw.get("seed_variants") or [11])[0]
        wait_timeout = float(self.config.get("fixer.wait_timeout_s", 2.0))

        for name in strategies:
            if name == "wait_for_condition":
                out = self._wait_for_condition(source, tree, func, wait_timeout)
            elif name == "reset_shared_state":
                out = self._reset_shared_state(source, tree, func)
            elif name == "seed_random":
                out = self._seed_random(source, tree, func, seed)
            else:
                out = None
            if out is None:
                continue
            new_source, rationale = out
            problems = self._safety_problems(source, new_source, rel_path)
            if problems:
                return None, f"strategy {name} produced an unsafe patch: {'; '.join(problems)}"
            diff = "".join(
                difflib.unified_diff(
                    source.splitlines(keepends=True),
                    new_source.splitlines(keepends=True),
                    fromfile=f"a/{rel_path}",
                    tofile=f"b/{rel_path}",
                )
            )
            return (
                PatchProposal(
                    test_id=test_id,
                    file_path=rel_path,
                    strategy=name,
                    rationale=rationale,
                    diff=diff,
                    new_content=new_source,
                    file_sha_before=gitops.file_sha(abs_path),
                ),
                "",
            )
        return None, (
            "No configured fix strategy applies to this failure "
            f"(tried: {', '.join(strategies) or 'none'})."
        )

    # ------------------------------------------------------------ strategies
    def _wait_for_condition(self, source: str, tree: ast.Module, func: ast.AST,
                            wait_timeout: float) -> tuple[str, str] | None:
        sleeps = _sleep_statements(func)
        if not sleeps:
            return None
        if not _imports_time(tree):
            return None
        sleep_stmt = sleeps[0]
        end_line = sleep_stmt.end_lineno or sleep_stmt.lineno
        assertion = _next_assert_after(func, end_line)
        if assertion is None:
            return None
        condition = ast.unparse(assertion.test)
        indent = _indent_of(sleep_stmt)
        deadline_name = "nightcourt_deadline"
        # Avoid clobbering a name the test already uses.
        used = _names_used(func)
        if deadline_name in used:
            deadline_name = "nightcourt_deadline_"
        new_lines = [
            f"{indent}{deadline_name} = time.monotonic() + {wait_timeout}",
            f"{indent}while not ({condition}) and time.monotonic() < {deadline_name}:",
            f"{indent}    time.sleep(0.01)",
        ]
        lines = source.splitlines()
        new_source = "\n".join(
            _replace_lines(lines, sleep_stmt.lineno, end_line, new_lines)
        ) + ("\n" if source.endswith("\n") else "")
        rationale = (
            f"Replaced the fixed `{ast.unparse(sleep_stmt)}` with a bounded wait "
            f"({wait_timeout:g}s) on the condition the test actually asserts: "
            f"`{condition}`. The assertion itself is unchanged, so a real regression "
            "still fails; only the arbitrary race is removed."
        )
        return new_source, rationale

    def _reset_shared_state(self, source: str, tree: ast.Module,
                            func: ast.AST) -> tuple[str, str] | None:
        used = _names_used(func)
        for module, imported in _from_imports(tree):
            if imported not in used:
                continue
            module_path = _resolve_module_file(self.repo_path, module)
            if not module_path:
                continue
            if not _module_has_reset_object(module_path, imported):
                continue
            first = getattr(func, "body", [None])[0]
            if first is None:
                return None
            indent = _indent_of(first)
            new_lines = [f"{indent}{imported}.reset()"]
            lines = source.splitlines()
            new_source = "\n".join(_insert_lines(lines, first.lineno, new_lines)) + (
                "\n" if source.endswith("\n") else ""
            )
            rationale = (
                f"`{imported}` is module-level shared state with a `reset()` method in "
                f"{os.path.relpath(module_path, self.repo_path)}. Calling `{imported}.reset()` "
                "at the start of the test removes the dependence on what ran before it, "
                "without changing the assertion."
            )
            return new_source, rationale
        return None

    def _seed_random(self, source: str, tree: ast.Module, func: ast.AST,
                     seed: int) -> tuple[str, str] | None:
        if not _imports_random(tree):
            return None
        uses_random = any(
            isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "random"
            for n in ast.walk(func)
        )
        if not uses_random:
            return None
        already_seeded = any(
            isinstance(n, ast.Attribute) and n.attr == "seed" for n in ast.walk(tree)
        )
        if already_seeded:
            return None
        first = getattr(func, "body", [None])[0]
        if first is None:
            return None
        indent = _indent_of(first)
        new_lines = [f"{indent}random.seed({seed})"]
        lines = source.splitlines()
        new_source = "\n".join(_insert_lines(lines, first.lineno, new_lines)) + (
            "\n" if source.endswith("\n") else ""
        )
        rationale = (
            f"The test reads the global `random` module without seeding it, so its input "
            f"changes every run. Seeding it with {seed} makes the input reproducible; the "
            "assertion is unchanged."
        )
        return new_source, rationale

    # ----------------------------------------------------------------- safety
    def _safety_problems(self, old: str, new: str, rel_path: str) -> list[str]:
        problems: list[str] = []
        try:
            old_tree = ast.parse(old)
            new_tree = ast.parse(new)
        except SyntaxError as exc:
            return [f"patched source does not parse: {exc}"]
        old_asserts = sum(isinstance(n, ast.Assert) for n in ast.walk(old_tree))
        new_asserts = sum(isinstance(n, ast.Assert) for n in ast.walk(new_tree))
        if new_asserts < old_asserts:
            problems.append(f"patch removes assertions ({old_asserts} -> {new_asserts})")
        for marker in SKIP_MARKERS:
            if marker in new and marker not in old:
                problems.append(f"patch adds skip/xfail marker: {marker}")
        if rel_path.startswith(".."):
            problems.append("patch escapes the repository")
        return problems
