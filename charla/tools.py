"""Opt-in, read-only model tools."""

import ast
import asyncio
from collections.abc import Awaitable, Callable
import math
import operator
import stat
from pathlib import Path

from pydantic_ai import ModelRetry

MAX_BYTES = 64 * 1024
MAX_ENTRIES = 200
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Mod: operator.mod}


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
            raise ValueError('Unsupported arithmetic expression')
        if not math.isfinite(value):
            raise ValueError('Non-finite result')
        return value

    try:
        if len(expression) > 256:
            raise ValueError('Expression too long')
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
        raise ValueError(f'Unknown tools: {", ".join(sorted(unknown))}')
    if names & {'read_file', 'list_directory'} and not root:
        raise ValueError('File tools require --tool-root')
    base = Path(root).expanduser().resolve(strict=True) if root else None
    if base is not None and not base.is_dir():
        raise ValueError('Tool root must be a directory')

    def resolve(path):
        target = (base / path).resolve(strict=True)
        if not target.is_relative_to(base):
            raise ValueError('Path outside tool root')
        return target

    def read_file(path: str) -> str:
        """Read a UTF-8 text file relative to the configured tool root (64 KiB maximum)."""
        try:
            target = resolve(path)
            if not stat.S_ISREG(target.stat().st_mode):
                raise ValueError('Not a regular file')
            with target.open('rb') as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError('File exceeds 64 KiB')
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
        """Read a UTF-8 text file relative to the configured tool root."""
        if approve is None or not await approve('read_file', path):
            raise ModelRetry('File access denied by user.')
        return await asyncio.to_thread(read_file, path)

    async def approved_list_directory(path: str = '.') -> list[str]:
        """List entries relative to the configured tool root."""
        if approve is None or not await approve('list_directory', path):
            raise ModelRetry('Directory access denied by user.')
        return await asyncio.to_thread(list_directory, path)

    if approve is not None:
        approved_read_file.__name__ = 'read_file'
        approved_list_directory.__name__ = 'list_directory'
    registry = {
        'calculate': calculate,
        'read_file': approved_read_file if approve is not None else read_file,
        'list_directory': approved_list_directory if approve is not None else list_directory,
    }
    return [registry[name] for name in sorted(names)]
