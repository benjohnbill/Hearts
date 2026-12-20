import json

LIMIT = 1024 * 1024


def send(channel, record):
    data = json.dumps(record, ensure_ascii=False).encode() + b'\n'
    if len(data) > LIMIT:
        raise ValueError('sandbox message too large')
    channel.write(data)
    channel.flush()


def receive(channel):
    data = channel.readline(LIMIT)
    if not data.endswith(b'\n'):
        raise RuntimeError('sandbox channel lost or message too large')
    result = json.loads(data)
    if result == {'failed': 'unsafe'}:
        raise PermissionError('unsafe sandbox')
    if result == {'failed': 'cleanup'}:
        raise RuntimeError('sandbox cleanup failed')
    return result
