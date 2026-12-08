"""Series-separated rejection calibration.

The same original specimen (the exhibition board / 展板) often has several
tracings (拓描).  Validating one tracing against the other tracings of the
same board makes distances look artificially small and accuracy inflated.
This module runs the calibration the honest way:

* every probe is ranked against the library with **all** references of its
  own original-specimen series removed;
* when removing that series drains the probe's taxon class completely, the
  row is counted together with the out-of-library test pieces;
* raw distances and top-two ties are returned before any threshold is
  adopted, and a deterministic envelope rule proposes a threshold pair.

The module is database-free: ``build_report`` takes the current reference
snapshot and the active rule, so it is unit-testable and the HTTP/desk layer
only persists the decision.
"""

from dataclasses import dataclass
import math

from .features import describe
from .geometry import parse_sketch
from .matcher import (
    DEFAULT_MAX_DISTANCE,
    DEFAULT_MIN_GAP,
    MODEL_NAME,
    Reference,
    classify,
    compare,
)
from .samples import TAXA, references as seed_references, trials


CALIBRATION_SCHEMA = "leafprofile-calibration/1"
RECOMMEND_RULE = "series-envelope-v1"
# Inspection band for raw "two classes too close" reporting; it is the
# product's established tie floor (the factory gap threshold).
TIE_REPORT_GAP = DEFAULT_MIN_GAP
DISTANCE_LIMITS = (0.001, 1.0)
GAP_LIMITS = (0.0, 1.0)


class CalibrationError(ValueError):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


@dataclass(frozen=True)
class SeriesSpec:
    id: str
    label: str
    taxon: str | None
    ref_ids: tuple[str, ...]
    trial_ids: tuple[str, ...] = ()
    external: bool = False


# The four seeded classes each rest on one original board with two reference
# tracings.  Trials A/B/C are further tracings of those same boards; D is the
# explicitly out-of-library wide piece; E is the between-class boundary.
SERIES_SPECS: tuple[SeriesSpec, ...] = (
    SeriesSpec("board-reed", "澄针叶 · 原标本展板（两张参照拓描）", "reed",
               ("reed-1", "reed-2"), ("needle",)),
    SeriesSpec("board-fan", "圆幕叶 · 原标本展板（两张参照拓描）", "fan",
               ("fan-1", "fan-2"), ()),
    SeriesSpec("board-saw", "霜齿叶 · 原标本展板（两张参照拓描）", "saw",
               ("saw-1", "saw-2"), ("frost",)),
    SeriesSpec("board-heart", "云肩叶 · 原标本展板（两张参照拓描）", "heart",
               ("heart-1", "heart-2"), ("no-veins",)),
    SeriesSpec("board-outside", "库外宽形试片 · 馆内无对应原标本", None,
               (), ("outside",), external=True),
    SeriesSpec("board-between", "细宽之间试片 · 两类边界待判", None,
               (), ("between",)),
)

SERIES_BY_ID = {spec.id: spec for spec in SERIES_SPECS}
SERIES_BY_REF_ID = {ref_id: spec for spec in SERIES_SPECS for ref_id in spec.ref_ids}
SERIES_BY_TRIAL_ID = {trial_id: spec for spec in SERIES_SPECS for trial_id in spec.trial_ids}


def series_id_of_reference(ref):
    """Series membership of a live library reference.

    Seeded references belong to their board series.  A reference enrolled
    from an archived observation is a tracing of a new board, so it gets
    its own single-member series.
    """
    spec = SERIES_BY_REF_ID.get(ref.id)
    return spec.id if spec is not None else f"user:{ref.id}"


def series_label(ref):
    spec = SERIES_BY_REF_ID.get(ref.id)
    if spec is not None:
        return spec.label
    taxon = TAXA.get(ref.taxon, ref.taxon)
    return f"补录参照 · {ref.title}（{taxon} · 独立系列）"


def validate_thresholds(distance, gap):
    """Validate an adopt request; return rounded concrete floats."""
    if isinstance(distance, bool) or not isinstance(distance, (int, float)) or \
            not math.isfinite(float(distance)) or \
            not DISTANCE_LIMITS[0] < float(distance) <= DISTANCE_LIMITS[1]:
        raise CalibrationError("距离上限须是大于 0 且不超过 1 的数值。")
    if isinstance(gap, bool) or not isinstance(gap, (int, float)) or \
            not math.isfinite(float(gap)) or \
            not GAP_LIMITS[0] <= float(gap) <= GAP_LIMITS[1]:
        raise CalibrationError("并列分差下限须是 0 到 1 之间的数值。")
    return round(float(distance), 6), round(float(gap), 6)


