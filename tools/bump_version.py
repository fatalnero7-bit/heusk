"""CI only: 0.3.0 -> 0.3.1 in heusk/version.py (used after a vocabulary rebuild)."""
import re

p = "heusk/version.py"
v = re.search(r'"(\d+)\.(\d+)\.(\d+)"', open(p).read()).groups()
new = f"{v[0]}.{v[1]}.{int(v[2]) + 1}"
open(p, "w").write(f'__version__ = "{new}"\n')
print(new)
