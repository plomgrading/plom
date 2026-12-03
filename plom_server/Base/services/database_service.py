# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2023 Andrew Rechnitzer
# Copyright (C) 2023-2026 Colin B. Macdonald
# Copyright (C) 2023 Edith Coates
# Copyright (C) 2026 Aidan Murphy

import logging
from pathlib import Path
import sqlite3

from django.conf import settings

from plom_server import __version__, Plom_DB_Version

log = logging.getLogger(__name__)


DEFAULT_POSTGRES_CONNECTION_DB = "postgres"


def get_database_engine() -> str:
    """Which database engine are we using?"""
    engine = settings.DATABASES["default"]["ENGINE"]
    log.debug(f'Using database engine "{engine}"')
    if "postgres" in engine:
        return "postgres"
    elif "sqlite" in engine:
        return "sqlite"
    elif "mysql" in engine:
        return "mysql"
    else:
        return "unknown"


def is_there_a_database() -> bool:
    """Return True if there is already a Plom database."""
    engine = settings.DATABASES["default"]["ENGINE"]
    if "postgres" in engine:
        return _is_there_a_postgres_database()
    elif "sqlite" in engine:
        return _is_there_a_sqlite_database()
    elif "mysql" in engine:
        return _is_there_a_mysql_database()
    else:
        raise NotImplementedError(f'Database engine "{engine}" not implemented')


def _is_there_a_postgres_database(*, verbose: bool = True) -> bool:
    """Return True if there is already a Plom database in PostgreSQL."""
    import psycopg

    host = settings.DATABASES["default"]["HOST"]
    user = settings.DATABASES["default"]["USER"]
    password = settings.DATABASES["default"]["PASSWORD"]
    db_name = settings.DATABASES["default"]["NAME"]
    try:
        conn = psycopg.connect(user=user, password=password, host=host, dbname=db_name)
    except psycopg.OperationalError:
        if verbose:
            log.info(f'Cannot find database "{db_name}"')
        return False
    conn.close()
    return True


def _is_there_a_sqlite_database(*, verbose: bool = True) -> bool:
    db_name = settings.DATABASES["default"]["NAME"]
    r = Path(db_name).exists()
    if verbose and not r:
        log.info(f"Cannot find database {db_name}")
    return r


def _is_there_a_mysql_database(*, verbose: bool = True) -> bool:
    """Return True if there is already a Plom database in mysql."""
    import MySQLdb  # pylint: disable=E0401

    host = settings.DATABASES["default"]["HOST"]
    user = settings.DATABASES["default"]["USER"]
    password = settings.DATABASES["default"]["PASSWORD"]
    db_name = settings.DATABASES["default"]["NAME"]
    try:
        conn = MySQLdb.connect(
            user=user, password=password, host=host, database=db_name
        )
    except MySQLdb.OperationalError:
        if verbose:
            log.info(f'Cannot find database "{db_name}"')
        return False
    conn.close()
    return True


def get_database_metadata() -> dict[str, str]:
    # local import b/c other functions in this file don't need Django DB access
    from plom_server.Base.services import Settings

    d = {
        key: Settings.key_value_store_get_or_none(key)
        for key in (
            "database-created-by-plom-version",
            "database-last-used-by-plom-version",
            "database-version-integer",
        )
    }
    for k, v in d.items():
        d[k] = "" if v is None else v
    d.update(
        {
            "database-engine": get_database_engine(),
            "database-name": settings.DATABASES["default"]["NAME"],
        }
    )
    return d


def get_database_version() -> int:
    """An integer for the version of the database, or -1 if no such thing."""
    # local import b/c other functions in this file don't need Django DB access
    from plom_server.Base.services import Settings

    ver = Settings.key_value_store_get_or_none("database-version-integer")
    if ver is None:
        return -1
    return int(ver)


def check_database_version(*, verbose: bool = True) -> None:
    """Raise a ValueError if the internal database version is not compatible.

    Prints some diagnostic information to the stdout.
    """
    dbver = get_database_version()
    if dbver == -1:
        raise ValueError("Older database w/o metadata: compatibility unknown")
    if dbver != Plom_DB_Version:
        raise ValueError(
            f"There is an existing database of version {dbver},"
            f" but we support only {Plom_DB_Version}"
        )
    if verbose:
        d = get_database_metadata()
        dbname = d["database-name"]
        created_ver = d["database-created-by-plom-version"]
        log.info(
            f'Plom {__version__}: compatible database "{dbname}"'
            f" version {dbver}; created by Plom {created_ver}"
        )
    # Note: we check database versions but how can we be confident
    # that the file system stuff is consistent?  (Issue #3299)


def created_record_plom_version() -> None:
    # local import b/c other functions in this file don't need Django DB access
    from plom_server.Base.services import Settings

    Settings.key_value_store_set("database-created-by-plom-version", __version__)
    Settings.key_value_store_set("database-last-used-by-plom-version", __version__)
    Settings.key_value_store_set("database-version-integer", str(Plom_DB_Version))


def update_last_used_plom_version() -> None:
    # local import b/c other functions in this file don't need Django DB access
    from plom_server.Base.services import Settings

    Settings.key_value_store_set("database-last-used-by-plom-version", __version__)


def drop_database(*, verbose: bool = True) -> None:
    """Delete the existing database: DESTRUCTIVE!"""
    engine = settings.DATABASES["default"]["ENGINE"]
    if "postgres" in engine:
        return _drop_postgres_database()
    elif "sqlite" in engine:
        return sqlite_delete_database()
    elif "mysql" in engine:
        return _drop_mysql_database()
    else:
        raise NotImplementedError(f'Database engine "{engine}" not implemented')


