"""Generate sample 4Ps data shaped like the Pantawid information system (PPIS) tables.

Version 2 of the sample data. Version 1 (../4ps_synthetic) copied the shape of the
four 4Ps datamarts (DM1-DM4). This version copies the shape of the operational
database described in the PPPP data dictionary (DDT v0.4, Nov 2025): the same table
and column names, keys and library codes, but only the columns the model needs.
No names, addresses, phone numbers or account numbers are generated.

Everything here is made up. No real household is represented. The household
behaviour (who disengages, who complies, who graduates) follows the same rules as
version 1, so the two versions can be compared.

Usage:
    python generate_data.py --out data/ [--households 10000] [--seed 4]

Writes one CSV per table (see README.md for what each one holds):
    lib_psgc_region, lib_psgc_province, lib_psgc_city, lib_psgc_barangay
    lib_client_status, lib_client_status_category, lib_period
    tbl_household, tbl_beneficiary, tbl_hh_roster, tbl_person
    tbl_hh_status_history          every change of client status, with its date
    tbl_payroll_history_v3         one row per household per paid month
    tbl_napa_education             education compliance, per child per period
    tbl_napa_health                health and FDS compliance, per member per period
    tbl_cvs_noncompliant           one row per non-compliant member per period
    tbl_force_majeure_household    households excused from conditions (disasters)
    tbl_f1kd_service               First 1000 Days services received
    tbl_swdi_transaction_log_yearly, tbl_swdi_score_yearly   SWDI assessments
    tbl_cms                        case management cases
    tbl_grievance                  grievances (GRS)
    truth_exits                    the simulator's true exit reasons (for checking only)
"""

import argparse
import csv
import os
from datetime import date, timedelta

import numpy as np

START_YEAR, START_MONTH = 2019, 1
N_MONTHS = 84  # Jan 2019 to Dec 2025

# Region -> (PSGC region code, name, share of 4Ps households). Same as version 1.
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
REGION_RISK = {1: 0.35, 20: 0.30, 6: 0.20, 5: 0.10, 12: 0.15, 15: 0.15}
PROVINCES_PER_REGION, CITIES_PER_PROVINCE, BRGYS_PER_CITY = 3, 4, 15

# lib_client_status and lib_client_status_category, copied from the data dictionary.
CLIENT_STATUS = [
    (1, "1 - Active", 1), (2, "2 - Delisted by Region", 4),
    (3, "3 - Graduated Due to Improved Level of Well-Being", 6), (4, "4 - Shady", 4),
    (5, "5 - GRS delisted due to Misbehavior", 4), (6, "6 - Duplicates", 4),
    (7, "7 - Delisted due to non-compliance", 4), (8, "8 - Waived", 4),
    (9, "9 - Not Registered", 2), (10, "10 - GRS delisted due to Disqualification", 4),
    (11, "11 - Moved to Non-PP Area through BUS type 3", 2),
    (12, "12 - Moved out of the Area Without Notice", 2),
    (13, "13 - Validated Not Poor due to Change of Address", 4),
    (14, "14 - No Eligible (0-18 y/o) for CVS Monitoring (Certified by RPMO)", 2),
    (15, "15 - No Eligible member of HH for CVS monitoring", 2),
    (16, "16 - Did not Complete Registration Process", 2),
    (17, "17 - GRS (Not Eligible - Regular Income)", 4),
    (18, "18 - Delisted due to Non-Registration", 4),
    (19, "19 - Grants Temporarily On-Hold", 2), (20, "20 - Failed in ECR-2 (System Generated)", 2),
    (21, "21 - RPMO Approved Household for NPMO Processing", 2),
    (22, "22 - Unlocated Households", 2), (23, "23 - Migrated to PPIS (BAPORS only)", 2),
    (24, "24 - GRS: Suspended grants due to misbehavior of HH", 3),
    (25, "25 - Suspended due to non-compliance", 3),
    (26, "26 - Deferred Exit due to NAC Resolution No. 2 s. 2020", 2),
    (28, "28 - Purple Tagged Households", 1),
    (29, "29 - Delisted due to Aging Inactive Status in the Program", 4),
    (30, "30 - L3 for Validation", 2), (31, "31 - Validated Non-Poor Households", 4),
    (32, "32 - 4Ps HHs with L3 concerns while waiting for the matching result", 2),
    (33, "33 - Non-poor without SWDI assessment", 4),
]
# The category ids above are a guess for the sample data; the dictionary lists the
# categories but not which status belongs to which.
STATUS_CATEGORY = [(1, "Active"), (2, "Inactive"), (3, "Appealable"), (4, "Delisted"),
                   (5, "Pool of Qualified Households"), (6, "Graduated"),
                   (7, "Reactivated"), (8, "Deactivated"), (9, "Reinstatement")]

