"""Read a password on stdin and print its PostgreSQL SCRAM-SHA-256 verifier."""
import base64
import hashlib
import hmac
import os
import sys

password = sys.stdin.readline().rstrip('\n').encode()
salt, rounds = os.urandom(16), 4096
salted = hashlib.pbkdf2_hmac('sha256', password, salt, rounds)
stored = hashlib.sha256(hmac.digest(salted, b'Client Key', 'sha256')).digest()
server = hmac.digest(salted, b'Server Key', 'sha256')
encode = lambda value: base64.b64encode(value).decode()
print(f'SCRAM-SHA-256${rounds}:{encode(salt)}${encode(stored)}:{encode(server)}')
