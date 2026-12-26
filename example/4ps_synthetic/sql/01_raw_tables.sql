-- Synthetic copies of the 4Ps staging (silver) tables, plus two helper tables
-- the real warehouse does not have yet (ID link and household traits).
-- Run by load_data.py, which then copies the CSV files into these tables.
drop schema if exists raw cascade;
create schema raw;

-- DM2: one row per household per month with a grant (stg_4ps_household_grants_data)
create table raw.stg_4ps_household_grants_data (
    region            varchar(10),   -- PSGC region code
    listahanan_id     text,
    payroll_type_desc text,
    year              int,
    for_month         int,
    educ_amount       numeric(10,2),
    educ_amount_3_5   numeric(10,2),
    health_amount     numeric(10,2),
    rice_amount       numeric(10,2),
    f1kd_amount       numeric(10,2),
    amount            numeric(10,2),
    received          text
);

-- DM3: one row per person-service per period that the household complied with
create table raw.stg_4ps_f1kd_grants_compliant (
    region     varchar(10),
    hhid       text,
    period_id  text,
    year       int,
    month_id   int,
    person_id  text,
    service_id text,
    code       text,
    services   text
);

-- DM4: one row per household per SWDI assessment
create table raw.stg_4ps_household_level (
    date_recorded date,
    region        int,              -- region parameter code 1-21
    lowb          int,              -- level of wellbeing 1, 2, 3
    hhid          text
);

-- DM3 period library (getLibPeriod)
create table raw.lib_period (
    period_id        text,
    name             text,
    year             int,
    period           int,
    start_month_date date
);

-- NOT in the warehouse yet: links the two household IDs and gives Triage an integer id
create table raw.household_id_link (
    entity_id     int primary key,
    hhid          text unique,
    listahanan_id text unique
);

-- NOT in the warehouse yet: synthetic household traits for fairness checks
create table raw.household_traits (
    hhid            text primary key,
    enrollment_date date,
    sex_of_head     text,
    household_size  int,
    ip_status       text,
    urban_rural     text
);

-- Simulator ground truth: why each household really left. Never use this as a feature.
create table raw.truth_exits (
    hhid       text,
    exit_year  int,
    exit_month int,
    reason     text
);
