"""Run the 4Ps synthetic Triage experiment.

Usage:
    python run_experiment.py [--db database.yaml] [--config experiment.yaml] [--validate-only]
"""

import argparse
import logging
import os

import yaml
from sqlalchemy.engine.url import URL

from triage import create_engine
from triage.experiments import MultiCoreExperiment

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "database.yaml"))
    ap.add_argument("--config", default=os.path.join(HERE, "experiment.yaml"))
    ap.add_argument("--project-path", default=os.path.join(HERE, "triage_output"))
    ap.add_argument("--processes", type=int, default=2)
    ap.add_argument("--validate-only", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)

    with open(args.db) as f:
        db = yaml.safe_load(f)
    engine = create_engine(URL.create(
        "postgresql", host=db["host"], username=db["user"], database=db["db"],
        password=db["pass"], port=db["port"]))
    with open(args.config) as f:
        config = yaml.safe_load(f)

    # The cohort and label SQL live next to this script
    os.chdir(HERE)
    experiment = MultiCoreExperiment(
        config=config,
        db_engine=engine,
        project_path=args.project_path,
        n_processes=args.processes,
        n_db_processes=args.processes,
        replace=True,
    )
    experiment.validate()
    if not args.validate_only:
        experiment.run()


if __name__ == "__main__":
    main()
