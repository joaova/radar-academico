"""Regras puras de UC01/UC02. Não importa FastAPI, Pydantic ou SQLite."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from fractions import Fraction
from math import exp, fsum, log
import unicodedata
from zoneinfo import ZoneInfo

LANGUAGE_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
GRADE_POINTS = {"A": 100, "B": 80, "C": 60, "D": 0, "FF": 0}
ACADEMIC_LEVELS = ("graduação", "pós-graduação")
LANGUAGES = ("Inglês", "Espanhol", "Francês", "Alemão", "Italiano", "Português")
NO_SCHOLARSHIP = "Sem bolsa"
SCHOLARSHIP_TYPES = (NO_SCHOLARSHIP, "Bolsa parcial", "Bolsa integral")
LEGACY_MONTHLY_AID = "auxilio mensal"
AREAS = (
    "Engenharia e Tecnologia", "Ciências Exatas e Computação",
    "Negócios, Gestão e Finanças", "Ciências Sociais e Relações Internacionais",
    "Saúde e Bioeconomia",
)


class Region(StrEnum):
    EUROPE = "Europa"
    SOUTH_AMERICA = "América do Sul"
    NORTH_AMERICA = "América do Norte"
    ASIA = "Ásia"
    AFRICA = "África"
    OCEANIA = "Oceania"


# Países dos editais que já existiam antes da inclusão da coluna de região.
LEGACY_REGIONS_BY_COUNTRY = {
    "alemanha": Region.EUROPE,
    "canada": Region.NORTH_AMERICA,
    "espanha": Region.EUROPE,
    "franca": Region.EUROPE,
    "italia": Region.EUROPE,
    "portugal": Region.EUROPE,
    "suecia": Region.EUROPE,
}


def normalize(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", value)
                   if unicodedata.category(c) != "Mn").casefold().strip()


def today() -> date:
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def is_active(opportunity: dict, on_date: date | None = None) -> bool:
    return bool(opportunity["ativa"]) and date.fromisoformat(
        opportunity["data_limite"]
    ) >= (on_date or today())


def credit_percentage(profile: dict) -> float | None:
    completed = profile.get("creditos_concluidos")
    total = profile.get("creditos_totais")
    if completed is not None and total is not None:
        # Não arredondar antes de comparar com o mínimo do edital.
        return float(Decimal(str(completed)) * 100 / Decimal(str(total)))
    return profile.get("creditos")


def criterion_value(profile: dict, opportunity: dict, criterion: dict):
    field = criterion["campo"]
    key = criterion.get("chave")
    if field == "idioma":
        return profile.get("idiomas", {}).get(key or opportunity["idioma"])
    if field == "creditos":
        return credit_percentage(profile)
    if field in ("experiencia", "disciplina"):
        values = profile.get("experiencias" if field == "experiencia" else "disciplinas")
        if values is None:
            return None
        expected = key or opportunity["area"]
        return "Sim" if normalize(expected) in {normalize(v) for v in values} else "Não"
    if field == "documento":
        if key == "historico_escolar":
            return "Presente" if profile.get("historico_escolar") else None
        return profile.get("documentos", {}).get(key)
    if field == "desempenho":
        subjects = {normalize(name) for name in profile.get("disciplinas") or []}
        if normalize(key) not in subjects:
            return None
        return next((grade for name, grade in profile.get("conceitos", {}).items()
                     if normalize(name) == normalize(key)), None)
    return profile.get(field)


def evaluate_criterion(profile: dict, opportunity: dict, criterion: dict) -> dict:
    return _evaluate_value(criterion_value(profile, opportunity, criterion), criterion)


def _evaluate_value(value, criterion: dict) -> dict:
    expected = criterion["esperado"]
    field = criterion["campo"]
    missing = value is None or value == ""
    meets = False
    if not missing:
        if field in ("i3", "creditos", "horas_extensao"):
            meets = Decimal(str(value)) >= Decimal(str(expected))
        elif field == "idioma":
            meets = LANGUAGE_LEVELS.index(value) >= LANGUAGE_LEVELS.index(expected)
        elif field == "documento":
            meets = bool(str(value).strip())
        else:
            meets = normalize(str(value)) == normalize(str(expected))
    state = "ausente" if missing else "atendido" if meets else "não atendido"
    if missing:
        explanation = f"{criterion['rotulo']} não informado."
    elif meets:
        explanation = f"{criterion['rotulo']}: critério atendido."
    else:
        kind = "obrigatório" if criterion["obrigatorio"] else "adicional"
        explanation = (f"Requisito {kind} não atendido: {criterion['rotulo']}; "
                       f"exigido: {expected}; valor registrado: {value}.")
    percentage = 100 if meets else 0
    if field == "desempenho":
        percentage = GRADE_POINTS.get(value, 0)
        explanation = (f"Conceito {value}: {percentage}%." if value is not None else
                       "Conceito não informado ou disciplina não cursada: 0%.")
    return {**criterion, "estado": state, "valor": value, "justificativa": explanation,
            "percentual": percentage,
            "pontos_obtidos": criterion.get("peso", 0) * percentage / 100,
            "contribuicao_percentual": 0}


def eligibility(profile: dict, opportunity: dict) -> dict:
    required = [evaluate_criterion(profile, opportunity, c)
                for c in opportunity["requisitos"] if c["obrigatorio"]]
    absent = [c for c in required if c["estado"] == "ausente"]
    failed = [c for c in required if c["estado"] == "não atendido"]
    if failed:
        status = "nao_elegivel"
    elif absent:
        status = "incompleta"
    else:
        status = "elegivel"
    return {"situacao": status,
            "criterios": required,
            "atendidos": [c for c in required if c["estado"] == "atendido"],
            "nao_atendidos": failed, "ausentes": absent}


def evaluate_additional_criteria(profile: dict, opportunity: dict) -> tuple[str, list[dict]]:
    config = opportunity.get("compatibilidade")
    if config is None:
        return "ponderada", [evaluate_criterion(profile, opportunity, c)
                             for c in opportunity["requisitos"] if not c["obrigatorio"]]

    subjects = {}
    for name in profile.get("disciplinas") or []:
        subjects.setdefault(normalize(name), name)
    grades = {normalize(name): grade for name, grade in profile.get("conceitos", {}).items()}
    absent_experience = None if profile.get("disciplinas") is None else "Não"

    criteria = []
    for item in config.get("criterios", []):
        common = {"obrigatorio": False, "rotulo": item["rotulo"]}
        if item["tipo"] == "area":
            criteria.append(evaluate_criterion(profile, opportunity, {
                **common, "campo": "experiencia", "esperado": "Sim", "peso": item.get("peso", 1),
            }))
            continue

        accepted = {normalize(name) for name in (item["disciplina"], *item.get("disciplinas_relacionadas", []))}
        matches = [(key, name) for key, name in subjects.items() if key in accepted]
        divisor = len(matches) or 1
        experience_weight = Fraction(str(item.get("pesoExperiencia", 1))) / divisor
        grade_weight = Fraction(str(item.get("pesoDesempenho", 1))) / divisor
        for key, name in matches or [(None, item["disciplina"])]:
            subject = {**common, "chave": name, "disciplina_cursada": name if key is not None else None}
            criteria.append(_evaluate_value("Sim" if key is not None else absent_experience, {
                **subject, "campo": "disciplina", "rotulo": f"{item['rotulo']} · Experiência",
                "esperado": "Sim", "peso": experience_weight,
            }))
            criteria.append(_evaluate_value(grades.get(key), {
                **subject, "campo": "desempenho", "rotulo": f"{item['rotulo']} · Desempenho",
                "esperado": "A", "peso": grade_weight,
            }))
    return config.get("formula", "aritmetica"), criteria


def simulate(profile: dict, opportunity: dict, *, assessment: dict | None = None) -> dict:
    formula, scored = evaluate_additional_criteria(profile, opportunity)
    if assessment is None:
        assessment = eligibility(profile, opportunity)
    required = [{**criterion, "peso": 0, "pontos_obtidos": 0.0} for criterion in assessment["criterios"]]
    criteria = required + scored
    missing = bool(assessment["ausentes"])
    incomplete = assessment["situacao"] == "incompleta"
    eligible = assessment["situacao"] == "elegivel"
    weights = [Fraction(str(c.get("peso", 0))) if formula == "ponderada" else Fraction(1) for c in scored]
    points = [item_weight * c["percentual"] / 100 for c, item_weight in zip(scored, weights)]
    weight = sum(weights, Fraction(0))
    obtained = sum(points, Fraction(0))
    raw = obtained * 100 / weight if weight else None
    calculation = ""
    if raw is not None:
        if formula == "geometrica":
            scores = [c["percentual"] for c in scored]
            mean = exp(fsum(map(log, scores)) / len(scores)) if all(scores) else 0
            raw = Fraction(str(mean))
            calculation = f"Raiz de ordem {len(scores)} de ({' × '.join(str(s) for s in scores)})"
        elif formula == "aritmetica":
            calculation = f"({' + '.join(str(c['percentual']) for c in scored)}) ÷ {len(scored)}"
        else:
            terms = ' + '.join(f"{c['percentual']}×{item_weight:g}" for c, item_weight in zip(scored, weights))
            calculation = f"({terms}) ÷ {weight:g}"
    index = None if missing or raw is None else int(raw + Fraction(1, 2))
    for criterion, item_weight, item_points in zip(scored, weights, points):
        criterion["peso"] = float(item_weight)
        criterion["pontos_obtidos"] = float(item_points)
        if weight and formula != "geometrica":
            criterion["contribuicao_percentual"] = int(item_points * 10000 / weight + Fraction(1, 2)) / 100
    status = "incompleta" if incomplete else "compativel" if eligible else "incompativel"
    label = {"incompleta": "Avaliação incompleta", "compativel": "Elegível",
             "incompativel": "Requisito obrigatório não atendido"}[status]
    return {"situacao": status, "estado": label, "indice": index,
            "incompleta": incomplete, "elegivel": eligible,
            "candidatura_habilitada": eligible, "completar_perfil": missing,
            "peso_total": float(weight), "pontos_obtidos": float(obtained),
            "formula": formula, "calculo": calculation,
            "criterios": criteria,
            "atendidos": [c for c in criteria if c["estado"] == "atendido"],
            "nao_atendidos": [c for c in criteria if c["estado"] == "não atendido"],
            "ausentes": [c for c in criteria if c["estado"] == "ausente"]}

