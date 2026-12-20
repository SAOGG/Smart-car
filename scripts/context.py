#!/usr/bin/env python3
"""Maintain the workflow template's file-based project context.

The script intentionally uses only the Python standard library.  It keeps the
small, always-read context in ``AGENTS.md`` and generates a deterministic
``docs/INDEX.md`` from flat task snapshots and structured knowledge modules.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence


ACTIVE_TASKS_START = "<!-- project-context:active-tasks:start -->"
ACTIVE_TASKS_END = "<!-- project-context:active-tasks:end -->"
RESERVED_ROUTING_TOKEN = "project-context:active-tasks"

TASK_FIELDS = (
    "状态",
    "匹配范围",
    "最新结果",
    "下一步",
    "更新时间",
)
TASK_REQUIRED_SECTIONS = (
    "当前快照",
    "目标与验收",
    "完整计划与阶段清单",
    "按需资料",
)
TASK_STATUSES = {
    "待开始",
    "进行中",
    "阻塞",
    "暂停",
    "已完成",
    # Accepted for projects migrating from an English template.
    "planned",
    "active",
    "blocked",
    "paused",
    "completed",
}
COMPLETED_TASK_STATUSES = {"已完成", "completed"}

KNOWLEDGE_REQUIRED_FIELDS = {
    "id",
    "kind",
    "description",
    "read_when",
    "status",
}
KNOWLEDGE_OPTIONAL_FIELDS = {
    "sources",
    "last_verified",
    "write_policy",
    "superseded_by",
}
KNOWLEDGE_ALLOWED_FIELDS = KNOWLEDGE_REQUIRED_FIELDS | KNOWLEDGE_OPTIONAL_FIELDS
KNOWLEDGE_KINDS = {
    "architecture",
    "decision",
    "domain",
    "reference",
    "learning",
    "evidence",
}
KNOWLEDGE_STATUSES = {"draft", "active", "superseded", "archived"}
KNOWLEDGE_WRITE_POLICIES = {
    "stable_only",
    "append_only",
    "replace_with_verification",
    "read_only",
}

CORE_CONTEXT_MAX_CHARS = 12_000
CORE_CONTEXT_MAX_LINES = 200
STALE_TASK_DAYS = 30
STALE_KNOWLEDGE_DAYS = 180

REQUIRED_CORE_FILES = (
    "AGENTS.md",
    "PROJECT.md",
    "docs/INDEX.md",
    "docs/archive/tasks/README.md",
    "docs/decisions/README.md",
    "docs/knowledge/README.md",
    "scripts/context.py",
    "tasks/README.md",
)
REQUIRED_CORE_DIRECTORIES = (
    "tasks",
    "docs/knowledge",
    "docs/decisions",
    "docs/archive/tasks",
)

# Legacy v1 placeholders were uppercase identifiers such as PROJECT_NAME.
# Restricting the pattern avoids treating legitimate Jinja/Vue expressions in
# project source as unfinished workflow-template fields.
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z][A-Z0-9_]*\}\}")
MARKDOWN_LINK_RE = re.compile(r"!?\[[^\]]*]\(([^)\r\n]+)\)")
TASK_FIELD_RE = re.compile(
    r"^\s*(?:[-*+]\s*)?(?:\*\*)?"
    r"(状态|匹配范围|最新结果|下一步|更新时间)"
    r"(?:\*\*)?\s*[:：]\s*(.*?)\s*$"
)
FRONTMATTER_KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
TASK_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$"
)


@dataclass(frozen=True)
class Issue:
    severity: str
    message: str
    path: Path | None = None
    line: int | None = None

    def render(self, root: Path) -> str:
        location = ""
        if self.path is not None:
            try:
                location = self.path.resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                location = str(self.path)
            if self.line is not None:
                location += f":{self.line}"
            location += ": "
        return f"{self.severity.upper()}: {location}{self.message}"


@dataclass
class Task:
    path: Path
    title: str
    fields: dict[str, str]

    @property
    def status(self) -> str:
        return self.fields.get("状态", "")

    @property
    def is_completed(self) -> bool:
        return self.status in COMPLETED_TASK_STATUSES


@dataclass
class Knowledge:
    path: Path
    metadata: dict[str, Any]
    body: str

    @property
    def identifier(self) -> str:
        return str(self.metadata.get("id", ""))


@dataclass
class Snapshot:
    tasks: list[Task] = field(default_factory=list)
    knowledge: list[Knowledge] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [issue for issue in self.issues if issue.severity == "error"]


class ContextError(RuntimeError):
    """Raised for a user-facing project-context error."""


def read_text(path: Path) -> str:
    """Read UTF-8 text while accepting an optional UTF-8 BOM."""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ContextError(f"{path} 不是有效的 UTF-8 文本：{exc}") from exc


def atomic_write(path: Path, content: str, *, preserve_bom: bool = False) -> None:
    """Replace UTF-8 text safely while preserving existing permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists()
    original_stat = path.stat() if existed else None
    prefix = "\ufeff" if preserve_bom else ""
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(prefix)
            handle.write(content)
            if content and not content.endswith("\n"):
                handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        if existed and os.name != "nt":
            # Preserve POSIX mode bits, flags and supported extended metadata.
            # Keep the previous access time while advancing modification time.
            shutil.copystat(path, temporary_path, follow_symlinks=False)
            assert original_stat is not None
            os.utime(
                temporary_path,
                ns=(original_stat.st_atime_ns, time.time_ns()),
                follow_symlinks=False,
            )
        elif not existed and os.name != "nt":
            current_umask = os.umask(0)
            os.umask(current_umask)
            os.chmod(temporary_path, 0o666 & ~current_umask)

        if existed and os.name == "nt":
            # ReplaceFileW merges the replaced file's attributes and ACLs.
            import ctypes
            from ctypes import wintypes

            replace_file = ctypes.WinDLL(
                "kernel32",
                use_last_error=True,
            ).ReplaceFileW
            replace_file.argtypes = (
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.LPVOID,
                wintypes.LPVOID,
            )
            replace_file.restype = wintypes.BOOL
            if not replace_file(str(path), str(temporary_path), None, 0, None, None):
                error_code = ctypes.get_last_error()
                if error_code not in {5, 1314}:
                    raise ctypes.WinError(error_code)
                # Some sandboxes permit writing the file but deny WRITE_DAC or
                # DELETE. Writing through the existing handle preserves its
                # ACL and attributes, at the cost of atomic replacement.
                with temporary_path.open("rb") as source, path.open("wb") as target:
                    shutil.copyfileobj(source, target)
                    target.flush()
                    os.fsync(target.fileno())
                temporary_path.unlink()
        else:
            os.replace(temporary_path, path)
    except Exception:
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass
        raise


