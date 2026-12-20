from base64 import b64decode
from threading import Lock

from server.sandbox.wire import receive, send


class Takeover:
    """Only an explicit return of this particular handle restores agent control."""
    def __init__(self, page):
        self._page = page

    def click(self, selector):
        self._page._request(self, 'click', selector=selector)

    def give_back(self):
        self._page._transfer(self, self._page)


class Page:
    def __init__(self, job, use, channel):
        self._job, self._use, self._channel = job, use, channel
        self._lock = Lock()
        self._controller = self

    def _check(self, caller):
        if self._controller is not caller:
            raise PermissionError('browser control unavailable')
        self._job._check(self._use)

    def _request(self, caller, action, **fields):
        with self._lock:
            self._check(caller)
            send(self._channel, dict(action=action, **fields))
            result = receive(self._channel)
            self._check(caller)
            return result['value']

    def _close(self):
        with self._lock:
            self._controller = None
            send(self._channel, {'action': 'close'})
            if receive(self._channel) != {'closed': True}:
                raise RuntimeError('browser cleanup failed')

    def _transfer(self, caller, next_controller):
        with self._lock:
            self._check(caller)
            self._controller = next_controller

    def takeover(self):
        user = Takeover(self)
        self._transfer(self, user)
        return user

    def text(self, selector):
        return self._request(self, 'text', selector=selector)

    def click(self, selector):
        self._request(self, 'click', selector=selector)

    def saved(self, name):
        data = self._request(self, 'saved', selector=name)
        if data is None:
            raise FileNotFoundError('not downloaded in this session')
        return b64decode(data, validate=True)

    def download(self, selector):
        name, data = self._request(self, 'download', selector=selector)
        return name, b64decode(data, validate=True)
