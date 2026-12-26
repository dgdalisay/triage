# 4Ps dropout early warning, version 2: sample data shaped like the real database

Version 1 (`../4ps_synthetic`) built sample 4Ps data shaped like the four 4Ps
datamarts (DM1 to DM4). Those datamarts lack three things the model needs: a link
between household IDs, household traits, and an official exit date and reason.

The PPPP data dictionary (DDT v0.4, Nov 2025) describes the Pantawid information
system (PPIS) itself, and it has all three. This version makes sample data with the
**same table names, column names and library codes as that database**, and rebuilds
the Triage experiment on it.

Nothing here describes a real household. Every ID, date and amount is made up, and
no names, addresses, phone numbers or account numbers are generated. The household
behaviour follows the same rules as version 1, so the two versions can be compared.

---

## Quick start

Same requirements as version 1: Postgres 13+, Python 3.10 or 3.11 with Triage
installed, `pyarrow<16`.

```bash
cd example/4ps_ppis_v2
python generate_data.py --out data/          # ~10 seconds, ~17,700 households, 2019-2025
cp database.example.yaml database.yaml       # then edit; use a separate database from v1
python load_data.py --data data/             # ~10 seconds
python run_experiment.py                     # ~7 minutes on 4 cores
psql -f results.sql                          # cohort, model and fairness summaries
python compare_versions.py --v1-db fourps --v2-db fourps_v2   # needs both runs
```

---

## The tables

### Raw tables (schema `raw`), named as in the data dictionary

| Table | Dictionary sheet | One row per | Used for |
|---|---|---|---|
| `tbl_household` | MAIN | household | `household_id` (the Triage `entity_id`), `listahanan_id`, barangay, IP label |
| `tbl_beneficiary` | BUS | household | `pppp_id` (the household number SWDI, CMS and GRS use), current status, registration date |
| `tbl_hh_roster`, `tbl_person` | MAIN, BUS | member | head of household, household size, children by age, schooling |
| `tbl_hh_status_history` | BUS | change of client status | **the label**, and status features (holds, suspensions, reactivations) |
| `tbl_payroll_history_v3` | PAYROLL | household per paid month | months paid, on hold, deductions, claimed or not, days to claim |
| `tbl_napa_education`, `tbl_napa_health` | CVS | monitored member per period | compliance, **including non-compliance** |
| `tbl_cvs_noncompliant` | CVS | non-compliant member per period | non-compliance by type (education, health, family development session) |
| `tbl_force_majeure_household` | CVS | excused household per period | periods excused because of a disaster |
| `tbl_f1kd_service` | CVS | F1KD service received | First 1000 Days services |
| `tbl_swdi_score_yearly`, `tbl_swdi_transaction_log_yearly` | SWDI | assessment | SWDI score, level of wellbeing, components, income; date encoded |
| `tbl_cms` | CMS | case | case management cases and home visits |
| `tbl_grievance` | GRS | grievance | grievances filed; `household_id` here is free text and not always valid |
| `lib_client_status`, `lib_psgc_*`, `lib_period` | libraries | code | status names, geography (urban/rural, GIDA), periods |
| `truth_exits` | none | true exit | **sample data only**: what really happened, for checking the label |

Only the columns the model needs are generated. Codes not listed in the dictionary
are assumptions: `compliance_status_id` 1 = compliant, 2 = non-compliant;
`compliance_type_id` 1 = education, 2 = health, 3 = family development session;
`claim_status` 1 = claimed; `payment_status` 9 = on hold (GRS), 10 = claimed. **Check
these with DSWD.**

### Clean tables (schema `semantic`, built by `sql/02_semantic.sql`)

Every table is keyed on `entity_id` = `household_id` and has a `knowledge_date`, the
first day the system would have had the record (payroll generation date, CVS encoding
date, SWDI encoding date, status change date). Whether a grant was claimed is treated
as known 3 months after the payroll month.

---

## Cohort and label

**Cohort** (`cohort.sql`): on each as-of date, households whose client status is one
that still receives grants (`in_cohort = 1` in `status_groups.csv`) **and** that had
a payroll row in the previous 3 months. The second condition leaves out households
whose grants have stopped but whose status hasn't been updated yet: they have already
left, so flagging them is too late to help.

**Label** (`label.sql`): 1 if a status in the **dropout** group of `status_groups.csv`
is recorded in the next 6 months, otherwise 0. Graduation (3), no eligible members
(14, 15) and administrative removals (duplicates, validated non-poor) count as 0.

