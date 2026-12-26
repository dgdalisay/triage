-- Label: did this household get a dropout status within the label window?
-- outcome = 1 if a status in the "dropout" group of status_groups.csv (delisted, waived,
--           moved out without notice, unlocated, suspended, ...) is recorded in
--           [as_of_date, as_of_date + label_timespan).
-- outcome = 0 otherwise: still in the program, graduated, no eligible members left, or
--           removed for administrative reasons.
-- The grouping is provisional until DSWD confirms it: edit status_groups.csv and rerun.
with cohort as (
    select distinct entity_id
    from semantic.status_spells
    where start_date <= '{as_of_date}'::date
      and end_date > '{as_of_date}'::date
      and in_cohort = 1
      and entity_id in (select entity_id from semantic.payroll
                        where month_date >= '{as_of_date}'::date - interval '3 months'
                          and knowledge_date <= '{as_of_date}'::date)
)
select
    c.entity_id,
    coalesce(max((e.status_group = 'dropout')::int), 0) as outcome
from cohort c
left join semantic.status_events e
    on e.entity_id = c.entity_id
   and e.knowledge_date >= '{as_of_date}'::date
   and e.knowledge_date < '{as_of_date}'::date + interval '{label_timespan}'
group by c.entity_id
