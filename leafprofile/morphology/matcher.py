"""Deterministic exemplar matching behind a replaceable adapter."""

from dataclasses import dataclass
from statistics import mean
from typing import Protocol

from .features import CHANNELS, Profile, describe
from .geometry import parse_sketch


WEIGHTS = {"proportion": .50, "margin": .25, "veins": .25}


@dataclass(frozen=True)
class Reference:
    id: str
    taxon: str
    title: str
    sketch: dict


class Adapter(Protocol):
    name: str

    def rank(self, query: Profile, references: list[Reference]) -> dict: ...


def distance(channel, left, right):
    factors = {"proportion": (1.8,) * 8, "margin": (34, 13),
               "veins": (.12, .85, .85, .85, .85)}
    return min(1., mean(abs(a - b) * f for a, b, f in zip(left, right, factors[channel])))


def compare(query, ref_profile):
    parts = {}
    for channel in CHANNELS:
        observed, reference = query.groups[channel], ref_profile.groups[channel]
        delta = None if observed is None or reference is None else distance(channel, observed, reference)
        parts[channel] = {
            "used": delta is not None, "distance": delta, "weight": WEIGHTS[channel],
            "query": query.evidence[channel], "reference": ref_profile.evidence[channel],
        }
    used = [part for part in parts.values() if part["used"]]
    score = sum(item["weight"] * item["distance"] for item in used) / sum(item["weight"] for item in used)
    return score, parts


class OfflineMatcher:
    name = "profile-v1"
    max_distance = .21
    min_gap = .036

    def rank(self, query, references):
        best = {}
        for ref in references:
            score, parts = compare(query, describe(parse_sketch(ref.sketch)))
            candidate = {
                "taxon": ref.taxon, "reference_id": ref.id, "reference_title": ref.title,
                "reference_sketch": ref.sketch, "distance": score, "parts": parts,
            }
            existing = best.get(ref.taxon)
            if existing is None or (score, ref.id) < (existing["distance"], existing["reference_id"]):
                best[ref.taxon] = candidate
        ordered = sorted(best.values(), key=lambda item: (item["distance"], item["taxon"]))
        gap = ordered[1]["distance"] - ordered[0]["distance"] if len(ordered) > 1 else None
        state = "suggested"
        if not ordered:
            state = "empty"
        elif ordered[0]["distance"] > self.max_distance:
            state = "outside"
        elif gap is not None and gap < self.min_gap:
            state = "ambiguous"
        return {
            "state": state, "suggested": ordered[0]["taxon"] if state == "suggested" else None,
            "gap": gap, "model": self.name, "candidates": ordered[:4],
            "thresholds": {"distance": self.max_distance, "gap": self.min_gap},
        }
