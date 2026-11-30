"""Adapt libSQL's tuple results to the sqlite3.Row interface the ledger uses."""

import re
from urllib.parse import urlsplit


class Row:
    def __init__(self, columns, values):
        self._values = values
        self._mapping = dict(zip(columns, values))

    def keys(self):
        return self._mapping.keys()

    def __getitem__(self, key):
        return self._mapping[key] if isinstance(key, str) else self._values[key]


class Cursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def execute(self, sql, parameters=()):
        if isinstance(parameters, dict):
            names = re.findall(r":([a-zA-Z_]\w*)", sql)
            sql = re.sub(r":[a-zA-Z_]\w*", "?", sql)
            parameters = tuple(parameters[name] for name in names)
        self._cursor.execute(sql, parameters)
        return self

    def fetchone(self):
        values = self._cursor.fetchone()
        if values is not None:
            return Row((column[0] for column in self._cursor.description), values)
        return None

    def fetchall(self):
        columns = [column[0] for column in self._cursor.description]
        return [Row(columns, values) for values in self._cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class LayerbaseConnection:
    def __init__(self, url, token):
        import libsql

        url = url.replace("libsql://", "https://", 1)
        endpoint = urlsplit(url)
        if (
            endpoint.scheme != "https"
            or not (endpoint.hostname or "").endswith(".cloud.layerbase.dev")
            or endpoint.username
            or endpoint.password
        ):
            raise RuntimeError("LIBSQL_URL must be a Layerbase Cloud HTTPS endpoint.")
        self._connection = libsql.connect(
            url, auth_token=token, isolation_level=None, timeout=25
        )

    def cursor(self):
        return Cursor(self._connection.cursor())

    def execute(self, sql, parameters=()):
        return self.cursor().execute(sql, parameters)

    def commit(self):
        self._connection.execute("COMMIT")

    def rollback(self):
        self._connection.execute("ROLLBACK")

    def close(self):
        self._connection.close()
