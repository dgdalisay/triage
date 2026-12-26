-- Cohort: who the model scores on each as-of date.
-- Households whose client status on the as-of date is one that still receives grants
-- (in_cohort = 1 in status_groups.csv: Active, Grants on hold, Purple tagged, L3 for
-- validation, Deferred exit). Uses only records known by that date.
select distinct entity_id
from semantic.status_spells
where start_date <= '{as_of_date}'::date
  and end_date > '{as_of_date}'::date
  and in_cohort = 1
  -- and still on the payroll: a grant row in the 3 months before the as-of date. This
  -- leaves out households whose grants have already stopped but whose status has not
  -- been updated yet; they have already left, so flagging them is too late to help.
  and entity_id in (select entity_id from semantic.payroll
                    where month_date >= '{as_of_date}'::date - interval '3 months'
                      and knowledge_date <= '{as_of_date}'::date)
