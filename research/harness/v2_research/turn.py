import sys,numpy as np,pandas as pd
sys.path.insert(0,'/home/claude/signal-pro-dashboard/research/harness'); import fs_screen as fs, fs_v2 as v2
R=v2.regimes(); rows=[]
for m in ["US","KR","TW"]:
    P=pd.read_pickle(f'/tmp/fs_cache/{m}.pkl'); Z=pd.read_pickle(f'/tmp/fs_cache/{m}_z_0.025_z_10.pkl'); F=v2.factors(P,Z)
    for var,RR in [("regime",R),("static",None)]:
        s=v2.scores(P,F,RR,"sum")["score"]
        sm=s.groupby(P["ticker"]).transform(lambda x: x.rolling(3,min_periods=1).mean())
        for sname,sc in [("raw",s),("avg3",sm)]:
            for buf in [1.5,2.0,2.5]:
                b=fs.run_book(P,sc,20,m,buf,"2010-12-31","2026-10-31")
                for per,a in [("2011-26","2010-12-31"),("5y","2021-11-30")]:
                    x=b.loc[a:]
                    rows.append(dict(mkt=m,var=var,score=sname,exit_rank=int(buf*20),per=per,net=fs.cagr(x.net)*100,gross=fs.cagr(x.gross)*100,cost=x.cost.mean()*1200,turn=x.turnover.mean()))
T=pd.DataFrame(rows); T.to_csv('turn.csv',index=False); pd.set_option('display.width',250)
print(T.pivot_table(index=["mkt","var","score","exit_rank"],columns="per",values=["net","cost"]).round(1))
print(T.pivot_table(index=["mkt","var","score","exit_rank"],columns="per",values="turn").round(2)["2011-26"].unstack())
