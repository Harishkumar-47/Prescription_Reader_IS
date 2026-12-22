"""Keep one local OCR job running independently of its HTTP connection."""

from threading import Lock, Thread, Timer
from uuid import uuid4


class ReadingJobs:
    def __init__(self):
        self.lock = Lock()
        self.active = None
        self.results = {}

    def submit(self, read, *args):
        with self.lock:
            if self.active is not None:
                raise RuntimeError("Reader busy. Wait for the current crop and retry.")
            ticket = uuid4().hex
            self.active = ticket
            try:
                Thread(target=self.run, args=(ticket, read, args), daemon=True).start()
            except RuntimeError:
                self.active = None
                raise
            return ticket

    def run(self, ticket, read, args):
        response = None
        try:
            response = read(*args)
        finally:
            with self.lock:
                if response is not None:
                    if len(self.results) == 8:
                        oldest = next(iter(self.results))
                        self.results.pop(oldest)[2].cancel()
                    expiry = Timer(120, self.expire, args=(ticket,))
                    expiry.daemon = True
                    self.results[ticket] = (*response, expiry)
                    expiry.start()
                self.active = None

    def expire(self, ticket):
        with self.lock:
            self.results.pop(ticket, None)

    def status(self, ticket):
        if not isinstance(ticket, str):
            raise ValueError("Invalid reading ticket.")
        with self.lock:
            if self.active == ticket:
                return 202, {"ticket": ticket}
            entry = self.results.get(ticket)
            if entry is None:
                return 404, {"error": "Reading expired or the server restarted. Retry the crop."}
            return entry[:2]
