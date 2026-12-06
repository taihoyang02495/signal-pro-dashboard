import sys, numpy as np, pandas as pd
sys.path.insert(0,'/home/claude/signal-pro-dashboard/research/harness'); import fs_panel
S=pd.read_pickle('/tmp/sr/spreads.pkl'); M=fs_panel.macro().sort_index()
M.index=pd.to_datetime(M.index)
pmi=M["NAPMPMI Index"].shift(1)  # released next month -> lag 1
ma3,ma12=pmi.rolling(3).mean(),pmi.rolling(12).mean()
up=ma3>ma12; lvl=pmi>50
R=pd.DataFrame(index=M.index)
R["pmi4"]=np.select([lvl&up,lvl&~up,~lvl&~up,~lvl&up],["Expansion","Slowdown","Contraction","Recovery"],None)
R.loc[ma12.isna(),"pmi4"]=None
y=M["USGG10YR Index"]; d=y-y.shift(6); sd=d.rolling(60,min_periods=24).std().fillna(d.expanding(min_periods=6).std())
s=d/sd; R["rate"]=np.where(s>0.75,"Rising",np.where(s<-0.75,"Falling","Flat")); R.loc[s.isna(),"rate"]=None
o=M["LF98OAS Index"]; R["risk"]=np.where(o-o.shift(3)>0,"RiskOff(widen)","RiskOn(tighten)")
R["invesco"]=np.where(up,"Grow↑","Grow↓")+"/"+R["risk"].str[:7]
R.loc[ma12.isna(),"invesco"]=None
R.to_pickle('/tmp/sr/regimes.pkl')
STY=["growth","quality","value","momentum","lowvol"]
res=[]
for mkt,Sm in S.items():
    Sm=Sm.copy(); Sm.index=pd.to_datetime(Sm.index)
    J=Sm.join(R,how="left")
    J=J[J.index>="2010-12-31"]
    for f in STY:
        x=J[f].dropna(); res.append(dict(mkt=mkt,regime="ALL",state="ALL",style=f,n=len(x),mean=x.mean()*100,t=x.mean()/x.std()*np.sqrt(len(x))))
    for rg in ["pmi4","rate","risk","invesco"]:
        for st,g in J.groupby(rg):
            for f in STY:
                x=g[f].dropna()
                res.append(dict(mkt=mkt,regime=rg,state=st,style=f,n=len(x),mean=x.mean()*100,t=x.mean()/x.std()*np.sqrt(len(x)) if len(x)>2 else np.nan))
T=pd.DataFrame(res); T.to_csv('/tmp/sr/by_regime.csv',index=False)
pd.set_option('display.width',200)
for rg in ["ALL","pmi4","rate","risk","invesco"]:
    t=T[T.regime==rg]
    pv=t.pivot_table(index=["mkt","state"],columns="style",values="mean").round(2)[STY]
    tv=t.pivot_table(index=["mkt","state"],columns="style",values="t").round(1)[STY]
    n=t.groupby(["mkt","state"]).n.max()
    print("\n==",rg,"mean %/mo (top quintile − EW universe)"); print(pv.assign(n=n))
    print("t-stat"); print(tv)
