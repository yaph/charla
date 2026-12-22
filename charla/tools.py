"""Opt-in, read-only model tools."""

import ast
import asyncio
import math
import operator
import os
import stat
from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic_ai import ModelRetry

type ToolApproval = Callable[[str, str], Awaitable[bool]]

MAX_TOOL_PREVIEW = 1000
MAX_BYTES = 64 * 1024
MAX_ENTRIES = 200
MAX_EXPRESSION_LENGTH = 256
OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}


def tool_preview(detail: str) -> str:
    """Bound display text without altering the source tool call or result."""
    if len(detail) <= MAX_TOOL_PREVIEW:
        return detail
    return detail[:MAX_TOOL_PREVIEW] + '…'


def calculate(expression: str) -> float:
    """Evaluate basic arithmetic with numbers, parentheses and +, -, *, /, %."""

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = float(node.value)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            value = OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
        else:
            message = 'Unsupported arithmetic expression'
            raise ValueError(message)
        if not math.isfinite(value):
            message = 'Non-finite result'
            raise ValueError(message)
        return value

    if len(expression) > MAX_EXPRESSION_LENGTH:
        message = 'Expression too long'
        raise ModelRetry(message)
    try:
        return evaluate(ast.parse(expression, mode='eval').body)
    except (ValueError, SyntaxError, ArithmeticError, RecursionError) as err:
        raise ModelRetry(str(err)) from err


READ_FILE = 'read_file'
LIST_DIRECTORY = 'list_directory'
FILE_TOOLS = (READ_FILE, LIST_DIRECTORY)
TOOL_NAMES = (calculate.__name__, *FILE_TOOLS)


def build_tools(names, root=None, approve: ToolApproval | None = None):
    """Build only explicitly enabled tools, restricting files to a chosen root."""
    if isinstance(names, str):
        names = names.split(',')
    names = set(names or [])
    unknown = names.difference(TOOL_NAMES)
    if unknown:
        message = f'Unknown tools: {", ".join(sorted(unknown))}'
        raise ValueError(message)
    if names.intersection(FILE_TOOLS) and not root:
        message = 'File tools require --tool-root'
        raise ValueError(message)
    base = Path(root).expanduser().resolve(strict=True) if root else None
    if base is not None and not base.is_dir():
        message = 'Tool root must be a directory'
        raise ValueError(message)

    def resolve(path):
        if Path(path).is_absolute():
            message = 'Use a path relative to the tool root'
            raise ValueError(message)
        target = (base / path).resolve(strict=True)
        if not target.is_relative_to(base):
            message = 'Path outside tool root'
            raise ValueError(message)
        return target

    def read_file(path: str) -> str:
        """Read a UTF-8 text file relative to the configured tool root."""
        try:
            target = resolve(path)
            if not stat.S_ISREG(target.stat().st_mode):
                message = 'Not a regular file'
                raise ModelRetry(message)
            flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
            with os.fdopen(os.open(target, flags), 'rb') as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    message = 'Not a regular file'
                    raise ModelRetry(message)
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                message = f'File exceeds {MAX_BYTES / 1024:g} KiB'
                raise ModelRetry(message)
            return data.decode('utf-8')
        except (OSError, ValueError) as err:
            raise ModelRetry(str(err)) from err

    def list_directory(path: str = '.') -> list[str]:
        """List entries in a directory relative to the configured tool root."""
        try:
            target = resolve(path)
            entries: list[str] = []
            for entry in target.iterdir():
                if len(entries) >= MAX_ENTRIES:
                    break
                entries.append(entry.name)
            return sorted(entries)
        except (OSError, ValueError) as err:
            raise ModelRetry(str(err)) from err

    async def approved_read_file(path: str) -> str:
        """Return complete UTF-8 file contents (maximum 64 KiB); use a path relative to the tool root."""
        if approve is None:
            message = 'File access denied by user.'
            raise ModelRetry(message)
        try:
            target = resolve(path)
        except (OSError, ValueError, RuntimeError) as err:
            raise ModelRetry(str(err)) from err
        if not await approve(READ_FILE, str(target)):
            message = 'File access denied by user.'
            raise ModelRetry(message)
        return await asyncio.to_thread(read_file, str(target.relative_to(base)))

    async def approved_list_directory(path: str = '.') -> list[str]:
        """List entries relative to the configured tool root."""
        if approve is None or not await approve(LIST_DIRECTORY, path):
            message = 'Directory access denied by user.'
            raise ModelRetry(message)
        return await asyncio.to_thread(list_directory, path)

    approved_read_file.__name__ = READ_FILE
    approved_list_directory.__name__ = LIST_DIRECTORY
    registry = {tool.__name__: tool for tool in (calculate, approved_read_file, approved_list_directory)}
    return [registry[name] for name in sorted(names)]
