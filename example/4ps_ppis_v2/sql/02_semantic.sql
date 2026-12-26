-- Turns the raw PPIS-shaped tables into the clean tables Triage reads.
-- Every table is keyed on entity_id = tbl_household.household_id (an integer), and every
-- record has a knowledge_date: the first day the system would have had it.
-- SWDI, CMS and GRS key on the text household number (hh_id); tbl_beneficiary.pppp_id
-- is used to map it to household_id.
drop schema if exists semantic cascade;
create schema semantic;
analyze raw.tbl_household; analyze raw.tbl_beneficiary; analyze raw.tbl_hh_roster;
analyze raw.tbl_person; analyze raw.tbl_hh_status_history; analyze raw.tbl_payroll_history_v3;
analyze raw.tbl_napa_education; analyze raw.tbl_napa_health; analyze raw.tbl_cvs_noncompliant;

-- Map from the text household number to household_id
create table semantic.hh_id_map as
select pppp_id as hh_id, household_id as entity_id from raw.tbl_beneficiary;
create unique index on semantic.hh_id_map (hh_id);

-- One row per household: traits used as features and for the fairness check.
-- Taken as of registration (tbl_person/tbl_hh_roster in the sample hold no later changes).
create table semantic.households as
with roster as (
    select r.household_id,
           count(*) filter (where r.roster_status_id = 1) as household_size,
           max(case when r.rel_hh_id = 1 then p.sex_id end) as head_sex_id,
           max(p.ip_group_id) as ip_group_id
    from raw.tbl_hh_roster r
    join raw.tbl_person p using (person_id)
    group by r.household_id
)
select
    h.household_id as entity_id,
    b.pppp_id,
    h.listahanan_id,
    b.d_reg as registration_date,
    case r.head_sex_id when 2 then 'F' when 1 then 'M' end as sex_of_head,
    r.household_size,
    case when r.household_size <= 4 then '3-4'
         when r.household_size <= 6 then '5-6'
         else '7+' end as household_size_group,
    case when h.ip_label = 1 or r.ip_group_id is not null then 'IP' else 'non-IP' end as ip_status,
    brgy.urban_rural,
    case when brgy.is_gida = 1 then 'GIDA' else 'non-GIDA' end as gida,
    reg.psa_code as region   -- PSGC code: full names are too long for column names
from raw.tbl_household h
join raw.tbl_beneficiary b using (household_id)
join roster r using (household_id)
join raw.lib_psgc_barangay brgy using (barangay_id)
join raw.lib_psgc_city city on city.city_id = brgy.city_id
join raw.lib_psgc_province prov on prov.province_id = city.province_id
join raw.lib_psgc_region reg on reg.region_id = prov.region_id;
create unique index on semantic.households (entity_id);
analyze semantic.households;

-- Household members, to count children by age on any date
create table semantic.members as
select r.household_id as entity_id, p.person_id, p.date_of_birth, p.dt_inserted as knowledge_date,
       p.attending_school
from raw.tbl_hh_roster r join raw.tbl_person p using (person_id)
where r.roster_status_id = 1;
create index on semantic.members (entity_id, knowledge_date);
analyze semantic.members;

-- Client status changes, with the provisional grouping from status_groups.csv
create table semantic.status_events as
select
    s.id as event_id,
    s.household_id as entity_id,
    s.dt_inserted::date as event_date,
    s.dt_inserted::date as knowledge_date,
    s.old_cs, s.new_cs,
    g.status_group, g.in_cohort,
    s.process_in
from raw.tbl_hh_status_history s
join raw.status_groups g on g.client_status_id = s.new_cs;
create index on semantic.status_events (entity_id, knowledge_date);
analyze semantic.status_events;

-- Status spells: which status a household was in, from when to when
create table semantic.status_spells as
select entity_id, new_cs as client_status_id, status_group, in_cohort,
       knowledge_date as start_date,
       coalesce(lead(knowledge_date) over (partition by entity_id order by knowledge_date, event_id),
                'infinity'::date) as end_date
from semantic.status_events;
delete from semantic.status_spells where start_date = end_date;
create index on semantic.status_spells (entity_id, start_date, end_date);
create index on semantic.status_spells (start_date, end_date);
analyze semantic.status_spells;

