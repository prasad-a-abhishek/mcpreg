"""Entry point so ``python3 -m mcpreg`` works as well as the console script."""

import sys

from mcpreg.cli import main

if __name__ == "__main__":
    sys.exit(main())
