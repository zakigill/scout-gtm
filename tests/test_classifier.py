"""Accuracy check for classify.py on 50 real, hand-labelled headlines.

Run:  python tests/test_classifier.py      (costs about half a US cent)

Items come from Tech.eu, Sifted, EU-Startups, Real Deals and Companies House:
VC fund events, startup rounds, PE fund events, PE deals and general news.
Each item lists the categories accepted as correct (a few are genuinely ambiguous).
"""

import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import sheet  # noqa: E402,F401  (loads .env)
from classify import classify_items  # noqa: E402
from matching import normalise_name  # noqa: E402

TESTSET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "classifier_testset.json")


def firm_ok(expected, got):
    if not expected:
        return True
    a, b = normalise_name(expected), normalise_name(got)
    return bool(b) and (a == b or a in b or b in a)


def main():
    cases = json.load(open(TESTSET))
    results, cost = classify_items(cases)

    right, wrong = 0, []
    tp = fp = fn = 0
    trig_right = trig_total = firm_right = firm_total = 0
    confusion = Counter()
    for case, res in zip(cases, results):
        got = res["category"]
        want = case["expected_category"]
        confusion[(want[0], got)] += 1
        ok = got in want
        right += ok
        is_vc, want_vc = got == "vc_fund_event", want[0] == "vc_fund_event"
        tp += is_vc and want_vc
        fp += is_vc and not want_vc
        fn += want_vc and not is_vc and "unsure" not in want
        problems = []
        if not ok:
            problems.append(f"category {got} (want {'/'.join(want)})")
        if is_vc and want_vc:
            trig_total += 1
            if res["trigger_type"] in case["expected_trigger"]:
                trig_right += 1
            else:
                problems.append(f"trigger {res['trigger_type']} "
                                f"(want {'/'.join(case['expected_trigger'])})")
            if case["expected_firm"]:
                firm_total += 1
                if firm_ok(case["expected_firm"], res.get("firm_name", "")):
                    firm_right += 1
                else:
                    problems.append(f"firm '{res.get('firm_name')}' "
                                    f"(want '{case['expected_firm']}')")
        if res.get("check"):
            problems.append(f"[{res['check']}]")
        if problems:
            wrong.append((case["title"], problems))

    n = len(cases)
    print(f"\nCategory accuracy: {right}/{n} = {right / n:.0%}")
    print(f"VC fund events -> signals: precision {tp}/{tp + fp}, recall {tp}/{tp + fn}")
    print(f"Trigger type right (on VC events found): {trig_right}/{trig_total}")
    print(f"Firm name right (on VC events found): {firm_right}/{firm_total}")
    print(f"Cost: ${cost:.4f}")
    print("\nConfusion (expected -> got):")
    for (want, got), k in sorted(confusion.items()):
        print(f"  {want:18} -> {got:18} {k}")
    if wrong:
        print("\nItems with a problem:")
        for title, problems in wrong:
            print(f"  {title[:80]}\n      " + "; ".join(problems))


if __name__ == "__main__":
    main()
