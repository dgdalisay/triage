"""Build the data files for the three 4Ps dashboards from the version 2 Triage run
(sample data shaped like the PPIS database, label from the client status history).

Writes to OUT:
  results dashboard:  headline, model_summary, models_by_split, cohort, features, fairness,
                      recall_curve, risk_list (.json)
  program manager:    pm_scored_households.csv
  case manager:       cm_caseload.json, cm_history.json
Run with the venv that has shap (venv2): PGPASSWORD=... python build_v2_datasets.py
"""
import json, os
import joblib, numpy as np, pandas as pd, psycopg2, shap

SRC = open(os.path.abspath(__file__)).read()
OUT = '/home/user/dashv2/out'; os.makedirs(OUT, exist_ok=True)
EXP = '/home/user/triage/example/4ps_ppis_v2/triage_output'
conn = psycopg2.connect(host='localhost', user='triage', password=os.environ['PGPASSWORD'], dbname='fourps_v2')
cur = conn.cursor()
def q(sql): return pd.read_sql(sql, conn)
def rows(sql): cur.execute(sql); return cur.fetchall()
def meta(inputs): return [{'label': 'build_v2_datasets.py', 'value': SRC, 'type': 'code', 'lang': 'python'},
                          {'label': 'Input', 'value': inputs}]
def save(name, recs, inputs):
    json.dump({'rows': recs, 'meta': meta(inputs)}, open(f'{OUT}/{name}.json', 'w'), ensure_ascii=False)

RF = 7
NAMES = {1: 'Rule: most grants unclaimed', 2: 'Rule: fewest months paid',
         3: 'Decision tree (simple)', 4: 'Decision tree (deeper)',
         5: 'Logistic regression (strong smoothing)', 6: 'Logistic regression', 7: 'Random forest'}
KIND = {1: 'Simple rule', 2: 'Simple rule'}
REG = {'1300000000': 'NCR', '1400000000': 'CAR', '0100000000': 'Region I', '0200000000': 'Region II',
       '0300000000': 'Region III', '0400000000': 'Region IV-A', '1700000000': 'MIMAROPA', '0500000000': 'Region V',
       '0600000000': 'Region VI', '0700000000': 'Region VII', '0800000000': 'Region VIII', '0900000000': 'Region IX',
       '1000000000': 'Region X', '1100000000': 'Region XI', '1200000000': 'Region XII', '1600000000': 'Region XIII',
       '1900000000': 'BARMM', '1800000000': 'NIR'}

# ---------------- Results dashboard ----------------
by = {}
for g, d, k, v in rows("""select m.model_group_id, e.evaluation_start_time::date, e.metric || e.parameter, e.stochastic_value
                          from test_results.evaluations e join triage_metadata.models m using (model_id)"""):
    by.setdefault((g, d.isoformat()), {})[k] = float(v)
split_rows = [{'model': NAMES[g], 'test_date': d, 'precision_top10': round(m['precision@10_pct'], 4),
               'recall_top10': round(m['recall@10_pct'], 4), 'auc': round(m.get('roc_auc', float('nan')), 4)}
              for (g, d), m in sorted(by.items())]
save('models_by_split', split_rows, 'test_results.evaluations, triage_metadata.models')

summary = []
for g, name in NAMES.items():
    ms = [m for (gg, _), m in by.items() if gg == g]
    avg = lambda k: round(float(np.mean([m[k] for m in ms])), 4)
    summary.append({'model': name, 'kind': KIND.get(g, 'Machine learning'), 'splits': len(ms),
                    'precision_top5': avg('precision@5_pct'), 'precision_top10': avg('precision@10_pct'),
                    'precision_top20': avg('precision@20_pct'), 'recall_top5': avg('recall@5_pct'),
                    'recall_top10': avg('recall@10_pct'), 'recall_top20': avg('recall@20_pct'),
                    'precision_top500': avg('precision@500_abs'), 'recall_top500': avg('recall@500_abs'),
                    'auc': avg('roc_auc')})
summary.sort(key=lambda r: -r['precision_top10'])
save('model_summary', summary, 'test_results.evaluations, triage_metadata.models')

