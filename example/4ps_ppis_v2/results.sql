-- Summaries of the latest experiment run. Run with: psql -f results.sql

-- 1. How big is the cohort and how common is dropout on each as-of date?
select as_of_date::date, count(*) as active_households,
       sum(label) as dropouts_next_6m,
       round(avg(label) * 100, 1) as dropout_pct
from (select distinct as_of_date, entity_id, label_value as label
      from test_results.predictions) p
group by 1 order by 1;

-- 2. Model groups and their average test performance across all splits.
--    precision@10% = of the top 10% flagged, share who really dropped out.
--    recall@10%    = of all who dropped out, share that were in the top 10%.
select mg.model_group_id,
       mg.model_type,
       mg.hyperparameters,
       count(distinct m.model_id) as splits,
       round(avg(e.stochastic_value) filter (where e.metric = 'precision@' and e.parameter = '10_pct')::numeric, 3) as precision_top10pct,
       round(avg(e.stochastic_value) filter (where e.metric = 'recall@' and e.parameter = '10_pct')::numeric, 3) as recall_top10pct,
       round(avg(e.stochastic_value) filter (where e.metric = 'roc_auc')::numeric, 3) as auc
from triage_metadata.model_groups mg
join triage_metadata.models m using (model_group_id)
join test_results.evaluations e using (model_id)
group by 1, 2, 3
order by precision_top10pct desc;

-- 3. Fairness for the best model group: does the top 10% list flag groups at
--    similar rates relative to their real dropout rate?
--    tpr_disparity = recall for the group / recall for the reference group (1.0 = equal)
with best as (
    select m.model_group_id
    from triage_metadata.models m
    join test_results.evaluations e using (model_id)
    where e.metric = 'precision@' and e.parameter = '10_pct'
    group by 1 order by avg(e.stochastic_value) desc limit 1
)
select a.attribute_name, a.attribute_value,
       round(avg(a.group_size)) as avg_group_size,
       round(avg(a.prev)::numeric, 3) as dropout_rate,
       round(avg(a.tpr)::numeric, 3) as recall,
       round(avg(a.tpr_disparity)::numeric, 2) as recall_vs_reference,
       round(avg(a.fdr_disparity)::numeric, 2) as false_alarm_share_vs_reference
from test_results.aequitas a
join triage_metadata.models m using (model_id)
join best using (model_group_id)
where a.parameter = '0.1_pct' and a.tie_breaker = 'worst'
group by 1, 2 order by 1, 2;
