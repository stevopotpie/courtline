"""Courtline: players who may return tonight from an injury absence, and what to expect from them.

Measured on regular season box scores (hoopR, ESPN): a rotation player's first and second games back after missing
time for an injury, compared with his own season average (leave one out). Single games missed for rest or load
management are listed separately and get no adjustment (Nov 9 2026 check, 3 seasons of starters: +3.6% points,
about +/-5%, so not proven). Courtline has no props model yet, so this is a reference list for prop shopping.

Usage: python3 -I returns.py HOOPR_DIR [YYYY-MM-DD]
Needs nba/player_box/parquet/player_box_YYYY.parquet for this season and the last two, and the schedules.
"""
import glob, os, sys
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

H = sys.argv[1]
ET = ZoneInfo("America/New_York")
today = datetime.strptime(sys.argv[2], "%Y-%m-%d").date() if len(sys.argv) > 2 else datetime.now(ET).date()
MIN_MPG = 24                 # rotation players only
SHRINK_N = 50                # a bucket with n cases keeps n / (n + 50) of its measured effect
REST = r"REST|MANAGEMENT"
NOT_INJURY = r"COACH|SUSPEN|NOT WITH|LEAGUE|TRADE|PERSONAL"


def load(path):
    b = pd.read_parquet(path)
    b = b[b.season_type == 2].copy()
    b["game_date"] = pd.to_datetime(b.game_date).dt.date
    b["m"] = pd.to_numeric(b.minutes, errors="coerce").fillna(0)
    b["played"] = b.m > 0
    r = b.reason.fillna("").str.upper()
    b["why"] = np.where(b.played, "", np.where(r.str.contains(REST), "rest", np.where(r.str.contains(NOT_INJURY) | (r == ""), "other", "injury")))
    return b.sort_values(["athlete_id", "game_date"])


def bucket(missed):
    return "1" if missed == 1 else "2" if missed == 2 else "3+"


def measure(files):
    """Average points and minutes vs the player's own average, first and second game back from injury."""
    out = []
    for f in files:
        b = load(f)
        for _, x in b.groupby("athlete_id"):
            x = x.reset_index(drop=True); pl = x[x.played]
            if len(pl) < 20 or pl.m.mean() < MIN_MPG:
                continue
            run, why, back_at = 0, None, {}
            for i, row in x.iterrows():
                if not row.played:
                    run += 1; why = why or row.why; continue
                if run and why == "injury":
                    back_at[i] = run
                run, why = 0, None
            for i, missed in back_at.items():
                o = pl[pl.index != i]
                nxt = pl[pl.index > i].head(1)
                for k, j in (("g1", i), ("g2", nxt.index[0] if len(nxt) else None)):
                    if j is None:
                        continue
                    oo = pl[pl.index != j]
                    out.append(dict(game=k, b=bucket(missed), pts=x.at[j, "points"] / oo.points.mean(), mins=x.at[j, "m"] / oo.m.mean()))
    d = pd.DataFrame(out)
    eff = {}
    for (g, b_), y in d.groupby(["game", "b"]):
        n = len(y); s = n / (n + SHRINK_N)
        eff[(g, b_)] = dict(n=n, pts=1 + (y.pts.mean() - 1) * s, mins=1 + (y.mins.mean() - 1) * s)
    return eff