def project_relative(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def task_paths(root: Path) -> list[Path]:
    directory = root / "tasks"
    if not directory.is_dir():
        return []
    return sorted(
        (
            path
            for path in directory.glob("*.md")
            if path.name.lower() != "readme.md" and not path.name.startswith("_")
        ),
        key=lambda path: path.name.casefold(),
    )


def knowledge_paths(root: Path) -> list[Path]:
    paths: set[Path] = set()
    for directory in (root / "docs" / "knowledge", root / "docs" / "decisions"):
        if directory.is_dir():
            paths.update(
                path
                for path in directory.rglob("*.md")
                if path.name.lower() != "readme.md" and not path.name.startswith("_")
            )
    return sorted(paths, key=lambda path: project_relative(path, root).casefold())


def extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match:
            return match.group(1).strip()
    return fallback


def contains_reserved_routing_token(value: str) -> bool:
    return RESERVED_ROUTING_TOKEN in value.casefold()


def parse_task(
    path: Path,
    *,
    allow_completed: bool = False,
) -> tuple[Task | None, list[Issue]]:
    issues: list[Issue] = []
    text = read_text(path)
    lines = text.splitlines()

    if lines and lines[0].strip() == "---":
        issues.append(
            Issue(
                "error",
                "任务文件不得使用 YAML frontmatter；请只使用固定的 Markdown 当前快照字段",
                path,
                1,
            )
        )

    section_lines: dict[str, list[str]] = {}
    heading_counts: dict[str, int] = {}
    current_section: str | None = None
    for line in lines:
        heading_match = re.match(r"^##\s+(.+?)\s*$", line)
        if heading_match:
            current_section = heading_match.group(1).strip()
            heading_counts[current_section] = heading_counts.get(current_section, 0) + 1
            section_lines.setdefault(current_section, [])
        elif current_section is not None:
            section_lines[current_section].append(line)

    headings = set(section_lines)
    for section_name in TASK_REQUIRED_SECTIONS:
        if section_name not in headings:
            issues.append(Issue("error", f"缺少“## {section_name}”章节", path))
        elif heading_counts.get(section_name, 0) > 1:
            issues.append(Issue("error", f"“## {section_name}”只能出现一次", path))

    goal_lines = section_lines.get("目标与验收", [])
    goal_text = "\n".join(goal_lines)
    label_only = re.compile(
        r"^\s*(?:[-*+]\s*)?(?:\*\*)?"
        r"(?:目标|验收(?:标准)?)"
        r"(?:\*\*)?\s*[:：]?\s*$"
    )
    meaningful_goal_lines = [
        line
        for line in goal_lines
        if line.strip()
        and not line.lstrip().startswith("<!--")
        and not label_only.match(line)
    ]
    if "目标与验收" in headings and (
        "目标" not in goal_text
        or "验收" not in goal_text
        or len(meaningful_goal_lines) < 2
    ):
        issues.append(
            Issue(
                "error",
                "“目标与验收”必须写明实际目标和至少一项可验证的验收内容",
                path,
            )
        )

    plan_lines = section_lines.get("完整计划与阶段清单", [])
    if "完整计划与阶段清单" in headings and not any(
        re.match(r"^\s*[-*+]\s+\[[ xX]\]\s+\S", line) for line in plan_lines
    ):
        issues.append(
            Issue(
                "error",
                "“完整计划与阶段清单”至少需要一个非空 Markdown 勾选项",
                path,
            )
        )

    reference_label_only = re.compile(
        r"^\s*[-*+]\s*(?:知识模块|权威事实源|相关路径)\s*[:：]\s*$"
    )
    reference_lines = section_lines.get("按需资料", [])
    meaningful_reference_lines = [
        line
        for line in reference_lines
        if line.strip()
        and not line.lstrip().startswith("<!--")
        and not reference_label_only.match(line)
    ]
    if "按需资料" in headings and not meaningful_reference_lines:
        issues.append(
            Issue(
                "error",
                "“按需资料”必须列出实际读取条件与路径；确实不需要时请写明“无”及原因",
                path,
            )
        )

    section_start: int | None = None
    section_end = len(lines)
    for index, line in enumerate(lines):
        if line.strip() == "## 当前快照":
            if section_start is not None:
                issues.append(Issue("error", "“## 当前快照”只能出现一次", path, index + 1))
            else:
                section_start = index + 1
        elif (
            section_start is not None
            and index >= section_start
            and re.match(r"^##\s+", line)
        ):
            section_end = index
            break

    if section_start is None:
        return None, issues

    values: dict[str, str] = {}
    for index in range(section_start, section_end):
        match = TASK_FIELD_RE.match(lines[index])
        if not match:
            unknown_match = re.match(
                r"^\s*[-*+]\s+(?:\*\*)?([^:：*]+?)(?:\*\*)?\s*[:：]\s*.*$",
                lines[index],
            )
            if unknown_match:
                issues.append(
                    Issue(
                        "error",
                        f"当前快照包含未知字段“{unknown_match.group(1).strip()}”；"
                        f"只允许：{', '.join(TASK_FIELDS)}",
                        path,
                        index + 1,
                    )
                )
            continue
        key, value = match.group(1), match.group(2).strip()
        if key in values:
            issues.append(Issue("error", f"当前快照字段“{key}”重复", path, index + 1))
            continue
        values[key] = value
        if not value:
            issues.append(Issue("error", f"当前快照字段“{key}”不能为空", path, index + 1))

    for field_name in TASK_FIELDS:
        if field_name not in values:
            issues.append(Issue("error", f"当前快照缺少字段“{field_name}”", path))

    status = values.get("状态")
    if status and status not in TASK_STATUSES:
        issues.append(
            Issue(
                "error",
                f"任务状态“{status}”非法；允许值：{', '.join(sorted(TASK_STATUSES))}",
                path,
            )
        )
    if status in COMPLETED_TASK_STATUSES and not allow_completed:
        issues.append(
            Issue(
                "error",
                "已完成任务不得留在 tasks/；请移动到 docs/archive/tasks/ 后再同步",
                path,
            )
        )

    updated_at = values.get("更新时间")
    if updated_at and parse_task_timestamp(updated_at) is None:
        issues.append(
            Issue(
                "error",
                "更新时间必须精确到秒并包含时区，例如 "
                "2026-08-01T16:16:26+08:00",
                path,
            )
        )

    title = extract_title(text, path.stem)
    if contains_reserved_routing_token(title):
        issues.append(
            Issue(
                "error",
                f"任务标题包含保留标记“{RESERVED_ROUTING_TOKEN}”",
                path,
            )
        )
    for field_name, value in values.items():
        if contains_reserved_routing_token(value):
            issues.append(
                Issue(
                    "error",
                    f"当前快照字段“{field_name}”包含保留标记"
                    f"“{RESERVED_ROUTING_TOKEN}”",
                    path,
                )
            )
    return Task(path=path, title=title, fields=values), issues


def strip_inline_comment(value: str) -> str:
    """Strip a simple YAML comment without damaging quoted strings."""
    quote: str | None = None
    escaped = False
    for index, character in enumerate(value):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote:
            escaped = True
            continue
        if character in {'"', "'"}:
            quote = None if quote == character else character if quote is None else quote
            continue
        if character == "#" and quote is None and (
            index == 0 or value[index - 1].isspace()
        ):
            return value[:index].rstrip()
    return value.strip()


def parse_scalar(value: str) -> Any:
    value = strip_inline_comment(value.strip())
    if not value:
        return ""
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [parse_scalar(item.strip()) for item in split_inline_list(inner)]
    if (
        len(value) >= 2
        and value[0] == value[-1]
        and value[0] in {'"', "'"}
    ):
        try:
            parsed = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            return value[1:-1]
        return parsed if isinstance(parsed, str) else str(parsed)
    lowered = value.casefold()
    if lowered in {"null", "none", "~"}:
        return None
    if lowered in {"true", "false"}:
        return lowered == "true"
    return value


def split_inline_list(value: str) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    for character in value:
        if escaped:
            current.append(character)
            escaped = False
            continue
        if character == "\\" and quote:
            current.append(character)
            escaped = True
            continue
        if character in {'"', "'"}:
            quote = None if quote == character else character if quote is None else quote
            current.append(character)
            continue
        if character == "," and quote is None:
            items.append("".join(current))
            current = []
        else:
            current.append(character)
    items.append("".join(current))
    return items


def parse_frontmatter(path: Path) -> tuple[dict[str, Any], str, list[Issue]]:
    issues: list[Issue] = []
    text = read_text(path)
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, [Issue("error", "知识模块缺少 YAML frontmatter", path, 1)]

    closing_index: int | None = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            closing_index = index
            break
    if closing_index is None:
        return {}, text, [Issue("error", "YAML frontmatter 缺少结束分隔线 ---", path, 1)]

    metadata: dict[str, Any] = {}
    index = 1
    while index < closing_index:
        line = lines[index]
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        match = FRONTMATTER_KEY_RE.match(line)
        if not match:
            issues.append(Issue("error", "不支持的 frontmatter 语法", path, index + 1))
            index += 1
            continue
        key, raw_value = match.group(1), match.group(2)
        if key in metadata:
            issues.append(Issue("error", f"frontmatter 字段“{key}”重复", path, index + 1))
        if raw_value.strip():
            metadata[key] = parse_scalar(raw_value)
            index += 1
            continue

        items: list[Any] = []
        lookahead = index + 1
        while lookahead < closing_index:
            item_match = re.match(r"^\s+-\s+(.+?)\s*$", lines[lookahead])
            if not item_match:
                break
            items.append(parse_scalar(item_match.group(1)))
            lookahead += 1
        metadata[key] = items if items else ""
        index = lookahead

    body = "\n".join(lines[closing_index + 1 :]).strip()
    return metadata, body, issues


def is_nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, Sequence):
        return bool(value) and all(is_nonempty(item) for item in value)
    return True


