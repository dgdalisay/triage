"""Generate a synthetic 4Ps dataset shaped like the DSWD 4Ps staging (silver) tables.

Everything here is made up. No real household is represented. The goal is a dataset
with the same columns as the real feeds and plausible patterns (monthly grants, F1KD
compliance, SWDI wellbeing levels, dropouts that are preceded by warning signs) so a
Triage experiment can be built and tested before real data arrives.

Usage:
    python generate_data.py --out data/ [--households 10000] [--seed 4]

Writes these CSV files (one per table, see README.md):
    stg_4ps_household_grants_data.csv   DM2, one row per household per month with a grant
    stg_4ps_f1kd_grants_compliant.csv    DM3, one row per person-service per period complied
    stg_4ps_household_level.csv          DM4, one row per household per SWDI assessment
    lib_period.csv                       DM3 period library (period_id <-> months)
    household_id_link.csv                synthetic link between hhid and listahanan_id
    household_traits.csv                 synthetic household traits for fairness checks
    truth_exits.csv                      the simulator's true exit reasons (for checking only)
"""

import argparse
import csv
import os
from datetime import date

import numpy as np

START_YEAR, START_MONTH = 2019, 1
N_MONTHS = 84  # Jan 2019 to Dec 2025

# Region parameter code -> (PSGC region code, name, share of 4Ps households).
# Shares are rough and only meant to look plausible.
REGIONS = {
    1: ("1300000000", "National Capital Region (NCR)", 0.05),
    2: ("1400000000", "Cordillera Administrative Region (CAR)", 0.02),
    3: ("0100000000", "Region I (Ilocos Region)", 0.04),
    4: ("0200000000", "Region II (Cagayan Valley)", 0.03),
    5: ("0300000000", "Region III (Central Luzon)", 0.06),
    6: ("0400000000", "Region IV-A (CALABARZON)", 0.07),
    7: ("1700000000", "MIMAROPA Region", 0.04),
    8: ("0500000000", "Region V (Bicol Region)", 0.09),
    9: ("0600000000", "Region VI (Western Visayas)", 0.07),
    10: ("0700000000", "Region VII (Central Visayas)", 0.07),
    11: ("0800000000", "Region VIII (Eastern Visayas)", 0.07),
    12: ("0900000000", "Region IX (Zamboanga Peninsula)", 0.06),
    13: ("1000000000", "Region X (Northern Mindanao)", 0.06),
    14: ("1100000000", "Region XI (Davao Region)", 0.05),
    15: ("1200000000", "Region XII (SOCCSKSARGEN)", 0.06),
    16: ("1600000000", "Region XIII (Caraga)", 0.04),
    20: ("1900000000", "Bangsamoro Autonomous Region in Muslim Mindanao (BARMM)", 0.10),
    21: ("1800000000", "Negros Island Region (NIR)", 0.02),
}
# Extra monthly dropout risk by region (log-odds), so region matters a little.
REGION_RISK = {1: 0.35, 20: 0.30, 6: 0.20, 5: 0.10, 12: 0.15, 15: 0.15}

# Illustrative F1KD services. The real service list comes from dim_4ps_f1kd_attributes.
F1KD_SERVICES = [
    ("11", "1a", "Prenatal check-up"),
    ("12", "2a", "Growth and development monitoring"),
    ("13", "2b", "Immunization"),
    ("14", "2c", "Micronutrient supplementation"),
]

FIRST_PERIOD_ID = 150  # "2019 Period 1" gets this id; ids go up by one per period


def month_ym(t):
    """Month index t (0 = Jan 2019) -> (year, month)."""
    m = START_MONTH - 1 + t
    return START_YEAR + m // 12, m % 12 + 1


def month_end(y, m):
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return date.fromordinal(nxt.toordinal() - 1)


