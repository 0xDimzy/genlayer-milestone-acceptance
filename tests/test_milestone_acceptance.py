# Locally runnable tests: python3 tests/test_milestone_acceptance.py
# Stubs the small genlayer surface the contract uses, then exercises the
# real contract code: open, a rejected delivery naming failed criteria,
# a resubmission accepted, attempt exhaustion, cancel rules, worker
# locking, bounds and invalid verdicts. The LLM verdict itself is
# stubbed here; on Studionet validators produce it.
import importlib.util
import json
import py_compile
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "contracts" / "milestone_acceptance_registry.py"
CLIENT = "0x1111111111111111111111111111111111111111"
WORKER = "0x2222222222222222222222222222222222222222"
OTHER = "0x3333333333333333333333333333333333333333"

verdicts = []  # queued stub LLM answers


class Address:
    def __init__(self, value):
        self.as_hex = value if isinstance(value, str) else value.as_hex


def _identity(fn):
    return fn


gl = types.ModuleType("genlayer")
gl.contract = types.SimpleNamespace(Contract=object)
gl.public = types.SimpleNamespace(view=_identity, write=_identity)
gl.storage = types.SimpleNamespace(TreeMap=dict)
gl.message = types.SimpleNamespace(sender_address=Address(CLIENT))
gl.vm = types.SimpleNamespace(UserError=ValueError)
gl.nondet = types.SimpleNamespace(exec_prompt=lambda prompt: verdicts.pop(0))
gl.eq_principle = types.SimpleNamespace(prompt_comparative=lambda fn, rule: fn())
gl_types = types.ModuleType("genlayer.types")
gl_types.Address = Address
gl_types.u256 = int
gl_types.__all__ = ["Address", "u256"]
gl.types = gl_types
sys.modules["genlayer"] = gl
sys.modules["genlayer.types"] = gl_types

spec = importlib.util.spec_from_file_location("milestones", CONTRACT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

failures = []
CRITERIA = ("Public repository with a README covering install and usage | "
            "At least 10 automated tests, all passing | "
            "A live demo URL anyone can open")


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


def raises(name, fn):
    try:
        fn(); check(name, False)
    except ValueError:
        check(name, True)


def as_sender(address):
    gl.message.sender_address = Address(address)


def fresh(max_milestones=10, max_attempts=3):
    as_sender(CLIENT)
    c = mod.MilestoneAcceptanceRegistry.__new__(mod.MilestoneAcceptanceRegistry)
    c.milestones, c.attempts = {}, {}
    c.__init__("Grant milestones", max_milestones, max_attempts)
    return c


def main():
    py_compile.compile(str(CONTRACT), doraise=True)
    src = CONTRACT.read_text()
    check("compiles, v0.4.0 header", src.splitlines()[0] == "# v0.4.0")
    check("no funds/frontend code", "emit_transfer" not in src and "payable" not in src)

    c = fresh()
    c.open_milestone("Duplicate checker v1", WORKER, CRITERIA)
    m = json.loads(c.get_milestone(1))
    check("criteria parsed and numbered by order",
          len(m["criteria"]) == 3 and m["status"] == "open" and m["worker"] == WORKER)

    as_sender(OTHER)
    raises("non-worker cannot submit",
           lambda: c.submit_delivery(1, "I did the whole thing, trust me, it is all finished.", ""))

    as_sender(WORKER)
    verdicts.append(json.dumps({"reasoning": "Draft only; no tests or demo yet.",
                                "met": False, "failed_criteria": [2, 3]}))
    c.submit_delivery(1, "Repository and README are up. Tests and the live demo "
                         "are still coming soon.", "https://github.com/example/repo")
    m, a = json.loads(c.get_milestone(1)), json.loads(c.get_attempt(1))
    check("weak delivery rejected, milestone stays open",
          m["status"] == "open" and m["attempts_used"] == 1)
    check("failed criteria recorded exactly", a["failed_criteria"] == [2, 3] and not a["met"])

    verdicts.append(json.dumps({"reasoning": "Repo, 14 passing tests and demo all stated.",
                                "met": True, "failed_criteria": []}))
    c.submit_delivery(1, "Public repo with install and usage README, 14 automated "
                         "tests all passing, and the demo is live for anyone.",
                      "https://github.com/example/repo https://example.github.io/repo/")
    m = json.loads(c.get_milestone(1))
    check("strong resubmission accepted",
          m["status"] == "accepted" and m["accepted_attempt"] == 2)
    raises("accepted milestone takes no more deliveries",
           lambda: c.submit_delivery(1, "One more delivery that should never be judged.", ""))

    # Empty worker: first submitter locks in (also the one-account demo path).
    as_sender(CLIENT)
    c.open_milestone("Open bounty", "", CRITERIA)
    verdicts.append(json.dumps({"reasoning": "Nothing finished.", "met": False,
                                "failed_criteria": [1, 2, 3]}))
    c.submit_delivery(2, "Started sketching the idea, nothing is finished yet.", "")
    check("first submitter becomes worker",
          json.loads(c.get_milestone(2))["worker"] == CLIENT)
    as_sender(CLIENT)
    raises("cannot cancel after a judged attempt", lambda: c.cancel_milestone(2))

    c.open_milestone("Dropped idea", WORKER, CRITERIA)
    as_sender(WORKER)
    raises("only client cancels", lambda: c.cancel_milestone(3))
    as_sender(CLIENT)
    c.cancel_milestone(3)
    check("untouched milestone cancelled",
          json.loads(c.get_milestone(3))["status"] == "cancelled")

    # Exhaustion: bounded resubmissions end in closed_rejected.
    small = fresh(10, 2)
    small.open_milestone("Hard one", WORKER, CRITERIA)
    as_sender(WORKER)
    for _ in range(2):
        verdicts.append(json.dumps({"reasoning": "Still missing demo.", "met": False,
                                    "failed_criteria": [3]}))
        small.submit_delivery(1, "Repo and tests done, demo still not deployed yet.", "")
    check("attempts exhausted closes rejected",
          json.loads(small.get_milestone(1))["status"] == "closed_rejected")

    # Invalid verdicts never touch state.
    bad = fresh()
    bad.open_milestone("Guarded", WORKER, CRITERIA)
    as_sender(WORKER)
    verdicts.append(json.dumps({"reasoning": "bad id", "met": False, "failed_criteria": [9]}))
    raises("verdict naming missing criterion rejected",
           lambda: bad.submit_delivery(1, "A delivery summary long enough to be judged.", ""))
    verdicts.append(json.dumps({"reasoning": "inconsistent", "met": True,
                                "failed_criteria": [1]}))
    raises("inconsistent verdict rejected",
           lambda: bad.submit_delivery(1, "A delivery summary long enough to be judged.", ""))
    check("invalid verdicts left no attempts", bad.attempt_count == 0)

    as_sender(CLIENT)
    raises("too many criteria rejected",
           lambda: c.open_milestone("Many", "", " | ".join(["A criterion here"] * 7)))
    raises("short criterion rejected", lambda: c.open_milestone("Short", "", "done"))
    raises("bad worker address rejected",
           lambda: c.open_milestone("Bad worker", "not-an-address", CRITERIA))
    raises("missing milestone rejected",
           lambda: c.submit_delivery(99, "A delivery summary long enough to be judged.", ""))
    raises("max_attempts bound", lambda: fresh(10, 6))
    check("audit trail keeps every judged attempt", c.attempt_count == 3)
    check("missing milestone getter is empty", c.get_milestone(99) == "")

    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