cohort = [{'test_date': d.isoformat(), 'active_households': int(n), 'dropouts_next_6m': int(p),
           'dropout_rate': round(int(p) / int(n), 4)}
          for d, n, p in rows(f"""select as_of_date::date, count(*), sum(label_value)
                                  from test_results.predictions p join triage_metadata.models m using (model_id)
                                  where m.model_group_id = {RF} group by 1 order by 1""")]
save('cohort', cohort, 'test_results.predictions (random forest model group)')

base = float(np.mean([r['dropout_rate'] for r in cohort]))
rf_sum = next(s for s in summary if s['model'] == 'Random forest')
# The dashboards follow the random forest (Dani's choice); logistic regression is within 0.002 of it.
save('headline', [{'best_model': 'Random forest', 'precision_top10': rf_sum['precision_top10'],
                   'recall_top10': rf_sum['recall_top10'], 'auc': rf_sum['auc'],
                   'base_rate': round(base, 4), 'lift_top10': round(rf_sum['precision_top10'] / base, 2),
                   'test_dates': len(cohort), 'models_trained': len(split_rows)}],
     'model_summary and cohort above')

SOURCE = {'payroll': 'Payroll', 'claims': 'Payroll claims', 'cvs': 'Compliance (CVS)', 'noncomp': 'Compliance (CVS)',
          'fm': 'Compliance (CVS)', 'f1kd': 'F1KD services (CVS)', 'swdi': 'SWDI', 'status': 'Client status history',
          'cms': 'Case management', 'grs': 'Grievances', 'members': 'Household roster', 'hh': 'Household',
          'tenure': 'Household'}
WINDOW = {'3month': 'last 3 months', '6month': 'last 6 months', '1year': 'last year', '2year': 'last 2 years',
          'all': 'all history'}
PLAIN = {
    'days_to_claim_max': 'Longest wait to claim a grant', 'days_to_claim_avg': 'Average days to claim a grant',
    'months_paid_count': 'Months with a grant', 'noncompliant_avg': 'Share of conditions missed',
    'noncompliant_sum': 'Conditions missed', 'new_cs_19_sum': 'Times grants were put on hold',
    'new_cs_25_sum': 'Times suspended', 'new_cs_30_sum': 'Flagged as Level 3 for validation',
    'new_cs_1_sum': 'Times (re)activated', 'compliance_type_education_sum': 'Missed school attendance',
    'compliance_type_health_sum': 'Missed health check-ups', 'compliance_type_fds_sum': 'Missed family development sessions',
    'swdi_score_max': 'Highest SWDI score', 'swdi_score_avg': 'Average SWDI score', 'swdi_score_min': 'Lowest SWDI score',
    'lowb_max': 'Highest wellbeing level', 'lowb_min': 'Lowest wellbeing level', 'econ_suff_avg': 'Economic sufficiency score',
    'soc_adeq_avg': 'Social adequacy score', 'per_capita_income_avg': 'Income per person',
    'unclaimed_sum': 'Grants left unclaimed', 'unclaimed_avg': 'Share of grants left unclaimed',
    'on_hold_sum': 'Months on hold in payroll', 'deducted_sum': 'Months with a deduction', 'deduction_sum': 'Total deducted',
    'net_amount_avg': 'Average grant received', 'f1kd_eligible_max': 'Has an F1KD grant', 'services_count': 'F1KD services received',
    'monitored_count': 'Member-periods monitored', 'domain_education_sum': 'Education checks', 'domain_health_sum': 'Health checks',
    'months_since_registration_max': 'Months since registration', 'household_size_max': 'Household size',
    'cases_count': 'Case management cases', 'grievances_count': 'Grievances filed', 'age_17_sum': 'Children aged 17',
    'under_6_sum': 'Children under 6', 'age_6_to_17_sum': 'Children 6 to 17', 'attending_school_sum': 'Children in school',
}
def plain(f):
    prefix, rest = f.split('_entity_id_')
    win, stat = rest.split('_', 1)
    return f"{PLAIN.get(stat, stat.replace('_', ' '))}, {WINDOW.get(win, win)}", SOURCE.get(prefix, prefix)
