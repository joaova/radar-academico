"""Copia os dados do desenvolvimento antigo para o PostgreSQL local."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from psycopg import sql

from app.config import BASE_DIR, LOCAL_DATABASE_URL
from app.database import REGION_BACKFILL
from app.domain import LEGACY_MONTHLY_AID, LEGACY_REGIONS_BY_COUNTRY, NO_SCHOLARSHIP, normalize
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
                field_indices = {field: index for index, field in enumerate(columns)} if table == "oportunidades" else {}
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
                    if field_indices:
                        migrated = list(row)
                        if normalize(migrated[field_indices["bolsa"]]) == LEGACY_MONTHLY_AID:
                            migrated[field_indices["bolsa"]] = NO_SCHOLARSHIP
                            migrated[field_indices["beneficio"]] = NO_SCHOLARSHIP
                        if "regiao" in field_indices and migrated[field_indices["regiao"]] is None:
                            country = normalize(migrated[field_indices["pais"]])
                            migrated[field_indices["regiao"]] = LEGACY_REGIONS_BY_COUNTRY.get(country)
                        row = tuple(migrated)
                    if target.execute(insert, row).rowcount == 0:
                        existing = target.execute(select, (row[key_index],)).fetchone()
                        if existing is None or tuple(existing[column] for column in columns) != row:
                            raise ValueError(f"Dados diferentes na tabela {table}. A importação foi cancelada.")
                    counts[table] += 1
            target.execute(REGION_BACKFILL)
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
