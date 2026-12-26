"""PyInstaller entry point: package ko module ki tarah chalao.

cli.py ko seedha script banane par uske relative imports (``from . import``)
toot jate hain ("attempted relative import with no known parent package"),
isliye freeze isi launcher se hota hai jo absolute import karta hai.
"""

import sys

from victus.cli import main

if __name__ == "__main__":
    sys.exit(main())