# How a true dropout shows up in the status history (share, client status).
DROPOUT_STATUS = [(0.35, 7), (0.20, 8), (0.18, 12), (0.10, 22), (0.07, 29), (0.10, 15)]
# ^ 10% of dropouts are recorded as "no eligible member" (15): a recording error the
#   label cannot see. Natural exits are recorded as 15 or 14, a few as 7.

# Compliance codes (assumed; the dictionary does not list lib_compliance_status values)
COMPLIANT, NON_COMPLIANT = 1, 2
TYPE_EDUC, TYPE_HEALTH, TYPE_FDS = 1, 2, 3

F1KD_SERVICES = [(11, "Prenatal check-up"), (12, "Growth and development monitoring"),
                 (13, "Immunization"), (14, "Micronutrient supplementation")]
FIRST_PERIOD_ID = 150


def month_ym(t):
    m = START_MONTH - 1 + t
    return START_YEAR + m // 12, m % 12 + 1


def month_end(y, m):
    return date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)


def period_of(y, m):
    """4Ps compliance periods: P1 Feb-Mar, P2 Apr-May, ..., P6 Dec-Jan (of next year)."""
    if m == 1:
        return y - 1, 6
    return y, m // 2


def period_id(py, p):
    return FIRST_PERIOD_ID + (py - 2019) * 6 + p - 1


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


