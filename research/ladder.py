"""Courtline stat ladder v2: likely stats and the chance of clearing each level, adjusted for tonight.
Usage: python3 -I ladder.py HOOPR_DIR [player names...]   (edit GAMES, OUT, QUESTIONABLE below for the night; no names = top 3 scorers per team)
Adjustments:
- base: 70% season average + 30% last 5
- defense: how tonight's opponent treats 20+ ppg scorers (points, PRA), shrunk g/(g+20)
- teammates out tonight: the player's with/without split vs each OUT teammate (same team, 2025-26 and 2026-27),
  only in seasons that teammate played for the team, shrunk n/(n+8) and scaled by the share of base games that teammate played (games he already missed are in the base)
- returning from absence: missed his team's last 1 game -1% pts, 2 games 0%, 3+ games -8% pts (RUNBOOK returns study)
- back-to-back: none. 2023-24 to 2026-27, 28+ min players who suited up on a back-to-back scored within 1% of
  their average (2,825 games), so a B2B matters only through who sits
- questionable players are flagged; the ladder assumes a normal game
"""
import sys, pandas as pd, numpy as np
from math import erf, sqrt
H=sys.argv[1]
GAMES={'DEN':'PHI','MEM':'DET','CHA':'BOS','IND':'ATL','BKN':'OKC','ORL':'DAL','LAL':'NO','NY':'MIL','TOR':'SA','SAC':'PHX','MIN':'LAC'}
GAMES.update({v:k for k,v in list(GAMES.items())})
OUT={'DEN':['Spencer Jones'],'PHI':['Jaylen Brown','Dean Wade'],'MEM':['Zach Edey','Scotty Pippen Jr.','Cameron Boozer','Jerami Grant','GG Jackson'],
     'DET':['Jalen Duren'],'CHA':['Dennis Schroder','Kon Knueppel'],'IND':['Tyrese Haliburton'],'ATL':['Jock Landale','CJ McCollum','Asa Newell','Mouhamed Gueye'],
     'BKN':['Moritz Wagner','Nolan Traore'],'OKC':['Jaylin Williams','Jalen Williams','Chet Holmgren','Cason Wallace'],'ORL':['Paolo Banchero','Jonathan Isaac','Noah Penda'],
     'DAL':['Dereck Lively II','Marcus Sasser','Caleb Martin'],'NO':['Dejounte Murray'],'NY':['Josh Hart','Jordan Clarkson','Andre Drummond'],
     'MIL':['Myles Turner','Kasparas Jakucionis'],'TOR':['Kawhi Leonard','RJ Barrett'],'SA':['Stephon Castle','Tobias Harris'],'SAC':['Zach LaVine'],
     'MIN':['LaMelo Ball','Anthony Edwards','Donte DiVincenzo','Jaylen Clark'],'LAC':['Bradley Beal','Yanic Konan Niederhauser'],'LAL':[],'BOS':[],'PHX':[]}
QUESTIONABLE={'Cade Cunningham','Kevin Huerter','Christian Braun','Matisse Thybulle','Bennedict Mathurin','Herbert Jones','Yves Missi','Jaime Jaquez Jr.','Julian Champagnie'}
PLAYERS=sys.argv[2:] or None   # None = top 3 scorers (24+ min) on each team tonight
STATS=['points','rebounds','assists','pra']
LV={'points':[10,15,20,25,30,35],'rebounds':[4,6,8,10,12,14],'assists':[2,4,6,8,10],'pra':[20,25,30,35,40,45,50]}

B=pd.concat([pd.read_parquet(f'{H}/nba/player_box/parquet/player_box_{y}.parquet') for y in (2026,2027)])
B=B[B.season_type==2].copy(); B['min']=pd.to_numeric(B.minutes,errors='coerce').fillna(0); B['pra']=B.points+B.rebounds+B.assists
B['game_date']=B.game_date.astype(str); B=B.sort_values('game_date')
cur=B[B.season==B.season.max()]; P=cur[cur['min']>0]
# defense vs stars
st=P.groupby('athlete_id').agg(n=('points','size'),s=('points','sum'),sp=('pra','sum'))
j=P.join(st,on='athlete_id'); j['avg']=(j.s-j.points)/(j.n-1); j['pavg']=(j.sp-j.pra)/(j.n-1)
s=j[(j.avg>=20)&(j.n>=8)].assign(v=lambda d:d.points-d.avg,pv=lambda d:d.pra-d.pavg)
D=s.groupby('opponent_team_abbreviation').agg(p=('v','mean'),pr=('pv','mean'),g=('v','size'))
D['p']*=D.g/(D.g+20); D['pr']*=D.g/(D.g+20)
def played_ids(team,name,frame):
    x=frame[(frame.team_abbreviation==team)&(frame.athlete_display_name==name)&(frame['min']>0)]
    return set(x.game_id)
