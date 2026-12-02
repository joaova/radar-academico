"""Conexões curtas e transacionais, com migrações incrementais do schema."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

from .domain import LEGACY_MONTHLY_AID, LEGACY_REGIONS_BY_COUNTRY, NO_SCHOLARSHIP, Region, normalize

REGION_COLUMN = "regiao TEXT CHECK(regiao IN (" + ", ".join(f"'{region}'" for region in Region) + "))"
REGION_BACKFILL = f"""
UPDATE oportunidades
SET regiao = CASE normalizar(pais)
    {' '.join(f"WHEN '{country}' THEN '{region}'" for country, region in LEGACY_REGIONS_BY_COUNTRY.items())}
END
WHERE regiao IS NULL AND normalizar(pais) IN ({', '.join(f"'{country}'" for country in LEGACY_REGIONS_BY_COUNTRY)})
"""

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS usuarios (
    id TEXT PRIMARY KEY,
    nome TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    senha_hash TEXT NOT NULL,
    criado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS perfis (
    usuario_id TEXT PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
    dados TEXT NOT NULL CHECK(json_valid(dados)),
    atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS historicos_escolares (
    usuario_id TEXT PRIMARY KEY REFERENCES perfis(usuario_id) ON DELETE CASCADE,
    nome TEXT NOT NULL,
    conteudo BLOB NOT NULL CHECK(length(conteudo) BETWEEN 1 AND (10 * 1024 * 1024))
);
CREATE TABLE IF NOT EXISTS sessoes (
    token_hash TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    expira_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessoes_usuario ON sessoes(usuario_id);
CREATE TABLE IF NOT EXISTS oportunidades (
    id TEXT PRIMARY KEY,
    universidade TEXT NOT NULL,
    titulo TEXT NOT NULL,
    cidade TEXT NOT NULL,
    pais TEXT NOT NULL,
    {REGION_COLUMN},
    area TEXT NOT NULL,
    meses INTEGER NOT NULL CHECK(meses > 0),
    nivel TEXT NOT NULL CHECK(nivel IN ('graduação', 'pós-graduação')),
    idioma TEXT NOT NULL,
    proficiencia TEXT,
    bolsa TEXT NOT NULL,
    beneficio TEXT NOT NULL,
    vagas INTEGER NOT NULL CHECK(vagas >= 0),
    ativa INTEGER NOT NULL CHECK(ativa IN (0,1)),
    data_limite TEXT NOT NULL,
    requisitos TEXT NOT NULL CHECK(json_valid(requisitos)),
    compatibilidade TEXT CHECK(compatibilidade IS NULL OR json_valid(compatibilidade))
);
CREATE INDEX IF NOT EXISTS idx_oportunidades_ativas
    ON oportunidades(ativa, data_limite);
CREATE TABLE IF NOT EXISTS avaliacoes_elegibilidade (
    id TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    oportunidade_id TEXT NOT NULL REFERENCES oportunidades(id),
    criado_em TEXT NOT NULL,
    situacao TEXT NOT NULL CHECK(situacao IN ('elegivel', 'nao_elegivel', 'incompleta')),
    dados TEXT NOT NULL CHECK(json_valid(dados))
);
CREATE INDEX IF NOT EXISTS idx_avaliacoes_elegibilidade_usuario
    ON avaliacoes_elegibilidade(usuario_id, criado_em DESC, id);
CREATE TABLE IF NOT EXISTS simulacoes (
    id TEXT PRIMARY KEY,
    usuario_id TEXT NOT NULL REFERENCES usuarios(id),
    oportunidade_id TEXT NOT NULL REFERENCES oportunidades(id),
    criado_em TEXT NOT NULL,
    resultado TEXT NOT NULL CHECK(json_valid(resultado)),
    perfil_snapshot TEXT NOT NULL CHECK(json_valid(perfil_snapshot)),
    oportunidade_snapshot TEXT NOT NULL CHECK(json_valid(oportunidade_snapshot))
);
CREATE INDEX IF NOT EXISTS idx_simulacoes_usuario
    ON simulacoes(usuario_id, criado_em DESC, id);
"""


def migrate_scholarship_types(connection):
    connection.execute(
        "UPDATE oportunidades SET bolsa = ?, beneficio = ? WHERE normalizar(bolsa) = ?",
        (NO_SCHOLARSHIP, NO_SCHOLARSHIP, LEGACY_MONTHLY_AID),
    )


class Database:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(str(self.path), timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.create_function("normalizar", 1,
                                   lambda value: normalize(value) if value is not None else None,
                                   deterministic=True)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3):
                raise RuntimeError(f"Versão SQLite não suportada: {version}")
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA)
            connection.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(oportunidades)")}
            if "compatibilidade" not in columns:
                connection.execute("ALTER TABLE oportunidades ADD COLUMN compatibilidade TEXT "
                                   "CHECK(compatibilidade IS NULL OR json_valid(compatibilidade))")
            if "regiao" not in columns:
                connection.execute(f"ALTER TABLE oportunidades ADD COLUMN {REGION_COLUMN}")
            connection.execute(REGION_BACKFILL)
            migrate_scholarship_types(connection)
            connection.execute("PRAGMA user_version = 3")