def _drop_postgres_database(*, verbose: bool = True) -> None:
    """Delete the existing database."""
    import psycopg

    # use local "socket" thing
    # conn = psycopg.connect(user="postgres", password="postgres")
    # use TCP/IP
    host = settings.DATABASES["default"]["HOST"]
    user = settings.DATABASES["default"]["USER"]
    password = settings.DATABASES["default"]["PASSWORD"]
    target_db_name = settings.DATABASES["default"]["NAME"]
    # Note: when connecting to postgres you *must* specify a database to connect to,
    # this database *must* exist, and the specified user *must* have connection
    # permission on the database.
    # If a database name is not specified, postgres will use the "user" as the
    # database name.
    # https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNECT-DBNAME
    # https://stackoverflow.com/questions/2370525/default-database-named-postgres-on-postgresql-server
    # Specify a database that's guaranteed to exist to initialize the connection with.
    conn = psycopg.connect(
        user=user, password=password, host=host, dbname=DEFAULT_POSTGRES_CONNECTION_DB
    )
    conn.autocommit = True

    if verbose:
        log.info(f'Removing old database "{target_db_name}"')
    try:
        with conn.cursor() as curs:
            curs.execute(f"DROP DATABASE {target_db_name};")
    except psycopg.errors.InvalidCatalogName:
        if verbose:
            log.info(f'There was no database "{target_db_name}"')
    conn.close()


def _drop_mysql_database(*, verbose: bool = True) -> None:
    """Delete the existing database."""
    import MySQLdb  # pylint: disable=E0401

    # use TCP/IP
    host = settings.DATABASES["default"]["HOST"]
    user = settings.DATABASES["default"]["USER"]
    password = settings.DATABASES["default"]["PASSWORD"]
    target_db_name = settings.DATABASES["default"]["NAME"]
    # intentionally omit database name - we can't be connected to the DB we drop
    conn = MySQLdb.connect(user=user, password=password, host=host)
    conn.autocommit(True)

    if verbose:
        log.info(f'Removing old database "{target_db_name}"')
    try:
        with conn.cursor() as curs:
            curs.execute(f"DROP DATABASE {target_db_name};")
    except MySQLdb.OperationalError as e:
        if e.args[0] != 1008:  # 1008 means db not found, re-raise anything else
            raise
        if verbose:
            log.info(f'There was no database "{target_db_name}"')
    conn.close()


def create_database() -> None:
    """Create a new database.

    Raises:
        ValueError: there is already a database.
    """
    engine = settings.DATABASES["default"]["ENGINE"]
    if "postgres" in engine:
        return _create_postgres_database()
    elif "sqlite" in engine:
        return _create_sqlite_database()
    elif "mysql" in engine:
        return _create_mysql_database()
    else:
        raise NotImplementedError(f'Database engine "{engine}" not implemented')


def _create_postgres_database(*, verbose: bool = True) -> None:
    import psycopg

    host = settings.DATABASES["default"]["HOST"]
    user = settings.DATABASES["default"]["USER"]
    password = settings.DATABASES["default"]["PASSWORD"]
    target_db_name = settings.DATABASES["default"]["NAME"]
    # see _drop_postgres_database() for why a default dbname is used
    conn = psycopg.connect(
        user=user, password=password, host=host, dbname=DEFAULT_POSTGRES_CONNECTION_DB
    )
    conn.autocommit = True

    if verbose:
        log.info(f'Creating database "{target_db_name}"')
    try:
        with conn.cursor() as curs:
            curs.execute(f"CREATE DATABASE {target_db_name};")
    except psycopg.errors.DuplicateDatabase as e:
        raise ValueError(f'Failed to create database "{target_db_name}": {e}') from e
    finally:
        conn.close()


def _create_sqlite_database(*, verbose: bool = True) -> None:
    db_name = settings.DATABASES["default"]["NAME"]

    if _is_there_a_sqlite_database(verbose=False):
        raise ValueError(f"Database already exists: {db_name}")

    if verbose:
        log.info(f'Creating database "{db_name}"')
    _sqlite_set_wal()
    conn = sqlite3.connect(db_name)
    conn.close()


def _create_mysql_database(*, verbose: bool = True) -> None:
    import MySQLdb  # pylint: disable=E0401

    host = settings.DATABASES["default"]["HOST"]
    user = settings.DATABASES["default"]["USER"]
    password = settings.DATABASES["default"]["PASSWORD"]
    target_db_name = settings.DATABASES["default"]["NAME"]
    conn = MySQLdb.connect(user=user, password=password, host=host)
    conn.autocommit(True)

    if verbose:
        log.info(f'Creating database "{target_db_name}"')
    try:
        with conn.cursor() as curs:
            curs.execute(f"CREATE DATABASE {target_db_name};")
    except MySQLdb.OperationalError as e:
        raise ValueError(f'Failed to create database "{target_db_name}": {e}') from e
    finally:
        conn.close()


def _sqlite_set_wal() -> None:
    db_name = settings.DATABASES["default"]["NAME"]
    log.info(f"Setting journal mode WAL for sqlite database: {db_name}")
    conn = sqlite3.connect(db_name)
    conn.execute("pragma journal_mode=wal")
    conn.close()


def sqlite_delete_database() -> None:
    db_name = settings.DATABASES["default"]["NAME"]
    log.info(f"Deleting sqlite database: {db_name}")
    Path(db_name).unlink(missing_ok=True)
