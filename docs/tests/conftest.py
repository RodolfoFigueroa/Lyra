from pathlib import Path
from sys import path

pytest_plugins = ("tests.pytest_fixtures",)

root = Path(__file__).resolve().parents[2]
path[:0] = [str(root)] + [
    str(root / "examples" / project) for project in ("city-plugin", "lyra-plugin")
]