def factory_rule():
    return {
        "id": None, "version": 0, "source": "factory", "created_at": None,
        "model": MODEL_NAME,
        "distance": DEFAULT_MAX_DISTANCE, "gap": DEFAULT_MIN_GAP,
    }


def _round3(value):
    return round(float(value) + 1e-12, 3)


def ranking_for_profile(query_profile, refs, profile_cache=None):
    """Compact per-taxon nearest ranking carrying series membership."""
    best = {}
    for ref in refs:
        if profile_cache is not None and ref.id in profile_cache:
            ref_profile = profile_cache[ref.id]
        else:
            ref_profile = describe(parse_sketch(ref.sketch))
            if profile_cache is not None:
                profile_cache[ref.id] = ref_profile
        score, _parts = compare(query_profile, ref_profile)
        candidate = {
            "taxon": ref.taxon,
            "taxon_title": TAXA.get(ref.taxon, ref.taxon),
            "reference_id": ref.id,
            "reference_title": ref.title,
            "series_id": series_id_of_reference(ref),
            "distance": score,
        }
        existing = best.get(ref.taxon)
        if existing is None or (score, ref.id) < (existing["distance"], existing["reference_id"]):
            best[ref.taxon] = candidate
    return sorted(best.values(), key=lambda item: (item["distance"], item["taxon"]))


def raw_ranking(sketch, refs, profile_cache=None):
    return ranking_for_profile(describe(parse_sketch(sketch)), refs, profile_cache)


def _outcome(ordered, rule):
    decision = classify(ordered, rule["distance"], rule["gap"])
    return {
        "state": decision["state"],
        "suggested": decision["suggested"],
        "suggested_title": TAXA.get(decision["suggested"], decision["suggested"])
        if decision["suggested"] else None,
        "gap": decision["gap"],
        "thresholds": {"distance": rule["distance"], "gap": rule["gap"]},
    }


def _bucket(item, grouped_pool):
    if item["taxon"] is None:
        return "outside" if item["external"] else "boundary"
    remaining = [ref for ref in grouped_pool if ref.taxon == item["taxon"]]
    return "known" if remaining else "drained"