-- Payroll: one row per household per paid month, known when the payroll is generated
create table semantic.payroll as
select
    household_id as entity_id,
    make_date(for_year, for_month, 1) as month_date,
    date_inserted as knowledge_date,
    gross_amount, net_amount,
    -adjustment_amount as deduction,
    (adjustment_amount < 0)::int as deducted,
    (payment_status = 9)::int as on_hold,
    educ_amount, f1kd_amount,
    (f1kd_amount > 0)::int as f1kd_eligible
from raw.tbl_payroll_history_v3;
create index on semantic.payroll (entity_id, knowledge_date);
analyze semantic.payroll;

-- Claims: whether the grant was claimed is only settled after the claim window.
-- We treat it as known 3 months after the payroll month.
create table semantic.claims as
select
    household_id as entity_id,
    make_date(for_year, for_month, 1) as month_date,
    (make_date(for_year, for_month, 1) + interval '3 months')::date as knowledge_date,
    claim_status as claimed,
    (claim_status = 0 and payment_status <> 9)::int as unclaimed,
    case when claim_status = 1
         then date_claimed - (make_date(for_year, for_month, 1) + interval '1 month')::date
    end as days_to_claim
from raw.tbl_payroll_history_v3;
create index on semantic.claims (entity_id, knowledge_date);
analyze semantic.claims;

-- Compliance: one row per monitored member per period, compliant or not
create table semantic.compliance as
select household_id as entity_id, period_id, person_id, dt_inserted::date as knowledge_date,
       'education' as domain, (compliance_status_id = 2)::int as noncompliant
from raw.tbl_napa_education
union all
select household_id, period_id, person_id, dt_inserted::date, 'health',
       (compliance_status_id = 2)::int
from raw.tbl_napa_health;
create index on semantic.compliance (entity_id, knowledge_date);
analyze semantic.compliance;

-- Non-compliance by type (1 education, 2 health check-up, 3 family development session)
create table semantic.noncompliance as
select r.household_id as entity_id, n.period_id, n.person_id, n.dt_inserted::date as knowledge_date,
       case n.compliance_type_id when 1 then 'education' when 2 then 'health'
            when 3 then 'fds' else 'other' end as compliance_type
from raw.tbl_cvs_noncompliant n
join raw.tbl_hh_roster r using (person_id);
create index on semantic.noncompliance (entity_id, knowledge_date);
analyze semantic.noncompliance;

-- Periods excused because of a disaster (force majeure)
create table semantic.force_majeure as
select household_id as entity_id, period_id, dt_inserted::date as knowledge_date
from raw.tbl_force_majeure_household;
create index on semantic.force_majeure (entity_id, knowledge_date);

-- First 1000 Days services received
create table semantic.f1kd as
select household_id as entity_id, period_id, service_id, dt_inserted::date as knowledge_date
from raw.tbl_f1kd_service;
create index on semantic.f1kd (entity_id, knowledge_date);
analyze semantic.f1kd;

-- SWDI assessments, known on the date they were encoded
create table semantic.swdi as
select m.entity_id, t.date_encoded::date as knowledge_date, s.year,
       s."SWDI_Score" as swdi_score,
       substr(s."LOWB", 7)::int as lowb,
       s."EconSuff" as econ_suff, s."SocAdeq" as soc_adeq,
       s."Per_Capita_Income" as per_capita_income
from raw.tbl_swdi_score_yearly s
join raw.tbl_swdi_transaction_log_yearly t using (swdi_txn_log_id)
join semantic.hh_id_map m on m.hh_id = s.hh_id;
create index on semantic.swdi (entity_id, knowledge_date);
analyze semantic.swdi;

-- Case management cases
create table semantic.cms_cases as
select m.entity_id, c.date_reported, c.date_encoded::date as knowledge_date,
       (c.date_home_visit is not null)::int as home_visit, c.priority, c.case_type
from raw.tbl_cms c join semantic.hh_id_map m on m.hh_id = c.hh_id;
create index on semantic.cms_cases (entity_id, knowledge_date);

-- Grievances that carry a valid household number
create table semantic.grievances as
select m.entity_id, g.dt_intake as knowledge_date, g.category_id,
       (g.date_resolved is null)::int as unresolved
from raw.tbl_grievance g join semantic.hh_id_map m on m.hh_id = g.household_id;
create index on semantic.grievances (entity_id, knowledge_date);

-- Only in the sample data: true exits, for checking the label
create table semantic.truth_exits as
select household_id as entity_id, make_date(exit_year, exit_month, 1) as exit_date, reason,
       recorded_status
from raw.truth_exits;
create index on semantic.truth_exits (entity_id, exit_date);