### The status grouping is provisional

`status_groups.csv` groups the 32 client statuses into `active`, `dropout`,
`exit_not_dropout` and `administrative`. DSWD has not confirmed it. To try another
grouping, edit the CSV, then rerun `load_data.py` and `run_experiment.py`. The main
questions are whether Waived (8), Moved out without notice (12) and the suspensions
(24, 25) should count as dropout.

---

## Results (sample data)

10 test dates from Jul 2020 to Jan 2025, about 9,900 households each, 3.1% labelled
dropouts. Average over the test dates:

| Model | Precision in top 10% | Recall in top 10% | AUC |
|---|---|---|---|
| Baseline: most grants unclaimed | 0.042 | 0.136 | 0.527 |
| Baseline: fewest months paid, then most unclaimed | 0.074 | 0.239 | 0.615 |
| Decision tree | 0.125 | 0.405 | 0.731 |
| Logistic regression | 0.137 | 0.441 | 0.764 |
| Random forest | 0.135 | 0.436 | 0.765 |

Version 1's random forest had precision 0.100, recall 0.319 and AUC 0.785. See
`comparison.md` for the full comparison, including checks against what really
happened in the simulation.

The random forest leans most on **days taken to claim grants**, months paid in the
last 3 months, the non-compliance rate in the last 6 months, recent grant holds
(status 19) and the SWDI score. How strongly these predict dropout comes from the
rules of the simulator (for example, disengaging households take longer to claim),
so the real data may rank them differently.

Fairness (random forest, top 10%): recall is within about 17% of the reference group
for every group checked (sex of head, IP status, urban/rural, GIDA, household size).
IP, urban and larger households have higher dropout rates and are flagged somewhat
more.

---

## What changed from version 1

| | Version 1 | Version 2 |
|---|---|---|
| Tables | DM2 grants, DM3 F1KD compliant, DM4 SWDI level | PPIS payroll, CVS (NAPA, non-compliant, force majeure, F1KD), SWDI score, status history, CMS, GRS, roster |
| Household ID | invented link table `hhid` to `listahanan_id` | `tbl_household.household_id`; `pppp_id` for SWDI, CMS, GRS |
| Household traits | invented | from the roster, person and barangay tables (adds GIDA) |
| Cohort | a grant in the last 3 months | active status and a grant in the last 3 months |
| Label | grants stop 3+ months, not after SWDI Level 3 | dropout status recorded in the next 6 months |
| Compliance | complied services only | compliant and non-compliant, education and health |
| New features | none | deductions, unclaimed grants, days to claim, holds, suspensions, reactivations, CMS cases, grievances, children by age, SWDI score and components |
| Last as-of date | Oct 2025 | Jul 2025 (status window must end by Dec 2025) |
| `feature_start_time` | 2019-01-01 | 2008-01-01, so registration and roster records before 2019 are used |

---

## Graduation model

`experiment_graduation.yaml` and `label_graduation.sql` train a second set of models on
the same cohort, features and time splits: the label is 1 if status 3 (Graduated due to
improved level of well-being) is recorded in the next 6 months. Run it into its own
database so its results don't mix with the dropout run:

```bash
python load_data.py --db database_grad.yaml     # a copy of database.yaml pointing at another database
python run_experiment.py --db database_grad.yaml --config experiment_graduation.yaml \
    --project-path "$PWD/triage_output_graduation"
```

Results on the sample data (10 test dates, 2.2% graduate in a 6-month window):

| Model | Precision in top 10% | Recall in top 10% | AUC |
|---|---|---|---|
| Baseline: highest SWDI score | 0.048 | 0.230 | 0.774 |
| Baseline: flagged Level 3 for validation, then longest enrolled | 0.081 | 0.390 | 0.789 |
| Logistic regression | 0.089 | 0.431 | 0.870 |
| Random forest | 0.090 | 0.432 | 0.871 |

The models beat the simple rules only slightly at the top of the list. In the simulator,
graduation among eligible households (Level 3, 5+ years in the program) is close to
random from month to month, so there is little more to learn. Years since registration
and the SWDI score are the main inputs.

## Dashboards

`dashboard/` holds the scripts that turn both runs into the dashboard data files
(`build_v2_datasets.py`, then `build_grad_datasets.py`) and the three dashboard pages
(results, program manager, case manager).
