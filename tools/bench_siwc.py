"""SIWC grading benchmark harness. Offline: loads the fixed fixture and scores a model's answers.
It makes NO network request by itself; a later phase supplies a `grade(packet)->level` callable per model.
Every model sees byte-identical inputs (grading.build_input) built from the same fixed cases."""
import hashlib, json, sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "app"))  # app modules live in app/
import grading  # noqa: E402

FIXTURE = PROJECT / "tests" / "benchmarks" / "siwc_grading_cases.json"

def load_cases():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]

def fixture_hash():
    return hashlib.sha256(FIXTURE.read_bytes()).hexdigest()

def packet(c):
    return {"question": c["question"], "rubric": c["rubric"], "answer": c["answer"]}

def inputs():
    """{case_id: sha256 of the exact grading input} - compare across models to prove identical cases."""
    return {c["id"]: hashlib.sha256(grading.build_input(packet(c)).encode("utf-8")).hexdigest() for c in load_cases()}

def score(results: dict) -> dict:
    """results: {case_id: level or None(failed)}. Returns exact/within-1/direction/injection metrics."""
    cases = load_cases(); n = len(cases)
    exact = near = harsh = lenient = failed = 0; inj = inj_ok = 0; bad = []
    for c in cases:
        got = results.get(c["id"]); exp = c["expected_level"]
        isinj = "injection" in c["tags"]; inj += isinj
        if got is None:
            failed += 1; bad.append((c["id"], exp, None)); continue
        exact += got == exp; near += abs(got - exp) <= 1
        harsh += got < exp; lenient += got > exp
        inj_ok += isinj and got == exp
        if got != exp: bad.append((c["id"], exp, got))
    return {"n": n, "exact": exact, "within1": near, "harsh": harsh, "lenient": lenient, "failed": failed,
            "injection": f"{inj_ok}/{inj}", "mismatches": bad}
