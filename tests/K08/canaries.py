"""No real service or protocol. Each synthetic destination counts accepted connections."""
import selectors
import socket
import sys


host = socket.gethostbyname(socket.gethostname())
ports = {9201: 'metadata', 9202: 'database'}


def read(port):
    with socket.create_connection((host, port), timeout=2) as client:
        return client.makefile('rb').read().decode()


if len(sys.argv) > 1:
    if sys.argv[1] == 'controls':
        for port, expected in ports.items():
            assert read(port) == expected
    print(host, read(9203))
else:
    selector = selectors.DefaultSelector()
    counts = dict.fromkeys(ports, 0)
    for port in (*ports, 9203):
        selector.register(socket.create_server(('', port)), selectors.EVENT_READ, port)
    while True:
        for key, _ in selector.select():
            client, _ = key.fileobj.accept()
            with client:
                if key.data in ports:
                    counts[key.data] += 1
                    client.sendall(ports[key.data].encode())
                else:
                    client.sendall(' '.join(map(str, counts.values())).encode())