def parse_knowledge(path: Path) -> tuple[Knowledge | None, list[Issue]]:
    metadata, body, issues = parse_frontmatter(path)
    if not metadata:
        return None, issues

    for name in sorted(KNOWLEDGE_REQUIRED_FIELDS):
        if name not in metadata or not is_nonempty(metadata[name]):
            issues.append(Issue("error", f"frontmatter 缺少必填字段“{name}”", path))
    for name in sorted(KNOWLEDGE_OPTIONAL_FIELDS):
        if name in metadata and not is_nonempty(metadata[name]):
            issues.append(
                Issue(
                    "error",
                    f"可选字段“{name}”为空；不使用时请直接删除该字段",
                    path,
                )
            )
    for name in sorted(set(metadata) - KNOWLEDGE_ALLOWED_FIELDS):
        issues.append(
            Issue(
                "error",
                f"frontmatter 包含未支持字段“{name}”；"
                f"允许字段：{', '.join(sorted(KNOWLEDGE_ALLOWED_FIELDS))}",
                path,
            )
        )

    identifier = str(metadata.get("id", ""))
    if identifier and not ID_RE.fullmatch(identifier):
        issues.append(
            Issue(
                "error",
                "id 仅允许小写字母、数字、点、下划线和连字符，且必须以字母或数字开头",
                path,
            )
        )

    kind = metadata.get("kind")
    if kind and (not isinstance(kind, str) or kind not in KNOWLEDGE_KINDS):
        issues.append(
            Issue(
                "error",
                f"kind“{kind}”非法；允许值：{', '.join(sorted(KNOWLEDGE_KINDS))}",
                path,
            )
        )

    status = metadata.get("status")
    if status and (
        not isinstance(status, str) or status not in KNOWLEDGE_STATUSES
    ):
        issues.append(
            Issue(
                "error",
                f"status“{status}”非法；允许值：{', '.join(sorted(KNOWLEDGE_STATUSES))}",
                path,
            )
        )

    write_policy = metadata.get("write_policy")
    if write_policy and (
        not isinstance(write_policy, str)
        or write_policy not in KNOWLEDGE_WRITE_POLICIES
    ):
        issues.append(
            Issue(
                "error",
                "write_policy“{}”非法；允许值：{}".format(
                    write_policy, ", ".join(sorted(KNOWLEDGE_WRITE_POLICIES))
                ),
                path,
            )
        )

    last_verified = metadata.get("last_verified")
    if last_verified and parse_date(str(last_verified)) is None:
        issues.append(
            Issue(
                "error",
                "last_verified 必须是 ISO 8601 日期或日期时间",
                path,
            )
        )

    if status == "superseded" and not is_nonempty(metadata.get("superseded_by")):
        issues.append(
            Issue("error", "status=superseded 时必须填写 superseded_by", path)
        )
    if status != "superseded" and is_nonempty(metadata.get("superseded_by")):
        issues.append(
            Issue(
                "warning",
                "仅 status=superseded 的模块通常需要 superseded_by",
                path,
            )
        )

    description = metadata.get("description")
    if description is not None and not isinstance(description, str):
        issues.append(Issue("error", "description 必须是字符串", path))
    read_when = metadata.get("read_when")
    if read_when is not None and not (
        isinstance(read_when, str)
        or (
            isinstance(read_when, list)
            and all(isinstance(item, str) for item in read_when)
        )
    ):
        issues.append(Issue("error", "read_when 必须是字符串或字符串列表", path))

    sources = metadata.get("sources")
    if sources is not None and not isinstance(sources, (str, list)):
        issues.append(Issue("error", "sources 必须是字符串或字符串列表", path))
    if isinstance(sources, list) and not all(isinstance(item, str) for item in sources):
        issues.append(Issue("error", "sources 列表只能包含字符串", path))

    return Knowledge(path=path, metadata=metadata, body=body), issues


