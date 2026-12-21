# 4Ps dropout early warning: synthetic data and a first Triage experiment

This folder lets you build and test a Triage experiment for the 4Ps (Pantawid
Pamilyang Pilipino Program) **before any real data arrives**. It has:

1. A script that makes **fake but realistic** 4Ps data with the same columns as the
   DSWD warehouse staging tables described in the 4Ps data dictionary (DM2 grants,
   DM3 F1KD compliance, DM4 SWDI wellbeing level).
2. SQL that loads that data into Postgres and reshapes it for Triage.
3. A Triage experiment (`experiment.yaml`) that predicts **which households still
   receiving grants are likely to drop out in the next 6 months**.

Nothing here describes a real household. Every ID, trait and amount is made up.

---

## Quick start

You need Postgres (13 or newer) and Python 3.10 or 3.11 with Triage installed
(`pip install -e .` from the repo root). If importing Triage fails with
"pyarrow requires NumPy 2.0", run `pip install "pyarrow<16"`.

```bash
cd example/4ps_synthetic

# 1. Make the fake data (about 5 seconds, ~18,000 households, 2019 to 2025)
python generate_data.py --out data/

# 2. Tell the scripts how to reach your database
cp database.example.yaml database.yaml      # then edit host / user / password

# 3. Load it into Postgres and build the tables Triage reads (about 10 seconds)
python load_data.py --data data/

# 4. Run the experiment (about 5 minutes on a 4-core laptop)
python run_experiment.py

# 5. See the results
psql -f results.sql
```

Use `python run_experiment.py --validate-only` to check the config without training.

---

## The tables

### What the warehouse has (synthetic copies, schema `raw`)

| Table | From | One row per | Columns we actually use |
|---|---|---|---|
| `stg_4ps_household_grants_data` | DM2 grants | household per month with a grant | `listahanan_id`, `year`, `for_month`, `amount`, `educ_amount`, `f1kd_amount`, `received`, `region` |
| `stg_4ps_f1kd_grants_compliant` | DM3 F1KD compliance | person per service per period complied with | `hhid`, `year`, `month_id`, `service_id`, `code` |
| `stg_4ps_household_level` | DM4 SWDI level | household per assessment | `hhid`, `date_recorded`, `lowb` |
| `lib_period` | DM3 period library | compliance period | `period_id`, `name` |

Other columns from the dictionary (payroll type, the other grant amounts, `person_id`,
`services`) are included so the files look like the real feeds, but the model doesn't
need them. DM1 (regional totals) is skipped because it has no household-level data.

### What the warehouse doesn't have yet (also synthetic)

| Table | Why it's needed |
|---|---|
| `household_id_link` | DM2 grants use `listahanan_id`, while DM3 and DM4 use `hhid`. Something must connect the two. It also gives every household a whole-number `entity_id`, which Triage requires. **Ask DSWD for this mapping.** |
| `household_traits` | Sex of household head, household size, IP (Indigenous Peoples) status, urban or rural, and enrollment date. Used for the fairness check. **None of these are in the four datamarts**, so they are invented here. |
| `truth_exits` | The simulator's record of why each household really left. Only for checking how good the inferred dropout label is. Never use it as a feature. |

### What Triage reads (schema `semantic`, built by `sql/02_semantic.sql`)

| Table | What it is |
|---|---|
| `semantic.households` | One row per household with its traits and main region |
| `semantic.grants` | Monthly grants, keyed by `entity_id` |
| `semantic.compliance` | F1KD services complied with, keyed by `entity_id` |
| `semantic.wellbeing` | SWDI level assessments, keyed by `entity_id` |
| `semantic.exits` | Every time a household's grants stopped for 3+ months, labeled `dropout` or `graduated` |

Every event table has a **`knowledge_date`**: the first day the warehouse would
actually have the record. The 4Ps feeds are loaded on the 1st of each month, so a
March grant is known on April 1. Triage only uses records whose knowledge date is
before the prediction date. This prevents the model from "seeing the future".

---

## How "dropout" is defined (and why it's imperfect)

The datamarts have **no enrollment date, exit date or exit reason**. So dropout
has to be inferred:

> A household **exits** when it goes **3 or more months in a row with no grant**.
> If its latest SWDI level before the exit was **Level 3** (self-sufficient), we call
> it a **graduation**. Otherwise it's a **dropout**.

The simulator knows the truth, so we can check how well that rule works. Of the
5,004 exits the rule calls dropouts, about 83% are real dropouts. The rest are
households that left for other reasons, such as no longer having eligible children
(13%) or graduating (3%). About 1 in 6 real dropouts was in Level 3 and gets
mislabeled as a graduation. **Expect the same kind of noise with real data.** Asking
DSWD for an official exit date and reason (for example from the Pantawid
Pamilya Information System) would fix most of it.

A second gap: the **F1KD feed lists only households that complied**. A household
missing from it either didn't comply or isn't eligible (no child under 2 or pregnant
member). We tell these apart with `f1kd_amount` in the grants feed: a household
getting an F1KD grant is eligible, so missing from the compliance feed means it
didn't comply.

---

## How the fake data is made (`generate_data.py`)

The story the simulator tells, month by month from January 2019 to December 2025:

- About 10,000 households are already enrolled in January 2019, and about 100 join
  each month after that. Each is placed in one of 18 regions.
- Each household has a hidden **"frailty"** score. Higher frailty means lower SWDI
  level, worse compliance and a higher chance of dropping out. IP households, urban
  households, larger households and some regions (NCR, BARMM, CALABARZON) carry a
  bit more risk.
- Before dropping out, a household usually goes through a **"disengaging"** phase of a
  few months. During it, it complies with fewer F1KD services, more grants go
  unreceived, education grants shrink and payments get skipped more often. Some
  disengaging households recover. These are the **warning signs** the model can learn.
