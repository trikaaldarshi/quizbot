# Created by @shuklaji

import os
import tempfile

from cryptography.fernet import Fernet


class SessionVault:
    def __init__(self, directory, key):
        self.path = directory / "telegram.session.enc"
        self.cipher = Fernet(key)

    def load(self):
        if self.path.is_file():
            return self.cipher.decrypt(self.path.read_bytes()).decode("ascii")
        return None

    def save(self, value):
        fd, name = tempfile.mkstemp(dir=self.path.parent)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(self.cipher.encrypt(value.encode("ascii")))
                file.flush()
                os.fsync(file.fileno())
            os.replace(name, self.path)
        finally:
            if os.path.exists(name):
                os.unlink(name)

