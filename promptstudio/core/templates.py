"""Single-pass template renderer with delimiter escaping."""

import re
from typing import Dict, List, Optional

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")
_TAG_BREAKOUT_RE = re.compile(r"<\s*/\s*([a-zA-Z0-9_\-]+)\s*>")


def extract_variables(template_text: str) -> List[str]:
    """Return unique variable names in order of first appearance."""
    seen: set[str] = set()
    ordered: List[str] = []
    for match in _VAR_PATTERN.finditer(template_text):
        name = match.group(1)
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def escape_delimiter_content(value: str, delimiter_tag: Optional[str] = None) -> str:
    """Escape XML-style closing tags (case- and whitespace-insensitive) in untrusted values.

    If delimiter_tag is provided, escapes closing tags matching that tag name;
    otherwise escapes all XML-like closing tags ``</...>`` so values cannot break out
    of surrounding XML delimiters.
    """
    if not value:
        return value

    def _replace(match: re.Match[str]) -> str:
        tag = match.group(1)
        if delimiter_tag is None or tag.lower() == delimiter_tag.lower():
            return match.group(0).replace("<", "&lt;").replace(">", "&gt;")
        return match.group(0)

    return _TAG_BREAKOUT_RE.sub(_replace, value)


def render_single_pass(
    template_text: str,
    variables: Dict[str, str],
    *,
    escape_delimiters: bool = True,
    delimiter_tag: Optional[str] = None,
    strict: bool = False,
) -> str:
    """Substitute ``{{var}}`` placeholders in a single regex pass.

    Values containing ``{{other_var}}`` are never re-expanded.
    """
    missing: List[str] = []

    def _subst(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in variables:
            if strict:
                missing.append(key)
            return match.group(0)
        raw_val = str(variables[key])
        if escape_delimiters:
            return escape_delimiter_content(raw_val, delimiter_tag=delimiter_tag)
        return raw_val

    rendered = _VAR_PATTERN.sub(_subst, template_text)
    if strict and missing:
        raise ValueError(f"Missing required template variable(s): {', '.join(sorted(set(missing)))}")
    return rendered
