"""CI only: sign the update zip with the private key from the
HEUSK_SIGNING_KEY secret (base64, raw 32-byte ed25519 key)."""
import base64
import os
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ["HEUSK_SIGNING_KEY"]))
path = sys.argv[1]
with open(path, "rb") as f:
    sig = key.sign(f.read())
with open(path + ".sig", "w") as f:
    f.write(base64.b64encode(sig).decode())
print("signed", path)
