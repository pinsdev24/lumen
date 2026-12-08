"""Write the GraphQL SDL to a file: python -m app.api.graphql.export ../schema.graphql

The frontend generates its TypeScript types from this file, and a test fails when it
drifts from the code, so the contract between the two halves is always explicit."""

import sys
from pathlib import Path

from app.api.graphql.schema import schema


def main() -> None:
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "../schema.graphql")
    target.write_text(schema.as_str() + "\n")
    print(f"wrote {target}")


if __name__ == "__main__":
    main()
