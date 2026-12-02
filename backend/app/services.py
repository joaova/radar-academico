"""Casos de uso e transações; a camada HTTP somente adapta entrada/saída."""

from datetime import datetime, timedelta, timezone
import re
import sqlite3
from uuid import uuid4

from psycopg.errors import UniqueViolation

from .domain import credit_percentage, is_active, normalize, simulate, eligibility
from .errors import ApplicationError
from .repository import CATALOG_DURATION_FILTERS, CATALOG_EXACT_FILTERS, Repository
from .security import create_token, hash_password, token_digest, verify_password

MAX_TRANSCRIPT_BYTES = 10 * 1024 * 1024


def utc_now():
    return datetime.now(timezone.utc)


def public_user(user):
    return {key: user[key] for key in ("id", "nome", "email", "criado_em")}


def _empty_catalog_message(filters):
    has_text = bool(normalize(filters.get("busca", "")))
    has_filters = any(filters.get(field) for field in CATALOG_EXACT_FILTERS) or any(
        filters.get(field) is not None for field, _ in CATALOG_DURATION_FILTERS
    )
    search_scope = "A busca por palavras-chave considera a universidade de destino, o título do edital, a cidade e o país."
    if has_text and has_filters:
        return f"{search_scope} Altere o termo pesquisado ou ajuste os filtros selecionados."
    if has_text:
        return f"{search_scope} Tente outro termo de busca."
    if has_filters:
        return f"Altere ou remova algum filtro para ampliar os resultados. {search_scope}"
    return "Não há editais ativos disponíveis no momento."


class AuthService:
    def __init__(self, database, session_hours=8):
        self.database = database
        self.session_hours = session_hours

    def register(self, name, email, password):
        user = {"id": str(uuid4()), "nome": name, "email": email,
                "senha_hash": hash_password(password), "criado_em": utc_now().isoformat()}
        profile = {"nome": name, "curso": None, "area": None,
                   "nivel": None, "i3": None, "creditos": None,
                   "creditos_concluidos": None, "creditos_totais": None,
                   "idiomas": {}, "experiencias": None, "horas_extensao": None,
                   "disciplinas": None, "conceitos": {}, "documentos": {}}
        try:
            with self.database.connect() as connection:
                Repository(connection).register(user, profile)
        except (sqlite3.IntegrityError, UniqueViolation) as error:
            duplicate_email = (error.diag.constraint_name == "usuarios_email_key"
                               if isinstance(error, UniqueViolation) else "usuarios.email" in str(error))
            if not duplicate_email:
                raise
            raise ApplicationError(409, "email_cadastrado", "Este e-mail já está cadastrado.") from error
        return public_user(user)

    def login(self, email, password):
        with self.database.connect() as connection:
            user = Repository(connection).user_by_email(email)
        # Executa a função de derivação também para e-mails não cadastrados.
        if user is None:
            hash_password(password)
        if user is None or not verify_password(password, user["senha_hash"]):
            raise ApplicationError(401, "credenciais_invalidas", "E-mail ou senha inválidos.")
        token = create_token()
        now = utc_now()
        expiration = (now + timedelta(hours=self.session_hours)).isoformat()
        with self.database.connect() as connection:
            Repository(connection).add_session(token_digest(token), user["id"], expiration, now.isoformat())
        return {"access_token": token, "token_type": "bearer", "expira_em": expiration,
                "usuario": public_user(user)}

    def authenticate(self, token):
        if not token or len(token) > 200:
            raise ApplicationError(401, "nao_autenticado", "Faça login para acessar este recurso.")
        with self.database.connect() as connection:
            user = Repository(connection).session_user(token_digest(token), utc_now().isoformat())
        if user is None:
            raise ApplicationError(401, "sessao_invalida", "Sessão inválida ou expirada. Faça login novamente.")
        return public_user(user)

    def logout(self, token):
        with self.database.connect() as connection:
            Repository(connection).revoke_session(token_digest(token))


