"""Record a finished training run in the platform, with the migration-owner connection.

python -m scripts.record_training_run --database-url-file <private file> --tenant ID --user ID \\
    --run run.json --evaluation evaluation.json
"""

import argparse
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from ml.training.summary import summarize
from services.api.training.service import record_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url-file", type=Path, required=True)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--evaluation", type=Path, required=True)
    args = parser.parse_args()
    summary = summarize(args.run, args.evaluation)
    engine = create_engine(args.database_url_file.read_text().strip(), hide_parameters=True)
    with Session(engine) as session, session.begin():
        print(record_run(session, args.tenant, args.user, summary))


if __name__ == "__main__":
    main()
