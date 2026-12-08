"""Case workflow shared by the HTTP routes."""

from uuid import uuid4

from .calibration import build_report, validate_thresholds
from .features import describe
from .geometry import parse_sketch
from .matcher import DEFAULT_MAX_DISTANCE, DEFAULT_MIN_GAP, MODEL_NAME, OfflineMatcher, Reference
from .samples import TAXA, trials


class DeskError(ValueError):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def title_of(value, fallback):
    if value is None or value == "":
        return fallback
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise DeskError("标题应为 1 至 80 个字符。")
    return value.strip()


def factory_rule():
    return {
        "id": None, "version": 0, "source": "factory", "created_at": None,
        "model": MODEL_NAME, "distance": DEFAULT_MAX_DISTANCE, "gap": DEFAULT_MIN_GAP,
    }


class Desk:
    def __init__(self, store, adapter=None):
        self.store = store
        # A injected adapter follows the replaceable-adapter protocol and is
        # used as-is.  The default matcher is rebuilt per judgement from the
        # currently enabled threshold policy so adopting a new rule affects
        # new verdicts without rewriting archived ones.
        self.adapter = adapter

    def bootstrap(self):
        refs = self.store.snapshot()
        return {"taxa": TAXA, "trials": trials(), "reference_count": len(refs),
                "cases": self.store.cases(), "rule": self.active_rule()}

    def active_rule(self):
        row = self.store.active_policy()
        if row is None:
            return factory_rule()
        return {
            "id": row["id"], "version": row["version"], "source": row["source"],
            "created_at": row["created_at"], "model": MODEL_NAME,
            "distance": row["distance"], "gap": row["gap"],
        }

    @staticmethod
    def rule_echo(rule):
        """The rule snapshot embedded into a verdict's archived result."""
        return {
            "id": rule["id"], "version": rule["version"], "source": rule["source"],
            "model": rule["model"], "distance": rule["distance"], "gap": rule["gap"],
        }

    def load(self, case_id):
        case = self.store.get_case(case_id)
        if case is None:
            raise DeskError("找不到这张观察稿。", 404)
        return case

    def analyze(self, case, *, new=False):
        profile = describe(parse_sketch(case["sketch"]))
        refs = self.store.snapshot()
        rule = self.active_rule()
        if self.adapter is None:
            matcher = OfflineMatcher(rule["distance"], rule["gap"], rule=self.rule_echo(rule))
            answer = matcher.rank(profile, refs)
        else:
            answer = self.adapter.rank(profile, refs)
        verdict_id = uuid4().hex
        self.store.save_verdict(case, verdict_id, answer, [ref.id for ref in refs], new=new)
        return {**self.load(case["id"]), "active_verdict": verdict_id}

    def submit(self, sketch, title):
        valid = parse_sketch(sketch)
        case = {"id": uuid4().hex, "title": title_of(title, "未命名观察"), "sketch": valid.wire()}
        return self.analyze(case, new=True)

    def rerun(self, case_id):
        return self.analyze(self.load(case_id))

    def enroll(self, case_id, taxon, title):
        if not isinstance(taxon, str) or taxon not in TAXA:
            raise DeskError("请选择展馆内的标本类。")
        case = self.load(case_id)
        ref = Reference(uuid4().hex, taxon, title_of(title, case["title"]), case["sketch"])
        record, added = self.store.add_reference(ref, case_id)
        if not added and record["taxon"] != taxon:
            raise DeskError("这张观察稿已补录到其他类。", 409)
        return {"reference": record, "added": added, "case": self.load(case_id)}

    def calibration_report(self):
        report = build_report(self.store.snapshot(), self.active_rule())
        report["policies"] = self.store.policies()
        return report

    def adopt_thresholds(self, payload):
        if not isinstance(payload, dict):
            raise DeskError("请求须为 JSON 对象。")
        distance, gap = validate_thresholds(payload.get("distance"), payload.get("gap"))
        source = payload.get("source", "custom")
        if source not in ("suggested", "custom"):
            source = "custom"
        # The recommendation is recomputed server-side; a "suggested" adopt
        # must actually carry the recommended pair, otherwise it is a custom
        # decision even if the button was labelled.
        before = self.calibration_report()
        suggestion = before["suggestion"]
        if source == "suggested" and (
            abs(distance - suggestion["distance"]) > 1e-9 or
            abs(gap - suggestion["gap"]) > 1e-9
        ):
            source = "custom"
        summary = {
            "recommendation_rule": suggestion["rule"],
            "suggested": {"distance": suggestion["distance"], "gap": suggestion["gap"]},
            "rationale": suggestion["rationale"],
            "adopted": {"distance": distance, "gap": gap, "source": source},
        }
        self.store.adopt_policy(distance, gap, source, summary)
        report = self.calibration_report()
        return {"policy": self.active_rule(), "report": report}
