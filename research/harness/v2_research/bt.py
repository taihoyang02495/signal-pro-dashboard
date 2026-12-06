import sys, json, numpy as np, pandas as pd
sys.path.insert(0,'/home/claude/signal-pro-dashboard/research/harness')
import fs_screen as fs, fs_v2 as v2
R=v2.regimes(); R.to_csv('/tmp/v2/regimes.csv')
tri=pd.read_csv('/home/claude/signal-pro-dashboard/research/data/fs/index_tri.csv',parse_dates=['date'])
IDX={"US":"SPX Index","KR":"KOSPI2 Index","TW":"TWSE Index"}
res={}; books={}
for m in ["US","KR","TW"]:
    P=pd.read_pickle(f'/tmp/fs_cache/{m}.pkl'); Z=pd.read_pickle(f'/tmp/fs_cache/{m}_z_0.025_z_10.pkl')
    F=v2.factors(P,Z)
    t=tri[tri['index']==IDX[m]].assign(date=lambda x: x.date+pd.offsets.MonthEnd(0)).set_index('date').tri.sort_index(); ir=(t.shift(-1)/t-1)
    V={"v1_FS":fs.composite(P,fs.factors_from_z(P,Z,v2.PARAMS),fs.CANDIDATES["FS"],None,None)}
    for meth in ["sum","band"]:
        V[f"static_{meth}"]=v2.scores(P,F,None,meth)["score"]
        V[f"regime_{meth}"]=v2.scores(P,F,R,meth)["score"]
    for k,s in V.items():
        b=fs.run_book(P,s,20,m,1.5,"2010-12-31","2026-10-31"); books[(m,k)]=b
        for per,(a,z) in {"2011-26":("2010-12-31","2026-10-31"),"5y":("2021-11-30","2026-10-31"),"2011-18":("2010-12-31","2018-12-31"),"2019-22":("2019-01-01","2022-12-31"),"2023-26":("2023-01-01","2026-10-31")}.items():
            x=b.loc[a:z,"net"]; i=ir.reindex(x.index)
            res[(m,k,per)]=dict(cagr=fs.cagr(x)*100,idx=fs.cagr(i)*100,ex=(fs.cagr(x)-fs.cagr(i))*100,turn=b.loc[a:z,"turnover"].mean())
pd.to_pickle(books,'/tmp/v2/books.pkl')
T=pd.DataFrame(res).T; T.index.names=["mkt","var","per"]
pd.set_option('display.width',220)
print(T["ex"].unstack("per").round(1)); print(T["cagr"].unstack("per").round(1)); print(T["idx"].unstack("per").round(1).groupby("mkt").first())
print(T["turn"].unstack("per").round(2)["2011-26"])
T.to_csv('/tmp/v2/bt.csv')
