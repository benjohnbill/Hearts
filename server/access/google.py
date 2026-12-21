"""Google authorization-code flow. Only the fixed provider receives a code or verifier."""
import hashlib
import json
import os
import secrets
from base64 import urlsafe_b64encode
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

from cryptography.fernet import Fernet
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2.id_token import verify_oauth2_token
from psycopg.types.json import Jsonb

from server.state import Scope, now


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def flow_scope(state, verifier):
    binding = digest(state + ':' + verifier)
    return Scope(binding, binding, None, 'primary')


class Google:
    def __init__(self):
        self.client_id = os.getenv('HEARTS_GOOGLE_CLIENT_ID')
        self.redirect = os.getenv('HEARTS_GOOGLE_REDIRECT')
        self.client_credential = os.getenv('HEARTS_GOOGLE_CLIENT_SECRET')
        self.request = Request()
        key = os.getenv('HEARTS_OAUTH_VAULT')
        self.vault = Fernet(key) if key else None

    def origin(self):
        uri = urlsplit(self.redirect or '')
        if not self.client_id or not self.client_credential or uri.scheme != 'https' or not uri.netloc:
            raise PermissionError
        return f'https://{uri.netloc}'

    def start(self, database, choice, scopes):
        self.origin()
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        with database.transaction(flow_scope(state, verifier)) as tx:
            tx.connection.execute('INSERT INTO access_flow (nonce,choice,expires_at) VALUES (%s,%s,%s)',
                                  (nonce, Jsonb(choice), now() + timedelta(minutes=5)))
        challenge = urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        url = 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(dict(
            response_type='code', client_id=self.client_id, redirect_uri=self.redirect,
            scope=' '.join(['openid', *scopes]), nonce=nonce, state=state,
            code_challenge_method='S256', code_challenge=challenge))
        return url, verifier

    def _request(self, *args, **kwargs):
        return self.request(*args, **kwargs, timeout=5, allow_redirects=False)

    def complete(self, database, state, verifier, code):
        self.origin()
        with database.transaction(flow_scope(state, verifier)) as tx:
            flow = tx.connection.execute('''
                DELETE FROM access_flow WHERE expires_at > %s RETURNING nonce, choice
            ''', (now(),)).fetchone()
        if not flow:
            raise PermissionError
        nonce, choice = flow
        try:
            form = dict(grant_type='authorization_code', client_id=self.client_id, redirect_uri=self.redirect,
                        code_verifier=verifier, code=code)
            form['client_secret'] = self.client_credential
            result = self._request('https://oauth2.googleapis.com/token', method='POST',
                                   headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                   body=urlencode(form).encode())
            if result.status != 200:
                raise PermissionError
            data = json.loads(result.data)
            claims = verify_oauth2_token(data['id_token'], self._request, audience=self.client_id)
            instant = now().timestamp()
            if (claims['nonce'] != nonce or claims['aud'] != self.client_id
                    or claims.get('azp', self.client_id) != self.client_id
                    or not isinstance(claims['sub'], str) or not claims['sub'].strip()
                    or type(claims['iat']) is not int or type(claims['exp']) is not int
                    or not claims['iat'] <= instant < claims['exp']):
                raise PermissionError
            return choice, digest('google:' + claims['sub']), datetime.fromtimestamp(claims['exp'], UTC), data
        except (exceptions.GoogleAuthError, ValueError, KeyError, TypeError, OverflowError) as error:
            raise PermissionError from error
