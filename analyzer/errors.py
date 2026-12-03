from __future__ import annotations

import contextlib
import re
from typing import Any

_ERROR_HELP: dict[str, tuple[str, list[str]]] = {
    "ZeroDivisionError": (
        "You attempted to divide by zero, which is not allowed in mathematics or Python.",
        [
            "Check the value of the denominator before dividing.",
            "Guard the division with an `if denominator != 0:` condition.",
        ],
    ),
    "NameError": (
        "Python tried to use a variable or name that has not been defined yet.",
        [
            "Make sure the variable is defined before you use it.",
            "Check for typos in the variable or function name.",
        ],
    ),
    "TypeError": (
        "An operation or function was applied to a value of an inappropriate type.",
        [
            "Check the types of the variables used on the failing line.",
            "Convert values to the expected type (for example, `int(...)` or `str(...)`).",
        ],
    ),
    "IndexError": (
        "You tried to access a list (or similar container) at a position that does not exist.",
        [
            "Check the length of the list before indexing.",
            "Remember that valid indices go from 0 up to `len(list) - 1`.",
        ],
    ),
    "KeyError": (
        "You tried to access a dictionary key that does not exist.",
        [
            "Use `in` to check whether a key exists before accessing it.",
            "Use `dict.get(key, default)` if the key might be missing.",
        ],
    ),
}

def _python_error_help(
    exc_type: str,
    message: str,
    line: int | None = None,
) -> dict[str, Any]:
    exc_type = exc_type or ""
    entry = _ERROR_HELP.get(exc_type)
    if entry is not None:
        explanation, suggestions = entry
    else:
        explanation = "Your program raised a runtime error."
        suggestions = [
            "Read the error message carefully and check the referenced line number.",
            "Print intermediate values to understand what the program is doing before it crashes.",
        ]
    if line:
        explanation += f" Review line {line}."
    return {
        "type": exc_type,
        "message": message,
        "explanation": explanation,
        "suggestions": suggestions,
    }

def _parse_python_traceback(stderr: str) -> dict[str, Any]:
    if not stderr:
        return {
            "type": None,
            "message": "",
            "line": None,
            "explanation": "",
            "suggestions": [],
        }

    lines = stderr.strip().splitlines()
    exc_type = None
    exc_message = ""
    line_number: int | None = None

    file_line_pattern = re.compile(r'File ".*", line (\d+)')
    for line in lines:
        match = file_line_pattern.search(line)
        if match:
            with contextlib.suppress(ValueError):
                line_number = int(match.group(1))

    for candidate in reversed(lines):
        stripped = candidate.strip()
        if not stripped or stripped == "Traceback (most recent call last):":
            continue
        if ":" in stripped:
            exc_type, _, exc_message = stripped.partition(":")
            exc_type = exc_type.strip()
            exc_message = exc_message.strip()
        else:
            exc_type = stripped
        break

    help_data = _python_error_help(
        str(exc_type) if exc_type else "",
        exc_message,
        line=line_number,
    )
    help_data["line"] = line_number
    return help_data