class Tables:
    """One CSV writer per table."""

    def __init__(self, out):
        self.out, self.files, self.writers = out, {}, {}

    def add(self, name, header):
        f = open(os.path.join(self.out, f"{name}.csv"), "w", newline="")
        self.files[name] = f
        self.writers[name] = csv.writer(f)
        self.writers[name].writerow(header)

    def __getitem__(self, name):
        return self.writers[name]

    def close(self):
        for f in self.files.values():
            f.close()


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
    T = Tables(args.out)

    # ---- Geography library -------------------------------------------------------
    T.add("lib_psgc_region", ["region_id", "name", "psa_code"])
    T.add("lib_psgc_province", ["province_id", "name", "psa_code", "region_id"])
    T.add("lib_psgc_city", ["city_id", "name", "psa_code", "province_id", "4p_area"])
    T.add("lib_psgc_barangay", ["barangay_id", "name", "psa_code", "city_id",
                                "is_gida", "urban_rural"])
    brgys_of_region, brgy_info = {}, {}
    for rid, (code, name, _) in REGIONS.items():
        T["lib_psgc_region"].writerow([rid, name, code])
        brgys_of_region[rid] = []
        for p in range(1, PROVINCES_PER_REGION + 1):
            pid = rid * 100 + p
            pcode = f"{code[:2]}{p:02d}000000"
            T["lib_psgc_province"].writerow([pid, f"Province {rid}-{p}", pcode, rid])
            for c in range(1, CITIES_PER_PROVINCE + 1):
                cid = pid * 100 + c
                ccode = f"{pcode[:4]}{c:02d}0000"
                T["lib_psgc_city"].writerow([cid, f"City/Municipality {rid}-{p}-{c}", ccode, pid, 1])
                city_urban = 0.95 if rid == 1 else (0.6 if c == 1 else 0.2)
                for b in range(1, BRGYS_PER_CITY + 1):
                    bid = cid * 100 + b
                    urban = rng.random() < city_urban
                    gida = (not urban) and rng.random() < 0.25
                    T["lib_psgc_barangay"].writerow([bid, f"Barangay {bid}", f"{ccode[:6]}{b:03d}0",
                                                     cid, int(gida), "urban" if urban else "rural"])
                    brgys_of_region[rid].append(bid)
                    brgy_info[bid] = (rid, pid, cid, urban, gida, f"{ccode[:6]}{b:03d}0")

    T.add("lib_client_status", ["client_status_id", "name", "category_id"])
    for row in CLIENT_STATUS:
        T["lib_client_status"].writerow(row)
    T.add("lib_client_status_category", ["id", "name"])
    for row in STATUS_CATEGORY:
        T["lib_client_status_category"].writerow(row)
    T.add("lib_period", ["period_id", "name", "code", "year", "period", "start_month_date"])
    for py in range(2019, 2026):
        for p in range(1, 7):
            T["lib_period"].writerow([period_id(py, p), f"{py} Period {p}", f"{py} P{p}", py, p,
                                      date(py, 2 * p, 1).isoformat()])

    # ---- Households (same rules as version 1) -------------------------------------
    n0 = args.households
    entry = np.concatenate([np.zeros(n0, int),
                            np.repeat(np.arange(1, N_MONTHS - 6), args.entrants_per_month)])
    n = len(entry)
    region_codes = np.array(list(REGIONS))
    region = rng.choice(region_codes, n, p=[v[2] for v in REGIONS.values()])
    barangay = np.array([rng.choice(brgys_of_region[r]) for r in region])
    urban = np.array([brgy_info[b][3] for b in barangay])
    hh_size = np.clip(rng.poisson(5.3, n), 3, 12)
    head_female = rng.random(n) < 0.27
    ip = rng.random(n) < np.where(np.isin(region, [2, 20, 12, 14, 15, 16]), 0.35, 0.08)
    n_school = np.clip(rng.binomial(hh_size - 2, 0.55), 0, 3)
    child_3_5 = rng.random(n) < 0.3
    prior_years = np.where(entry == 0, rng.integers(0, 10, n), 0)
    frailty = rng.normal(0, 1, n)
    f1kd_start = np.where(rng.random(n) < 0.45, entry + rng.integers(-24, 48, n), 10**6)
    f1kd_end = f1kd_start + rng.integers(24, 31, n)
    lvl_p = sigmoid(-0.4 + 0.9 * frailty)
    lowb = np.where(rng.random(n) < lvl_p, 1, np.where(rng.random(n) < 0.85, 2, 3))
    next_assess = entry + np.where(entry == 0, rng.integers(0, 24, n), 0)

    # ---- IDs ------------------------------------------------------------------------
    household_id = np.arange(100001, 100001 + n)
    used = set()

    def uniq(make):
        while True:
            v = make()
            if v not in used:
                used.add(v)
                return v

    pppp_id, lid = [], []
    for i in range(n):
        bcode = brgy_info[barangay[i]][5][:9]
        pppp_id.append(uniq(lambda: f"{bcode}-{rng.integers(1, 10)}-{rng.integers(0, 10**8):08d}"))
        lid.append(uniq(lambda: f"{bcode}-{rng.integers(0, 10**4):04d}-{rng.integers(0, 10**5):05d}"))

    def entry_date(i):
        if entry[i] == 0:
            return date(2018 - prior_years[i], int(rng.integers(1, 13)), int(rng.integers(1, 28)))
        y, m = month_ym(entry[i])
        return date(y, m, int(rng.integers(1, 28)))

    d_reg = [entry_date(i) for i in range(n)]

    # ---- Household members: roster and person tables ---------------------------------
    T.add("tbl_household", ["household_id", "listahanan_id", "barangay_id", "set_grp_id",
                            "dt_enumerated", "ip_label", "dt_inserted"])
    T.add("tbl_hh_roster", ["hh_roster_id", "household_id", "person_id", "rel_hh_id",
                            "roster_status_id"])
    T.add("tbl_person", ["person_id", "date_of_birth", "sex_id", "civil_status_id",
                         "attending_school", "grade_level_id", "is_pregnant", "ip_group_id",
                         "dt_inserted"])
    next_person, roster_id = 5_000_001, 1
    school_kids, young_kid, grantee = [], [], []
    for i in range(n):
        T["tbl_household"].writerow([household_id[i], lid[i], barangay[i],
                                     int(rng.integers(1, 9)),
                                     (d_reg[i] - timedelta(days=int(rng.integers(60, 400)))).isoformat(),
                                     int(ip[i]), d_reg[i].isoformat()])
        ipg = int(rng.integers(1, 40)) if ip[i] else ""
        members = []  # (rel_hh_id, sex_id, age_in_2019, attending_school, pregnant)
        head_sex = 2 if head_female[i] else 1
        members.append((1, head_sex, int(rng.integers(25, 60)), 0, 0))
        n_kids = hh_size[i] - 1
        if not head_female[i] or rng.random() < 0.3:
            members.append((2, 3 - head_sex, int(rng.integers(22, 58)), 0, 0))
            n_kids -= 1
        ages = []
        for k in range(n_kids):
            if k < n_school[i]:
                ages.append(int(rng.integers(6, 15)))
            elif k == n_school[i] and child_3_5[i]:
                ages.append(int(rng.integers(3, 6)))
            else:
                ages.append(int(rng.integers(0, 17)))
        for k, a in enumerate(ages):
            members.append((3, int(rng.integers(1, 3)), a, int(k < n_school[i]), 0))
        sk, yk = [], None
        for rel, sex, age, school, preg in members:
            pid = next_person
            next_person += 1
            dob = date(2019 - age, int(rng.integers(1, 13)), int(rng.integers(1, 28)))
            T["tbl_person"].writerow([pid, dob.isoformat(), sex, 2 if rel in (1, 2) else 1,
                                      school, max(1, 2019 - dob.year - 5) if school else "",
                                      preg, ipg, d_reg[i].isoformat()])
            T["tbl_hh_roster"].writerow([roster_id, household_id[i], pid, rel, 1])
            roster_id += 1
            if school and len(sk) < 3:
                sk.append(pid)
            if rel == 3 and age <= 5 and yk is None:
                yk = pid
        # The grantee is the mother where there is one, else the head
        mothers = [r for r in members if r[0] in (1, 2) and r[1] == 2]
        grantee.append(next_person - len(members) + (members.index(mothers[0]) if mothers else 0))
        school_kids.append(sk)
        young_kid.append(yk if yk is not None else grantee[-1])

    # ---- Event tables ---------------------------------------------------------------
    T.add("tbl_hh_status_history", ["id", "hh_id", "household_id", "old_cs", "new_cs",
                                    "dt_inserted", "process_in"])
    T.add("tbl_payroll_history_v3", [
        "payroll_row_id", "listahanan_id", "household_id", "period_id", "psgc_region",
        "psgc_province", "psgc_municipality", "psgc_barangay", "for_month", "for_year",
        "health_amount", "educ_amount", "educ_amount_3_5", "f1kd_amount", "rice_amount",
        "payment_status", "payroll_type", "date_claimed", "claim_status",
        "adjustment_amount", "gross_amount", "net_amount", "date_inserted"])
    T.add("tbl_napa_education", ["id", "period_id", "year_id", "month_id", "household_id",
                                 "person_id", "compliance_status_id", "dt_inserted"])
    T.add("tbl_napa_health", ["id", "period_id", "year_id", "month_id", "household_id",
                              "person_id", "compliance_status_id", "dt_inserted"])
    T.add("tbl_cvs_noncompliant", ["id", "person_id", "period_id", "year_id", "month_id",
                                   "compliance_type_id", "dt_inserted"])
    T.add("tbl_force_majeure_household", ["id", "request_id", "household_id", "year",
                                          "period_id", "dt_inserted"])
    T.add("tbl_f1kd_service", ["id", "household_id", "person_id", "service_id", "period_id",
                               "month_id", "year", "dt_inserted"])
    T.add("tbl_swdi_transaction_log_yearly", ["id", "swdi_txn_log_id", "hh_id", "date_encoded",
                                              "year", "psgc_region"])
    T.add("tbl_swdi_score_yearly", ["id", "swdi_txn_log_id", "hh_id", "year", "SWDI_Score",
                                    "LOWB", "EconSuff", "SocAdeq", "Total_Income",
                                    "Family_Size", "Per_Capita_Income", "total_children", "IP"])
    T.add("tbl_cms", ["id", "cms_txn_log_id", "hh_id", "hh_status", "lowb", "date_reported",
                      "case_type", "date_home_visit", "status", "priority", "date_encoded"])
    T.add("tbl_grievance", ["grievance_id", "household_id", "barangay_id", "category_id",
                            "dt_intake", "status", "date_resolved"])
    T.add("truth_exits", ["household_id", "exit_year", "exit_month", "reason", "recorded_status"])
    ids = {k: 1 for k in ("status", "payroll", "napa_e", "napa_h", "nc", "fm", "f1kd",
                          "swdi", "cms", "grs")}

    def nid(k):
        ids[k] += 1
        return ids[k] - 1

    # Pending status writes: (dt_inserted, household index, new_cs). Written in date order
    # per household so that old_cs is right.
    cur_cs = np.full(n, 9)  # 9 = Not Registered, before entry
    pending = []  # (month index when recorded, day, i, new_cs, process_in)

    def queue_status(t_rec, i, cs, process="BUS"):
        pending.append((t_rec, int(rng.integers(1, 28)), i, cs, process))

    def flush_status(t):
        """Write status changes recorded in month t."""
        keep = []
        due = []
        for p in pending:
            (due if p[0] <= t else keep).append(p)
        pending[:] = keep
        for t_rec, day, i, cs, process in sorted(due):
            if cs == cur_cs[i]:
                continue
            y, m = month_ym(t_rec)
            T["tbl_hh_status_history"].writerow([nid("status"), pppp_id[i], household_id[i],
                                                 cur_cs[i], cs, f"{date(y, m, day)} 09:00:00",
                                                 process])
            cur_cs[i] = cs

    # Everyone enrolled before 2019 gets their registration record
    for i in np.flatnonzero(entry == 0):
        T["tbl_hh_status_history"].writerow([nid("status"), pppp_id[i], household_id[i], 9, 1,
                                             f"{d_reg[i]} 09:00:00", "REG"])
        cur_cs[i] = 1

    ACTIVE, DISENGAGING, OUT, PENDING = 0, 1, 2, 3
    state = np.where(entry == 0, ACTIVE, PENDING)
    out_until = np.full(n, -1)
    exited_for_good = np.zeros(n, bool)
    hold_until = np.full(n, -1)  # status 19 (grants on hold) until this month
    region_risk = np.array([REGION_RISK.get(r, 0.0) for r in region])
    base_logit = (-5.7 + 0.55 * frailty + 0.35 * ip + 0.25 * urban
                  + 0.08 * (hh_size - 5) + region_risk)
    recent_noncomp = np.zeros(n)
    nc_kids = np.zeros(n, int)  # school children non-compliant last period (cuts educ grant)
    l3_flagged = np.zeros(n, bool)
    drop_lag = np.zeros(n, int)
    fm_brgys = set()

    for t in range(N_MONTHS):
        y, m = month_ym(t)
        joining = (state == PENDING) & (entry == t)
        state[joining] = ACTIVE
        for i in np.flatnonzero(joining):
            T["tbl_hh_status_history"].writerow([nid("status"), pppp_id[i], household_id[i], 9, 1,
                                                 f"{d_reg[i]} 09:00:00", "REG"])
            cur_cs[i] = 1
        back = (state == OUT) & (out_until == t) & ~exited_for_good
        state[back] = ACTIVE
        for i in np.flatnonzero(back):
            queue_status(t, i, 1, "REACTIVATION")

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
            for i in np.flatnonzero(assess):
                band = {1: (1.0, 1.83), 2: (1.84, 2.83), 3: (2.84, 3.0)}[lowb[i]]
                score = rng.uniform(*band)
                pci = max(2000, rng.normal(9000 + 9000 * (lowb[i] - 1), 3000))
                txn = nid("swdi")
                d = month_end(y, m) - timedelta(days=int(rng.integers(0, 20)))
                T["tbl_swdi_transaction_log_yearly"].writerow([txn, f"SWDI-{txn:08d}", pppp_id[i],
                                                               f"{d} 10:00:00", y, REGIONS[region[i]][0]])
                T["tbl_swdi_score_yearly"].writerow([
                    txn, f"SWDI-{txn:08d}", pppp_id[i], y, f"{score:.3f}", f"Level {lowb[i]}",
                    f"{min(3, max(1, score + rng.normal(0, 0.3))):.3f}",
                    f"{min(3, max(1, score + rng.normal(0, 0.3))):.3f}",
                    f"{pci * hh_size[i]:.0f}", hh_size[i], f"{pci:.0f}",
                    hh_size[i] - 1 - (not head_female[i]), "IP" if ip[i] else ""])
                if lowb[i] == 3 and not l3_flagged[i] and rng.random() < 0.5:
                    l3_flagged[i] = True
                    queue_status(t + 1, i, 30, "SWDI")

        # Exits
        grad = in_prog & (lowb == 3) & (tenure_years >= 5) & (rng.random(n) < 0.015)
        natural = in_prog & ~grad & (rng.random(n) < 0.0012)
        drop = (state == DISENGAGING) & ~grad & ~natural & (rng.random(n) < 0.28)
        # Administrative removals (duplicates, failed validation): rare, not a dropout
        admin = in_prog & ~grad & ~natural & ~drop & (rng.random(n) < 0.0003)
        recover = (state == DISENGAGING) & ~grad & ~natural & ~drop & ~admin & (rng.random(n) < 0.07)
        state[recover] = ACTIVE
        logit = base_logit + 0.5 * (lowb == 1) - 0.4 * (lowb == 3) + 1.2 * recent_noncomp \
            - 0.04 * np.minimum(tenure_years, 10)
        start_dis = (state == ACTIVE) & ~grad & ~natural & ~admin & (rng.random(n) < sigmoid(logit) * 1.6)
        state[start_dis] = DISENGAGING

        for i in np.flatnonzero(grad):
            lag = int(rng.integers(0, 3))
            queue_status(t + lag, i, 3, "GRADUATION")
            T["truth_exits"].writerow([household_id[i], y, m, "graduated", 3])
        for i in np.flatnonzero(natural):
            cs = rng.choice([15, 14, 7], p=[0.75, 0.17, 0.08])
            queue_status(t + int(rng.integers(0, 3)), i, cs)
            T["truth_exits"].writerow([household_id[i], y, m, "natural_exit", cs])
        for i in np.flatnonzero(drop):
            u, acc = rng.random(), 0
            for share, cs in DROPOUT_STATUS:
                acc += share
                if u < acc:
                    break
            # Status updates lag the real exit; aging-inactive delisting lags the most
            lag = int(rng.integers(6, 13)) if cs == 29 else int(rng.choice([0, 1, 2, 3, 4, 6],
                                                                         p=[.25, .3, .2, .12, .08, .05]))
            # Delisting for non-compliance usually follows a suspension
            if cs == 7 and rng.random() < 0.6:
                queue_status(t, i, 25, "CVS")
                lag = max(lag, 1)
            queue_status(t + lag, i, cs)
            drop_lag[i] = lag
            T["truth_exits"].writerow([household_id[i], y, m, "dropout", cs])
        for i in np.flatnonzero(admin):
            cs = rng.choice([6, 13, 31])
            queue_status(t + int(rng.integers(0, 2)), i, cs)
            T["truth_exits"].writerow([household_id[i], y, m, "administrative", cs])

        leaving = grad | natural | drop | admin
        state[leaving] = OUT
        exited_for_good |= grad | natural | admin
        returns = drop & (rng.random(n) < 0.15)
        out_until[drop] = -1
        # A household that comes back does so after its exit has been recorded
        out_until[returns] = t + np.maximum(rng.integers(4, 13, returns.sum()),
                                            drop_lag[returns] + 2)

        in_prog = (state == ACTIVE) | (state == DISENGAGING)
        dis = state == DISENGAGING

        # Grants put on hold (status 19) now and then, more often when disengaging
        hold = in_prog & (hold_until < t) & (rng.random(n) < np.where(dis, 0.06, 0.002))
        hold_until[hold] = t + rng.integers(1, 4, hold.sum())
        for i in np.flatnonzero(hold):
            queue_status(t, i, 19, "BUS")
        release = in_prog & (hold_until == t)
        for i in np.flatnonzero(release):
            queue_status(t, i, 1, "BUS")
        on_hold = in_prog & (hold_until >= t)

        # Compliance, once per period (first month of the period), recorded after it ends
        f1kd_elig = in_prog & (f1kd_start <= t) & (t < f1kd_end)
        if m % 2 == 0:
            py, pnum = period_of(y, m)
            pid = period_id(py, pnum)
            rec = date(y + (m == 12), (m + 1) % 12 + 1, int(rng.integers(5, 25)))
            rec_s = f"{rec} 08:00:00"
            # A few barangays hit by a disaster are excused this period
            fm_brgys = set(rng.choice(list(brgy_info), size=len(brgy_info) // 50, replace=False))
            comp_p = sigmoid(1.9 - 0.5 * frailty - 1.8 * dis)
            missed, monitored = np.zeros(n), np.zeros(n)
            nc_kids[:] = 0
            for i in np.flatnonzero(in_prog):
                if barangay[i] in fm_brgys:
                    T["tbl_force_majeure_household"].writerow([nid("fm"), 1000 + pid, household_id[i],
                                                               py, pid, rec_s])
                    continue
                # Education: each school child
                for c in school_kids[i]:
                    ok = rng.random() < min(0.99, comp_p[i] + 0.05)
                    T["tbl_napa_education"].writerow([nid("napa_e"), pid, py, m, household_id[i], c,
                                                      COMPLIANT if ok else NON_COMPLIANT, rec_s])
                    monitored[i] += 1
                    if not ok:
                        missed[i] += 1
                        nc_kids[i] += 1
                        T["tbl_cvs_noncompliant"].writerow([nid("nc"), c, pid, py, m, TYPE_EDUC, rec_s])
                # Health: family development session (grantee) and child check-ups
                checks = [(grantee[i], TYPE_FDS)]
                if f1kd_elig[i] or child_3_5[i]:
                    checks.append((young_kid[i], TYPE_HEALTH))
                for person, ctype in checks:
                    ok = rng.random() < comp_p[i]
                    T["tbl_napa_health"].writerow([nid("napa_h"), pid, py, m, household_id[i], person,
                                                   COMPLIANT if ok else NON_COMPLIANT, rec_s])
                    monitored[i] += 1
                    if not ok:
                        missed[i] += 1
                        T["tbl_cvs_noncompliant"].writerow([nid("nc"), person, pid, py, m, ctype, rec_s])
                # F1KD services received
                if f1kd_elig[i]:
                    for sid, _ in F1KD_SERVICES:
                        if rng.random() < comp_p[i]:
                            T["tbl_f1kd_service"].writerow([nid("f1kd"), household_id[i], young_kid[i],
                                                            sid, pid, m, py, rec_s])
                        else:
                            missed[i] += 1
                        monitored[i] += 1
            recent_noncomp = np.where(monitored > 0, missed / np.maximum(monitored, 1),
                                      recent_noncomp * 0.5)

        # Case management: workers open cases for households that are struggling
        cms_p = np.where(dis, 0.05, 0.002) + 0.01 * (recent_noncomp > 0.5)
        for i in np.flatnonzero(in_prog & (rng.random(n) < cms_p)):
            cid = nid("cms")
            rep = date(y, m, int(rng.integers(1, 28)))
            visit = rep + timedelta(days=int(rng.integers(3, 45))) if rng.random() < 0.8 else ""
            T["tbl_cms"].writerow([cid, f"CMS-{cid:08d}", pppp_id[i], cur_cs[i], lowb[i],
                                   rep.isoformat(), int(rng.integers(1, 6)),
                                   visit.isoformat() if visit else "",
                                   int(rng.choice([1, 2], p=[0.4, 0.6])), int(rng.integers(1, 4)),
                                   f"{rep + timedelta(days=int(rng.integers(0, 10)))} 10:00:00"])

        # Monthly payroll
        skip_p = np.where(dis, 0.30, 0.025)
        paid = in_prog & (rng.random(n) >= skip_p)
        claim_p = np.where(dis, 0.70, 0.96)
        school_month = m not in (4, 5)
        py, pnum = period_of(y, m)
        pid = period_id(py, pnum) if py >= 2019 else FIRST_PERIOD_ID
        me = month_end(y, m)
        for i in np.flatnonzero(paid):
            full_educ = 300 * len(school_kids[i]) if school_month else 0
            deduct = 300 * min(nc_kids[i], len(school_kids[i])) if school_month else 0
            educ35 = 300 if (child_3_5[i] and school_month) else 0
            f1 = 350 if f1kd_elig[i] else 0
            health, rice = 750, 600
            gross = full_educ + educ35 + health + rice + f1
            net = gross - deduct
            b = brgy_info[barangay[i]]
            if on_hold[i]:
                status, claim, dclaim = 9, 0, ""
            elif rng.random() < claim_p[i]:
                lagd = rng.integers(20, 90) if dis[i] else rng.integers(3, 35)
                status, claim, dclaim = 10, 1, (me + timedelta(days=int(lagd))).isoformat()
            else:
                status, claim, dclaim = 4, 0, ""
            T["tbl_payroll_history_v3"].writerow([
                nid("payroll"), lid[i], household_id[i], pid, REGIONS[region[i]][0], b[1], b[2],
                barangay[i], m, y, health, full_educ - deduct, educ35, f"{f1:.2f}", rice, status, 1,
                dclaim, claim, f"{-deduct:.2f}", f"{gross:.2f}", f"{net:.2f}",
                (me + timedelta(days=1)).isoformat()])

        # Grievances, more likely when grants are cut or unclaimed
        grs_p = 0.001 + 0.006 * (nc_kids > 0) + 0.01 * on_hold
        for i in np.flatnonzero(in_prog & (rng.random(n) < grs_p)):
            dt = date(y, m, int(rng.integers(1, 28)))
            res = dt + timedelta(days=int(rng.integers(5, 120))) if rng.random() < 0.8 else ""
            hid = pppp_id[i] if rng.random() > 0.03 else ""  # the form does not always carry an ID
            T["tbl_grievance"].writerow([nid("grs"), hid, barangay[i], int(rng.integers(1, 60)),
                                         dt.isoformat(), 3 if res else 1, res.isoformat() if res else ""])

        flush_status(t)

    # Status changes that would be recorded after Dec 2025 are not in the data yet

    T.add("tbl_beneficiary", ["beneficiary_id", "household_id", "pppp_id", "client_status_id",
                              "registered", "d_reg"])
    for i in range(n):
        if entry[i] < N_MONTHS - 6:
            T["tbl_beneficiary"].writerow([i + 1, household_id[i], pppp_id[i], cur_cs[i], 1,
                                           d_reg[i].isoformat()])
    T.close()
    print(f"households: {n}")


if __name__ == "__main__":
    main()
