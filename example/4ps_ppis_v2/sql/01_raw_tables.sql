-- Raw tables, shaped like the Pantawid information system (PPIS) tables in the
-- PPPP data dictionary. Only the columns the model needs are kept, and no names,
-- addresses, phone numbers or account numbers. Column names match the dictionary.
drop schema if exists raw cascade;
create schema raw;

-- Libraries
create table raw.lib_psgc_region (region_id int primary key, name text, psa_code text);
create table raw.lib_psgc_province (province_id int primary key, name text, psa_code text, region_id int);
create table raw.lib_psgc_city (city_id int primary key, name text, psa_code text, province_id int, "4p_area" smallint);
create table raw.lib_psgc_barangay (barangay_id int primary key, name text, psa_code text, city_id int,
                                    is_gida smallint, urban_rural text);
create table raw.lib_client_status (client_status_id int primary key, name text, category_id int);
create table raw.lib_client_status_category (id int primary key, name text);
create table raw.lib_period (period_id int primary key, name text, code text, year int, period int,
                             start_month_date date);

-- MAIN / BUS: households, members, current status and status history
create table raw.tbl_household (household_id int primary key, listahanan_id text unique, barangay_id int,
                                set_grp_id int, dt_enumerated date, ip_label int, dt_inserted date);
create table raw.tbl_beneficiary (beneficiary_id int primary key, household_id int, pppp_id text,
                                  client_status_id int, registered smallint, d_reg date);
create table raw.tbl_hh_roster (hh_roster_id int primary key, household_id int, person_id int,
                                rel_hh_id int, roster_status_id int);
create table raw.tbl_person (person_id int primary key, date_of_birth date, sex_id int, civil_status_id int,
                             attending_school smallint, grade_level_id int, is_pregnant smallint,
                             ip_group_id int, dt_inserted date);
create table raw.tbl_hh_status_history (id int primary key, hh_id text, household_id int, old_cs int,
                                        new_cs int, dt_inserted timestamp, process_in text);

-- PAYROLL
create table raw.tbl_payroll_history_v3 (
    payroll_row_id bigint primary key, listahanan_id text, household_id int, period_id int,
    psgc_region text, psgc_province int, psgc_municipality int, psgc_barangay int,
    for_month smallint, for_year smallint, health_amount int, educ_amount int, educ_amount_3_5 int,
    f1kd_amount numeric(12,2), rice_amount int, payment_status smallint, payroll_type smallint,
    date_claimed date, claim_status smallint, adjustment_amount numeric(12,2),
    gross_amount numeric(12,2), net_amount numeric(12,2), date_inserted date);

-- CVS: compliance verification
create table raw.tbl_napa_education (id int primary key, period_id int, year_id int, month_id int,
                                     household_id int, person_id int, compliance_status_id int,
                                     dt_inserted timestamp);
create table raw.tbl_napa_health (like raw.tbl_napa_education);
create table raw.tbl_cvs_noncompliant (id int primary key, person_id int, period_id int, year_id int,
                                       month_id int, compliance_type_id int, dt_inserted timestamp);
create table raw.tbl_force_majeure_household (id int primary key, request_id int, household_id int,
                                              year int, period_id int, dt_inserted timestamp);
create table raw.tbl_f1kd_service (id int primary key, household_id int, person_id int, service_id int,
                                   period_id int, month_id int, year int, dt_inserted timestamp);

-- SWDI
create table raw.tbl_swdi_transaction_log_yearly (id int primary key, swdi_txn_log_id text, hh_id text,
                                                  date_encoded timestamp, year int, psgc_region text);
create table raw.tbl_swdi_score_yearly (id int primary key, swdi_txn_log_id text, hh_id text, year int,
                                        "SWDI_Score" float, "LOWB" text, "EconSuff" float, "SocAdeq" float,
                                        "Total_Income" float, "Family_Size" int, "Per_Capita_Income" float,
                                        total_children int, "IP" text);

-- CMS and GRS
create table raw.tbl_cms (id int primary key, cms_txn_log_id text, hh_id text, hh_status int, lowb int,
                          date_reported date, case_type int, date_home_visit date, status smallint,
                          priority smallint, date_encoded timestamp);
create table raw.tbl_grievance (grievance_id int primary key, household_id text, barangay_id int,
                                category_id int, dt_intake date, status int, date_resolved date);

-- Only in the sample data: what really happened, for checking the label
create table raw.truth_exits (household_id int, exit_year int, exit_month int, reason text,
                              recorded_status int);

-- Provisional grouping of client statuses (status_groups.csv). Change the CSV, reload,
-- and rerun to try a different definition of dropout.
create table raw.status_groups (client_status_id int primary key, status_group text,
                                in_cohort smallint, note text);
