"""Decide which personal dates the main scrape already covers.

A personal window reuses saved main fares when the origin and destination
match and the departure date sits inside a main route window. Only the
departure dates outside that overlap become a scrape job. Identical uncovered
windows share one fingerprint so two people do not schedule the same search.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta

from scraper.config import AppConfig

DEFAULT_TRIP_LENGTHS = tuple(range(7, 16))


@dataclass(frozen=True)
class Segment:
    start: date
    end: date


@dataclass(frozen=True)
class DestinationPlan:
    dest: str
    label: str
    trip_length_days: tuple[int, ...]
    covered: tuple[Segment, ...]
    uncovered: tuple[Segment, ...]

    def fingerprint(self, origin: str, segment: Segment) -> str:
        lengths = ",".join(str(length) for length in self.trip_length_days)
        payload = f"{origin}|{self.dest}|{segment.start.isoformat()}|{segment.end.isoformat()}|{lengths}"
        return hashlib.sha256(payload.encode()).hexdigest()[:32]


def _merge(segments: list[Segment]) -> list[Segment]:
    ordered = sorted(segments, key=lambda item: (item.start, item.end))
    merged: list[Segment] = []
    for segment in ordered:
        if not merged or segment.start > merged[-1].end + timedelta(days=1):
            merged.append(segment)
            continue
        previous = merged[-1]
        merged[-1] = Segment(previous.start, max(previous.end, segment.end))
    return merged


def _intersect(start: date, end: date, blocks: list[Segment]) -> list[Segment]:
    found: list[Segment] = []
    for block in blocks:
        left = max(start, block.start)
        right = min(end, block.end)
        if left <= right:
            found.append(Segment(left, right))
    return _merge(found)


def _subtract(start: date, end: date, blocks: list[Segment]) -> list[Segment]:
    spans = [Segment(start, end)]
    for block in _merge(blocks):
        nxt: list[Segment] = []
        for span in spans:
            if block.end < span.start or block.start > span.end:
                nxt.append(span)
                continue
            if block.start > span.start:
                nxt.append(Segment(span.start, block.start - timedelta(days=1)))
            if block.end < span.end:
                nxt.append(Segment(block.end + timedelta(days=1), span.end))
        spans = [span for span in nxt if span.start <= span.end]
    return spans


def plan_destination(
    config: AppConfig,
    origin: str,
    dest: str,
    start: date,
    end: date,
) -> DestinationPlan:
    """Split one personal window into main-scrape overlap and dates still to fetch."""
    windows: list[Segment] = []
    lengths: tuple[int, ...] = ()
    label = dest
    for route in config.routes:
        if not route.active or origin not in route.origins or dest not in route.destinations:
            continue
        windows.append(Segment(route.depart_window.start, route.depart_window.end))
        if not lengths and route.trip_length_days:
            lengths = tuple(route.trip_length_days)
        if route.label:
            label = route.label
    if not lengths:
        lengths = DEFAULT_TRIP_LENGTHS
    covered = tuple(_intersect(start, end, windows))
    uncovered = tuple(_subtract(start, end, windows))
    return DestinationPlan(
        dest=dest,
        label=label,
        trip_length_days=lengths,
        covered=covered,
        uncovered=uncovered,
    )


def reused_searches(latest: dict | None, origin: str, dest: str, segments: tuple[Segment, ...]) -> list[dict]:
    """Saved main fares whose departure date falls in a covered segment."""
    if not latest or not segments:
        return []
    rows: list[dict] = []
    seen: set[str] = set()
    for route in latest.get("routes") or []:
        if not isinstance(route, dict):
            continue
        for search in route.get("searches") or []:
            if not isinstance(search, dict):
                continue
            if search.get("origin") != origin or search.get("dest") != dest:
                continue
            if not isinstance(search.get("price"), int):
                continue
            key = str(search.get("key") or "")
            if not key or key in seen:
                continue
            try:
                depart = date.fromisoformat(str(search.get("depart")))
            except ValueError:
                continue
            if any(segment.start <= depart <= segment.end for segment in segments):
                seen.add(key)
                rows.append(dict(search))
    rows.sort(key=lambda item: (item.get("depart") or "", item.get("return") or "", item.get("origin") or ""))
    return rows