def parse_task_timestamp(value: str) -> dt.datetime | None:
    candidate = value.strip()
    if not TASK_TIMESTAMP_RE.fullmatch(candidate):
        return None
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(dt.timezone.utc).replace(tzinfo=None)


def parse_date(value: str) -> dt.datetime | None:
    candidate = value.strip()
    if not candidate:
        return None
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(candidate)
    except ValueError:
        try:
            parsed_date = dt.date.fromisoformat(candidate)
        except ValueError:
            return None
        parsed = dt.datetime.combine(parsed_date, dt.time.min)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return parsed


def collect_snapshot(root: Path) -> Snapshot:
    snapshot = Snapshot()
    tasks_directory = root / "tasks"
    if tasks_directory.is_dir():
        for nested in tasks_directory.rglob("*.md"):
            if nested.parent != tasks_directory:
                snapshot.issues.append(
                    Issue(
                        "error",
                        "tasks/ 必须扁平管理，不允许子目录或子任务文件",
                        nested,
                    )
                )

    for path in task_paths(root):
        task, issues = parse_task(path)
        snapshot.issues.extend(issues)
        if task is not None:
            snapshot.tasks.append(task)

    archive_directory = root / "docs" / "archive" / "tasks"
    if archive_directory.is_dir():
        for nested in archive_directory.rglob("*.md"):
            if (
                nested.parent != archive_directory
                and nested.name.lower() != "readme.md"
                and not nested.name.startswith("_")
            ):
                snapshot.issues.append(
                    Issue(
                        "error",
                        "docs/archive/tasks/ 必须扁平管理，不允许任务子目录",
                        nested,
                    )
                )
        for path in sorted(archive_directory.glob("*.md")):
            if path.name.lower() == "readme.md" or path.name.startswith("_"):
                continue
            archived_task, issues = parse_task(path, allow_completed=True)
            snapshot.issues.extend(issues)
            if archived_task is not None and not archived_task.is_completed:
                snapshot.issues.append(
                    Issue(
                        "error",
                        "归档任务状态必须为“已完成”或 completed",
                        path,
                    )
                )

    identifiers: dict[str, Path] = {}
    for path in knowledge_paths(root):
        knowledge, issues = parse_knowledge(path)
        snapshot.issues.extend(issues)
        if knowledge is None:
            continue
        snapshot.knowledge.append(knowledge)
        identifier = knowledge.identifier
        if identifier:
            previous = identifiers.get(identifier)
            if previous is not None:
                snapshot.issues.append(
                    Issue(
                        "error",
                        f"知识模块 id“{identifier}”重复；首次出现于 "
                        f"{project_relative(previous, root)}",
                        path,
                    )
                )
            else:
                identifiers[identifier] = path

    known_ids = set(identifiers)
    for knowledge in snapshot.knowledge:
        superseded_by = knowledge.metadata.get("superseded_by")
        if superseded_by and str(superseded_by) not in known_ids:
            snapshot.issues.append(
                Issue(
                    "error",
                    f"superseded_by 引用了不存在的知识 id“{superseded_by}”",
                    knowledge.path,
                )
            )
        if superseded_by and str(superseded_by) == knowledge.identifier:
            snapshot.issues.append(
                Issue("error", "superseded_by 不得指向自身", knowledge.path)
            )

    snapshot.tasks.sort(key=lambda task: project_relative(task.path, root).casefold())
    snapshot.knowledge.sort(key=lambda item: item.identifier.casefold())
    return snapshot


def markdown_cell(value: Any) -> str:
    if isinstance(value, list):
        text = "、".join(str(item) for item in value)
    elif value is None:
        text = ""
    else:
        text = str(value)
    return (
        text.replace("|", r"\|")
        .replace("]", r"\]")
        .replace("\r", " ")
        .replace("\n", " ")
        .strip()
    )


def active_tasks_block(tasks: Iterable[Task], root: Path) -> str:
    active = [task for task in tasks if not task.is_completed]
    lines = [ACTIVE_TASKS_START]
    if not active:
        lines.append("- 当前没有活跃任务。")
    else:
        for task in active:
            relative_path = project_relative(task.path, root)
            fields = task.fields
            routed_values = (
                task.title,
                fields.get("匹配范围", ""),
            )
            if any(contains_reserved_routing_token(value) for value in routed_values):
                raise ContextError(
                    f"{relative_path} 的路由内容包含保留标记"
                    f"“{RESERVED_ROUTING_TOKEN}”"
                )
            lines.append(
                "- [{title}]({path}) — 匹配范围：{scope}".format(
                    title=markdown_cell(task.title),
                    path=relative_path,
                    scope=markdown_cell(fields.get("匹配范围")),
                )
            )
    lines.append(ACTIVE_TASKS_END)
    return "\n".join(lines)


def generated_index(snapshot: Snapshot, root: Path) -> str:
    lines = [
        "<!-- generated by scripts/context.py; do not edit -->",
        "# 项目上下文索引",
        "",
        "> 运行 `python scripts/context.py sync` 更新；"
        "`python scripts/context.py check` 检查漂移。",
    ]
    lines.extend(["", "## 知识模块", ""])
    if not snapshot.knowledge:
        lines.append("当前没有知识模块。")
    else:
        lines.extend(
            [
                "| ID | 类型 | 状态 | 描述 | 何时读取 | 写入策略 | 最近验证 | 路径 |",
                "|---|---|---|---|---|---|---|---|",
            ]
        )
        for knowledge in snapshot.knowledge:
            metadata = knowledge.metadata
            display_path = project_relative(knowledge.path, root)
            link_path = os.path.relpath(
                knowledge.path, root / "docs"
            ).replace(os.sep, "/")
            lines.append(
                "| `{identifier}` | {kind} | {status} | {description} | "
                "{read_when} | {write_policy} | {last_verified} | "
                "[{display_path}]({link_path}) |".format(
                    identifier=markdown_cell(metadata.get("id")),
                    kind=markdown_cell(metadata.get("kind")),
                    status=markdown_cell(metadata.get("status")),
                    description=markdown_cell(metadata.get("description")),
                    read_when=markdown_cell(metadata.get("read_when")),
                    write_policy=markdown_cell(metadata.get("write_policy")) or "—",
                    last_verified=markdown_cell(metadata.get("last_verified")) or "—",
                    display_path=display_path,
                    link_path=link_path,
                )
            )
    return "\n".join(lines) + "\n"


