Exploratory scripts behind cmp-v2 (2026-12-06), kept for reproducibility. They read the
panel cache written by fs_run.py (/tmp/fs_cache/{M}.pkl and {M}_z_0.025_z_10.pkl, pandas 3)
and write to /tmp; edit the paths to rerun. Summary numbers: research/results/fs/v2_results.json.

- style_regime.py, regime_test.py: monthly top-quintile style spreads by regime (PMI, rates, HY OAS)
- walk.py, robust.py: literature map vs walk-forward regime tilts; definition variants
- bt.py: 20-name book, v1 vs static/regime x sum/band; turn.py: 3-month average and exit-rank grid
