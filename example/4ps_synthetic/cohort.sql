-- Cohort: who the model scores on each as-of date.
-- A household is "active" if it got a grant in any of the 3 months before the as-of date.
-- (Grants for month M are known on the 1st of month M+1, so this uses only known data.)
select distinct entity_id
from semantic.grants
where month_date >= '{as_of_date}'::date - interval '3 months'
  and knowledge_date <= '{as_of_date}'::date