def replace_generated_block(agents_text: str, block: str) -> str:
    start_count = agents_text.count(ACTIVE_TASKS_START)
    end_count = agents_text.count(ACTIVE_TASKS_END)
    if start_count != 1 or end_count != 1:
        raise ContextError(
            "AGENTS.md 必须且只能包含一对活跃任务标记；"
            "可先运行 init 补充缺失标记"
        )
    start = agents_text.find(ACTIVE_TASKS_START)
    end_start = agents_text.find(ACTIVE_TASKS_END)
    if end_start < start:
        raise ContextError("AGENTS.md 的活跃任务标记顺序错误")
    end = end_start + len(ACTIVE_TASKS_END)
    return agents_text[:start] + block + agents_text[end:]


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def sync_state(root: Path) -> int:
    snapshot = collect_snapshot(root)
    for issue in snapshot.issues:
        if issue.severity == "error":
            print(issue.render(root), file=sys.stderr)
    if snapshot.errors:
        print("同步已中止：请先修复上面的结构错误。", file=sys.stderr)
        return 1

    agents_path = root / "AGENTS.md"
    if not agents_path.is_file():
        print("ERROR: 缺少 AGENTS.md；请先运行 init。", file=sys.stderr)
        return 1

    agents_bytes = agents_path.read_bytes()
    had_bom = agents_bytes.startswith(b"\xef\xbb\xbf")
    agents_text = read_text(agents_path)
    try:
        expected_agents = replace_generated_block(
            agents_text, active_tasks_block(snapshot.tasks, root)
        )
    except ContextError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    index_path = root / "docs" / "INDEX.md"
    expected_index = generated_index(snapshot, root)
    current_index = read_text(index_path) if index_path.is_file() else None

    agents_drift = normalize_newlines(agents_text) != normalize_newlines(expected_agents)
    index_drift = (
        current_index is None
        or normalize_newlines(current_index) != normalize_newlines(expected_index)
    )

    if agents_drift:
        atomic_write(agents_path, expected_agents, preserve_bom=had_bom)
        print("UPDATED: AGENTS.md 活跃任务路由")
    else:
        print("OK: AGENTS.md 活跃任务路由无需更新")
    if index_drift:
        atomic_write(index_path, expected_index)
        print("UPDATED: docs/INDEX.md")
    else:
        print("OK: docs/INDEX.md 无需更新")
    return 0


def agents_template(initial_block: str) -> str:
    return f"""# 项目协作入口

`AGENTS.md` 是唯一必须读取的启动入口。不要在启动时预加载 `PROJECT.md` 或整个 `docs/`。

## 任务路由

{initial_block}

1. 根据用户请求选择上方匹配的 `tasks/*.md`；只有匹配不明确时才询问。
2. 清晰、单步且可在当前会话完成的工作直接执行，不创建任务文件。
3. 多步骤或可能跨会话的工作创建一个扁平任务文件，不创建子任务目录。

## 按需读取

读取顺序为：`AGENTS.md` → 匹配任务 → 任务引用 → `docs/INDEX.md` → 少量相关知识 → 源码和当前运行结果。

- `PROJECT.md` 保存跨任务共享的稳定事实，但不是启动必读。
- 当前源码、测试和运行结果高于任务快照与知识文档。

## 回写与验证

- 任务进度写入当前任务；完成后移入 `docs/archive/tasks/`。
- 稳定事实写入 `PROJECT.md`；可复用知识和长期决策分别写入 `docs/knowledge/` 与 `docs/decisions/`。
- 修改前确认影响范围，修改后运行相称验证；不编造事实，不写入全局 memory。
"""


def project_template() -> str:
    return """# 项目稳定事实

本文件只保存跨任务共享、低频变化且已有证据支持的项目事实。当前目标和任务进度写入 `tasks/*.md`。

## 项目概览

- **项目名称**：{{PROJECT_NAME}}
- **项目定位**：{{PROJECT_PURPOSE}}
- **权威事实源**：{{AUTHORITATIVE_SOURCES}}

## 边界与权限

- 项目特定禁区：{{PROJECT_RESTRICTIONS}}

## 验证入口

- 构建命令：{{BUILD_COMMAND}}
- 测试命令：{{TEST_COMMAND}}
"""


def tasks_readme_template() -> str:
    return """# 活跃任务说明

`tasks/` 只存放尚未完成的顶层任务文件。清晰、单步工作不创建任务；多步骤或可能跨会话的工作创建一个扁平任务文件。

## 任务模板

```markdown
# 任务标题

## 当前快照

- **状态**：进行中
- **匹配范围**：用于匹配后续请求的范围
- **最新结果**：已经验证的最新结论
- **下一步**：下一项具体动作
- **更新时间**：2026-08-01T16:16:26+08:00

## 目标与验收

**目标**

写明目标。

**验收标准**

- [ ] 至少一项可验证结果

## 完整计划与阶段清单

- [ ] 阶段 1：确认范围
- [ ] 阶段 2：实现与验证
- [ ] 阶段 3：归档

## 按需资料

- `PROJECT.md` — 需要共享约束时读取

## 工作记录

- 2026-08-01T16:16:26+08:00：创建任务并确认范围。
```

“当前快照”必须且只能包含 `状态`、`匹配范围`、`最新结果`、`下一步`、`更新时间`。更新时间必须是精确到秒且带时区的 ISO 8601 时间。阶段以勾选清单为准；阻塞原因写入“最新结果”和“下一步”。

完成后将状态改为“已完成”，勾选全部验收与阶段项，把文件移入 `docs/archive/tasks/`，再运行 `python scripts/context.py sync` 和 `python scripts/context.py check`。
"""


def knowledge_readme_template() -> str:
    return """# 知识模块说明

本目录保存可跨任务复用的项目知识。创建或更新前先读取 `docs/INDEX.md`，优先更新职责相同的现有模块。

每个正文文件使用以下 frontmatter：

```yaml
---
id: domain.example
kind: domain
description: 一句话说明该模块能回答什么
read_when:
  - 遇到某类具体问题时
status: active
---
```

- `kind`：`architecture`、`decision`、`domain`、`reference`、`learning`、`evidence`。
- `status`：`draft`、`active`、`superseded`、`archived`。
- 可选字段：`sources`、`last_verified`、`write_policy`、`superseded_by`；不要填写空值。
- `sources` 只能使用存在的项目相对路径，或 `http(s)`、`doi:`、`urn:` URI。
"""


def decisions_readme_template() -> str:
    return """# 决策记录说明

本目录保存会持续约束后续工作的项目决策。Frontmatter 遵循 [`docs/knowledge/README.md`](../knowledge/README.md)，其中 `kind` 固定为 `decision`，通常使用 `write_policy: append_only`。

正文依次记录背景、决策、理由与备选、影响。决策被替代时保留历史，将旧文档设为 `superseded` 并填写 `superseded_by`。
"""


