"""Predicate dataclasses for MobAI DSL.

- Predicate: the main element matcher (text/type/state/nested).
- Near: predicate fragment for Predicate.near (target + direction + max_distance).

Prefer text_contains over text - UI text shifts with state and locale.
Add `type` alongside text matchers when several element types share text.
"""
from dataclasses import dataclass, asdict
from typing import Optional, Union


def _clean(d):
    if isinstance(d, dict):
        return {k: _clean(v) for k, v in d.items() if v is not None}
    return d


@dataclass
class Near:
    """Predicate fragment for a Predicate's `near` field.

    Same text matcher fields as Predicate plus direction and max_distance.
    direction: below, above, left, right, any.
    """
    text: Optional[str] = None
    text_contains: Optional[str] = None
    text_starts_with: Optional[str] = None
    text_regex: Optional[str] = None
    type: Optional[str] = None
    direction: Optional[str] = None
    max_distance: Optional[int] = None

    def to_dict(self) -> dict:
        return _clean(asdict(self))


@dataclass
class Predicate:
    """Element matcher. Native fields by default; web via css_selector/xpath."""
    # native text matchers
    text: Optional[str] = None
    text_contains: Optional[str] = None
    text_starts_with: Optional[str] = None
    text_regex: Optional[str] = None
    # native filters
    type: Optional[str] = None
    accessibility_id: Optional[str] = None
    enabled: Optional[bool] = None
    visible: Optional[bool] = None
    selected: Optional[bool] = None
    bounds_hint: Optional[str] = None
    index: Optional[int] = None
    # nested - Near/Predicate instances or plain dicts both accepted
    near: Optional[Union[Near, dict]] = None
    parent_of: Optional[Union["Predicate", dict]] = None
    # web
    css_selector: Optional[str] = None
    xpath: Optional[str] = None

    def to_dict(self) -> dict:
        return _clean(asdict(self))
