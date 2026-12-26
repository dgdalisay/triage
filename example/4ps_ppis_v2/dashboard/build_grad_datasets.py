"""Graduation model datasets for the 4Ps dashboards (version 2 data, separate Triage run in
database fourps_v2_grad). Run after build_v2_datasets.py; it adds graduation columns to the
program manager and case manager files and writes grad_* files for the results dashboard.
"""
import json, os
import numpy as np, pandas as pd, psycopg2

SRC = open(os.path.abspath(__file__)).read()
OUT = '/home/user/dashv2/out'
conn = psycopg2.connect(host='localhost', user='triage', password=os.environ['PGPASSWORD'], dbname='fourps_v2_grad')
cur = conn.cursor()
def q(sql): return pd.read_sql(sql, conn)
def rows(sql): cur.execute(sql); return cur.fetchall()
def meta(inputs): return [{'label': 'build_grad_datasets.py', 'value': SRC, 'type': 'code', 'lang': 'python'},
                          {'label': 'Input', 'value': inputs}]
def save(name, recs, inputs):
    json.dump({'rows': recs, 'meta': meta(inputs)}, open(f'{OUT}/{name}.json', 'w'), ensure_ascii=False)

RF = 7
NAMES = {1: 'Rule: highest SWDI score', 2: 'Rule: flagged Level 3, then longest enrolled',
         3: 'Decision tree (simple)', 4: 'Decision tree (deeper)',
         5: 'Logistic regression (strong smoothing)', 6: 'Logistic regression', 7: 'Random forest'}
KIND = {1: 'Simple rule', 2: 'Simple rule'}
REG = {'1300000000': 'NCR', '1400000000': 'CAR', '0100000000': 'Region I', '0200000000': 'Region II',
       '0300000000': 'Region III', '0400000000': 'Region IV-A', '1700000000': 'MIMAROPA', '0500000000': 'Region V',
       '0600000000': 'Region VI', '0700000000': 'Region VII', '0800000000': 'Region VIII', '0900000000': 'Region IX',
       '1000000000': 'Region X', '1100000000': 'Region XI', '1200000000': 'Region XII', '1600000000': 'Region XIII',
       '1900000000': 'BARMM', '1800000000': 'NIR'}

by = {}
for g, d, k, v in rows("""select m.model_group_id, e.evaluation_start_time::date, e.metric || e.parameter, e.stochastic_value
                          from test_results.evaluations e join triage_metadata.models m using (model_id)"""):
    by.setdefault((g, d.isoformat()), {})[k] = float(v)
summary = []
for g, name in NAMES.items():
    ms = [m for (gg, _), m in by.items() if gg == g]
    avg = lambda k: round(float(np.mean([m[k] for m in ms])), 4)
    summary.append({'model': name, 'kind': KIND.get(g, 'Machine learning'), 'splits': len(ms),
                    'precision_top5': avg('precision@5_pct'), 'precision_top10': avg('precision@10_pct'),
                    'precision_top20': avg('precision@20_pct'), 'recall_top5': avg('recall@5_pct'),
                    'recall_top10': avg('recall@10_pct'), 'recall_top20': avg('recall@20_pct'), 'auc': avg('roc_auc')})
summary.sort(key=lambda r: -r['precision_top10'])
save('grad_model_summary', summary, 'test_results.evaluations (graduation run)')

cohort = rows(f"""select as_of_date::date, count(*), sum(label_value) from test_results.predictions p
                  join triage_metadata.models m using (model_id) where m.model_group_id = {RF} group by 1 order by 1""")
base = float(np.mean([int(p) / int(n) for _, n, p in cohort]))
rf = next(s for s in summary if s['model'] == 'Random forest')
save('grad_headline', [{'best_model': 'Random forest', 'precision_top10': rf['precision_top10'], 'recall_top10': rf['recall_top10'],
                        'auc': rf['auc'], 'base_rate': round(base, 4), 'lift_top10': round(rf['precision_top10'] / base, 2),
                        'test_dates': len(cohort)}], 'grad_model_summary and test_results.predictions')

import importlib.util
spec = importlib.util.spec_from_file_location('v2', '/home/user/dashv2/plain_names.py')
pn = importlib.util.module_from_spec(spec); spec.loader.exec_module(pn)
feats = []
for i, (f, v) in enumerate(rows(f"""select feature, avg(feature_importance) from train_results.feature_importances
                                    join triage_metadata.models m using (model_id)
                                    where m.model_group_id = {RF} group by 1 order by 2 desc limit 15""")):
    name, src = pn.plain(f)
    feats.append({'rank': i + 1, 'feature': f, 'plain_name': name, 'data_source': src, 'importance': round(float(v), 4)})
save('grad_features', feats, 'train_results.feature_importances (graduation random forest)')

