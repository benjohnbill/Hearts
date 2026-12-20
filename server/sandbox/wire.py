import json
from hashlib import sha256

LIMIT = 1024 * 1024


def encode(record):
    data = json.dumps(record, ensure_ascii=False).encode() + b'\n'
    if len(data) > LIMIT:
        raise ValueError('sandbox message too large')
    return data


def send(channel, record):
    channel.write(encode(record))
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


def close(channel):
    if not channel.closed:
        send(channel, {'action': 'close'})
        if receive(channel) != {'closed': True}:
            raise RuntimeError('sandbox cleanup failed')
        channel.close()


def exchange(channel, request, admit):
    """One pending request on this private connection. No replay after failure."""
    payload = encode(request)
    send(channel, {'prepare': request.get('action', 'python'), 'digest': sha256(payload).hexdigest()})
    if receive(channel) != {'ready': True}:
        raise RuntimeError('guest not ready')
    admitted = False
    try:
        # Admission linearizes at the K10 transaction commit. Never wait on a
        # socket, Docker, or the guest while holding that transaction.
        admit()
        admitted = True
    finally:
        if not admitted:
            close(channel)
    channel.write(payload)
    channel.flush()
    return receive(channel)


def release(reader, writer, reservation):
    send(writer, {'ready': True})
    request = receive(reader)
    if request == {'action': 'close'}:
        return None
    if (request.get('action', 'python') != reservation['prepare']
            or sha256(encode(request)).hexdigest() != reservation['digest']):
        raise PermissionError('mismatched sandbox request')
    return request
