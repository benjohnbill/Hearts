import json
import os
import re
from datetime import datetime, timedelta
from http.client import HTTPConnection
from urllib.parse import urlsplit
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

core = Path('contracts/core')
examples = json.loads((core / 'accepted.json').read_text())
spec = json.loads((core / 'openapi.json').read_text())
assert spec['openapi'].startswith('3.1.')
schemes = spec['components']['securitySchemes']
transports = {schemes[key]['in']: schemes[key]['name']
              for option in spec['security'] for key in option if len(option) == 1}
schema = json.loads((core / 'schema.json').read_text())
registry = Registry().with_resource('schema.json', Resource.from_contents(schema))


def check_http(path, method, body, status, result):
    operations = next(ops for template, ops in spec['paths'].items()
                      if re.fullmatch(re.sub(r'{[^}]+}', '[^/]+', template), path))
    operation = operations[method]
    if status == 200 and body is not None:
        request_schema = operation['requestBody']['content']['application/json']['schema']
        Draft202012Validator(request_schema, registry=registry).validate(body)
    responses = operation['responses']
    response = responses.get(str(status), responses['default'])
    result_schema = response['content']['application/json']['schema']
    Draft202012Validator(result_schema, registry=registry).validate(result)

# Just after the reference meeting and explicit answer, before any expiry.
now = datetime.fromisoformat(os.environ['HEARTS_NOW']) + timedelta(minutes=52)
authority = json.loads((core / 'authority.json').read_text())
target = ('sample-account', 'item-1')
delivery = {'account_id': target[0], 'target': target[1], 'attempt_id': 'send-1',
            'operation_key': 'replace-1', 'expected_revision': 7, 'value': {'marker': 'new'}}


def progress_with_fields(url, path, fields):
    connection = HTTPConnection(urlsplit(url).netloc, timeout=2)
    try:
        connection.putrequest('GET', path)
        for name, value in fields:
            connection.putheader(name, value)
        connection.endheaders()
        with connection.getresponse() as response:
            result = json.load(response)
            check_http(path, 'get', None, response.status, result)
            return response.status, result
    finally:
        connection.close()

def request(url, path, body=None, session='web-1', *, cookie=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {'Content-Type': 'application/json'}
    if path.startswith('/v1/'):
        if session is not None:
            headers[transports['header']] = session
        if cookie is not None:
            headers['Cookie'] = transports['cookie'] + '=' + cookie
    try:
        response = urlopen(Request(url + path, data, headers), timeout=2)
    except HTTPError as error:
        response = error
    with response:
        result = json.load(response)
        if path.startswith('/v1/'):
            check_http(path, 'get' if body is None else 'post', body, response.status, result)
        return response.status, result