feats = []
for i, (f, v) in enumerate(rows(f"""select feature, avg(feature_importance) from train_results.feature_importances
                                    join triage_metadata.models m using (model_id)
                                    where m.model_group_id = {RF} group by 1 order by 2 desc limit 15""")):
    name, src = plain(f)
    feats.append({'rank': i + 1, 'feature': f, 'plain_name': name, 'data_source': src, 'importance': round(float(v), 4)})
save('features', feats, f'train_results.feature_importances (random forest, averaged over {len(cohort)} models)')

ATTR = {'sex_of_head': 'Sex of household head', 'ip_status': 'Indigenous Peoples status',
        'urban_rural': 'Urban or rural', 'gida': 'Geographically isolated (GIDA)', 'household_size_group': 'Household size'}
GRP = {'F': 'Female head', 'M': 'Male head', 'IP': 'IP', 'non-IP': 'Non-IP', 'urban': 'Urban', 'rural': 'Rural',
       'GIDA': 'GIDA', 'non-GIDA': 'Non-GIDA', '3-4': '3-4 members', '5-6': '5-6 members', '7+': '7+ members'}
REF = {'M', 'non-IP', 'rural', 'non-GIDA', '5-6'}
fair = [{'attribute': ATTR[a], 'group': GRP[v], 'is_reference': v in REF, 'avg_households': int(n),
         'dropout_rate': round(float(p), 4), 'share_flagged': round(float(pp), 4),
         'recall': round(float(t), 4), 'recall_vs_reference': round(float(td), 3)}
        for a, v, n, p, pp, t, td in rows(f"""select a.attribute_name, a.attribute_value, avg(a.group_size), avg(a.prev),
               avg(a.pprev), avg(a.tpr), avg(a.tpr_disparity)
               from test_results.aequitas a join triage_metadata.models m using (model_id)
               where m.model_group_id = {RF} and a.parameter = '0.1_pct' and a.tie_breaker = 'worst'
               group by 1, 2 order by 1, 2""")]
save('fairness', fair, f'test_results.aequitas (random forest, top 10%, averaged over {len(cohort)} test dates)')

latest = rows("select max(as_of_date) from test_results.predictions")[0][0]
curve = []
for g in (1, 2, 6, 7):
    a = np.array(rows(f"""select score, label_value from test_results.predictions p join triage_metadata.models m
                          using (model_id) where m.model_group_id = {g} and as_of_date = '{latest}'"""), dtype=float)
    r = np.random.default_rng(0).random(len(a)); a = a[np.lexsort((r, -a[:, 0]))]
    cum = np.cumsum(a[:, 1]); n = len(a)
    for k in range(1, 51):
        i = int(n * k / 100)
        curve.append({'model': NAMES[g], 'top_pct': k, 'recall': round(cum[i - 1] / cum[-1], 4),
                      'precision': round(cum[i - 1] / i, 4)})
save('recall_curve', curve, f'test_results.predictions on {latest.date()} (ties broken at random)')

mid, matrix = rows(f"""select m.model_id, p.matrix_uuid from triage_metadata.models m join test_results.predictions p using (model_id)
                       where m.model_group_id = {RF} order by m.train_end_time desc limit 1""")[0]
