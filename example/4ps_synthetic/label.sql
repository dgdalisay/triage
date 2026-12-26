-- Label: did this active household drop out within the label window?
-- outcome = 1 if its grants stop for 3+ months in a row, starting inside
--           [as_of_date, as_of_date + label_timespan), and the exit does not look
--           like a graduation (its last SWDI level before the exit was not Level 3).
-- outcome = 0 otherwise (still receiving grants, or graduated).
with cohort as (
    select distinct entity_id
    from semantic.grants
    where month_date >= '{as_of_date}'::date - interval '3 months'
      and knowledge_date <= '{as_of_date}'::date
)
select
    c.entity_id,
    coalesce(max((e.exit_type = 'dropout')::int), 0) as outcome
from cohort c
left join semantic.exits e
    on e.entity_id = c.entity_id
   and e.exit_date >= '{as_of_date}'::date
   and e.exit_date < '{as_of_date}'::date + interval '{label_timespan}'
group by c.entity_id
