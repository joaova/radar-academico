"""Catálogo fictício inicial. Não cria usuários ou senhas de demonstração."""

from datetime import timedelta
import json

from .config import BASE_DIR
from .domain import normalize, today
from .repository import Repository, dump
from .schemas import Compatibility, Opportunity


def _updated_compatibility(stored, template):
    if template is None:
        return None
    config = json.loads(stored) if stored is not None else None
    if config is None:
        return Compatibility.model_validate(template).model_dump(mode="json")

    related_by_subject = {normalize(c["disciplina"]): c["disciplinas_relacionadas"]
                          for c in template.get("criterios", []) if c["tipo"] == "disciplina" and c.get("disciplinas_relacionadas")}
    changed = False
    for criterion in config.get("criterios", []):
        if criterion["tipo"] != "disciplina" or "disciplinas_relacionadas" in criterion:
            continue
        related = related_by_subject.get(normalize(criterion["disciplina"]))
        if related:
            criterion["disciplinas_relacionadas"] = related
            changed = True
    if changed:
        Compatibility.model_validate(config)
        return config
    return None


def seed_catalog(database):
    examples = json.loads((BASE_DIR / "seed.json").read_text(encoding="utf-8"))
    with database.connect() as connection:
        repository = Repository(connection)
        for item in examples:
            existing = connection.execute("SELECT compatibilidade FROM oportunidades WHERE id = ?",
                                          (item["id"],)).fetchone()
            if existing is not None:
                stored = existing["compatibilidade"]
                config = _updated_compatibility(stored, item.get("compatibilidade"))
                if config is not None:
                    connection.execute(
                        "UPDATE oportunidades SET compatibilidade = ? WHERE id = ? "
                        "AND COALESCE(compatibilidade, '') = COALESCE(?, '')",
                        (dump(config), item["id"], stored),
                    )
                continue
            # Prazo relativo somente na primeira inserção; reiniciar não renova editais.
            opportunity = Opportunity.model_validate({
                **item, "data_limite": today() + timedelta(days=90),
            }).model_dump(mode="json")
            repository.add_opportunity(opportunity)