- SWDI level is assessed about every 2 years and tends to improve with tenure and
  good compliance. Level 3 households with 5+ years in the program graduate.
- About 2.5% of months are randomly skipped (payroll delays) even for healthy
  households, so a single missing month doesn't mean dropout.
- About 15% of dropouts come back after 4 to 12 months.

Change `--households`, `--entrants-per-month` or `--seed` to make bigger or different
datasets. The numbers in the simulator are guesses chosen to look plausible.
They are **not** estimates from real 4Ps data.

---

## The experiment config in plain language (`experiment.yaml`)

Triage works like this: pick a series of past dates ("as-of dates"). On each date,
take the households that were active, describe each one using only what was known
then, and record whether it dropped out in the following 6 months. Train models on
older dates, test them on newer ones, and see which model would have best picked
out the households that went on to drop out.

| Section | What it says |
|---|---|
| **Cohort** (`cohort.sql`) | Who gets scored: households that got a grant in any of the 3 months before the as-of date. About 10,300 households per date. |
| **Label** (`label.sql`) | 1 if the household's grants stop for 3+ months starting within the next 6 months and it isn't a graduation, otherwise 0. About 3% of active households drop out in any 6-month window. |
| **Time** (`temporal_config`) | Data runs January 2019 to December 2025. A new model is trained every 6 months on the previous 2 years (looking at households every 3 months), then tested on the next date. That gives **10 train/test splits**, with test dates from October 2020 to April 2025. Labels stop at October 2025 because a dropout needs 3 more months to be confirmed. |
| **Features** | Built automatically from the semantic tables over several look-back windows (3 months, 6 months, 1 year, 2 years, or all history). **Grants:** months paid, grants not received, average and total amount, education amount, F1KD eligibility. **Tenure:** months since first and latest grant. **F1KD:** number of services complied with, total and per service. **SWDI:** highest, lowest and average level. **Household:** size, urban or rural, region. Sex of head and IP status are left **out** of the features on purpose and only used for the fairness check. |
| **Models** (`grid_config`) | Two simple rules as baselines (rank by most grants not received, or by fewest months paid), two decision trees, two logistic regressions and one random forest. 7 models × 10 splits = 70 trained models. |
| **Scoring** | Precision and recall in the top 5%, 10%, 20% and top 500 households, plus AUC. If a field office can follow up with the top 10% of households, *precision* is the share of those who really would have dropped out, and *recall* is the share of all dropouts they'd reach. |
| **Fairness** (`bias_audit_config`) | For the top 10% list, compares each group's recall with a reference group (male head, non-IP, rural, household size 5-6). A ratio near 1.0 means the model catches dropouts in that group about as well as in the reference group. |

---

## Results from the first run (synthetic data, so only a test of the pipeline)

Averaged over the 10 test dates. About 3% of active households drop out in the
6 months after each date, so picking the top 10% at random would give about
3% precision and 10% recall.

| Model | Precision, top 10% | Recall, top 10% | AUC |
|---|---|---|---|
| Random forest | **0.100** | **0.319** | **0.785** |
| Logistic regression (C=1) | 0.096 | 0.305 | 0.780 |
| Logistic regression (C=0.01) | 0.093 | 0.297 | 0.779 |
| Decision tree (depth 6) | 0.089 | 0.285 | 0.767 |
| Decision tree (depth 3) | 0.083 | 0.265 | 0.763 |
| Baseline: fewest months paid | 0.058 | 0.182 | 0.562 |
| Baseline: most grants not received | 0.044 | 0.138 | 0.533 |

What this means:

- The pipeline works end to end: data loads, features build, 70 models train and
  get scored, and the fairness audit runs.
- The best model flags households that drop out at about **3 times the base rate**
  and catches about **1 in 3 dropouts** in its top 10%. It clearly beats the simple
  rules.
- The model relies most on **SWDI level**. This is partly built into the label: a
  Level 3 household that stops getting grants is counted as a graduation, not a
  dropout. With real data, check whether this is a real signal or a side effect of
  the definition.
- Fairness for the random forest top 10%: recall ratios range from 0.81 (households
  of 3-4) to 1.15 (female-headed). The groups the simulator made riskier
  (IP, urban, large households) are flagged a little more, as expected.

**Don't read these numbers as a forecast of how a real model will do.** They
only show what the simulator was told to do.

---

## Moving to real data

1. Replace `sql/01_raw_tables.sql` and `load_data.py` with views over the real
   `stg_4ps_*` tables. Keep the column names `sql/02_semantic.sql` expects.
2. Get the **hhid ↔ listahanan_id mapping** from DSWD. Without it, grants can't be
   joined to compliance and wellbeing.
3. Ask for **household traits** (sex of head, household size, IP status) and,
   ideally, **official exit dates and reasons**. With those, replace the inferred
   label in `label.sql`.
4. Check the knowledge-date rule (1st of the next month) against how the real feeds
   are loaded, including late corrections.
5. Re-check the time window in `temporal_config` against the years the real data covers.

## Files

| File | What it does |
|---|---|
| `generate_data.py` | Makes the synthetic CSV files |
| `load_data.py` | Loads the CSVs into Postgres and builds the `semantic` tables |
| `sql/01_raw_tables.sql` | Creates the `raw` tables (staging-shaped) |
| `sql/02_semantic.sql` | Builds the `semantic` tables Triage reads, including inferred exits |
| `cohort.sql`, `label.sql` | Who is scored, and what counts as dropout |
| `experiment.yaml` | The Triage experiment |
| `run_experiment.py` | Runs it |
| `results.sql` | Cohort sizes, model comparison and fairness table |
| `database.example.yaml` | Template for database connection settings |
