"""Field specs as data: what the coach edits (ADR-0007, 24 Nov).

Each field's description (what to extract, the boundaries: "el seguro de ejecución no es
solvencia") is what the extraction model reads in the tool schema; until 24 Nov it lived only in
code (`licita.extract.fields`), out of the coach's reach, while the coach edited six generic
rules in `prompts/extraction.md` (audit, 22 Nov).

`prompts/field_specs.yaml` lays descriptions over the code's, field by field: an empty file is
the code as it is. A coach run writes its proposal as such a file, so adopting it is a reviewed
diff of plain text, and a rollback is deleting a line.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import yaml

from licita.extract.fields import GROUPS, FieldGroup

SPECS_PATH = Path("prompts/field_specs.yaml")

Specs = dict[str, str]  # field name -> description


def load_specs(path: Path = SPECS_PATH) -> Specs:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text("utf-8")) or {}
    known = {f.name for g in GROUPS for f in g.fields}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"{path}: unknown fields {sorted(unknown)}")
    return {str(k): str(v).strip() for k, v in data.items()}


def save_specs(specs: Mapping[str, str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(dict(specs), allow_unicode=True, sort_keys=True, width=100)
    path.write_text(text, "utf-8")


def apply_specs(
    specs: Mapping[str, str], groups: Sequence[FieldGroup] = GROUPS
) -> tuple[FieldGroup, ...]:
    """The groups with each field's description replaced where `specs` has one."""
    return tuple(
        replace(
            g,
            fields=tuple(
                replace(f, description=specs[f.name]) if f.name in specs else f for f in g.fields
            ),
        )
        for g in groups
    )


def description(name: str, specs: Mapping[str, str] | None = None) -> str:
    """A field's description as the model reads it, with the overlay applied."""
    if specs and name in specs:
        return specs[name]
    for g in GROUPS:
        for f in g.fields:
            if f.name == name:
                return f.description
    raise KeyError(name)


def group_of(name: str) -> str:
    for g in GROUPS:
        if any(f.name == name for f in g.fields):
            return g.name
    raise KeyError(name)