# Scores for every household on every test date
sc = q(f"""select p.entity_id, p.as_of_date::date as test_date, p.score, p.rank_abs_no_ties, p.rank_pct_no_ties, p.label_value
           from test_results.predictions p join triage_metadata.models m using (model_id) where m.model_group_id = {RF}""")
sc['test_date'] = sc.test_date.astype(str)
hh = q("select entity_id, pppp_id, region from semantic.households")

# Results dashboard: top 25 on the latest date
latest = sc.test_date.max()
mid = rows(f"select model_id from triage_metadata.models where model_group_id = {RF} order by train_end_time desc limit 1")[0][0]
top = sc[sc.test_date == latest].sort_values('score', ascending=False).head(25).merge(hh, on='entity_id')
ids = ','.join(str(e) for e in top.entity_id)
feat = q(f"""select s.entity_id, s."swdi_entity_id_all_lowb_max" as lvl, s."swdi_entity_id_2year_swdi_score_avg" as score2y,
                    st."status_entity_id_all_new_cs_30_sum" as l3, t."tenure_entity_id_all_months_since_registration_max" as months
             from features.swdi_aggregation_imputed s
             join features.status_aggregation_imputed st using (entity_id, as_of_date)
             join features.tenure_aggregation_imputed t using (entity_id, as_of_date)
             where s.as_of_date = '{latest}' and s.entity_id in ({ids})""").set_index('entity_id')
save('grad_list', [{'rank': int(r.rank_abs_no_ties), 'hhid': r.pppp_id, 'region': REG.get(r.region, r.region),
                    'grad_score': round(float(r.score), 3), 'highest_swdi_level': int(round(feat.loc[r.entity_id, 'lvl'])),
                    'swdi_score_2y': round(float(feat.loc[r.entity_id, 'score2y']), 2),
                    'flagged_l3': 'Yes' if feat.loc[r.entity_id, 'l3'] >= 1 else 'No',
                    'years_in_program': round(float(feat.loc[r.entity_id, 'months']) / 12, 1),
                    'graduated': 'Yes' if r.label_value else 'No'} for r in top.itertuples()],
     f'test_results.predictions (graduation random forest, {latest}) joined to features.* and semantic.households')

# Program manager: add graduation score and outcome to each household-date row
pm = pd.read_csv(f'{OUT}/pm_scored_households.csv', dtype={'test_date': str})
v2 = psycopg2.connect(host='localhost', user='triage', password=os.environ['PGPASSWORD'], dbname='fourps_v2')
keys = pd.read_sql("""select p.entity_id, p.as_of_date::date::text as test_date, p.rank_abs_no_ties as national_rank
                      from test_results.predictions p join triage_metadata.models m using (model_id)
                      where m.model_group_id = 7""", v2)
assert len(keys) == len(pm)
pm = pm.merge(keys, on=['test_date', 'national_rank'], how='left')
pm = pm.merge(sc[['entity_id', 'test_date', 'score', 'rank_abs_no_ties', 'label_value']]
              .rename(columns={'score': 'grad_score', 'rank_abs_no_ties': 'grad_rank', 'label_value': 'graduated'}),
              on=['entity_id', 'test_date'], how='left')
assert pm.grad_score.notna().all(), 'graduation run scored a different cohort'
pm['grad_score'] = pm.grad_score.round(4)
pm = pm.drop(columns=['entity_id'])
pm['grad_rank'] = pm.grad_rank.astype(int); pm['graduated'] = pm.graduated.astype(int)
pm.to_csv(f'{OUT}/pm_scored_households.csv', index=False)

# Case manager: graduation readiness for the 500 households
cm = json.load(open(f'{OUT}/cm_caseload.json'))
g = sc[sc.test_date == latest].merge(hh, on='entity_id').set_index('pppp_id')
for r in cm['rows']:
    x = g.loc[r['hhid']]; p = float(x.rank_pct_no_ties)
    r['grad_score'] = round(float(x.score), 3)
    r['grad_percentile'] = round(p * 100, 1)
    r['grad_readiness'] = 'High' if p <= 0.05 else ('Medium' if p <= 0.15 else 'Low')
    r['graduated_next_6m'] = 'Yes' if x.label_value else 'No'
cm['meta'].append({'label': 'Graduation columns', 'value': f'Added by build_grad_datasets.py from the graduation random forest (model {mid})'})
json.dump(cm, open(f'{OUT}/cm_caseload.json', 'w'), ensure_ascii=False)
print('grad', rf, 'base', round(base, 4), 'pm', len(pm), 'cm readiness',
      pd.Series([r['grad_readiness'] for r in cm['rows']]).value_counts().to_dict(),
      'graduated in caseload', sum(r['graduated_next_6m'] == 'Yes' for r in cm['rows']))
print(feats[:6])