if PLAYERS is None:
    PLAYERS=[]
    for t in GAMES:
        x=P[P.team_abbreviation==t]; g=x.groupby('athlete_display_name').agg(n=('points','size'),m=('min','mean'),p=('points','mean'))
        PLAYERS+=list(g[(g.n>=5)&(g.m>=24)&(~g.index.isin(OUT.get(t,[])))].sort_values('p',ascending=False).head(3).index)
rows=[]
for nm in PLAYERS:
    x=P[P.athlete_display_name==nm]
    if x.empty: continue
    t=x.team_abbreviation.iloc[-1]; o=GAMES[t]; n=len(x)
    notes=[]
    # returning from absence
    tgames=cur[cur.team_abbreviation==t].drop_duplicates('game_id').sort_values('game_date').game_id.tolist()
    mine=set(x.game_id); k=0
    for gid in reversed(tgames):
        if gid in mine: break
        k+=1
    ret={0:1.0,1:0.99,2:1.0}.get(k,0.92)
    if k: notes.append(f"back after {k} missed ({ret-1:+.0%} pts)")
    # teammates out: with/without over 2 seasons, same team
    hist=B[(B.team_abbreviation==t)]
    me=hist[(hist.athlete_display_name==nm)&(hist['min']>0)]
    tm={c:0.0 for c in STATS}
    for T in OUT.get(t,[]):
        tp=hist[(hist.athlete_display_name==T)&(hist['min']>=20)]
        if len(tp)<5: continue
        seas=set(tp.season); mm=me[me.season.isin(seas)]          # only seasons T was on this team
        sp=set(tp.game_id); wo=mm[~mm.game_id.isin(sp)]; wi=mm[mm.game_id.isin(sp)]
        if len(wo)<2 or len(wi)<3: continue
        share=x.game_id.isin(sp).mean()            # share of this season's base games he played with T
        if share==0: continue
        sh=len(wo)/(len(wo)+8)
        d={c:(wo[c].mean()-wi[c].mean())*sh*share for c in STATS}
        for c in STATS: tm[c]+=d[c]
        if abs(d['points'])>=0.5 or abs(d['pra'])>=0.8: notes.append(f"{T.split()[-1]} out {d['points']:+.1f} pts/{d['pra']:+.1f} PRA (n={len(wo)})")
    out=dict(player=nm,team=t,opp=o,flag='Q' if nm in QUESTIONABLE else '')
    for c in STATS:
        v=x[c].astype(float); base=0.7*v.mean()+0.3*v.tail(5).mean()
        adj=D.p.get(o,0)*base/25 if c=='points' else (D.pr.get(o,0)*base/35 if c=='pra' else 0)
        proj=(base+adj+tm[c])*ret
        sd=v.std(); sim=v-v.mean()+proj; pr={}
        for l in LV[c]:
            emp=(sim>l-0.5).mean(); nor=0.5*(1-erf((l-0.5-proj)/(sd*sqrt(2))))
            pr[l]=(n*emp+10*nor)/(n+10)
        out[c]=(proj,pr)
        bl=round((0.6*v.mean()+0.4*v.tail(10).mean())*2)/2; bl=bl if bl%1 else bl+0.5   # proxy for the book's main line
        po=((sim>bl).mean()*n+10*0.5*(1-erf((bl-proj)/(sd*sqrt(2)))))/(n+10)
        out.setdefault('cand',[]).append((c,bl,po,n))
    out['notes']='; '.join(notes); rows.append(out)
for r in rows:
    print(f"{r['player']} ({r['team']} vs {r['opp']}) {r['flag']} {r['notes']}")
    for c in STATS:
        proj,pr=r[c]; print(f"   {c[:3]} {proj:5.1f} | "+' '.join(f"{l}+:{p*100:.0f}%" for l,p in pr.items()))

# ---------- candidates: proxy main line (60% season + 40% last 10, to the half point) vs tonight's adjusted chance ----------
BE=0.54   # about 1.92x on FanDuel Predicts after the fee
C=[]
for r in rows:
    for c,bl,po,n in r['cand']:
        for side,p in (('over',po),('under',1-po)):
            adj=(p-BE)*100*n/(n+10)
            C.append((adj,r['player'],r['team'],r['opp'],c,side,bl,p,r['flag'],r['notes']))
C.sort(reverse=True)
print("\nCANDIDATES (proxy main line, break even 54%; real FanDuel price decides the grade)")
for adj,pl,t,o,c,side,bl,p,fl,no in C[:20]:
    print(f"{adj:+5.1f}  {pl} ({t} vs {o}) {c} {side} {bl}  p={p*100:.0f}% {fl} {no}")
