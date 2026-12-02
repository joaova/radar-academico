"""Regras puras de UC01/UC02. Não importa FastAPI, Pydantic ou SQLite."""

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from math import prod
import unicodedata
from zoneinfo import ZoneInfo

LANGUAGE_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
GRADE_POINTS = {"A": 100, "B": 80, "C": 60, "D": 0, "FF": 0}
ACADEMIC_LEVELS = ("graduação", "pós-graduação")
LANGUAGES = ("Inglês", "Espanhol", "Francês", "Alemão", "Italiano", "Português")
AREAS = (
    "Engenharia e Tecnologia", "Ciências Exatas e Computação",
    "Negócios, Gestão e Finanças", "Ciências Sociais e Relações Internacionais",
    "Saúde e Bioeconomia",
)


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
    value = criterion_value(profile, opportunity, criterion)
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


def additional_criteria(opportunity: dict) -> tuple[str, list[dict]]:
    config = opportunity.get("compatibilidade")
    if config is None:
        return "ponderada", [c for c in opportunity["requisitos"] if not c["obrigatorio"]]
    criteria = []
    for item in config["criterios"]:
        common = {"obrigatorio": False, "rotulo": item["rotulo"]}
        if item["tipo"] == "area":
            criteria.append({**common, "campo": "experiencia", "esperado": "Sim",
                             "peso": item.get("peso", 1)})
        else:
            criteria.extend([
                {**common, "campo": "disciplina", "chave": item["disciplina"],
                 "rotulo": f"{item['rotulo']} · Experiência", "esperado": "Sim",
                 "peso": item.get("pesoExperiencia", 1)},
                {**common, "campo": "desempenho", "chave": item["disciplina"],
                 "rotulo": f"{item['rotulo']} · Desempenho", "esperado": "A",
                 "peso": item.get("pesoDesempenho", 1)},
            ])
    return config["formula"], criteria


def simulate(profile: dict, opportunity: dict, *, assessment: dict | None = None) -> dict:
    formula, additional = additional_criteria(opportunity)
    if assessment is None:
        assessment = eligibility(profile, opportunity)
    required = [{**criterion, "peso": 0, "pontos_obtidos": 0.0} for criterion in assessment["criterios"]]
    scored = [evaluate_criterion(profile, opportunity, criterion) for criterion in additional]
    criteria = required + scored
    missing = bool(assessment["ausentes"])
    incomplete = assessment["situacao"] == "incompleta"
    eligible = assessment["situacao"] == "elegivel"
    if formula != "ponderada":
        for criterion in scored:
            criterion["peso"] = 1
            criterion["pontos_obtidos"] = criterion["percentual"] / 100
    weight = sum(Decimal(str(c.get("peso", 0))) for c in scored)
    obtained = sum(Decimal(str(c["pontos_obtidos"])) for c in scored)
    raw = obtained * 100 / weight if weight else None
    calculation = ""
    if raw is not None:
        if formula == "geometrica":
            scores = [c["percentual"] for c in scored]
            raw = Decimal(str(prod(score / 100 for score in scores) ** (1 / len(scores)) * 100))
            calculation = f"Raiz de ordem {len(scores)} de ({' × '.join(str(s) for s in scores)})"
        elif formula == "aritmetica":
            calculation = f"({' + '.join(str(c['percentual']) for c in scored)}) ÷ {len(scored)}"
        else:
            terms = ' + '.join(f"{c['percentual']}×{c['peso']:g}" for c in scored)
            calculation = f"({terms}) ÷ {weight:g}"
    index = None if missing or raw is None else int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    for criterion in criteria:
        criterion["contribuicao_percentual"] = (
            float((Decimal(str(criterion["pontos_obtidos"])) * 100 / weight)
                  .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if weight and formula != "geometrica" else 0
        )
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

