"""jarvis CLI with the arda extensions registered. Started by jarvis.ps1."""

import fallback  # noqa: F401  (registers the "arda" engine)
from openjarvis.cli import main

if __name__ == "__main__":
    main()
