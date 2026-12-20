"""Consent is additive for one destination, never a replacement source of authority."""
from datetime import datetime

from server.access import grants
from server.access.authority import covered


MODEL = 'global.openai.gpt-6.1-terra'
MODEL_NOTICE = ('GPT-6.1 Terra on Amazon Bedrock uses Global routing. Requests may be processed '
                'in an AWS Region outside Korea. Separate consent is required.')
CAPTURE = {'file': {'content'}, 'screen': {'window', 'attachment_missing'},
           'microphone': {'audio'}, 'location': {'location'}}
DERIVED = {'summary', 'extract', 'file_name', 'transcript'}


def collect(tx, device, data, until):
    if not set(data.fields) <= CAPTURE[data.data_type]:
        raise PermissionError
    return grants.store(tx, 'collect', data.source_ref, data.data_type, data.purpose, data.fields, until,
                        recipient=device, destination='device', channel='local')


def permit(tx, device, data, until):
    source = grants.current(tx, data.grant_id)
    terms = source['grant']
    if (source['operation'] not in ('headers', 'calendar', 'body', 'collect', 'supplied')
            or (source['operation'] == 'collect' and terms['audience'] != device)
            or data.purpose != terms['purpose'] or until > datetime.fromisoformat(terms['valid_until'])):
        raise PermissionError
    operation = data.operation
    destinations = {'device': (device, 'local'), 'aws': ('hearts', 'internal'), 'model': (MODEL, 'bedrock')}
    if operation in destinations and (data.recipient, data.channel) != destinations[operation]:
        raise PermissionError
    if (operation == 'model') != data.off_korea:
        raise PermissionError
    if operation == 'share' and (data.recipient in ('unknown', 'hearts', MODEL, device)
                                 or data.channel in ('unknown', 'bedrock', 'internal', 'local')):
        raise PermissionError
    fields = set(data.fields)
    if not covered(terms['allowed_fields'], fields - DERIVED):
        raise PermissionError
    if ('file_name' in fields and source['data_type'] != 'file'
            or 'transcript' in fields and source['data_type'] != 'microphone'):
        raise PermissionError
    return grants.store(tx, operation, source['source_ref'], source['data_type'], data.purpose, data.fields,
                        until, recipient=data.recipient, destination=operation, channel=data.channel,
                        parent=data.grant_id, off_korea=data.off_korea)