model_hash = rows(f"select model_hash from triage_metadata.models where model_id = {mid}")[0][0]
X = pd.read_csv(f'{EXP}/matrices/{matrix}.csv.gz')
feat_cols = [c for c in X.columns if c not in ('entity_id', 'as_of_date') and not c.startswith('dropout')]
as_of = X.as_of_date.iloc[0][:10]
preds = q(f"select entity_id, score, rank_abs_no_ties, rank_pct_no_ties, label_value from test_results.predictions where model_id = {mid}")
hh = q("select * from semantic.households")
Xi = X.set_index('entity_id')
F = lambda r, k: float(r[k])
top25 = preds.sort_values('score', ascending=False).head(25).merge(hh, on='entity_id')
save('risk_list', [{'rank': int(c.rank_abs_no_ties), 'hhid': c.pppp_id, 'region': REG.get(c.region, c.region),
                    'risk_score': round(float(c.score), 3),
                    'months_paid_6m': int(F(Xi.loc[c.entity_id], 'payroll_entity_id_6month_months_paid_count')),
                    'not_received_6m': int(F(Xi.loc[c.entity_id], 'claims_entity_id_6month_unclaimed_sum')),
                    'highest_swdi_level': int(round(F(Xi.loc[c.entity_id], 'swdi_entity_id_all_lowb_max'))),
                    'f1kd_eligible': 'Yes' if F(Xi.loc[c.entity_id], 'payroll_entity_id_6month_f1kd_eligible_max') >= 1 else 'No',
                    'f1kd_services_1y': int(F(Xi.loc[c.entity_id], 'f1kd_entity_id_1year_services_count')),
                    'noncompliant_6m': int(F(Xi.loc[c.entity_id], 'cvs_entity_id_6month_noncompliant_sum')),
                    'dropped_out': 'Yes' if c.label_value else 'No'} for c in top25.itertuples()],
     f'test_results.predictions (random forest, {latest.date()}) joined to the test matrix and semantic.households')

# ---------------- Program manager: every scored household on every test date ----------------
pm = q(f"""select p.as_of_date::date as test_date, p.rank_abs_no_ties as national_rank, p.score, p.label_value as dropped_out,
                  h.region, h.sex_of_head, h.ip_status, h.urban_rural, h.household_size_group
           from test_results.predictions p join triage_metadata.models m using (model_id)
           join semantic.households h using (entity_id)
           where m.model_group_id = {RF} order by 1, 2""")
pm['region'] = pm.region.map(REG)
pm['test_date'] = pm.test_date.astype(str)
pm['sex_of_head'] = pm.sex_of_head.map({'F': 'Female', 'M': 'Male'})
pm['risk_score'] = pm.score.round(4)
pm[['test_date', 'national_rank', 'risk_score', 'dropped_out', 'region', 'sex_of_head', 'ip_status', 'urban_rural',
    'household_size_group']].to_csv(f'{OUT}/pm_scored_households.csv', index=False)

# ---------------- Case manager: 500 Region V households on the latest test date ----------------
rf = joblib.load(f'{EXP}/trained_models/{model_hash}')
case = (preds.merge(hh, on='entity_id').query("region == '0500000000'")
        .sample(500, random_state=7).sort_values('score', ascending=False).reset_index(drop=True))
Xc = Xi.loc[case.entity_id, feat_cols]
assert np.allclose(rf.predict_proba(Xc.values)[:, 1], case.score.values, atol=1e-4), 'model and stored scores disagree'
sv = shap.TreeExplainer(rf).shap_values(Xc.values)
sv = sv[1] if isinstance(sv, list) else (sv[:, :, 1] if sv.ndim == 3 else sv)

def family(f):
    if 'days_to_claim' in f: return 'claim_delay'
    if 'unclaimed' in f: return 'unclaimed'
    if 'months_paid' in f: return 'paid'
    if f.startswith('status') or 'on_hold' in f: return 'hold'
    if f.startswith(('cvs', 'noncomp', 'fm')) or 'deduct' in f: return 'compliance'
    if f.startswith('f1kd') or 'f1kd_eligible' in f: return 'f1kd'
    if f.startswith('swdi'): return 'swdi'
    if f.startswith(('cms', 'grs')): return 'cases'
    if f.startswith('members'): return 'members'
    if f.startswith('tenure'): return 'tenure'
    if 'net_amount' in f: return 'amount'
    return 'household'
fams = [family(f) for f in feat_cols]
latest_lvl = q(f"""select distinct on (entity_id) entity_id, lowb from semantic.swdi
                   where knowledge_date <= '{as_of}' order by entity_id, knowledge_date desc""").set_index('entity_id').lowb