def build_report(refs, current_rule):
    """Run the full series-separated calibration over the seeded panel.

    ``refs`` is the live reference snapshot (seeded rows plus any enrolled
    references).  The calibration panel itself is the deterministic built-in
    collection: the eight seeded reference tracings and the five trials.
    """
    current_rule = {**factory_rule(), **(current_rule or {})}
    seed_refs = [Reference(**row) for row in seed_references()]
    seed_by_id = {ref.id: ref for ref in seed_refs}
    trial_by_id = {row["id"]: row for row in trials()}
    profile_cache = {ref.id: describe(parse_sketch(ref.sketch)) for ref in refs}

    # Panel items: the five museum trials first, then the eight reference
    # tracings acting as leave-series-out probes.
    panel = []
    for trial in trials():
        spec = SERIES_BY_TRIAL_ID[trial["id"]]
        panel.append({
            "key": f"trial:{trial['id']}", "kind": "trial", "ref_id": None,
            "title": trial["title"], "sketch": trial["sketch"],
            "series_id": spec.id, "series_label": spec.label,
            "taxon": spec.taxon, "external": spec.external,
        })
    for ref in seed_refs:
        spec = SERIES_BY_REF_ID[ref.id]
        panel.append({
            "key": f"reference:{ref.id}", "kind": "reference", "ref_id": ref.id,
            "title": ref.title, "sketch": ref.sketch,
            "series_id": spec.id, "series_label": spec.label,
            "taxon": spec.taxon, "external": False,
        })

    series_view = []
    for spec in SERIES_SPECS:
        live_refs = [ref for ref in refs if series_id_of_reference(ref) == spec.id]
        series_view.append({
            "id": spec.id, "label": spec.label, "taxon": spec.taxon,
            "taxon_title": TAXA.get(spec.taxon) if spec.taxon else None,
            "reference_ids": list(spec.ref_ids),
            "reference_titles": [seed_by_id[rid].title for rid in spec.ref_ids if rid in seed_by_id],
            "trial_ids": list(spec.trial_ids),
            "trial_titles": [trial_by_id[tid]["title"] for tid in spec.trial_ids if tid in trial_by_id],
            "live_reference_count": len(live_refs),
        })

    items = []
    for item in panel:
        series_refs = [ref for ref in refs if series_id_of_reference(ref) == item["series_id"]]
        excluded_ids = sorted(ref.id for ref in series_refs)
        grouped_pool = [ref for ref in refs if series_id_of_reference(ref) != item["series_id"]]
        query_profile = describe(parse_sketch(item["sketch"]))
        grouped = ranking_for_profile(query_profile, grouped_pool, profile_cache)
        grouped_gap = grouped[1]["distance"] - grouped[0]["distance"] if len(grouped) > 1 else None

        # Leaky contrast: the ordinary validation that keeps same-board
        # siblings.  A reference probe excludes only its own catalog row so
        # the number is "one tracing tested against the other tracings".
        naive_pool = [ref for ref in refs if ref.id != item["ref_id"]]
        naive = ranking_for_profile(query_profile, naive_pool, profile_cache)
        same_series_distances = [
            compare(query_profile, profile_cache[ref.id])[0]
            for ref in series_refs if ref.id != item["ref_id"]
        ]
        same_series_best = min(same_series_distances) if same_series_distances else None

        bucket = _bucket(item, grouped_pool)
        tie = grouped_gap is not None and grouped_gap < TIE_REPORT_GAP
        row = {
            "key": item["key"], "kind": item["kind"], "title": item["title"],
            "series_id": item["series_id"], "series_label": item["series_label"],
            "taxon": item["taxon"],
            "taxon_title": TAXA.get(item["taxon"]) if item["taxon"] else None,
            "bucket": bucket,
            "external": item["external"],
            "own_class_remaining": bucket == "known",
            "excluded_reference_ids": excluded_ids,
            "excluded_titles": [ref.title for ref in series_refs],
            "same_series_best_distance": same_series_best,
            "grouped": {
                "candidates": grouped[:4],
                "nearest_distance": grouped[0]["distance"] if grouped else None,
                "nearest_taxon": grouped[0]["taxon"] if grouped else None,
                "nearest_taxon_title": grouped[0]["taxon_title"] if grouped else None,
                "gap": grouped_gap,
                "tie": tie,
                "tie_pair": [grouped[0]["taxon_title"], grouped[1]["taxon_title"]] if tie and len(grouped) > 1 else None,
                "current_outcome": _outcome(grouped, current_rule),
            },
            "naive": {
                "candidates": naive[:4],
                "nearest_distance": naive[0]["distance"] if naive else None,
                "nearest_taxon_title": naive[0]["taxon_title"] if naive else None,
                "gap": naive[1]["distance"] - naive[0]["distance"] if len(naive) > 1 else None,
                "current_outcome": _outcome(naive, current_rule),
            },
        }
        items.append(row)

    suggestion = recommend_thresholds(items, current_rule)
    suggested_rule = {**current_rule, "distance": suggestion["distance"], "gap": suggestion["gap"],
                      "source": "suggested", "model": MODEL_NAME}
    for row in items:
        row["grouped"]["suggested_outcome"] = _outcome(row["grouped"]["candidates"], suggested_rule)

    def evaluate(rule):
        states = {}
        correct = 0
        rejected = 0
        suggested = 0
        for row in items:
            outcome = _outcome(row["grouped"]["candidates"], rule)
            states[outcome["state"]] = states.get(outcome["state"], 0) + 1
            if outcome["state"] in ("outside", "ambiguous"):
                rejected += 1
            if outcome["state"] == "suggested":
                suggested += 1
            if protocol_ok(row, outcome):
                correct += 1
        return {"states": states, "correct": correct, "total": len(items),
                "rejected": rejected, "suggested": suggested}

    buckets = {}
    tie_rows = []
    for row in items:
        buckets[row["bucket"]] = buckets.get(row["bucket"], 0) + 1
        if row["grouped"]["tie"]:
            tie_rows.append({
                "key": row["key"], "title": row["title"], "series_label": row["series_label"],
                "gap": row["grouped"]["gap"], "pair": row["grouped"]["tie_pair"],
                "nearest_distance": row["grouped"]["nearest_distance"],
            })

    match_distances = [row["same_series_best_distance"] for row in items
                       if row["same_series_best_distance"] is not None]
    external_distances = [row["grouped"]["nearest_distance"] for row in items
                          if row["bucket"] in ("drained", "outside")
                          and row["grouped"]["nearest_distance"] is not None]
    naive_correct = sum(
        1 for row in items
        if row["taxon"] is not None and row["naive"]["current_outcome"]["state"] == "suggested"
        and row["naive"]["current_outcome"]["suggested"] == row["taxon"]
    )

    return {
        "schema": CALIBRATION_SCHEMA,
        "protocol": {
            "name": "series-separated-rejection-calibration",
            "description": "每次试识排除同一原标本系列的全部拓描；排空本类的行按库外试片统计。",
            "tie_report_gap": TIE_REPORT_GAP,
        },
        "model": MODEL_NAME,
        "current_rule": current_rule,
        "suggestion": suggestion,
        "series": series_view,
        "items": items,
        "ties": tie_rows,
        "statistics": {
            "total": len(items),
            "buckets": buckets,
            "drained_count": buckets.get("drained", 0),
            "outside_count": buckets.get("outside", 0),
            "boundary_count": buckets.get("boundary", 0),
            "known_count": buckets.get("known", 0),
            # The mandated aggregation: drained-own-class rows are tallied
            # with the out-of-library test pieces.
            "out_of_library_count": buckets.get("drained", 0) + buckets.get("outside", 0),
            "tie_count": len(tie_rows),
            "naive_suggested_correct": naive_correct,
            "match_envelope": {
                "same_series_min": min(match_distances) if match_distances else None,
                "same_series_max": max(match_distances) if match_distances else None,
            },
            "external_envelope": {
                "grouped_external_min": min(external_distances) if external_distances else None,
                "grouped_external_max": max(external_distances) if external_distances else None,
            },
            "current_rule_eval": evaluate(current_rule),
            "suggested_rule_eval": evaluate(suggested_rule),
        },
    }