def tonight(cur, sched, eff):
    """Rotation players on tonight's teams who missed their team's latest game(s) for an injury or rest."""
    games = sched[(sched.game_date == today) & (sched.season_type == 2)]
    rows = []
    for g in games.itertuples():
        for team, opp in ((g.away_abbreviation, g.home_abbreviation), (g.home_abbreviation, g.away_abbreviation)):
            t = cur[(cur.team_abbreviation == team) & (cur.game_date < today)]
            dates = sorted(t.game_date.unique())
            if not dates:
                continue
            for pid, x in t.groupby("athlete_id"):
                x = x.set_index("game_date").reindex(dates)
                pl = x[x.played == True]
                if len(pl) < 3 or pl.m.mean() < MIN_MPG or x.played.iloc[-1] == True:
                    continue
                missed, why, k = 0, None, len(dates) - 1
                while k >= 0 and x.played.iloc[k] != True:
                    missed += 1; why = why or (x.why.iloc[k] if isinstance(x.why.iloc[k], str) else "injury"); k -= 1
                if why == "other":
                    continue
                reason = x.reason.iloc[-1] if isinstance(x.reason.iloc[-1], str) else "no box score row, reason unknown"
                e = eff.get(("g1", bucket(missed))) if why == "injury" else None
                rows.append(dict(game=f"{g.away_abbreviation} at {g.home_abbreviation}", team=team,
                                 player=pl.athlete_display_name.iloc[-1], missed=missed, why=why, reason=reason.capitalize(),
                                 pts=pl.points.mean(), mins=pl.m.mean(),
                                 x_pts=pl.points.mean() * (e["pts"] if e else 1), x_mins=pl.m.mean() * (e["mins"] if e else 1)))
            # second game back: played the team's last game after an injury absence right before it
            for pid, x in t.groupby("athlete_id"):
                x = x.set_index("game_date").reindex(dates)
                pl = x[x.played == True]
                if len(dates) < 2 or len(pl) < 3 or pl.m.mean() < MIN_MPG or x.played.iloc[-1] != True or x.played.iloc[-2] == True:
                    continue
                missed, k = 0, len(dates) - 2
                while k >= 0 and x.played.iloc[k] != True:
                    missed += 1; k -= 1
                if x.why.iloc[-2] != "injury":
                    continue
                e = eff.get(("g2", bucket(missed)))
                rows.append(dict(game=f"{g.away_abbreviation} at {g.home_abbreviation}", team=team,
                                 player=pl.athlete_display_name.iloc[-1], missed=missed, why="2nd game back", reason="",
                                 pts=pl.points.mean(), mins=pl.m.mean(),
                                 x_pts=pl.points.mean() * (e["pts"] if e else 1), x_mins=pl.m.mean() * (e["mins"] if e else 1)))
    return pd.DataFrame(rows)


if __name__ == "__main__":
    files = sorted(glob.glob(os.path.join(H, "nba/player_box/parquet/player_box_20*.parquet")))
    sched = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(os.path.join(H, "nba/schedules/parquet/nba_schedule_20*.parquet")))])
    sched["game_date"] = pd.to_datetime(sched.game_date).dt.date
    season = int(sched[sched.game_date >= today].season.min())
    cur_f = os.path.join(H, f"nba/player_box/parquet/player_box_{season}.parquet")
    past = [f for f in files if int(f[-12:-8]) in (season - 3, season - 2, season - 1)]
    if not os.path.exists(cur_f) or not past:
        sys.exit(f"returns: need player_box files for {season} and earlier seasons in {H}")
    eff = measure(past)
    t = tonight(load(cur_f), sched, eff)
    print("returns effects (first game back, by games missed): " + ", ".join(
        f"{b_} missed: pts {(v['pts'] - 1) * 100:+.0f}%, min {(v['mins'] - 1) * 100:+.0f}% (n={v['n']})"
        for (g, b_), v in sorted(eff.items()) if g == "g1"))
    if t.empty:
        print("possible returns tonight: none"); sys.exit()
    print("possible returns tonight (status not known here; check the injury report):")
    for r in t.sort_values(["game", "pts"], ascending=[True, False]).itertuples():
        tag = "rest, no adjustment" if r.why == "rest" else ("2nd game back" if r.why == "2nd game back" else f"missed {r.missed}, {r.reason}")
        print(f"  {r.game}: {r.player} ({r.team}) {tag} | season {r.pts:.1f} pts in {r.mins:.0f} min -> expect {r.x_pts:.1f} in {r.x_mins:.0f}")
