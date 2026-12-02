# Created by @shuklaji

from cryptography.fernet import Fernet
from handlers.session_vault import SessionVault


def test_saved_session_is_encrypted_and_private(tmp_path):
    vault = SessionVault(tmp_path, Fernet.generate_key())
    vault.save("test-session")
    assert vault.load() == "test-session"
    assert b"test-session" not in vault.path.read_bytes()
    assert vault.path.stat().st_mode & 0o777 == 0o600
