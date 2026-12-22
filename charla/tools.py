"""Opt-in, read-only model tools."""

import ast
import asyncio
import math
import operator
import os
import stat
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic_ai import ModelRetry

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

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


def build_tools(names, root=None, approve: Callable[[str, str], Awaitable[bool]] | None = None):
    """Build only explicitly enabled tools, restricting files to a chosen root."""
    if isinstance(names, str):
        names = names.split(',')
    names = set(names or [])
    unknown = names - {'calculate', 'read_file', 'list_directory'}
    if unknown:
        message = f'Unknown tools: {", ".join(sorted(unknown))}'
        raise ValueError(message)
    if names & {'read_file', 'list_directory'} and not root:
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
        """Read a UTF-8 text file relative to the configured tool root (64 KiB maximum)."""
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
                message = 'File exceeds 64 KiB'
                raise ModelRetry(message)
            return data.decode('utf-8')
        except (OSError, ValueError) as err:
            raise ModelRetry(str(err)) from err

    def list_directory(path: str = '.') -> list[str]:
        """List up to 200 entries in a directory relative to the configured tool root."""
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
        if not await approve('read_file', str(target)):
            message = 'File access denied by user.'
            raise ModelRetry(message)
        return await asyncio.to_thread(read_file, str(target.relative_to(base)))

    async def approved_list_directory(path: str = '.') -> list[str]:
        """List entries relative to the configured tool root."""
        if approve is None or not await approve('list_directory', path):
            message = 'Directory access denied by user.'
            raise ModelRetry(message)
        return await asyncio.to_thread(list_directory, path)

    approved_read_file.__name__ = 'read_file'
    approved_list_directory.__name__ = 'list_directory'
    registry = {
        'calculate': calculate,
        'read_file': approved_read_file,
        'list_directory': approved_list_directory,
    }
    return [registry[name] for name in sorted(names)]