class RadarService:
    def __init__(self, database):
        self.database = database

    def get_profile(self, user_id):
        with self.database.connect() as connection:
            found = Repository(connection).profile(user_id)
        if found is None:
            raise ApplicationError(404, "perfil_inexistente", "Perfil não encontrado.")
        profile = found["dados"]
        return {**profile, "usuario_id": user_id, "atualizado_em": found["atualizado_em"],
                "creditos_percentual": credit_percentage(profile)}

    def update_profile(self, user_id, profile):
        with self.database.connect() as connection:
            repository = Repository(connection)
            if repository.profile(user_id) is None:
                raise ApplicationError(404, "perfil_inexistente", "Perfil não encontrado.")
            repository.update_profile(user_id, profile, utc_now().isoformat())
        return self.get_profile(user_id)

    def save_school_transcript(self, user_id, filename, content):
        if len(content) > MAX_TRANSCRIPT_BYTES:
            raise ApplicationError(413, "historico_muito_grande", "Envie um PDF de até 10 MB.")
        name = filename.replace("\\", "/").rsplit("/", 1)[-1]
        name = "".join(character for character in name if character.isprintable()).strip()
        trailer = re.search(rb"startxref\s+([0-9]{1,10})\s+%%EOF[\x00\t\n\x0c\r ]*\Z", content[-1024:])
        offset = int(trailer[1]) if trailer else len(content)
        if (not name.lower().endswith(".pdf") or not re.match(rb"%PDF-[0-9]\.[0-9][\r\n]", content)
                or not re.match(rb"(?:xref\s|[0-9]+\s+[0-9]+\s+obj\s)", content[offset:offset + 64])):
            raise ApplicationError(422, "historico_invalido", "Selecione um histórico escolar em formato PDF.")
        name = (name[:-4][:196].strip() or "historico-escolar") + ".pdf"
        with self.database.connect() as connection:
            if not Repository(connection).save_school_transcript(user_id, name, content):
                raise ApplicationError(404, "perfil_inexistente", "Perfil não encontrado.")
        return name

    def school_transcript(self, user_id):
        with self.database.connect() as connection:
            transcript = Repository(connection).school_transcript(user_id)
        if transcript is None:
            raise ApplicationError(404, "historico_inexistente", "Seu perfil ainda não tem um histórico escolar anexado.")
        return transcript

    def catalog(self, filters):
        with self.database.connect() as connection:
            items, total = Repository(connection).catalog(filters)
        return {"itens": items, "total": total, "limite": filters.get("limite", 20),
                "offset": filters.get("offset", 0), "mensagem": None if total else _empty_catalog_message(filters)}

    def filter_options(self):
        with self.database.connect() as connection:
            return Repository(connection).filter_options()

    @staticmethod
    def require_active(opportunity):
        if opportunity is None:
            raise ApplicationError(404, "edital_inexistente", "Edital não encontrado.")
        if not is_active(opportunity):
            raise ApplicationError(409, "edital_indisponivel", "Este edital está inativo ou com inscrições encerradas.")
        return opportunity

    def opportunity(self, identifier):
        with self.database.connect() as connection:
            return self.require_active(Repository(connection).opportunity(identifier))

    def _assessment_context(self, repository, user_id, opportunity_id):
        opportunity = self.require_active(repository.opportunity(opportunity_id))
        found = repository.profile(user_id)
        if found is None:
            raise ApplicationError(404, "perfil_inexistente", "Perfil não encontrado.")
        return opportunity, found["dados"]

    def simulate(self, user_id, opportunity_id):
        with self.database.connect() as connection:
            repository = Repository(connection)
            opportunity, profile = self._assessment_context(repository, user_id, opportunity_id)
            assessment = eligibility(profile, opportunity)
            if assessment["situacao"] == "nao_elegivel":
                raise ApplicationError(409, "nao_elegivel",
                                       "Você não está elegível para este edital. Verifique a elegibilidade para consultar os motivos.")
            if assessment["situacao"] == "incompleta":
                raise ApplicationError(409, "avaliacao_incompleta",
                                       "Complete as informações obrigatórias do perfil e verifique a elegibilidade antes de simular.")
            result = simulate(profile, opportunity, assessment=assessment)
            identifier = str(uuid4())
            repository.save_simulation(identifier, user_id, opportunity_id, utc_now().isoformat(),
                                       result, profile, opportunity)
            return repository.simulation(identifier, user_id)

    def eligibility(self, user_id, opportunity_id):
        with self.database.connect() as connection:
            opportunity, profile = self._assessment_context(Repository(connection), user_id, opportunity_id)
            return {**eligibility(profile, opportunity), "perfil_snapshot": profile}

    def record_eligibility(self, user_id, opportunity_id):
        with self.database.connect() as connection:
            repository = Repository(connection)
            opportunity, profile = self._assessment_context(repository, user_id, opportunity_id)
            data = eligibility(profile, opportunity)
            status = data.pop("situacao")
            data.update(universidade=opportunity["universidade"], titulo=opportunity["titulo"])
            identifier = str(uuid4())
            now = utc_now().isoformat()
            repository.save_eligibility(identifier, user_id, opportunity_id, now, status, data)
            return {**data, "id": identifier, "oportunidade_id": opportunity_id, "criado_em": now, "situacao": status}

    def eligibility_history(self, user_id, pagination):
        with self.database.connect() as connection:
            items, total = Repository(connection).eligibility_history(user_id, pagination["limite"], pagination["offset"])
        return {"itens": items, "total": total, **pagination}

    def simulation(self, user_id, identifier):
        with self.database.connect() as connection:
            result = Repository(connection).simulation(identifier, user_id)
        if result is None:
            raise ApplicationError(404, "simulacao_inexistente", "Simulação não encontrada.")
        return result

    def history(self, user_id, pagination):
        with self.database.connect() as connection:
            items, total = Repository(connection).history(user_id, pagination["limite"], pagination["offset"])
        return {"itens": items, "total": total, **pagination}

