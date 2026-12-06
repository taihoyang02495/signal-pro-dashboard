import numpy as np, pandas as pd
S=pd.read_pickle('/tmp/sr/spreads.pkl'); R=pd.read_pickle('/tmp/sr/regimes.pkl')
STY=["growth","quality","value","momentum","lowvol"]
LIT={"pmi4":{"Recovery":("value","lowvol"),"Expansion":("momentum","lowvol"),"Slowdown":("lowvol","value"),"Contraction":("quality","value")}}
def tilt_ret(row,best,worst,k=0.2):
    if best is None: return 0.0
    return k*(row[best]-row[worst])   # overlay vs static EW of 5 styles
out=[]
for mkt,Sm in S.items():
    Sm=Sm.copy(); Sm.index=pd.to_datetime(Sm.index); J=Sm.join(R); J=J[J.index>="2010-12-31"]
    dates=J.index
    rec={k:[] for k in ["lit_pmi4","wf_pmi4","wf_rate","wf_invesco","wf_risk","factmom12","factmom1","oracle_pmi4"]}
    for i,t in enumerate(dates):
        row=J.loc[t,STY]
        if row.isna().any(): 
            for k in rec: rec[k].append(np.nan); 
            continue
        H=J.iloc[:i]
        # literature map
        st=J.loc[t,"pmi4"]; b=LIT["pmi4"].get(st,(None,None)); rec["lit_pmi4"].append(tilt_ret(row,*b))
        for rg in ["pmi4","rate","invesco","risk"]:
            st=J.loc[t,rg]; h=H[H[rg]==st][STY]
            if len(h)<12 or st is None: rec["wf_"+rg].append(0.0); continue
            m=h.mean(); rec["wf_"+rg].append(tilt_ret(row,m.idxmax(),m.idxmin()))
        h=H[STY].tail(12)
        rec["factmom12"].append(tilt_ret(row,h.mean().idxmax(),h.mean().idxmin()) if len(h)==12 else 0.0)
        h=H[STY].tail(1)
        rec["factmom1"].append(tilt_ret(row,h.mean().idxmax(),h.mean().idxmin()) if len(h)==1 else 0.0)
        # in-sample oracle (full-sample conditional means incl. future) = upper bound
        g=J[J.pmi4==J.loc[t,"pmi4"]][STY].mean(); rec["oracle_pmi4"].append(tilt_ret(row,g.idxmax(),g.idxmin()))
    D=pd.DataFrame(rec,index=dates)
    for per,(a,b) in {"2011-18":("2011","2018"),"2019-26":("2019","2026"),"ALL":("2011","2026")}.items():
        X=D.loc[a:b]
        for k in rec:
            x=X[k].dropna(); 
            out.append(dict(mkt=mkt,period=per,rule=k,ann_pct=x.mean()*12*100,t=x.mean()/x.std()*np.sqrt(len(x)) if x.std()>0 else 0,hit=(x>0).mean(),n=len(x)))
T=pd.DataFrame(out); pd.set_option('display.width',200)
print(T.pivot_table(index=["rule"],columns=["mkt","period"],values="ann_pct").round(2))
print(T.pivot_table(index=["rule"],columns=["mkt","period"],values="t").round(1))
T.to_csv('/tmp/sr/walk.csv',index=False)