LEVEL = {1: 'Level 1 (survival)', 2: 'Level 2 (subsistence)', 3: 'Level 3 (self-sufficient)'}
ACTION = {
 'claim_delay': 'Check payout access: is the cash card or account working, and can the household reach the payout site in time?',
 'unclaimed': 'Find out why grants were left unclaimed and help the household claim them.',
 'paid': 'Ask the municipal link why grants were skipped (compliance verification, payroll hold) and fix the cause.',
 'hold': 'Review why grants were put on hold or suspended and what the household needs to do to lift it.',
 'compliance': "Go over the missed conditions (school attendance, health check-ups, family development sessions) and agree on a plan.",
 'f1kd': 'Remind the household of health center visits for the young child or pregnant member; coordinate with the barangay health worker.',
 'swdi': 'Update the case management plan and refer to convergence services (livelihood, health, social protection).',
 'cases': 'Follow up on the open case or grievance and close the loop with the household.',
 'members': 'Check which children are still eligible and whether any will age out soon.',
 'tenure': "Do a follow-up session on program conditions and the household's rights and responsibilities.",
 'amount': 'Review which grant conditions were missed recently and agree on a plan with the household.',
 'household': "Do a home visit to check the household's current situation.",
}
def reason(fam, r, lvl):
    g = lambda k: float(r[k])
    if fam == 'claim_delay':
        return f"Took up to {int(g('claims_entity_id_6month_days_to_claim_max'))} days to claim a grant in the last 6 months"
    if fam == 'unclaimed':
        n = int(g('claims_entity_id_6month_unclaimed_sum'))
        return f"{n} grant{'s' if n != 1 else ''} left unclaimed in the last 6 months" if n else "Grants left unclaimed earlier in the year"
    if fam == 'paid':
        return f"Grants paid in only {int(g('payroll_entity_id_6month_months_paid_count'))} of the last 6 months"
    if fam == 'hold':
        h = int(g('status_entity_id_1year_new_cs_19_sum')); s = int(g('status_entity_id_1year_new_cs_25_sum'))
        if h or s:
            return f"Grants put on hold {h} time{'s' if h != 1 else ''}" + (f" and suspended {s} time{'s' if s != 1 else ''}" if s else '') + " in the last year"
        return "Its record of holds and reactivations"
    if fam == 'compliance':
        m = int(g('cvs_entity_id_6month_noncompliant_sum')); n = int(g('cvs_entity_id_6month_monitored_count'))
        return f"Missed {m} of {n} monitored conditions in the last 6 months" if n else "No compliance checks in the last 6 months"
    if fam == 'f1kd':
        if g('payroll_entity_id_6month_f1kd_eligible_max') >= 1:
            return f"Received {int(g('f1kd_entity_id_1year_services_count'))} F1KD health services in the last year"
        return "Not receiving an F1KD grant (no child under 2 or pregnant member)"
    if fam == 'swdi':
        return f"Wellbeing at {LEVEL.get(lvl, 'unknown level')} at last assessment (SWDI score {g('swdi_entity_id_2year_swdi_score_avg'):.2f})"
    if fam == 'cases':
        c = int(g('cms_entity_id_1year_cases_count')); gr = int(g('grs_entity_id_1year_grievances_count'))
        return f"{c} case management case{'s' if c != 1 else ''} and {gr} grievance{'s' if gr != 1 else ''} in the last year"
    if fam == 'members':
        return f"{int(g('members_entity_id_all_age_6_to_17_sum'))} children aged 6 to 17, {int(g('members_entity_id_all_under_6_sum'))} under 6"
    if fam == 'tenure':
        return f"About {int(round(g('tenure_entity_id_all_months_since_registration_max')))} months since registration"
    if fam == 'amount':
        return f"Grants averaged ₱{g('payroll_entity_id_6month_net_amount_avg'):,.0f}/month in the last 6 months"
    return f"Household of {int(g('hh_entity_id_all_household_size_max'))}, {'urban' if g('hh_entity_id_all_urban_rural_urban_max') else 'rural'}"