def protocol_ok(row, outcome):
    """Whether a rule outcome matches the series-separated protocol label."""
    if row["bucket"] == "known":
        return outcome["state"] == "suggested" and outcome["suggested"] == row["taxon"]
    # drained / outside / boundary probes have no legitimate own-class
    # candidate in the separated pool: a rejection is the correct result.
    return outcome["state"] in ("outside", "ambiguous")


def recommend_thresholds(items, current_rule):
    """Envelope calibration.

    Distance ceiling: midpoint between the largest same-board tracing
    distance (the match regime a library board can actually produce) and the
    closest series-separated out-of-library distance (drained rows plus the
    explicit out-of-library trial).  Gap floor: midpoint between the largest
    raw gap inside the canonical tie band and the smallest gap above it.
    """
    match_distances = [row["same_series_best_distance"] for row in items
                       if row["same_series_best_distance"] is not None]
    external_distances = [row["grouped"]["nearest_distance"] for row in items
                          if row["bucket"] in ("drained", "outside")
                          and row["grouped"]["nearest_distance"] is not None]
    m_max = max(match_distances) if match_distances else DEFAULT_MAX_DISTANCE * 0.16
    e_min = min(external_distances) if external_distances else DEFAULT_MAX_DISTANCE
    distance = _round3((m_max + e_min) / 2)
    distance = min(DISTANCE_LIMITS[1], max(DISTANCE_LIMITS[0] + 0.001, distance))

    gaps = sorted(row["grouped"]["gap"] for row in items if row["grouped"]["gap"] is not None)
    below_band = [g for g in gaps if g < TIE_REPORT_GAP]
    above_band = [g for g in gaps if g >= TIE_REPORT_GAP]
    if below_band and above_band:
        gap = _round3((max(below_band) + min(above_band)) / 2)
        gap_basis = {
            "tie_cluster_max": round(max(below_band), 6),
            "separation_min": round(min(above_band), 6),
            "formula": "midpoint_of_tie_band_boundary",
        }
    else:
        gap = DEFAULT_MIN_GAP
        gap_basis = {"formula": "factory_default", "tie_cluster_max": None, "separation_min": None}

    rationale = (
        f"距离上限建议 {distance:.3f}：同系列拓描的最大最近距离为 {m_max:.3f}，"
        f"隔系列后按库外统计的最近距离下沿为 {e_min:.3f}，取两包络中点，"
        "使同展板拓描仍可建议、排空本类与库外试片落在拒识侧。"
        f"并列分差下限建议 {gap:.3f}：以 {TIE_REPORT_GAP:.3f} 的并列带为界，"
        f"取并列簇与清晰间隔之间的中点（{gap_basis.get('tie_cluster_max')} / "
        f"{gap_basis.get('separation_min')}），保留对前两类过近结果的拒识。"
    )
    return {
        "rule": RECOMMEND_RULE,
        "distance": distance,
        "gap": gap,
        "rationale": rationale,
        "basis": {
            "same_series_max": round(m_max, 6),
            "external_min": round(e_min, 6),
            "distance_formula": "midpoint_of_match_and_external_envelopes",
            **gap_basis,
        },
    }