def period_of(y, m):
    """4Ps compliance periods: P1 Feb-Mar, P2 Apr-May, ..., P6 Dec-Jan (of next year)."""
    if m == 1:
        return y - 1, 6
    return y, m // 2


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--households", type=int, default=10000,
                    help="households already enrolled in Jan 2019 (new ones join monthly)")
    ap.add_argument("--entrants-per-month", type=int, default=100)
    ap.add_argument("--seed", type=int, default=4)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)
    os.makedirs(args.out, exist_ok=True)

    # ---- Households and their (synthetic) traits -------------------------------
    n0 = args.households
    entry = np.concatenate([np.zeros(n0, int),
                            np.repeat(np.arange(1, N_MONTHS - 6), args.entrants_per_month)])
    n = len(entry)
    region_codes = np.array(list(REGIONS))
    region = rng.choice(region_codes, n, p=[v[2] for v in REGIONS.values()])
    hh_size = np.clip(rng.poisson(5.3, n), 3, 12)
    sex_head = np.where(rng.random(n) < 0.27, "F", "M")
    ip = rng.random(n) < np.where(np.isin(region, [2, 20, 12, 14, 15, 16]), 0.35, 0.08)
    urban = rng.random(n) < np.where(region == 1, 0.95, 0.30)
    n_school = np.clip(rng.binomial(hh_size - 2, 0.55), 0, 3)  # education grant caps at 3
    child_3_5 = rng.random(n) < 0.3
    # Years in the program before 2019 (unknown to the data, but it drives graduation).
    prior_years = np.where(entry == 0, rng.integers(0, 10, n), 0)
    frailty = rng.normal(0, 1, n)  # hidden: makes some households more likely to drop

    # F1KD eligibility (a child 0-2 or a pregnant member) is a window of ~24-30 months.
    f1kd_start = np.where(rng.random(n) < 0.45, entry + rng.integers(-24, 48, n), 10**6)
    f1kd_end = f1kd_start + rng.integers(24, 31, n)

    # Wellbeing level at entry. Higher frailty -> more likely Level 1.
    lvl_p = sigmoid(-0.4 + 0.9 * frailty)
    lowb = np.where(rng.random(n) < lvl_p, 1, np.where(rng.random(n) < 0.85, 2, 3))
    next_assess = entry + np.where(entry == 0, rng.integers(0, 24, n), 0)

    # ---- IDs ---------------------------------------------------------------------
    used = set()

    def uniq(make):
        while True:
            v = make()
            if v not in used:
                used.add(v)
                return v

    hhid, lid = [], []
    for i in range(n):
        psgc2 = REGIONS[region[i]][0][:2]
        brgy = f"{psgc2}{rng.integers(0, 10**7):07d}"
        hhid.append(uniq(lambda: f"{brgy}-{rng.integers(1, 10)}-{rng.integers(0, 10**8):08d}"))
        lid.append(uniq(lambda: f"{brgy}-{rng.integers(0, 10**4):04d}-{rng.integers(0, 10**5):05d}"))
    # Children for F1KD person_id
    person_id = rng.choice(np.arange(10**8, 10**9), n, replace=False)

    # ---- Monthly simulation -------------------------------------------------------
    ACTIVE, DISENGAGING, OUT, PENDING = 0, 1, 2, 3
    state = np.where(entry == 0, ACTIVE, PENDING)
    out_until = np.full(n, -1)  # for households that may re-enter
    exited_for_good = np.zeros(n, bool)

    g_f = open(os.path.join(args.out, "stg_4ps_household_grants_data.csv"), "w", newline="")
    c_f = open(os.path.join(args.out, "stg_4ps_f1kd_grants_compliant.csv"), "w", newline="")
    w_f = open(os.path.join(args.out, "stg_4ps_household_level.csv"), "w", newline="")
    t_f = open(os.path.join(args.out, "truth_exits.csv"), "w", newline="")
    g_w, c_w, w_w, t_w = (csv.writer(f) for f in (g_f, c_f, w_f, t_f))
    g_w.writerow(["region", "listahanan_id", "payroll_type_desc", "year", "for_month",
                  "educ_amount", "educ_amount_3_5", "health_amount", "rice_amount",
                  "f1kd_amount", "amount", "received"])
    c_w.writerow(["region", "hhid", "period_id", "year", "month_id", "person_id",
                  "service_id", "code", "services"])
    w_w.writerow(["date_recorded", "region", "lowb", "hhid"])
    t_w.writerow(["hhid", "exit_year", "exit_month", "reason"])

    region_risk = np.array([REGION_RISK.get(r, 0.0) for r in region])
    base_logit = (-5.7 + 0.55 * frailty + 0.35 * ip + 0.25 * urban
                  + 0.08 * (hh_size - 5) + region_risk)
    recent_noncomp = np.zeros(n)  # share of F1KD services missed last period

    for t in range(N_MONTHS):
        y, m = month_ym(t)
        # New entrants start this month
        joining = (state == PENDING) & (entry == t)
        state[joining] = ACTIVE
        # Some dropouts come back after a break
        back = (state == OUT) & (out_until == t) & ~exited_for_good
        state[back] = ACTIVE

        in_prog = (state == ACTIVE) | (state == DISENGAGING)
        tenure_years = prior_years + np.maximum(t - entry, 0) / 12

        # SWDI assessments (about every 2 years)
        assess = in_prog & (next_assess == t)
        if assess.any():
            up_p = sigmoid(-0.9 - 0.8 * frailty + 0.15 * tenure_years - 1.5 * recent_noncomp)
            down_p = 0.06 + 0.10 * (state == DISENGAGING)
            r = rng.random(n)
            move_up = assess & (r < up_p) & (lowb < 3)
            move_down = assess & ~move_up & (r > 1 - down_p) & (lowb > 1)
            lowb = lowb + move_up - move_down
            next_assess[assess] = t + rng.integers(20, 29, assess.sum())
            d = month_end(y, m).isoformat()
            for i in np.flatnonzero(assess):
                w_w.writerow([d, region[i], lowb[i], hhid[i]])

        # Exits
        # 1) Graduation: Level 3 households with long tenure leave the program.
        grad = in_prog & (lowb == 3) & (tenure_years >= 5) & (rng.random(n) < 0.015)
        # 2) Natural exit: no more eligible children (not a dropout, but the data
        #    can't tell, so it will look like one).
        natural = in_prog & ~grad & (rng.random(n) < 0.0012)
        # 3) Dropout: disengaging households eventually stop.
        drop = (state == DISENGAGING) & ~grad & ~natural & (rng.random(n) < 0.28)
        # Some disengaging households recover
        recover = (state == DISENGAGING) & ~grad & ~natural & ~drop & (rng.random(n) < 0.07)
        state[recover] = ACTIVE
        # Active households start disengaging at a rate driven by risk factors
        logit = base_logit + 0.5 * (lowb == 1) - 0.4 * (lowb == 3) + 1.2 * recent_noncomp \
            - 0.04 * np.minimum(tenure_years, 10)
        start_dis = (state == ACTIVE) & ~grad & ~natural & (rng.random(n) < sigmoid(logit) * 1.6)
        state[start_dis] = DISENGAGING

        for mask, reason in ((grad, "graduated"), (natural, "natural_exit"), (drop, "dropout")):
            for i in np.flatnonzero(mask):
                t_w.writerow([hhid[i], y, m, reason])
        leaving = grad | natural | drop
        state[leaving] = OUT
        exited_for_good |= grad | natural
        returns = drop & (rng.random(n) < 0.15)
        out_until[drop] = -1
        out_until[returns] = t + rng.integers(4, 13, returns.sum())

        in_prog = (state == ACTIVE) | (state == DISENGAGING)
        dis = state == DISENGAGING

        # F1KD compliance, reported once per period (the first month of the period)
        f1kd_elig = in_prog & (f1kd_start <= t) & (t < f1kd_end)
        if m % 2 == 0:  # Feb, Apr, Jun, Aug, Oct, Dec start a period
            py, pnum = period_of(y, m)
            pid = FIRST_PERIOD_ID + (py - 2019) * 6 + pnum - 1
            comp_p = sigmoid(1.9 - 0.5 * frailty - 1.8 * dis)
            missed = np.zeros(n)
            elig_idx = np.flatnonzero(f1kd_elig)
            for sid, code, desc in F1KD_SERVICES:
                ok = rng.random(len(elig_idx)) < comp_p[elig_idx]
                missed[elig_idx] += ~ok
                for i in elig_idx[ok]:
                    c_w.writerow([REGIONS[region[i]][0], hhid[i], pid, py, m,
                                  person_id[i], sid, code, desc])
            recent_noncomp = np.where(f1kd_elig, missed / len(F1KD_SERVICES), recent_noncomp * 0.5)

        # Monthly grants. Payroll delays skip a month now and then, more when disengaging.
        skip_p = np.where(dis, 0.30, 0.025)
        paid = in_prog & (rng.random(n) >= skip_p)
        received_p = np.where(dis, 0.70, 0.96)
        school_month = m not in (4, 5)
        for i in np.flatnonzero(paid):
            educ = 300 * n_school[i] if school_month else 0
            educ35 = 300 if (child_3_5[i] and school_month) else 0
            f1 = 350 if f1kd_elig[i] else 0
            health, rice = 750, 600
            if dis[i] and rng.random() < 0.5:  # partial compliance cuts education grants
                educ = educ // 2
            amt = educ + educ35 + health + rice + f1
            g_w.writerow([REGIONS[region[i]][0], lid[i], "1 - CVS Regular", y, m,
                          f"{educ:.2f}", f"{educ35:.2f}", f"{health:.2f}", f"{rice:.2f}",
                          f"{f1:.2f}", f"{amt:.2f}",
                          "Yes" if rng.random() < received_p[i] else "No"])

    for f in (g_f, c_f, w_f, t_f):
        f.close()

    with open(os.path.join(args.out, "household_id_link.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["entity_id", "hhid", "listahanan_id"])
        for i in range(n):
            w.writerow([i + 1, hhid[i], lid[i]])

    with open(os.path.join(args.out, "household_traits.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["hhid", "enrollment_date", "sex_of_head", "household_size",
                    "ip_status", "urban_rural"])
        for i in range(n):
            if entry[i] == 0:
                ey = 2018 - prior_years[i]
                ed = date(ey, int(rng.integers(1, 13)), 1)
            else:
                ed = date(*month_ym(entry[i]), 1)
            w.writerow([hhid[i], ed.isoformat(), sex_head[i], hh_size[i],
                        "IP" if ip[i] else "non-IP", "urban" if urban[i] else "rural"])

    with open(os.path.join(args.out, "lib_period.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["period_id", "name", "year", "period", "start_month_date"])
        for py in range(2019, 2026):
            for p in range(1, 7):
                pid = FIRST_PERIOD_ID + (py - 2019) * 6 + p - 1
                w.writerow([pid, f"{py} Period {p}", py, p, date(py, 2 * p, 1).isoformat()])

    print(f"households: {n}")


if __name__ == "__main__":
    main()
