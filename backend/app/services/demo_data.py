"""Lecture des données de démonstration (data/demo/), hors base de données."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from app.core.timeline import TraceInput
from app.domain_engines import Response


@dataclass
class DemoData:
    institution: dict[str, Any]
    events: dict[str, Any]

    @property
    def sessions(self) -> list[dict[str, Any]]:
        return self.events["sessions"]

    @property
    def session_ids(self) -> list[str]:
        return [s["id"] for s in self.sessions]

    def raw_events(self, student: str | None = None) -> list[dict[str, Any]]:
        return [e for e in self.events["events"] if student is None or e["student"] == student]

    def traces(self, student: str) -> list[TraceInput]:
        return [to_trace(e) for e in self.raw_events(student)]

    @property
    def student_ids(self) -> list[str]:
        return [s["id"] for s in self.events["students"]]


def to_trace(e: dict[str, Any]) -> TraceInput:
    return TraceInput(
        id=e["id"],
        session=e["session"],
        activity=e.get("activity") or e["assessment_item"],
        response=Response.from_mapping(e),
        occurred_at=e.get("at"),
        via_intervention=e.get("via_intervention"),
    )


def read_demo(demo_dir: Path | str) -> DemoData:
    demo_dir = Path(demo_dir)
    with open(demo_dir / "institution.yaml", encoding="utf-8") as f:
        inst = yaml.safe_load(f)
    with open(demo_dir / "learning_events.yaml", encoding="utf-8") as f:
        events = yaml.safe_load(f)
    return DemoData(inst, events)


def read_expected_states(demo_dir: Path | str) -> dict[str, Any]:
    with open(Path(demo_dir) / "expected_states.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)
