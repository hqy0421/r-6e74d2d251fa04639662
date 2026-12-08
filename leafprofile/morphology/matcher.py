"""Deterministic exemplar matching behind a replaceable adapter."""

from dataclasses import dataclass
from statistics import mean
from typing import Protocol

from .features import CHANNELS, Profile, describe
from .geometry import parse_sketch


WEIGHTS = {"proportion": .50, "margin": .25, "veins": .25}
MODEL_NAME = "profile-v1"
DEFAULT_MAX_DISTANCE = .21
DEFAULT_MIN_GAP = .036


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


def rank_candidates(query, references):
    """Per-taxon nearest reference, returned as raw sorted candidates.

    This performs no threshold rejection: callers (the desk matcher and the
    series calibration) decide the state with their own threshold pair.
    """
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
    return sorted(best.values(), key=lambda item: (item["distance"], item["taxon"]))


def gap_of(ordered):
    return ordered[1]["distance"] - ordered[0]["distance"] if len(ordered) > 1 else None


def classify(ordered, max_distance, min_gap):
    """Apply the distance ceiling and the top-two tie floor."""
    gap = gap_of(ordered)
    if not ordered:
        return {"state": "empty", "suggested": None, "gap": None}
    if ordered[0]["distance"] > max_distance:
        state = "outside"
    elif gap is not None and gap < min_gap:
        state = "ambiguous"
    else:
        state = "suggested"
    return {
        "state": state,
        "suggested": ordered[0]["taxon"] if state == "suggested" else None,
        "gap": gap,
    }


class OfflineMatcher:
    name = MODEL_NAME
    max_distance = DEFAULT_MAX_DISTANCE
    min_gap = DEFAULT_MIN_GAP

    def __init__(self, max_distance=None, min_gap=None, rule=None):
        self.max_distance = DEFAULT_MAX_DISTANCE if max_distance is None else max_distance
        self.min_gap = DEFAULT_MIN_GAP if min_gap is None else min_gap
        # Archived rule descriptor (policy version/id); echoed into verdicts so
        # a judgement keeps showing the thresholds it was made with.
        self.rule = rule

    def rank(self, query, references):
        ordered = rank_candidates(query, references)
        decision = classify(ordered, self.max_distance, self.min_gap)
        result = {
            **decision,
            "model": self.name,
            "candidates": ordered[:4],
            "thresholds": {"distance": self.max_distance, "gap": self.min_gap},
        }
        if self.rule is not None:
            result["rule"] = self.rule
        return result