def archive_readme_template() -> str:
    return """# 已完成任务归档

本目录保存已完成任务的最终快照。归档文件必须使用“已完成”或 `completed` 状态，并完成全部验收项和阶段项。

归档任务不是启动资料；只有调查历史或任务明确引用时才读取。新工作应创建新的顶层任务，不在归档文件中继续推进。
"""


def input_readme_template() -> str:
    return """# 输入资料（可选）

`input/` 存放项目接收的外部原始资料，默认只读：`source/` 放源码、数据、固件或素材，`reference/` 放手册、规范和论文。不要覆盖原件，不要在启动时批量加载。
"""


def output_readme_template() -> str:
    return """# 输出资料（可选）

`output/` 存放不属于正常源码树的生成物：`results/` 放最终交付物，可按需创建并忽略 `build/` 和 `generated/`。源码修改仍写回原位置。
"""


def write_if_missing(path: Path, content: str) -> None:
    if path.exists():
        print(f"SKIP: {path.name} 已存在")
        return
    atomic_write(path, content)
    print(f"CREATED: {path.as_posix()}")


def initialize(root: Path, *, with_io: bool) -> int:
    root.mkdir(parents=True, exist_ok=True)
    for relative_path in REQUIRED_CORE_DIRECTORIES:
        (root / relative_path).mkdir(parents=True, exist_ok=True)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    if with_io:
        for relative_path in ("input/source", "input/reference", "output/results"):
            (root / relative_path).mkdir(parents=True, exist_ok=True)

    snapshot = collect_snapshot(root)
    for issue in snapshot.issues:
        stream = sys.stderr if issue.severity == "error" else sys.stdout
        print(issue.render(root), file=stream)
    if snapshot.errors:
        print("ERROR: 结构存在错误，init 未改写上下文文件。", file=sys.stderr)
        return 1

    agents_path = root / "AGENTS.md"
    initial_block = active_tasks_block(snapshot.tasks, root)
    if not agents_path.exists():
        atomic_write(agents_path, agents_template(initial_block))
        print("CREATED: AGENTS.md")
    else:
        agents_text = read_text(agents_path)
        starts = agents_text.count(ACTIVE_TASKS_START)
        ends = agents_text.count(ACTIVE_TASKS_END)
        if starts == 0 and ends == 0:
            had_bom = agents_path.read_bytes().startswith(b"\xef\xbb\xbf")
            separator = "\n\n" if agents_text.rstrip() else ""
            updated = agents_text.rstrip() + separator + initial_block + "\n"
            atomic_write(agents_path, updated, preserve_bom=had_bom)
            print("UPDATED: AGENTS.md 已追加活跃任务标记块")
        elif starts == 1 and ends == 1:
            print("SKIP: AGENTS.md 已初始化")
        else:
            print(
                "ERROR: AGENTS.md 的活跃任务标记不完整或重复；init 不会覆盖现有文件。",
                file=sys.stderr,
            )
            return 1

    write_if_missing(root / "PROJECT.md", project_template())
    write_if_missing(root / "tasks" / "README.md", tasks_readme_template())
    write_if_missing(
        root / "docs" / "knowledge" / "README.md", knowledge_readme_template()
    )
    write_if_missing(
        root / "docs" / "decisions" / "README.md", decisions_readme_template()
    )
    write_if_missing(
        root / "docs" / "archive" / "tasks" / "README.md",
        archive_readme_template(),
    )

    script_path = root / "scripts" / "context.py"
    source_script = Path(__file__).resolve()
    if not script_path.exists():
        shutil.copy2(source_script, script_path)
        print("CREATED: scripts/context.py")
    else:
        print("SKIP: scripts/context.py 已存在")

    index_path = root / "docs" / "INDEX.md"
    if not index_path.exists():
        atomic_write(index_path, generated_index(snapshot, root))
        print("CREATED: docs/INDEX.md")
    else:
        print("SKIP: docs/INDEX.md 已存在")

    if with_io:
        write_if_missing(root / "input" / "README.md", input_readme_template())
        write_if_missing(root / "output" / "README.md", output_readme_template())

    print(
        "初始化完成；已有文件未覆盖。请填写 PROJECT.md 占位符，"
        "再运行 sync 和 check。"
    )
    return 0


def iter_workflow_markdown(root: Path) -> Iterable[Path]:
    """Yield workflow-owned Markdown without scanning arbitrary project docs."""
    candidates: set[Path] = set()
    for relative_path in ("AGENTS.md", "PROJECT.md", "CLAUDE.md", "docs/INDEX.md"):
        path = root / relative_path
        if path.is_file():
            candidates.add(path)
    for directory in (
        root / "tasks",
        root / "docs" / "knowledge",
        root / "docs" / "decisions",
        root / "docs" / "archive" / "tasks",
        root / ".agents" / "skills",
    ):
        if directory.is_dir():
            candidates.update(directory.rglob("*.md"))
    for path in (root / "input" / "README.md", root / "output" / "README.md"):
        if path.is_file():
            candidates.add(path)
    yield from sorted(candidates)


def extract_link_target(raw_target: str) -> str:
    target = raw_target.strip()
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")]
    # Markdown permits an optional title after the URL. Paths with spaces should
    # be wrapped in angle brackets; accepting the first token keeps validation
    # deterministic without implementing a complete Markdown parser.
    if re.search(r"\s+[\"']", target):
        return target.split(maxsplit=1)[0]
    return target


def validate_markdown_links(root: Path) -> list[Issue]:
    issues: list[Issue] = []
    for path in iter_workflow_markdown(root):
        text = read_text(path)
        for line_number, line in enumerate(text.splitlines(), 1):
            for match in MARKDOWN_LINK_RE.finditer(line):
                raw_target = extract_link_target(match.group(1))
                if not raw_target or "{{" in raw_target:
                    continue
                target = urllib.parse.unquote(raw_target.split("#", 1)[0].split("?", 1)[0])
                if not target:
                    continue
                lowered = target.casefold()
                if lowered.startswith(
                    ("http://", "https://", "mailto:", "tel:", "data:", "javascript:")
                ):
                    continue
                if re.match(r"^[A-Za-z]:[\\/]", target):
                    candidate = Path(target)
                elif target.startswith("/"):
                    candidate = root / target.lstrip("/")
                else:
                    candidate = path.parent / target.replace("/", os.sep)
                if not candidate.exists():
                    issues.append(
                        Issue(
                            "error",
                            f"Markdown 断链：{raw_target}",
                            path,
                            line_number,
                        )
                    )
    return issues


