"""Scores the email reader. A blank is safe (you type it). A wrong value is dangerous."""
import json, os, pathlib, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import extract

CASES = json.loads(pathlib.Path(__file__).with_name("cases.json").read_text())


def grade(expected, got):
    if got == expected:
        return "correct"
    return "blank" if got is None else "WRONG"


def run(api_key=None, model=extract.DEFAULT_MODEL, pause=0.0, progress=None):
    rows = []
    for n, case in enumerate(CASES, 1):
        result, reader, _ = extract.read_email(case["email"], api_key, model)
        got_date = result["charge_date"].isoformat() if result["charge_date"] else None
        rows.append({"id": case["id"], "kind": case["kind"], "reader": reader,
                     "date": grade(case["charge_date"], got_date), "got_date": got_date,
                     "price": grade(case["price"], result["price"]), "got_price": result["price"]})
        if progress:
            progress(n / len(CASES))
        if api_key and pause:
            time.sleep(pause)
    return rows


def summary(rows):
    out = {f"{field}_{grade_}": sum(r[field] == grade_ for r in rows)
           for field in ("date", "price") for grade_ in ("correct", "blank", "WRONG")}
    out["cases"] = len(rows)
    out["answered_by_AI"] = sum(r["reader"] == "AI" for r in rows)
    out["stop"] = out["date_WRONG"] + out["price_WRONG"] > 0
    return out


if __name__ == "__main__":
    rows = run(os.environ.get("GEMINI_API_KEY"), pause=4.5)
    for r in rows:
        if "WRONG" in (r["date"], r["price"]):
            print("WRONG:", r)
    print(summary(rows))
