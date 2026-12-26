"""SHAP summary for the dropout and graduation random forests (version 2 sample data).

For each model: the latest random forest, scored on its test matrix (January 2025). For a random
sample of 3,000 households, TreeExplainer gives each input's contribution to each household's score.
Writes shap_summary.json (top 15 inputs per model by mean |SHAP|, with direction) and
shap_vs_importance.json (rank by SHAP vs rank by the forest's built-in importance).
"""
import json, os, sys
import joblib, numpy as np, pandas as pd, psycopg2, shap
sys.path.insert(0, '/home/user/dashv2')
from plain_names import plain

SRC = open(os.path.abspath(__file__)).read()
OUT = '/home/user/dashv2/out'
RUNS = {'Dropout': ('fourps_v2', '/home/user/triage/example/4ps_ppis_v2/triage_output'),
        'Graduation': ('fourps_v2_grad', '/home/user/triage/example/4ps_ppis_v2/triage_output_graduation')}
summary, compare = [], []
for outcome, (db, exp) in RUNS.items():
    conn = psycopg2.connect(host='localhost', user='triage', password=os.environ['PGPASSWORD'], dbname=db)
    cur = conn.cursor()
    cur.execute("""select m.model_id, m.model_hash, p.matrix_uuid from triage_metadata.models m
                   join test_results.predictions p using (model_id) where m.model_group_id = 7
                   order by m.train_end_time desc limit 1""")
    mid, mhash, matrix = cur.fetchone()
    rf = joblib.load(f'{exp}/trained_models/{mhash}')
    X = pd.read_csv(f'{exp}/matrices/{matrix}.csv.gz')
    cols = [c for c in X.columns if c not in ('entity_id', 'as_of_date') and not c.startswith(('dropout', 'graduation'))]
    Xs = X[cols].sample(3000, random_state=11)
    sv = shap.TreeExplainer(rf).shap_values(Xs.values)
    sv = sv[1] if isinstance(sv, list) else (sv[:, :, 1] if sv.ndim == 3 else sv)
    mean_abs = np.abs(sv).mean(0)
    # Direction: does a higher value of the input push the score up or down?
    corr = np.array([np.corrcoef(Xs.iloc[:, j], sv[:, j])[0, 1] if Xs.iloc[:, j].std() > 0 and sv[:, j].std() > 0 else 0
                     for j in range(len(cols))])
    imp = dict(zip(cols, rf.feature_importances_))
    df = pd.DataFrame({'feature': cols, 'mean_abs_shap': mean_abs, 'direction_corr': corr,
                       'importance': [imp[c] for c in cols]})
    df['shap_rank'] = df.mean_abs_shap.rank(ascending=False, method='first').astype(int)
    df['importance_rank'] = df.importance.rank(ascending=False, method='first').astype(int)
    df = df.sort_values('shap_rank')
    for r in df.head(15).itertuples():
        name, src = plain(r.feature)
        d = 'Higher value raises the score' if r.direction_corr > 0.2 else ('Higher value lowers the score' if r.direction_corr < -0.2 else 'Mixed')
        summary.append({'outcome': outcome, 'rank': r.shap_rank, 'feature': r.feature, 'plain_name': name, 'data_source': src,
                        'mean_abs_shap': round(float(r.mean_abs_shap), 5), 'direction': d,
                        'direction_corr': round(float(r.direction_corr), 2), 'importance_rank': r.importance_rank})
    top = set(df.head(15).feature) | set(df.sort_values('importance_rank').head(15).feature)
    for r in df[df.feature.isin(top)].itertuples():
        name, src = plain(r.feature)
        compare.append({'outcome': outcome, 'feature': r.feature, 'plain_name': name, 'shap_rank': r.shap_rank,
                        'importance_rank': r.importance_rank, 'rank_gap': int(r.importance_rank - r.shap_rank)})
    from scipy.stats import spearmanr
    rho = spearmanr(df.mean_abs_shap, df.importance).correlation
    t15 = len(set(df.head(15).feature) & set(df.sort_values('importance_rank').head(15).feature))
    print(outcome, 'model', mid, 'spearman', round(rho, 3), 'top15 overlap', t15)
    print(df.head(15)[['feature', 'mean_abs_shap', 'direction_corr', 'importance_rank']].to_string())
    print('high importance, low shap:', df.sort_values('importance_rank').head(15).query('shap_rank > 20')[['feature', 'importance_rank', 'shap_rank']].to_string())
meta = [{'label': 'build_shap.py', 'value': SRC, 'type': 'code', 'lang': 'python'},
        {'label': 'Input', 'value': 'Latest random forest of each run (test date 2025-01-01), 3,000 sampled households'}]
json.dump({'rows': summary, 'meta': meta}, open(f'{OUT}/shap_summary.json', 'w'), ensure_ascii=False)
json.dump({'rows': compare, 'meta': meta}, open(f'{OUT}/shap_vs_importance.json', 'w'), ensure_ascii=False)