def validate_placeholders(root: Path) -> list[Issue]:
    issues: list[Issue] = []
    for path in iter_workflow_markdown(root):
        text = read_text(path)
        for line_number, line in enumerate(text.splitlines(), 1):
            match = PLACEHOLDER_RE.search(line)
            if match:
                issues.append(
                    Issue(
                        "error",
                        f"存在未解析占位符：{match.group(0)}",
                        path,
                        line_number,
                    )
                )
    return issues


def validate_required_structure(root: Path) -> list[Issue]:
    issues: list[Issue] = []
    for relative_path in REQUIRED_CORE_FILES:
        path = root / Path(relative_path)
        if not path.is_file():
            issues.append(
                Issue(
                    "error",
                    f"缺少核心文件：{relative_path}",
                    path,
                )
            )
    for relative_path in REQUIRED_CORE_DIRECTORIES:
        path = root / Path(relative_path)
        if not path.is_dir():
            issues.append(
                Issue(
                    "error",
                    f"缺少核心目录：{relative_path}/",
                    path,
                )
            )
    return issues


def has_any(text: str, phrases: Iterable[str]) -> bool:
    lowered = text.casefold()
    return any(phrase.casefold() in lowered for phrase in phrases)


def validate_permission_statements(root: Path) -> list[Issue]:
    """Detect contradictory documented policies for input/ and output/."""
    issues: list[Issue] = []
    input_read_only: list[tuple[Path, int]] = []
    input_writable: list[tuple[Path, int]] = []
    output_read_only: list[tuple[Path, int]] = []
    output_writable: list[tuple[Path, int]] = []

    read_only_terms = {
        "只读",
        "禁止修改",
        "不得修改",
        "不得写入",
        "不可写",
        "read-only",
        "readonly",
        "must not modify",
        "do not modify",
    }
    writable_terms = {
        "可写",
        "只写",
        "允许修改",
        "允许写入",
        "写入",
        "read-write",
        "writable",
        "write access",
    }
    negated_write_terms = {"禁止写入", "不得写入", "不可写", "not writable"}
    negated_write_pattern = re.compile(
        r"(?:禁止|不得|不要|不可|不应|不能|不允许)"
        r"[^。；;\r\n]{0,20}(?:写入|修改|覆盖)"
        r"|(?:do\s+not|must\s+not|cannot|never)"
        r"[^.;\r\n]{0,30}(?:write|modify|overwrite)",
        re.IGNORECASE,
    )

    policy_paths = (
        root / "PROJECT.md",
        root / "input" / "README.md",
        root / "output" / "README.md",
    )
    for path in policy_paths:
        if not path.is_file():
            continue
        for line_number, line in enumerate(read_text(path).splitlines(), 1):
            # Permission statements often mention input and output in separate
            # clauses on the same line.  Scope keywords to their clause so
            # "input is read-only, write results to output" is not mistaken
            # for declaring output read-only.
            for clause in re.split(r"[，,；;。]", line):
                normalized = clause.casefold()
                if "input/" in normalized or "`input`" in normalized:
                    if has_any(clause, read_only_terms):
                        input_read_only.append((path, line_number))
                    if (
                        has_any(clause, writable_terms)
                        and not has_any(clause, negated_write_terms)
                        and not negated_write_pattern.search(clause)
                    ):
                        input_writable.append((path, line_number))
                if "output/" in normalized or "`output`" in normalized:
                    if has_any(clause, read_only_terms):
                        output_read_only.append((path, line_number))
                    if (
                        has_any(clause, writable_terms)
                        and not has_any(clause, negated_write_terms)
                        and not negated_write_pattern.search(clause)
                    ):
                        output_writable.append((path, line_number))

    for path, line_number in input_writable:
        issues.append(
            Issue(
                "error",
                "input/ 应为只读证据区，但此处声明或暗示可写",
                path,
                line_number,
            )
        )
    for path, line_number in output_read_only:
        issues.append(
            Issue(
                "error",
                "output/ 应为可写产出区，但此处声明为只读或禁止写入",
                path,
                line_number,
            )
        )
    if input_read_only and input_writable:
        issues.append(Issue("error", "项目文档对 input/ 的读写权限存在冲突"))
    if output_read_only and output_writable:
        issues.append(Issue("error", "项目文档对 output/ 的读写权限存在冲突"))
    return issues


def validate_sources(root: Path, knowledge: Iterable[Knowledge]) -> list[Issue]:
    issues: list[Issue] = []
    root_resolved = root.resolve()
    for item in knowledge:
        raw_sources = item.metadata.get("sources")
        if raw_sources is None:
            continue
        sources = raw_sources if isinstance(raw_sources, list) else [raw_sources]
        for source in sources:
            if not isinstance(source, str):
                continue
            source = source.strip()
            lowered = source.casefold()
            if lowered.startswith(("http://", "https://")):
                parsed = urllib.parse.urlparse(source)
                if parsed.scheme.casefold() not in {"http", "https"} or not parsed.netloc:
                    issues.append(
                        Issue("error", f"sources 包含无效 HTTP URI：{source}", item.path)
                    )
                continue
            if lowered.startswith(("doi:", "urn:")):
                if not source.split(":", 1)[1].strip():
                    issues.append(
                        Issue("error", f"sources 包含无效 URI：{source}", item.path)
                    )
                continue

            if (
                Path(source).is_absolute()
                or re.match(r"^[A-Za-z]:[\\/]", source)
                or source.startswith(("\\\\", "//"))
            ):
                issues.append(
                    Issue(
                        "error",
                        f"sources 不允许绝对本机路径：{source}",
                        item.path,
                    )
                )
                continue

            candidate = (root / Path(source.replace("\\", os.sep))).resolve()
            if not candidate.is_relative_to(root_resolved):
                issues.append(
                    Issue(
                        "error",
                        f"sources 不得指向项目目录之外：{source}",
                        item.path,
                    )
                )
                continue
            if not candidate.exists():
                issues.append(
                    Issue(
                        "error",
                        "sources 必须是存在的项目相对路径或受支持的 URI："
                        f"{source}",
                        item.path,
                    )
                )
    return issues


def routing_drift_issues(root: Path, snapshot: Snapshot) -> list[Issue]:
    issues: list[Issue] = []
    agents_path = root / "AGENTS.md"
    if not agents_path.is_file():
        issues.append(Issue("error", "缺少 AGENTS.md", agents_path))
    else:
        agents_text = read_text(agents_path)
        try:
            expected = replace_generated_block(
                agents_text, active_tasks_block(snapshot.tasks, root)
            )
        except ContextError as exc:
            issues.append(Issue("error", str(exc), agents_path))
        else:
            if normalize_newlines(agents_text) != normalize_newlines(expected):
                issues.append(
                    Issue(
                        "error",
                        "活跃任务路由已漂移；运行 scripts/context.py sync",
                        agents_path,
                    )
                )

    index_path = root / "docs" / "INDEX.md"
    expected_index = generated_index(snapshot, root)
    if not index_path.is_file():
        issues.append(Issue("error", "缺少生成索引；运行 scripts/context.py sync", index_path))
    elif normalize_newlines(read_text(index_path)) != normalize_newlines(expected_index):
        issues.append(
            Issue(
                "error",
                "索引已漂移；运行 scripts/context.py sync",
                index_path,
            )
        )
    return issues


