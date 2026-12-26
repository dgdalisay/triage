"""Compare version 2 (PPIS-shaped tables, label from client status) with version 1
(datamart-shaped tables, label inferred from grants stopping).

Both versions come from the same household simulator, which records what really
happened to each household (truth_exits). That lets us check two things that real
data cannot show:
  1. How often each label is right about a real dropout.
  2. How many of the households each model puts in its top 10% really drop out.

Usage:
    python compare_versions.py --v1-db fourps --v2-db fourps_v2 [--out comparison.md]
"""

import argparse

import pandas as pd
import psycopg2

MODEL_NAMES = {
    "PercentileRankOneFeature": "Baseline: one warning sign",
    "BaselineRankMultiFeature": "Baseline: two warning signs",
    "DecisionTreeClassifier": "Decision tree",
    "ScaledLogisticRegression": "Logistic regression",
    "RandomForestClassifier": "Random forest",
}

# True dropout = the simulator says the household dropped out with an exit month
# inside the 6-month window. "Lenient" also accepts exits up to 3 months either side,
# since an exit and the record of it rarely fall in the same month.
TRUTH_V1 = """
    select l.entity_id, make_date(t.exit_year, t.exit_month, 1) as exit_date
    from raw.truth_exits t join raw.household_id_link l using (hhid)
    where t.reason = 'dropout'
"""
TRUTH_V2 = """
    select entity_id, exit_date from semantic.truth_exits where reason = 'dropout'
"""


def connect(db):
    return psycopg2.connect(host="localhost", port=5432, dbname=db, user="triage", password="triage")


def model_metrics(conn, groups):
    q = f"""
        select mg.model_group_id, mg.model_type, mg.hyperparameters::text as hp,
               count(distinct m.model_id) as splits,
               avg(e.stochastic_value) filter (where e.metric = 'precision@' and e.parameter = '10_pct') as p10,
               avg(e.stochastic_value) filter (where e.metric = 'recall@' and e.parameter = '10_pct') as r10,
               avg(e.stochastic_value) filter (where e.metric = 'roc_auc') as auc
        from triage_metadata.model_groups mg
        join triage_metadata.models m using (model_group_id)
        join test_results.evaluations e using (model_id)
        where mg.model_group_id in ({','.join(map(str, groups))})
        group by 1, 2, 3
    """
    return pd.read_sql(q, conn)


def truth_check(conn, truth_sql, groups):
    """Label accuracy and model precision against the simulator's truth, on test dates."""
    q = f"""
        with truth as ({truth_sql}),
        p as (
            select pr.model_id, m.model_group_id, pr.as_of_date::date as as_of, pr.entity_id,
                   pr.label_value, pr.score,
                   row_number() over (partition by pr.model_id, pr.as_of_date
                                      order by pr.score desc, random()) as rk,
                   count(*) over (partition by pr.model_id, pr.as_of_date) as n
            from test_results.predictions pr
            join triage_metadata.models m using (model_id)
            where m.model_group_id in ({','.join(map(str, groups))})
        )
        select p.model_group_id, p.as_of, p.entity_id, p.label_value, (p.rk <= 0.1 * p.n) as top10,
               exists (select 1 from truth t where t.entity_id = p.entity_id
                       and t.exit_date >= p.as_of and t.exit_date < p.as_of + interval '6 months') as truth_strict,
               exists (select 1 from truth t where t.entity_id = p.entity_id
                       and t.exit_date >= p.as_of - interval '3 months'
                       and t.exit_date < p.as_of + interval '9 months') as truth_lenient
        from p
    """
    return pd.read_sql(q, conn)


