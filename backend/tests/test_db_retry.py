"""Retrying database writes across a short Postgres outage."""

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.db.retry import is_transient, retry_db


def recovery_error() -> OperationalError:
    return OperationalError("INSERT", {}, Exception("the database system is in recovery mode"))


def test_only_connection_errors_are_transient() -> None:
    assert is_transient(recovery_error())
    assert is_transient(ConnectionResetError())
    assert not is_transient(IntegrityError("INSERT", {}, Exception("duplicate key")))
    assert not is_transient(ValueError("bad data"))


async def test_a_write_is_tried_again_until_the_database_is_back() -> None:
    attempts = 0

    async def write() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise recovery_error()
        return "saved"

    assert await retry_db(write, what="test", delays=(0, 0, 0)) == "saved"
    assert attempts == 3


async def test_a_wrong_write_fails_at_once_and_an_outage_eventually() -> None:
    attempts = 0

    async def duplicate() -> None:
        nonlocal attempts
        attempts += 1
        raise IntegrityError("INSERT", {}, Exception("duplicate key"))

    with pytest.raises(IntegrityError):
        await retry_db(duplicate, what="test", delays=(0, 0))
    assert attempts == 1

    async def down() -> None:
        raise recovery_error()

    with pytest.raises(OperationalError):
        await retry_db(down, what="test", delays=(0, 0))
