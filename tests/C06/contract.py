"""Validate the C06 producer and the examples at the HTTP boundary."""
from functools import cache
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


@cache
def contract():
    folder = Path('contracts/ext/C06').resolve()
    api = folder / 'openapi.json'
    spec = json.loads(api.read_text())
    assert spec['openapi'] == '3.1.1' and spec['info']['version'] == '1.0.0'
    registry = Registry()
    for file in (folder / 'schema.json', Path('contracts/core/schema.json').resolve()):
        schema = json.loads(file.read_text())
        Draft202012Validator.check_schema(schema)
        registry = registry.with_resource(file.as_uri(), Resource.from_contents(schema))
    return spec, registry, api.as_uri()


def check(path, data, response, *, rejected=False):
    spec, registry, uri = contract()
    route = ('/v1/proposals/{proposal_id}/direct' if path.startswith('/v1/proposals/')
             else '/v1/tasks/{task_id}/steps/{step_id}/approval')
    if path.endswith('/preview'):
        route += '/preview'
    operation = spec['paths'][route]['post']

    def valid(item, value):
        schema = {'$id': uri, **item['content']['application/json']['schema']}
        validator = Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())
        return validator.is_valid(value)

    assert valid(operation['requestBody'], data) != rejected
    expected = spec['components']['responses']['Denied'] if rejected else operation['responses']['200']
    assert valid(expected, response)
