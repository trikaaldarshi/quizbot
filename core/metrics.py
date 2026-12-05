# Created by @shuklaji

import json
import logging
from collections import deque
from logging.handlers import QueueHandler, QueueListener
from queue import Full, Queue


class DroppingQueueHandler(QueueHandler):
    def enqueue(self, record):
        try:
            super().enqueue(record)
        except Full:
            pass


class EventLog:
    def __init__(self, secrets=()):
        self.recent = deque(maxlen=100)
        self.secrets = tuple(filter(None, secrets))
        self.queue = Queue(maxsize=1024)
        output = logging.StreamHandler()
        output.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        self.worker = QueueListener(self.queue, output)
        self.logger = logging.Logger("quizbot")
        self.logger.addHandler(DroppingQueueHandler(self.queue))
        self.worker.start()

    def redact(self, value):
        for secret in self.secrets:
            value = value.replace(secret, "[redacted]")
        return value

    def event(self, name, **fields):
        for key, value in fields.items():
            if isinstance(value, str):
                fields[key] = self.redact(value)
        line = json.dumps({"event": name, **fields}, ensure_ascii=False)
        self.recent.append(line)
        self.logger.info(line)

    def close(self):
        # Drain one slot if the queue is full so the listener can accept its sentinel.
        if self.queue.full():
            self.queue.get_nowait()
        self.worker.stop()
