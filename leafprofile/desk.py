"""Case workflow shared by the HTTP routes."""

from uuid import uuid4

from .features import describe
from .geometry import parse_sketch
from .matcher import OfflineMatcher, Reference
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


class Desk:
    def __init__(self, store, adapter=None):
        self.store = store
        self.adapter = adapter if adapter is not None else OfflineMatcher()

    def bootstrap(self):
        refs = self.store.snapshot()
        return {"taxa": TAXA, "trials": trials(), "reference_count": len(refs), "cases": self.store.cases()}

    def load(self, case_id):
        case = self.store.get_case(case_id)
        if case is None:
            raise DeskError("找不到这张观察稿。", 404)
        return case

    def analyze(self, case, *, new=False):
        profile = describe(parse_sketch(case["sketch"]))
        refs = self.store.snapshot()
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
