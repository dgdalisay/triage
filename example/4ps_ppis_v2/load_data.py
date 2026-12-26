"""Load the sample PPIS-shaped CSV files into Postgres and build the semantic tables.

Usage:
    python load_data.py --data data/ --db database.yaml
"""

import argparse
import os

import psycopg2
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
TABLES = [
    "lib_psgc_region", "lib_psgc_province", "lib_psgc_city", "lib_psgc_barangay",
    "lib_client_status", "lib_client_status_category", "lib_period",
    "tbl_household", "tbl_beneficiary", "tbl_hh_roster", "tbl_person", "tbl_hh_status_history",
    "tbl_payroll_history_v3", "tbl_napa_education", "tbl_napa_health", "tbl_cvs_noncompliant",
    "tbl_force_majeure_household", "tbl_f1kd_service",
    "tbl_swdi_transaction_log_yearly", "tbl_swdi_score_yearly", "tbl_cms", "tbl_grievance",
    "truth_exits",
]
SEMANTIC = ["households", "members", "status_events", "status_spells", "payroll", "claims",
            "compliance", "noncompliance", "force_majeure", "f1kd", "swdi", "cms_cases",
            "grievances", "truth_exits"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    ap.add_argument("--db", default=os.path.join(HERE, "database.yaml"))
    ap.add_argument("--status-groups", default=os.path.join(HERE, "status_groups.csv"))
    args = ap.parse_args()

    with open(args.db) as f:
        db = yaml.safe_load(f)
    conn = psycopg2.connect(host=db["host"], port=db["port"], dbname=db["db"],
                            user=db["user"], password=db["pass"])
    with conn, conn.cursor() as cur:
        with open(os.path.join(HERE, "sql", "01_raw_tables.sql")) as f:
            cur.execute(f.read())
        for table in TABLES:
            with open(os.path.join(args.data, f"{table}.csv")) as f:
                cur.copy_expert(f"copy raw.{table} from stdin csv header", f)
            cur.execute(f"select count(*) from raw.{table}")
            print(f"raw.{table}: {cur.fetchone()[0]:,} rows")
        with open(args.status_groups) as f:
            cur.copy_expert("copy raw.status_groups from stdin csv header", f)
        with open(os.path.join(HERE, "sql", "02_semantic.sql")) as f:
            cur.execute(f.read())
        for table in SEMANTIC:
            cur.execute(f"select count(*) from semantic.{table}")
            print(f"semantic.{table}: {cur.fetchone()[0]:,} rows")
    conn.close()


if __name__ == "__main__":
    main()
