# tests/test_routing.py: how well does the embedding router do on phrases it has never seen?
# Run: venv/bin/python tests/test_routing.py          (router only, fast)
#      venv/bin/python tests/test_routing.py --full   (whole planner incl. LLM fallback, slower)
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import yaml, ollama

import main  # noqa: F401  (importing main registers every tool)
from brain.registry import get_all
from brain.router import Router

cases = yaml.safe_load((Path(__file__).parent / "routing_cases.yaml").read_text())
router = Router(ollama.Client())
router.load(get_all())
print(f"{len(router.examples)} examples, {len(cases)} test phrases\n")

rows = []
for text, expected in cases:
    r = router.route(text)
    rows.append((text, expected, r))

# How often is the top guess right, and how sure was it?
right = [r for t, e, r in rows if r["guess"] == e]
print(f"Top guess correct: {len(right)}/{len(rows)}")
for t, e, r in rows:
    if r["guess"] != e:
        print(f"  WRONG  {t!r}: guessed {r['guess']} (score {r['score']}, margin {r['margin']}, "
              f"nearest {r['nearest']!r}), expected {e}")

confident = [(t, e, r) for t, e, r in rows if r["action"]]
wrong_conf = [(t, e, r) for t, e, r in confident if r["action"] != e]
print(f"\nConfident (no LLM needed): {len(confident)}/{len(rows)}   "
      f"confident AND wrong: {len(wrong_conf)}  <- this number must stay ~0")
for t, e, r in wrong_conf:
    print(f"  CONFIDENTLY WRONG  {t!r} -> {r['action']}, expected {e}  (score {r['score']}, margin {r['margin']})")

if "--full" in sys.argv:
    from brain.planner import Planner
    p = Planner("qwen3.5:9b", router=router)
    bad, t0 = 0, time.perf_counter()
    for text, expected in cases:
        got = p.decision(text).get("action")
        if got != expected:
            bad += 1
            print(f"  PLANNER WRONG {text!r}: {got}, expected {expected}  (via {p.last_via})")
    print(f"\nFull planner: {len(cases) - bad}/{len(cases)} correct, "
          f"{(time.perf_counter() - t0) / len(cases):.1f}s per message on average")
