"""Copia os dados do desenvolvimento antigo para o PostgreSQL local."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from psycopg import sql

from app.config import BASE_DIR, LOCAL_DATABASE_URL
from app.domain import LEGACY_MONTHLY_AID, NO_SCHOLARSHIP, normalize
from app.postgres import PostgresDatabase

# Copia na ordem das chaves estrangeiras.
TABLE_KEYS = {
    "usuarios": "id",
    "perfis": "usuario_id",
    "historicos_escolares": "usuario_id",
    "sessoes": "token_hash",
    "oportunidades": "id",
    "avaliacoes_elegibilidade": "id",
    "simulacoes": "id",
}
OPTIONAL_SOURCE_TABLES = {"historicos_escolares", "avaliacoes_elegibilidade"}


def migrate(source: Path, database: PostgresDatabase) -> dict[str, int]:
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as sqlite:
        sqlite.execute("BEGIN")  # Um único snapshot para todas as tabelas.
        source_tables = {name for name, in sqlite.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        database.initialize()
        counts = {}
        with database.connect() as adapter:
            target = adapter.connection
            for table, key in TABLE_KEYS.items():
                if table in OPTIONAL_SOURCE_TABLES and table not in source_tables:
                    continue
                rows = sqlite.execute(f"SELECT * FROM {table}")
                columns = [column[0] for column in rows.description]
                key_index = columns.index(key)
                scholarship_index = columns.index("bolsa") if table == "oportunidades" else None
                table_id = sql.Identifier(table)
                key_id = sql.Identifier(key)
                column_ids = sql.SQL(", ").join(map(sql.Identifier, columns))
                values = sql.SQL(", ").join(sql.Placeholder() for _ in columns)
                insert = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT ({}) DO NOTHING").format(
                    table_id, column_ids, values, key_id,
                )
                select = sql.SQL("SELECT {} FROM {} WHERE {} = %s").format(column_ids, table_id, key_id)
                counts[table] = 0
                for row in rows:
                    if scholarship_index is not None and normalize(row[scholarship_index]) == LEGACY_MONTHLY_AID:
                        migrated = list(row)
                        migrated[scholarship_index] = NO_SCHOLARSHIP
                        migrated[columns.index("beneficio")] = NO_SCHOLARSHIP
                        row = tuple(migrated)
                    if target.execute(insert, row).rowcount == 0:
                        existing = target.execute(select, (row[key_index],)).fetchone()
                        if existing is None or tuple(existing[column] for column in columns) != row:
                            raise ValueError(f"Dados diferentes na tabela {table}. A importação foi cancelada.")
                    counts[table] += 1
        return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, nargs="?", default=BASE_DIR / "data" / "radar.sqlite3")
    args = parser.parse_args()
    try:
        counts = migrate(args.source, PostgresDatabase(LOCAL_DATABASE_URL))
    except (ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    for table, count in counts.items():
        print(f"{table}: {count}")