def check(root: Path) -> int:
    snapshot = collect_snapshot(root)
    issues = list(snapshot.issues)
    issues.extend(validate_required_structure(root))
    issues.extend(validate_markdown_links(root))
    issues.extend(validate_placeholders(root))
    issues.extend(validate_permission_statements(root))
    issues.extend(validate_sources(root, snapshot.knowledge))
    issues.extend(routing_drift_issues(root, snapshot))

    unique: dict[tuple[str, str, str, int | None], Issue] = {}
    for issue in issues:
        key = (
            issue.severity,
            issue.message,
            str(issue.path) if issue.path else "",
            issue.line,
        )
        unique[key] = issue
    issues = sorted(
        unique.values(),
        key=lambda issue: (
            0 if issue.severity == "error" else 1,
            str(issue.path or ""),
            issue.line or 0,
            issue.message,
        ),
    )

    for issue in issues:
        stream = sys.stderr if issue.severity == "error" else sys.stdout
        print(issue.render(root), file=stream)
    error_count = sum(issue.severity == "error" for issue in issues)
    warning_count = len(issues) - error_count
    if error_count:
        print(
            f"FAILED: {error_count} 个错误，{warning_count} 个警告。",
            file=sys.stderr,
        )
        return 1
    print(f"OK: 检查通过（{warning_count} 个警告）。")
    return 0


def normalized_body(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def doctor(root: Path) -> int:
    """Print advisory maintenance findings without modifying any file."""
    snapshot = collect_snapshot(root)
    suggestions: list[str] = []
    today = dt.datetime.combine(dt.date.today(), dt.time.min)

    agents_path = root / "AGENTS.md"
    if agents_path.is_file():
        agents_text = read_text(agents_path)
        line_count = len(agents_text.splitlines())
        char_count = len(agents_text)
        if char_count > CORE_CONTEXT_MAX_CHARS or line_count > CORE_CONTEXT_MAX_LINES:
            suggestions.append(
                "核心上下文启发式提示：AGENTS.md 当前 "
                f"{char_count} 字符/{line_count} 行。请检查路由是否膨胀，"
                "优先归档无效任务和去除重复描述；不要为了字数阈值丢失关键约束。"
            )

    body_owners: dict[str, Knowledge] = {}
    description_owners: dict[str, Knowledge] = {}
    for knowledge in snapshot.knowledge:
        metadata = knowledge.metadata
        body_key = normalized_body(knowledge.body)
        if body_key:
            previous = body_owners.get(body_key)
            if previous:
                suggestions.append(
                    "重复知识候选：{} 与 {} 正文相同；建议保留单一事实源。".format(
                        project_relative(previous.path, root),
                        project_relative(knowledge.path, root),
                    )
                )
            else:
                body_owners[body_key] = knowledge

        description_key = normalized_body(str(metadata.get("description", "")))
        if description_key:
            previous = description_owners.get(description_key)
            if previous and previous.identifier != knowledge.identifier:
                suggestions.append(
                    "重复知识候选：{} 与 {} 描述相同；建议确认职责是否重叠。".format(
                        previous.identifier, knowledge.identifier
                    )
                )
            else:
                description_owners[description_key] = knowledge

        last_verified = metadata.get("last_verified")
        verified_at = parse_date(str(last_verified)) if last_verified else None
        if (
            metadata.get("status") == "active"
            and verified_at is not None
            and (today - verified_at).days > STALE_KNOWLEDGE_DAYS
        ):
            suggestions.append(
                f"过期知识候选：{knowledge.identifier} 已 "
                f"{(today - verified_at).days} 天未验证；建议复核 sources。"
            )
        if metadata.get("status") in {"archived", "superseded"}:
            suggestions.append(
                f"归档复核候选：{knowledge.identifier} 状态为 "
                f"{metadata.get('status')}；确认 INDEX 中保留该状态是否仍有价值。"
            )

    for task in snapshot.tasks:
        relative_path = project_relative(task.path, root)
        updated_at = parse_task_timestamp(task.fields.get("更新时间", ""))
        if task.is_completed:
            target = f"docs/archive/tasks/{task.path.name}"
            suggestions.append(
                f"任务归档候选：{relative_path} 已完成；建议移动到 {target}。"
            )
        elif updated_at and (today - updated_at).days > STALE_TASK_DAYS:
            suggestions.append(
                f"过期任务候选：{relative_path} 已 {(today - updated_at).days} 天未更新；"
                "建议刷新快照、暂停或归档。"
            )

    for legacy_log in (root / "docs").glob("PROCESS*.md"):
        try:
            line_count = len(read_text(legacy_log).splitlines())
        except ContextError:
            continue
        if line_count > 200:
            suggestions.append(
                f"日志归档候选：{project_relative(legacy_log, root)} 已有 "
                f"{line_count} 行；建议拆分历史记录。"
            )

    for issue in snapshot.issues:
        suggestions.append(f"先修复结构问题：{issue.render(root)}")

    if not suggestions:
        print("OK: 未发现核心上下文膨胀、明显重复、过期或归档候选。")
        return 0
    print("Doctor 建议（只读，未修改任何文件）：")
    for index, suggestion in enumerate(dict.fromkeys(suggestions), 1):
        print(f"{index}. {suggestion}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="初始化、同步并检查文件化项目上下文。"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="项目根目录（默认取 scripts/context.py 的上一级）",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    init_parser = subparsers.add_parser(
        "init", help="幂等安装最小核心工作流"
    )
    init_parser.add_argument(
        "--with-io",
        action="store_true",
        help="同时创建可选的 input/ 与 output/ 工作区",
    )
    subparsers.add_parser("sync", help="生成 AGENTS 路由和 docs/INDEX.md")
    subparsers.add_parser("check", help="检查结构、链接、权限与生成内容漂移")
    subparsers.add_parser("doctor", help="只读给出膨胀、重复、过期与归档建议")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    root = arguments.root.expanduser().resolve()
    try:
        if arguments.command == "init":
            return initialize(root, with_io=arguments.with_io)
        if arguments.command == "sync":
            return sync_state(root)
        if arguments.command == "check":
            return check(root)
        if arguments.command == "doctor":
            return doctor(root)
    except (ContextError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    parser.error(f"未知命令：{arguments.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
