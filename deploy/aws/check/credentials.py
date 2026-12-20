"""Create random synthetic credentials (root only) and the digests the API reads."""
import hashlib
import json
import os
import secrets
import sys

private, public = sys.argv[1:]
credentials = {device: secrets.token_urlsafe(32) for device in ('check-a.web', 'check-a.phone', 'check-b.web')}
with open(os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
    json.dump(credentials, file)
with open(public, 'w') as file:
    json.dump({hashlib.sha256(value.encode()).hexdigest(): device for device, value in credentials.items()}, file)
os.chmod(public, 0o644)
