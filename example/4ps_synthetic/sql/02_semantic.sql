-- Turns the raw (staging-shaped) tables into the clean tables Triage reads.
-- Every table is keyed on entity_id (an integer household id) and every event has a
-- knowledge_date: the first day the warehouse would actually have that record.
-- The 4Ps feeds are ingested on the 1st of each month, so a grant for March is
-- known on April 1.
drop schema if exists semantic cascade;
create schema semantic;
analyze raw.household_id_link;
analyze raw.stg_4ps_household_grants_data;
analyze raw.stg_4ps_f1kd_grants_compliant;
analyze raw.stg_4ps_household_level;

-- One row per household, with traits used for the fairness check.
create table semantic.households as
with region_mode as (
    select distinct on (l.entity_id) l.entity_id, g.region
    from raw.stg_4ps_household_grants_data g
    join raw.household_id_link l using (listahanan_id)
    group by l.entity_id, g.region
    order by l.entity_id, count(*) desc
)
select
    l.entity_id,
    l.hhid,
    l.listahanan_id,
    t.enrollment_date,
    t.sex_of_head,
    t.household_size,
    case when t.household_size <= 4 then '3-4'
         when t.household_size <= 6 then '5-6'
         else '7+' end as household_size_group,
    t.ip_status,
    t.urban_rural,
    r.region
from raw.household_id_link l
join raw.household_traits t using (hhid)
left join region_mode r using (entity_id);
create index on semantic.households (entity_id);
analyze semantic.households;

-- DM2 grants: one row per household per month with a grant.
create table semantic.grants as
select
    l.entity_id,
    make_date(g.year, g.for_month, 1) as month_date,
    (make_date(g.year, g.for_month, 1) + interval '1 month')::date as knowledge_date,
    g.region,
    g.amount,
    g.educ_amount,
    g.f1kd_amount,
    (g.f1kd_amount > 0)::int as f1kd_eligible,
    (g.received = 'Yes')::int as received,
    (g.received <> 'Yes')::int as not_received
from raw.stg_4ps_household_grants_data g
join raw.household_id_link l using (listahanan_id);
create index on semantic.grants (entity_id, knowledge_date);
create index on semantic.grants (month_date);
analyze semantic.grants;

-- DM3 F1KD compliance: one row per person-service per period complied with.
-- A period covers two months; the feed for it is complete after the period ends.
create table semantic.compliance as
select
    l.entity_id,
    make_date(c.year, c.month_id, 1) as period_start,
    (make_date(c.year, c.month_id, 1) + interval '2 months')::date as knowledge_date,
    c.period_id,
    c.person_id,
    c.service_id,
    c.code as service_code
from raw.stg_4ps_f1kd_grants_compliant c
join raw.household_id_link l using (hhid);
create index on semantic.compliance (entity_id, knowledge_date);
analyze semantic.compliance;

-- DM4 SWDI level of wellbeing: one row per household per assessment.
create table semantic.wellbeing as
select
    l.entity_id,
    w.date_recorded,
    (w.date_recorded + 1) as knowledge_date,
    w.lowb
from raw.stg_4ps_household_level w
join raw.household_id_link l using (hhid);
create index on semantic.wellbeing (entity_id, knowledge_date);
analyze semantic.wellbeing;

-- Inferred exits: a household exits when it goes 3 or more months with no grant.
-- exit_date is the first month with no grant. If the last wellbeing level recorded
-- before the exit is Level 3 we call it a graduation, otherwise a dropout.
-- Gaps that run into the end of the data only count once 3 months are observed.
create table semantic.exits as
with months as (
    select distinct entity_id,
           extract(year from month_date)::int * 12 + extract(month from month_date)::int - 1 as mi
    from semantic.grants
),
gaps as (
    select entity_id, mi,
           lead(mi) over (partition by entity_id order by mi) as next_mi
    from months
),
candidate_exits as (
    select entity_id,
           make_date((mi + 1) / 12, (mi + 1) % 12 + 1, 1) as exit_date,
           coalesce(next_mi, (select max(mi) from months) + 1) - mi - 1 as gap_months,
           next_mi is not null as returned_later
    from gaps
)
select distinct on (e.entity_id, e.exit_date)
    e.entity_id,
    e.exit_date,
    e.gap_months,
    e.returned_later,
    case when w.lowb = 3 then 'graduated' else 'dropout' end as exit_type
from candidate_exits e
left join semantic.wellbeing w
    on w.entity_id = e.entity_id and w.date_recorded < e.exit_date
where e.gap_months >= 3
order by e.entity_id, e.exit_date, w.date_recorded desc;
create index on semantic.exits (entity_id, exit_date);
analyze semantic.exits;
