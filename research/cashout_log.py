"""
Courtline cash-out tracker.

Reads a bet log CSV, fills in the computed cash-out columns, and prints a
summary by grade and by trigger so you can see whether live cash-outs are
saving money or costing it.

Usage:
    python cashout_log.py cashouts.csv
    python cashout_log.py cashouts.csv --write   # also saves computed columns back to the CSV

Columns you fill in:
    date, sport, game, bet, grade, stake, odds, cashed_out,
    cashout_amount, trigger, ride_result, notes

    odds         American odds, e.g. -110 or +150
    cashed_out   Y or N
    trigger      foul_trouble, pace, blowout, injury, line_move, other
    ride_result  W, L or P: how the bet WOULD have finished if you let it ride
                 (leave blank until the game is final)

Columns the script computes:
    full_payout    stake plus profit if the bet wins
    cashout_pct    cashout_amount as a % of full_payout
    ride_payout    what riding actually would have paid
    cashout_value  cashout_amount minus ride_payout
                   (positive = cashing out saved money, negative = it cost you)
"""

import argparse
import csv
import sys
from collections import defaultdict

INPUT_COLS = [
    "date", "sport", "game", "bet", "grade", "stake", "odds", "cashed_out",
    "cashout_amount", "trigger", "ride_result", "notes",
]
COMPUTED_COLS = ["full_payout", "cashout_pct", "ride_payout", "cashout_value"]
GRADE_ORDER = ["A", "B", "C", "D", "F"]


def to_float(value):
    try:
        return float(str(value).replace("$", "").strip())
    except (TypeError, ValueError):
        return None


def full_payout(stake, odds):
    """Stake plus profit at American odds."""
    if odds > 0:
        return stake + stake * odds / 100
    return stake + stake * 100 / abs(odds)


def compute_row(row):
    stake = to_float(row.get("stake"))
    odds = to_float(row.get("odds"))
    cash = to_float(row.get("cashout_amount"))
    result = (row.get("ride_result") or "").strip().upper()

    for col in COMPUTED_COLS:
        row[col] = ""

    if stake is None or odds is None or odds == 0:
        return row

    payout = full_payout(stake, odds)
    row["full_payout"] = f"{payout:.2f}"

    if cash is not None:
        row["cashout_pct"] = f"{cash / payout * 100:.1f}"

    ride = {"W": payout, "L": 0.0, "P": stake}.get(result)
    if ride is not None:
        row["ride_payout"] = f"{ride:.2f}"
        if cash is not None:
            row["cashout_value"] = f"{cash - ride:.2f}"

    return row


def summarize(rows, key):
    groups = defaultdict(list)
    for row in rows:
        if (row.get("cashed_out") or "").strip().upper() != "Y":
            continue
        if row.get("cashout_value") == "":
            continue
        label = (row.get(key) or "unlabeled").strip() or "unlabeled"
        groups[label].append(row)

    if not groups:
        return None

    def sort_key(label):
        if key == "grade":
            base = label[:1].upper()
            return (GRADE_ORDER.index(base) if base in GRADE_ORDER else 99, label)
        return (0, label)

    lines = [f"{key.title():<14}{'Count':>6}{'Avg %':>8}{'Beat ride':>11}{'Net value':>12}"]
    for label in sorted(groups, key=sort_key):
        g = groups[label]
        values = [float(r["cashout_value"]) for r in g]
        pcts = [float(r["cashout_pct"]) for r in g if r["cashout_pct"]]
        beat = sum(1 for v in values if v > 0)
        avg_pct = sum(pcts) / len(pcts) if pcts else 0
        lines.append(
            f"{label:<14}{len(g):>6}{avg_pct:>7.1f}%"
            f"{beat:>6}/{len(g):<4}{sum(values):>+11.2f}"
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Courtline cash-out tracker")
    parser.add_argument("csv_path")
    parser.add_argument("--write", action="store_true",
                        help="save computed columns back to the CSV")
    args = parser.parse_args()

    try:
        with open(args.csv_path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except FileNotFoundError:
        sys.exit(f"Can't find {args.csv_path}")

    rows = [compute_row(r) for r in rows]

    if args.write:
        fieldnames = INPUT_COLS + COMPUTED_COLS
        extra = [c for c in (rows[0].keys() if rows else []) if c not in fieldnames]
        with open(args.csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames + extra)
            writer.writeheader()
            writer.writerows(rows)
        print(f"Updated {args.csv_path}\n")

    pending = sum(
        1 for r in rows
        if (r.get("cashed_out") or "").strip().upper() == "Y"
        and not (r.get("ride_result") or "").strip()
    )

    for key in ("grade", "trigger"):
        table = summarize(rows, key)
        if table:
            print(f"Cash-outs by {key}\n{table}\n")

    if pending:
        print(f"{pending} cash-out(s) still need a ride_result once the game is final.")

    print("Net value above 0 means cashing out saved money versus riding.")


if __name__ == "__main__":
    main()
