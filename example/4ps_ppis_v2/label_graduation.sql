-- Label for the graduation model: did this household graduate within the label window?
-- outcome = 1 if status 3 (Graduated due to improved level of well-being) is recorded in
--           [as_of_date, as_of_date + label_timespan).
-- outcome = 0 otherwise (still in the program, dropped out, or left for another reason).
-- Same cohort as the dropout model (cohort.sql).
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
    coalesce(max((e.new_cs = 3)::int), 0) as outcome
from cohort c
left join semantic.status_events e
    on e.entity_id = c.entity_id
   and e.knowledge_date >= '{as_of_date}'::date
   and e.knowledge_date < '{as_of_date}'::date + interval '{label_timespan}'
group by c.entity_id
