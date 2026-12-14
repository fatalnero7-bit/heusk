"""CI only: write the version from a release tag (v1.2.3) into heusk/version.py."""
import re
import sys

tag = sys.argv[1]
m = re.fullmatch(r"v(\d+\.\d+\.\d+)", tag)
if not m:
    sys.exit(f"release tag must look like v1.2.3, got {tag!r}")
open("heusk/version.py", "w").write(f'__version__ = "{m.group(1)}"\n')
print(m.group(1))