recs = []
for i, c in case.iterrows():
    r = Xc.iloc[i]
    byfam = pd.Series(sv[i]).groupby(fams).sum().sort_values(ascending=False)
    top = [f for f, v in byfam.items() if v > 0][:3]
    lvl = latest_lvl.get(c.entity_id)
    lvl = None if lvl is None or lvl != lvl else int(lvl)
    pct = float(c.rank_pct_no_ties)
    recs.append({
        'case_rank': i + 1, 'hhid': c.pppp_id, 'risk_score': round(float(c.score), 3),
        'national_percentile': round(pct * 100, 1),
        'priority': 'High' if pct <= 0.05 else ('Medium' if pct <= 0.15 else 'Low'),
        'reason_1': reason(top[0], r, lvl) if len(top) > 0 else '', 'reason_2': reason(top[1], r, lvl) if len(top) > 1 else '',
        'reason_3': reason(top[2], r, lvl) if len(top) > 2 else '',
        'action_1': ACTION[top[0]] if len(top) > 0 else 'Routine monitoring.', 'action_2': ACTION[top[1]] if len(top) > 1 else '',
        'action_3': ACTION[top[2]] if len(top) > 2 else '',
        'months_paid_6m': int(r['payroll_entity_id_6month_months_paid_count']),
        'not_received_6m': int(r['claims_entity_id_6month_unclaimed_sum']),
        'noncompliant_6m': int(r['cvs_entity_id_6month_noncompliant_sum']),
        'swdi_level': lvl, 'f1kd_eligible': 'Yes' if r['payroll_entity_id_6month_f1kd_eligible_max'] >= 1 else 'No',
        'f1kd_services_1y': int(r['f1kd_entity_id_1year_services_count']),
        'household_size': int(c.household_size), 'sex_of_head': {'F': 'Female', 'M': 'Male'}[c.sex_of_head],
        'ip_status': c.ip_status, 'urban_rural': c.urban_rural, 'enrolled': str(c.registration_date),
        'dropped_out_next_6m': 'Yes' if c.label_value else 'No'})
json.dump({'rows': recs, 'meta': meta(f'Random forest model {mid}, test matrix {matrix}, as of {as_of}; SHAP TreeExplainer for reasons')},
          open(f'{OUT}/cm_caseload.json', 'w'), ensure_ascii=False)

ids = ','.join(str(e) for e in case.entity_id)
hid = case.set_index('entity_id').pppp_id
# Whether a grant was claimed is only settled 3 months later; leave it empty until then
g = q(f"""select p.entity_id, p.month_date, p.net_amount,
                 case when p.on_hold = 1 then -1 when c.knowledge_date <= '{as_of}' then c.claimed end as claimed
          from semantic.payroll p left join semantic.claims c using (entity_id, month_date)
          where p.entity_id in ({ids}) and p.knowledge_date <= '{as_of}' and p.month_date >= '{as_of}'::date - interval '24 months'""")
f1 = q(f"""select f.entity_id, l.start_month_date, count(*) as services from semantic.f1kd f
           join raw.lib_period l using (period_id)
           where f.entity_id in ({ids}) and f.knowledge_date <= '{as_of}' and l.start_month_date >= '{as_of}'::date - interval '24 months'
           group by 1, 2""")
w = q(f"select entity_id, knowledge_date, lowb from semantic.swdi where entity_id in ({ids}) and knowledge_date <= '{as_of}'")
hist = ([{'hhid': hid[e], 'kind': 'grant', 'date': str(d), 'value': float(a), 'received': None if rv != rv or rv is None else int(rv)} for e, d, a, rv in g.itertuples(index=False)]
        + [{'hhid': hid[e], 'kind': 'f1kd', 'date': str(d), 'value': int(s), 'received': None} for e, d, s in f1.itertuples(index=False)]
        + [{'hhid': hid[e], 'kind': 'swdi', 'date': str(d), 'value': int(l), 'received': None} for e, d, l in w.itertuples(index=False)])
json.dump({'rows': hist, 'meta': meta(f'semantic.payroll, semantic.claims, semantic.f1kd, semantic.swdi up to {as_of}')},
          open(f'{OUT}/cm_history.json', 'w'))
pri = pd.Series([r['priority'] for r in recs]).value_counts().to_dict()
print('as_of', as_of, 'latest', latest, 'pm rows', len(pm), 'caseload', len(recs), pri,
      'dropped', sum(r['dropped_out_next_6m'] == 'Yes' for r in recs), 'history', len(hist))
print(json.dumps(recs[:2], indent=1, ensure_ascii=False))
