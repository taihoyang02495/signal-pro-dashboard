import sys,numpy as np,pandas as pd
sys.path.insert(0,'/home/claude/signal-pro-dashboard/research/harness'); import fs_screen as fs, fs_v2 as v2
R=v2.regimes(); rows=[]
tri=pd.read_csv('/home/claude/signal-pro-dashboard/research/data/fs/index_tri.csv',parse_dates=['date'])
IDX={"US":"SPX Index","KR":"KOSPI2 Index","TW":"TWSE Index"}
def comp(P,F,RR,rw):
    d=P["date"]
    if RR is None: W=pd.DataFrame(0.2,index=P.index,columns=v2.STYLES)
    else: W=pd.DataFrame(R[[f"w_{f}" for f in v2.STYLES]].reindex(pd.to_datetime(d.values)).fillna(0.2).values,index=P.index,columns=v2.STYLES)
    num=(F[v2.STYLES]*W).sum(axis=1,min_count=1); den=W.where(F[v2.STYLES].notna()).sum(axis=1)
    S=v2._zd(num/den.replace(0,np.nan),d); rv=F["revision"]
    c=pd.concat([rw*rv,(1-rw)*S],axis=1).sum(axis=1,min_count=1)/pd.concat([rv.notna()*rw,S.notna()*(1-rw)],axis=1).sum(axis=1).replace(0,np.nan)
    return v2.smooth(P,v2._zd(c,d))
for m in ["US","KR","TW"]:
    P=pd.read_pickle(f'/tmp/fs_cache/{m}.pkl'); Z=pd.read_pickle(f'/tmp/fs_cache/{m}_z_0.025_z_10.pkl'); F=v2.factors(P,Z)
    t=tri[tri['index']==IDX[m]].assign(date=lambda x: x.date+pd.offsets.MonthEnd(0)).set_index('date').tri.sort_index(); ir=(t.shift(-1)/t-1)
    # revision IC
    g=pd.DataFrame({"d":P.date,"r":F.revision,"y":P.fwd_ret.where(~P.fwd_missing)}).dropna()
    ic=g.groupby("d").apply(lambda q:q.r.corr(q.y,method="spearman"))
    print(m,"revision IC mean %.3f t %.1f"%(ic.mean(),ic.mean()/ic.std()*np.sqrt(len(ic))))
    for var,RR in [("regime",R),("static",None)]:
        for rw in [1/6,0.25,1/3,0.5]:
            b=fs.run_book(P,comp(P,F,RR,rw),20,m,1.5,"2010-12-31","2026-10-31")
            for per,a in [("2011-26","2010-12-31"),("5y","2021-11-30"),("2011-18","2010-12-31")]:
                x=b.loc[a:] if per!="2011-18" else b.loc[a:"2018-12-31"]
                rows.append(dict(mkt=m,var=var,rev_w=round(rw,3),per=per,net=fs.cagr(x.net)*100,ex=(fs.cagr(x.net)-fs.cagr(ir.reindex(x.index)))*100,cost=x.cost.mean()*1200))
T=pd.DataFrame(rows); T.to_csv('rev.csv',index=False); pd.set_option('display.width',250)
print(T.pivot_table(index=["mkt","var","rev_w"],columns="per",values=["net","ex"]).round(1))
