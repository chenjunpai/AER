"""Summarize dedicated extra-search JSON events, including holdout behavior."""
import argparse
import json
from pathlib import Path


def gate(event):
    return event["best_mode"] <= 10 or 20 * event["best_bytes"] > 7 * (1 + 4 * event["height"] * event["width"])


def summarize(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    events = document["events"]
    gated = [event for event in events if gate(event)]
    return {"file": path.name, "recorded_mode": document["mode"], "search_calls": len(events),
            "winners": sum(event["winner"] for event in events),
            "saved_bytes": sum(event["saved_bytes"] for event in events),
            "search_seconds": sum(event["search_seconds"] for event in events),
            "gate_pass_count_from_these_events": len(gated),
            "gate_pass_winners": sum(event["winner"] for event in gated),
            "gate_pass_saved_bytes": sum(event["saved_bytes"] for event in gated)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tuning", nargs="+", type=Path, required=True)
    parser.add_argument("--holdout", nargs="+", type=Path, required=True)
    parser.add_argument("--gated-wrf", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    tuning = [summarize(path) for path in args.tuning]
    holdout = [summarize(path) for path in args.holdout]
    gated_wrf = summarize(args.gated_wrf)
    def total(rows):
        return {key: sum(row[key] for row in rows) for key in ("search_calls", "winners", "saved_bytes", "search_seconds",
                "gate_pass_count_from_these_events", "gate_pass_winners", "gate_pass_saved_bytes")}
    tuning_total = total(tuning)
    retention = 100 * tuning_total["gate_pass_saved_bytes"] / tuning_total["saved_bytes"] if tuning_total["saved_bytes"] else None
    wrf_on = next(row for row in tuning if row["file"] == "search-stats-wrf.json")
    wrf_check = {"on_gate_predicted_calls": wrf_on["gate_pass_count_from_these_events"],
                 "actual_gated_calls": gated_wrf["search_calls"],
                 "predicted_winners": wrf_on["gate_pass_winners"], "actual_gated_winners": gated_wrf["winners"],
                 "predicted_saved_bytes": wrf_on["gate_pass_saved_bytes"], "actual_gated_saved_bytes": gated_wrf["saved_bytes"]}
    wrf_check["exact_match"] = (
        wrf_check["on_gate_predicted_calls"] == wrf_check["actual_gated_calls"] and
        wrf_check["predicted_winners"] == wrf_check["actual_gated_winners"] and
        wrf_check["predicted_saved_bytes"] == wrf_check["actual_gated_saved_bytes"])
    report = {"status": "PASS" if wrf_check["exact_match"] else "FAIL", "tuning": tuning, "tuning_total": tuning_total,
              "holdout": holdout, "holdout_total": total(holdout), "tuning_gate_call_fraction_pct":
              100 * tuning_total["gate_pass_count_from_these_events"] / tuning_total["search_calls"],
              "tuning_gate_saved_byte_retention_pct": retention, "wrf_gated_replay": gated_wrf,
              "wrf_prediction_vs_actual": wrf_check,
              "note": "Statistics runs are instrumented and excluded from formal timing; holdout inputs were not used to choose the gate."}
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if not wrf_check["exact_match"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
