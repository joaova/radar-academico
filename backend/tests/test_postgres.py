"""Contrato HTTP em PostgreSQL real; use uma URL de banco exclusivo para testes."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qsl, quote, urlencode, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql

from app.config import BASE_DIR, Settings
from app.database import Database
from app.domain import normalize
from app.main import create_app
from app.postgres import PostgresDatabase
from app.seed import seed_catalog
from migrate_sqlite import migrate
from tests import test_api


@unittest.skipUnless(os.environ.get("RADAR_TEST_POSTGRES_URL"), "Defina RADAR_TEST_POSTGRES_URL para testar PostgreSQL.")
class PostgresApiTests(test_api.ApiTests):
    def app_settings(self, path):
        url = os.environ["RADAR_TEST_POSTGRES_URL"]
        schema = "radar_test_" + uuid4().hex
        with psycopg.connect(url) as connection:
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

        def cleanup():
            with psycopg.connect(url) as connection:
                connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

        self.addCleanup(cleanup)
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        query["options"] = f"-csearch_path={schema},public"
        # O formato com host vazio é usado para conectar pelo socket Unix local.
        self.database_url = f"{parts.scheme}://{parts.netloc}{parts.path}?{urlencode(query, quote_via=quote)}"
        return Settings(database_url=self.database_url)

    def test_unicode_normalization_matches_local_database(self):
        database = self.client.app.state.database
        with database.connect() as connection:
            for value in (" ITÁLIA ", "INGLÊS", "München", "Straße", "İSTANBUL", "\u00a0PÓS-GRADUAÇÃO\t", "\u1ab0Á"):
                with self.subTest(value=value):
                    found = connection.execute("SELECT normalizar(?) AS value", (value,)).fetchone()
                    self.assertEqual(found["value"], normalize(value))

    def test_foreign_keys_and_transaction_rollback(self):
        database = self.client.app.state.database
        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            with database.connect() as connection:
                connection.execute("UPDATE usuarios SET nome = ? WHERE id = ?", ("Não persistir", self.user["id"]))
                connection.execute("INSERT INTO perfis VALUES(?,?,?)", ("inexistente", "{}", "2026-01-01"))
        self.assertEqual(self.get("/api/auth/me").json()["nome"], "Aluno")

    def test_reinitialization_preserves_account_session_and_seed(self):
        database = PostgresDatabase(self.database_url)
        database.initialize()
        seed_catalog(database)
        self.assertEqual(self.get("/api/auth/me").json()["id"], self.user["id"])
        self.assertEqual(self.get("/api/oportunidades").json()["total"], 8)

    def test_startup_accepts_opportunities_without_proficiency_in_legacy_database(self):
        database = self.client.app.state.database
        with database.connect() as connection:
            connection.execute("DELETE FROM oportunidades WHERE id = ?", ("demo-extensao",))
            connection.execute("ALTER TABLE oportunidades ALTER COLUMN proficiencia SET NOT NULL")

        with TestClient(create_app(Settings(database_url=self.database_url))) as restarted:
            self.assertEqual(restarted.get("/api/saude").status_code, 200)
            response = restarted.get("/api/oportunidades/demo-extensao", headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertIsNone(response.json()["proficiencia"])
            response = restarted.get("/api/oportunidades/milano", headers=self.headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["proficiencia"], "B2")

    def test_sqlite_import_converts_old_scholarship_on_first_run_and_retry(self):
        target = self.client.app.state.database
        with target.connect() as connection:
            connection.execute("DELETE FROM oportunidades WHERE id = 'milano'")

        with TemporaryDirectory() as directory:
            source = Database(Path(directory) / "radar.sqlite3")
            source.initialize()
            seed_catalog(source)
            with source.connect() as connection:
                connection.execute("ALTER TABLE oportunidades DROP COLUMN regiao")
                connection.execute("UPDATE oportunidades SET bolsa = ?, beneficio = ? WHERE id = 'milano'",
                                   ("Auxílio mensal", "€ 850/mês"))
            for _ in range(2):
                self.assertEqual(migrate(source.path, target)["oportunidades"], 8)
                details = self.get("/api/oportunidades/milano").json()
                self.assertEqual((details["bolsa"], details["beneficio"]), ("Sem bolsa", "Sem bolsa"))
                self.assertEqual(details["regiao"], "Europa")


class PostgresSettingsTests(unittest.TestCase):
    def test_default_development_connects_to_project_postgres_socket(self):
        settings = Settings(database_url=None, require_postgres=False)
        connection = psycopg.conninfo.conninfo_to_dict(settings.database_url)
        self.assertEqual(connection["dbname"], "radar_academico")
        self.assertEqual(connection["host"], str(BASE_DIR / "data" / "pgsocket"))

    def test_required_postgres_never_falls_back_to_local_sqlite(self):
        with self.assertRaisesRegex(ValueError, "Configure DATABASE_URL"):
            Settings(database_url=None, require_postgres=True)

    def test_connection_credentials_are_not_in_settings_repr_or_validation_error(self):
        settings = Settings(database_url="postgresql://user:segredo@localhost/radar")
        self.assertNotIn("segredo", repr(settings))
        with self.assertRaises(ValueError) as caught:
            Settings(database_url="https://user:segredo@localhost/radar")
        self.assertNotIn("segredo", str(caught.exception))