def summarize(name, conn, truth_sql):
    groups = pd.read_sql("select max(model_group_id) as g, model_type, hyperparameters::text as hp "
                         "from triage_metadata.model_groups group by 2, 3", conn)["g"].tolist()
    mm = model_metrics(conn, groups)
    tc = truth_check(conn, truth_sql, groups)
    rows = []
    for g, d in tc.groupby("model_group_id"):
        top = d[d.top10]
        rows.append({"model_group_id": g,
                     "true_p10": top.truth_lenient.mean(),
                     "true_r10": top.truth_strict.sum() / max(d.truth_strict.sum(), 1)})
    mm = mm.merge(pd.DataFrame(rows), on="model_group_id")
    mm["model"] = mm.model_type.str.split(".").str[-1].map(MODEL_NAMES)
    mm["version"] = name
    # Label accuracy on the test dates (same for every model group: take one)
    one = tc[tc.model_group_id == tc.model_group_id.max()]
    lab = {
        "version": name,
        "households_scored": len(one),
        "test_dates": one.as_of.nunique(),
        "label_dropout_rate": one.label_value.mean(),
        "true_dropout_rate": one.truth_strict.mean(),
        "label_right_strict": one[one.label_value == 1].truth_strict.mean(),
        "label_right_lenient": one[one.label_value == 1].truth_lenient.mean(),
        "true_dropouts_caught_strict": one[one.truth_strict].label_value.mean(),
    }
    return mm, lab


def pct(x):
    return f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--v1-db", default="fourps")
    ap.add_argument("--v2-db", default="fourps_v2")
    ap.add_argument("--out", default="comparison.md")
    args = ap.parse_args()

    m1, l1 = summarize("Version 1", connect(args.v1_db), TRUTH_V1)
    m2, l2 = summarize("Version 2", connect(args.v2_db), TRUTH_V2)
    # Keep the better of each model type's settings, by precision in the top 10%
    m = pd.concat([m1, m2])
    best = m.sort_values("p10", ascending=False).groupby(["version", "model"]).head(1)

    lines = ["# Version 1 vs version 2", "",
             "Version 1: datamart-shaped tables, dropout inferred from grants stopping.",
             "Version 2: PPIS-shaped tables, dropout from the client status history.", "",
             "## How good is the label?", "",
             "Checked against what really happened in the simulation, on the test dates.", "",
             "| | Version 1 | Version 2 |", "|---|---|---|"]
    for key, label, fmt in [
        ("households_scored", "Household-dates scored", lambda x: f"{x:,}"),
        ("test_dates", "Test dates", str),
        ("label_dropout_rate", "Labelled dropout rate", pct),
        ("true_dropout_rate", "True dropout rate (exit in the 6-month window)", pct),
        ("label_right_strict", "Labelled dropouts that truly dropped out in the window", pct),
        ("label_right_lenient", "... within 3 months of the window", pct),
        ("true_dropouts_caught_strict", "True dropouts in the window that the label marks", pct),
    ]:
        lines.append(f"| {label} | {fmt(l1[key])} | {fmt(l2[key])} |")
    lines += ["", "## How good are the models?", "",
              "Average over the test dates. *As scored* uses each version's own label; "
              "*true* uses what really happened (exit within 3 months of the window).", "",
              "| Model | Precision top 10%, v1 | v2 | True precision top 10%, v1 | v2 | "
              "Recall top 10%, v1 | v2 | AUC, v1 | v2 |",
              "|---|---|---|---|---|---|---|---|---|"]
    for model in MODEL_NAMES.values():
        a = best[(best.version == "Version 1") & (best.model == model)]
        b = best[(best.version == "Version 2") & (best.model == model)]
        if a.empty or b.empty:
            continue
        a, b = a.iloc[0], b.iloc[0]
        lines.append(f"| {model} | {a.p10:.3f} | {b.p10:.3f} | {a.true_p10:.3f} | {b.true_p10:.3f} | "
                     f"{a.r10:.3f} | {b.r10:.3f} | {a.auc:.3f} | {b.auc:.3f} |")
    text = "\n".join(lines) + "\n"
    with open(args.out, "w") as f:
        f.write(text)
    print(text)
    best.to_csv(args.out.replace(".md", "_models.csv"), index=False)


if __name__ == "__main__":
    main()
