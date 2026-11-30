"""Courtline player board: season and recent form for the players Steven follows, how steady each stat is
(the lower the spread, the safer an alt-line cushion), and which defenses hold stars under their averages.

Usage: python3 -I player_board.py HOOPR_DIR [extra player names...]
Needs nba/player_box/parquet/player_box_2027.parquet (this season) from sportsdataverse/hoopR-nba-data.
"""
import os, sys
import numpy as np
import pandas as pd

H = sys.argv[1]
BOARD = ["Luka Doncic", "Austin Reaves", "Victor Wembanyama", "LeBron James", "Giannis Antetokounmpo",
         "Jalen Brunson", "Karl-Anthony Towns", "Tyrese Maxey", "Deni Avdija", "Jalen Johnson"] + sys.argv[2:]

b = pd.read_parquet(os.path.join(H, "nba/player_box/parquet/player_box_2027.parquet"))
b = b[(b.season_type == 2) & (pd.to_numeric(b.minutes, errors="coerce") > 0)].copy()
b["min"] = pd.to_numeric(b.minutes); b["game_date"] = b.game_date.astype(str)
b["pa"] = b.points + b.assists; b["pra"] = b.points + b.rebounds + b.assists
b = b.sort_values("game_date")
team_games = b.drop_duplicates(["team_abbreviation", "game_id"]).groupby("team_abbreviation").size()

rows = []
for name in BOARD:
    x = b[b.athlete_display_name == name]
    if x.empty: print("not found:", name); continue
    t = x.team_abbreviation.iloc[-1]; l5 = x.tail(5)
    r = {"player": name, "team": t, "gp": f"{len(x)}/{team_games[t]}", "last": x.game_date.iloc[-1][5:], "min": x["min"].mean()}
    for s in ("points", "rebounds", "assists", "pra"):
        r[s[:3]] = x[s].mean(); r[f"{s[:3]} L5"] = l5[s].mean()
    r["3pm"] = x.three_point_field_goals_made.mean()
    r["blk"] = x.blocks.mean()
    # spread as a share of the average: how far a typical night lands from his norm (lower = steadier prop)
    r["pts swing"] = f"{x.points.std() / x.points.mean():.0%}"; r["pra swing"] = f"{x.pra.std() / x.pra.mean():.0%}"
    r["pts 80% floor"] = x.points.quantile(0.2); r["pra 80% floor"] = x.pra.quantile(0.2)
    rows.append(r)
B = pd.DataFrame(rows).round(1)
pd.set_option("display.width", 260); pd.set_option("display.max_columns", 30)
print(f"PLAYER BOARD, 2026-27 through {b.game_date.max()}  (gp = games played / team games; 80% floor = he beat it in 4 of 5 games)")
print(B.to_string(index=False))

# defenses vs stars: players averaging 20+ (8+ games), points and FG% vs their own average excluding that game
st = b.groupby("athlete_id").agg(n=("points", "size"), s=("points", "sum"), fm=("field_goals_made", "sum"), fa=("field_goals_attempted", "sum"))
b = b.join(st, on="athlete_id")
b["avg"] = (b.s - b.points) / (b.n - 1); b["fg_avg"] = (b.fm - b.field_goals_made) / (b.fa - b.field_goals_attempted)
s = b[(b.avg >= 20) & (b.n >= 8)].copy()
s["vs"] = s.points - s.avg; s["fg_vs"] = s.field_goals_made / s.field_goals_attempted - s.fg_avg
D = s.groupby("opponent_team_abbreviation").agg(star_games=("vs", "size"), pts_vs_avg=("vs", "mean"), fg_pct_vs_avg=("fg_vs", "mean")).sort_values("pts_vs_avg")
D["fg_pct_vs_avg"] = (D.fg_pct_vs_avg * 100).round(1); D = D.round(1)
print("\nTOUGHEST DEFENSES ON STARS (20+ ppg scorers; points and FG% points vs their own average):")
print(D.head(8).to_string())
print("...\nEASIEST:")
print(D.tail(5).to_string())
