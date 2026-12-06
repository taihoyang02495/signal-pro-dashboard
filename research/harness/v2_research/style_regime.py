import sys, json, numpy as np, pandas as pd
sys.path.insert(0,'/home/claude/signal-pro-dashboard/research/harness')
import fs_panel
p={"rev":"1m","mom":"mom12_1","vol":"neg_vol12"}
FM={"value":["ep_fwd","bp_fwd"],"growth":["fwd_eps_growth","eps_growth_1y","bps_growth_1y"],
    "quality":["roe","gpa","fcf_a","neg_lev","neg_roe_sd"],"momentum":["mom12_1"],"lowvol":["neg_vol12"]}
M=fs_panel.macro()
print(M.columns.tolist()); print(M.tail(3))
out={}
for mkt in ["US","KR","TW"]:
    P=pd.read_pickle(f'/tmp/fs_cache/{mkt}.pkl'); Z=pd.read_pickle(f'/tmp/fs_cache/{mkt}_z_0.025_z_10.pkl')
    F=pd.DataFrame(index=P.index)
    for f,ms in FM.items():
        sub=Z[ms]; ok=sub.notna().sum(axis=1)*2>len(ms); F[f]=sub.mean(axis=1).where(ok)
    F["date"]=P["date"]; F["r"]=P["fwd_ret"].where(~P["fwd_missing"])
    F=F[F.r.notna()]
    rows={}
    for d,g in F.groupby("date"):
        u=g.r.mean(); rr={}
        for f in FM:
            x=g[[f,"r"]].dropna()
            if len(x)<25: rr[f]=np.nan; continue
            q=x[f].rank(pct=True); rr[f]=x.r[q>0.8].mean()-u   # top quintile minus universe EW
        rows[d]=rr
    S=pd.DataFrame(rows).T.sort_index(); out[mkt]=S
    print(mkt,S.shape,S.index.min(),S.index.max())
pd.to_pickle(out,'/tmp/sr/spreads.pkl')
