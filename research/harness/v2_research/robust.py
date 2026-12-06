import sys,numpy as np, pandas as pd
sys.path.insert(0,'/home/claude/signal-pro-dashboard/research/harness'); import fs_panel
S=pd.read_pickle('/tmp/sr/spreads.pkl'); M=fs_panel.macro().sort_index(); M.index=pd.to_datetime(M.index)
STY=["growth","quality","value","momentum","lowvol"]
LIT={"Recovery":("value","lowvol"),"Expansion":("momentum","lowvol"),"Slowdown":("lowvol","value"),"Contraction":("quality","value")}
def reg(lag,dirdef,thr=50):
    pmi=M["NAPMPMI Index"].shift(lag)
    up = pmi.rolling(3).mean()>pmi.rolling(12).mean() if dirdef=="3v12" else pmi>pmi.shift(3) if dirdef=="d3" else pmi>pmi.shift(6)
    lvl=pmi>thr
    r=pd.Series(np.select([lvl&up,lvl&~up,~lvl&~up,~lvl&up],["Expansion","Slowdown","Contraction","Recovery"],None),index=M.index)
    return r
rows=[]
for lag in [1,2]:
  for dd in ["3v12","d3","d6"]:
    for thr in [50,52]:
      r=reg(lag,dd,thr)
      for mkt,Sm in S.items():
        Sm=Sm.copy(); Sm.index=pd.to_datetime(Sm.index); J=Sm.join(r.rename("st")); J=J.loc["2011":]
        x=J.apply(lambda q: 0.2*(q[LIT[q.st][0]]-q[LIT[q.st][1]]) if q.st in LIT else np.nan,axis=1).dropna()
        rows.append(dict(lag=lag,dir=dd,thr=thr,mkt=mkt,ann=x.mean()*1200,t=x.mean()/x.std()*np.sqrt(len(x))))
T=pd.DataFrame(rows); print(T.pivot_table(index=["lag","dir","thr"],columns="mkt",values=["ann","t"]).round(2))
# state contributions base spec
r=reg(1,"3v12")
for mkt,Sm in S.items():
    Sm=Sm.copy(); Sm.index=pd.to_datetime(Sm.index); J=Sm.join(r.rename("st")).loc["2011":]
    J["ov"]=J.apply(lambda q: 0.2*(q[LIT[q.st][0]]-q[LIT[q.st][1]]) if q.st in LIT else np.nan,axis=1)
    print(mkt, (J.groupby("st").ov.agg(['mean','count'])*[1200,1]).round(2).to_dict())
# current regime
pmi=M["NAPMPMI Index"]; print(pmi.tail(14).round(1).to_dict())
print("regime by lag1 3v12:", reg(1,"3v12").tail(6).to_dict())
y=M["USGG10YR Index"]; print("10Y", y.tail(7).round(2).to_dict()); print("OAS",M["LF98OAS Index"].tail(4).to_dict())
