"""Integração HTTP in-process. Necessita requirements-dev.txt; não abre portas."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest

try:
    from fastapi.testclient import TestClient
except ModuleNotFoundError as error:
    if error.name not in ("fastapi", "httpx"):
        raise
    raise unittest.SkipTest("Instale requirements-dev.txt para executar a integração HTTP.") from error

from app.config import Settings
from app.main import create_app
from app.seed import seed_catalog
from tests.helpers import complete_profile, school_transcript_pdf


class ApiTests(unittest.TestCase):
    def app_settings(self, path):
        return Settings(database_path=path, database_url=None, require_postgres=False)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.client = self.enterContext(TestClient(create_app(self.app_settings(
            Path(directory.name) / "http.sqlite3",
        ))))
        self.user = self.client.post("/api/auth/cadastro", json={
            "nome": "Aluno", "email": "aluno@example.com", "senha": "senha-segura",
        }).json()
        token = self.client.post("/api/auth/login", json={
            "email": "aluno@example.com", "senha": "senha-segura",
        }).json()["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}

    def get(self, path, **kwargs):
        return self.client.get(path, headers=self.headers, **kwargs)

    def post(self, path, **kwargs):
        return self.client.post(path, headers=self.headers, **kwargs)

    def upload_transcript(self, files=None):
        if files is None:
            files = {"arquivo": ("histórico.pdf", school_transcript_pdf(), "application/pdf")}
        return self.client.put("/api/perfil/historico-escolar", headers=self.headers, files=files)

    def test_openapi_health_and_authentication_required(self):
        self.assertEqual(self.client.get("/api/saude").status_code, 200)
        self.assertEqual(self.client.get("/openapi.json").status_code, 200)
        for path in ("/api/perfil", "/api/oportunidades", "/api/oportunidades/filtros", "/api/simulacoes"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_registration_validation_duplicate_and_password_not_exposed(self):
        response = self.client.post("/api/auth/cadastro", json={
            "nome": "Outro", "email": " ALUNO@EXAMPLE.COM ", "senha": "senha-segura",
        })
        self.assertEqual(response.status_code, 409)
        response = self.client.post("/api/auth/cadastro", json={
            "nome": "Outro", "email": "invalido", "senha": "123",
        })
        self.assertEqual(response.status_code, 422)
        self.assertNotIn('"input"', response.text)
        self.assertNotIn("senha_hash", self.get("/api/auth/me").text)

    def test_login_logout_and_invalid_password(self):
        response = self.client.post("/api/auth/login", json={
            "email": "aluno@example.com", "senha": "senha-errada",
        })
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.post("/api/auth/logout").status_code, 204)
        self.assertEqual(self.get("/api/perfil").status_code, 401)

    def test_combined_filters_and_details(self):
        response = self.get("/api/oportunidades", params={
            "busca": "italia", "regiao": "europa", "area": "Engenharia e Tecnologia", "idioma": "Inglês",
            "nivel": "graduação", "bolsa": "sem bolsa", "min": 6, "max": 6,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total"], 1)
        self.assertEqual(response.json()["itens"][0]["id"], "milano")
        details = self.get("/api/oportunidades/milano")
        self.assertEqual(details.status_code, 200)
        self.assertEqual((details.json()["bolsa"], details.json()["beneficio"]), ("Sem bolsa", "Sem bolsa"))
        options = self.get("/api/oportunidades/filtros")
        self.assertEqual(options.status_code, 200)
        self.assertEqual(options.json()["bolsa"], ["Sem bolsa", "Bolsa parcial", "Bolsa integral"])
        self.assertEqual(options.json()["regiao"], ["Europa", "América do Sul", "América do Norte", "Ásia", "África", "Oceania"])
        self.assertNotIn("pais", options.json())

    def test_region_migration_preserves_and_classifies_existing_opportunities(self):
        database = self.client.app.state.database
        with database.connect() as connection:
            connection.execute("ALTER TABLE oportunidades DROP COLUMN regiao")
        database.initialize()
        database.initialize()

        result = self.get("/api/oportunidades", params={"regiao": "america do norte"}).json()
        self.assertEqual([item["id"] for item in result["itens"]], ["demo-compatibilidade"])
        detail = self.get("/api/oportunidades/milano").json()
        self.assertEqual((detail["pais"], detail["regiao"]), ("Itália", "Europa"))
        self.assertEqual(self.get("/api/oportunidades").json()["total"], 8)

    def test_catalog_filters_exact_proficiency_and_region(self):
        cases = (
            ({"proficiencia": "b2"}, {"milano", "paris", "estocolmo", "coimbra"}),
            ({"regiao": "Europa", "proficiencia": "B1"}, {"salamanca"}),
            ({"regiao": "América do Norte", "proficiencia": "B1"}, {"demo-compatibilidade"}),
            ({"regiao": "Europa", "proficiencia": "B2", "idioma": "Inglês", "busca": "Itália"}, {"milano"}),
            ({"regiao": "Europa", "proficiencia": "B2", "busca": "Canadá"}, set()),
            ({"regiao": "Oceania"}, set()),
        )
        for params, expected in cases:
            with self.subTest(params=params):
                response = self.get("/api/oportunidades", params=params)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual({item["id"] for item in response.json()["itens"]}, expected)

    def test_migrate_monthly_aid_in_existing_catalog(self):
        database = self.client.app.state.database
        with database.connect() as connection:
            connection.execute("UPDATE oportunidades SET bolsa = ?, beneficio = ? WHERE id = 'milano'",
                               ("Auxílio mensal", "€ 850/mês"))
        database.initialize()
        database.initialize()

        expected = {
            "Sem bolsa": {"estocolmo", "milano", "salamanca"},
            "Bolsa parcial": {"demo-compatibilidade", "demo-extensao"},
            "Bolsa integral": {"coimbra", "munique", "paris"},
        }
        for scholarship, identifiers in expected.items():
            with self.subTest(scholarship=scholarship):
                response = self.get("/api/oportunidades", params={"bolsa": scholarship})
                self.assertEqual(response.status_code, 200)
                self.assertEqual({item["id"] for item in response.json()["itens"]}, identifiers)
        self.assertEqual(self.get("/api/oportunidades/milano").json()["beneficio"], "Sem bolsa")

    def test_unknown_filter_is_not_silently_ignored(self):
        for params in ({"orientador": "Fulano"}, {"pais": "Portugal"}):
            response = self.get("/api/oportunidades", params=params)
            self.assertEqual(response.status_code, 422)
            self.assertIn("Critério de busca não disponível", response.json()["mensagem"])

    def test_empty_results_and_reset(self):
        cases = (
            ({"busca": "Japão"}, "Tente outro termo de busca"),
            ({"regiao": "Ásia", "idioma": "Espanhol"}, "Altere ou remova algum filtro"),
            ({"min": 24}, "Altere ou remova algum filtro"),
            ({"busca": "Extensão Universitária", "bolsa": "Bolsa integral"},
             "Altere o termo pesquisado ou ajuste os filtros selecionados"),
        )
        for params, guidance in cases:
            with self.subTest(params=params):
                response = self.get("/api/oportunidades", params=params)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["total"], 0)
                self.assertEqual(result["itens"], [])
                self.assertIn(guidance, result["mensagem"])
                self.assertIn("a universidade de destino, o título do edital, a cidade e o país", result["mensagem"])
                if not params.get("busca"):
                    self.assertNotIn("Altere o termo pesquisado", result["mensagem"])

        result = self.get("/api/oportunidades").json()
        self.assertEqual(result["total"], 8)
        self.assertIsNone(result["mensagem"])

    def test_search_matches_university_title_city_and_country_with_structured_filters(self):
        cases = (
            ({"busca": "Politecnico di Milano"}, "milano"),
            ({"busca": "extensao universitaria"}, "demo-extensao"),
            ({"busca": "Porto"}, "demo-extensao"),
            ({"busca": "extensao universitaria portugal", "regiao": "Europa", "bolsa": "Bolsa parcial", "min": 12},
             "demo-extensao"),
            ({"busca": "França"}, "paris"),
        )
        for params, expected in cases:
            with self.subTest(params=params):
                response = self.get("/api/oportunidades", params=params)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual([item["id"] for item in result["itens"]], [expected])
                self.assertIsNone(result["mensagem"])

    def test_invalid_duration_and_pagination(self):
        for params in ({"min": 12, "max": 6}, {"min": 0}, {"min": "seis"}, {"limite": 101}):
            with self.subTest(params=params):
                self.assertEqual(self.get("/api/oportunidades", params=params).status_code, 422)

    def test_profile_validation_and_counts(self):
        response = self.client.put("/api/perfil", headers=self.headers, json=complete_profile(i3=11))
        self.assertEqual(response.status_code, 422)
        response = self.client.put("/api/perfil", headers=self.headers, json=complete_profile(
            creditos=None, creditos_concluidos=40, creditos_totais=100,
        ))
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["creditos_percentual"], 40)

    def test_incomplete_profile_cannot_simulate_until_eligible(self):
        path = "/api/oportunidades/milano/simulacoes"
        blocked = self.post(path)
        self.assertEqual(blocked.status_code, 409, blocked.text)
        self.assertEqual(blocked.json()["codigo"], "avaliacao_incompleta")
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 0)
        response = self.client.put("/api/perfil", headers=self.headers, json=complete_profile())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.upload_transcript().status_code, 200)
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 0)
        start = perf_counter()
        simulated = self.post(path)
        self.assertEqual(simulated.status_code, 201, simulated.text)
        self.assertLess(perf_counter() - start, 3)
        self.assertEqual(simulated.json()["indice"], 0)
        self.assertTrue(simulated.json()["candidatura_habilitada"])
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 1)

    def test_simulation_rechecks_eligibility_when_profile_changes(self):
        path = "/api/oportunidades/milano/simulacoes"
        self.client.put("/api/perfil", headers=self.headers, json=complete_profile())
        self.assertEqual(self.upload_transcript().status_code, 200)
        saved = self.post(path)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(self.get("/api/oportunidades/milano/elegibilidade").json()["situacao"], "elegivel")
        for changes in ({"i3": 6.5}, {"i3": 6.5, "idiomas": {}}):
            with self.subTest(changes=changes):
                self.client.put("/api/perfil", headers=self.headers, json=complete_profile(**changes))
                blocked = self.post(path)
                self.assertEqual(blocked.status_code, 409, blocked.text)
                self.assertEqual(blocked.json()["codigo"], "nao_elegivel")
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 1)
        result = saved.json()
        self.assertEqual(self.get(f"/api/simulacoes/{result['id']}").json(), result)

    def test_eligibility_reads_saved_profile_without_changing_it_or_creating_history(self):
        path = "/api/oportunidades/milano/elegibilidade"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.get(path).json()["situacao"], "incompleta")
        profile = complete_profile(nome="Meu perfil", disciplinas=["Aprendizado de Máquina"],
                                   conceitos={"Aprendizado de Máquina": "B"})
        self.client.put("/api/perfil", headers=self.headers, json={**profile, "i3": 6.5})
        mixed = self.get(path).json()
        self.assertEqual(mixed["situacao"], "nao_elegivel")
        self.assertEqual([c["campo"] for c in mixed["nao_atendidos"]], ["i3"])
        self.assertIn("6.5", mixed["nao_atendidos"][0]["justificativa"])
        self.assertEqual([c["campo"] for c in mixed["ausentes"]], ["documento"])
        self.client.put("/api/perfil", headers=self.headers, json=profile)
        self.assertEqual(self.upload_transcript().status_code, 200)
        before = self.get("/api/perfil").json()
        self.assertEqual(self.get("/api/oportunidades/milano").status_code, 200)
        eligibility = self.get(path)
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        self.assertEqual(eligibility.json()["situacao"], "elegivel")
        self.assertEqual(self.get("/api/perfil").json(), before)
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 0)
        self.client.put("/api/perfil", headers=self.headers, json={**profile, "i3": 6.5})
        self.assertEqual(self.get(path).json()["situacao"], "nao_elegivel")
        self.assertEqual(self.get("/api/oportunidades/inexistente/elegibilidade").status_code, 404)

    def test_real_grades_persist_and_saved_result_survives_profile_changes_and_login(self):
        subject = "Introdução ao Aprendizado de Máquina"
        profile = complete_profile(experiencias=["Engenharia e Tecnologia"],
                                   disciplinas=[subject], conceitos={subject: "B"})
        response = self.client.put("/api/perfil", headers=self.headers, json=profile)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.upload_transcript().status_code, 200)
        saved = self.post("/api/oportunidades/milano/simulacoes").json()
        self.assertEqual(saved["indice"], 97)
        self.assertEqual(saved["formula"], "ponderada")
        self.assertEqual(saved["perfil_snapshot"]["conceitos"], profile["conceitos"])
        performance = next(c for c in saved["criterios"] if c["campo"] == "desempenho")
        self.assertEqual((performance["disciplina_cursada"], performance["valor"], performance["percentual"]),
                         (subject, "B", 80))
        self.client.put("/api/perfil", headers=self.headers,
                        json={**profile, "conceitos": {subject: "D"}})
        self.assertEqual(self.post("/api/oportunidades/milano/simulacoes").json()["indice"], 83)
        self.assertEqual(self.get(f"/api/simulacoes/{saved['id']}").json(), saved)
        self.assertEqual(self.post("/api/auth/logout").status_code, 204)
        token = self.client.post("/api/auth/login", json={"email": "aluno@example.com", "senha": "senha-segura"}).json()["access_token"]
        self.headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.get("/api/perfil").json()["conceitos"], {subject: "D"})
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 2)
        self.assertEqual(self.get(f"/api/simulacoes/{saved['id']}").json(), saved)

    def test_seed_updates_existing_related_subjects_preserving_edited_settings(self):
        database = self.client.app.state.database
        path = "/api/oportunidades/milano"
        old = self.get(path).json()
        config = old["compatibilidade"]
        subject = next(c for c in config["criterios"] if c["tipo"] == "disciplina")
        subject.pop("disciplinas_relacionadas")
        subject["pesoExperiencia"] = 7
        config["formula"] = "geometrica"
        with database.connect() as connection:
            connection.execute("UPDATE oportunidades SET compatibilidade = ?, titulo = ? WHERE id = ?",
                               (json.dumps(config), "Título personalizado", "milano"))
        seed_catalog(database)
        updated = self.get(path).json()
        self.assertEqual(updated["data_limite"], old["data_limite"])
        self.assertEqual(updated["titulo"], "Título personalizado")
        self.assertEqual(updated["compatibilidade"]["formula"], "geometrica")
        subject["disciplinas_relacionadas"] = ["Introdução ao Aprendizado de Máquina"]
        self.assertEqual(updated["compatibilidade"], config)

        subject["disciplinas_relacionadas"] = ["Disciplina escolhida localmente"]
        with database.connect() as connection:
            connection.execute("UPDATE oportunidades SET compatibilidade = ? WHERE id = ?",
                               (json.dumps(config), "milano"))
        seed_catalog(database)
        self.assertEqual(self.get(path).json()["compatibilidade"], config)

    def test_eligibility_history_records_all_states_independently_of_simulations(self):
        path = "/api/oportunidades/milano/elegibilidade"
        history = "/api/avaliacoes-elegibilidade"
        self.assertEqual(self.client.post(path).status_code, 401)
        self.assertEqual(self.client.get(history).status_code, 401)
        self.assertEqual(self.get(path).json()["situacao"], "incompleta")
        self.assertEqual(self.get(history).json()["total"], 0)

        incomplete = self.post(path)
        self.assertEqual(incomplete.status_code, 201, incomplete.text)
        self.assertEqual(incomplete.json()["situacao"], "incompleta")
        self.assertTrue(incomplete.json()["ausentes"])

        profile = complete_profile()
        self.client.put("/api/perfil", headers=self.headers, json={**profile, "i3": 6.5})
        ineligible = self.post(path)
        self.assertEqual(ineligible.status_code, 201, ineligible.text)
        self.assertEqual(ineligible.json()["situacao"], "nao_elegivel")
        self.assertTrue(ineligible.json()["nao_atendidos"])
        self.assertTrue(ineligible.json()["ausentes"])

        self.client.put("/api/perfil", headers=self.headers, json=profile)
        self.assertEqual(self.upload_transcript().status_code, 200)
        eligible = self.post(path)
        self.assertEqual(eligible.status_code, 201, eligible.text)
        self.assertEqual(eligible.json()["situacao"], "elegivel")
        self.assertEqual(self.get("/api/simulacoes").json()["total"], 0)

        saved = [eligible.json(), ineligible.json(), incomplete.json()]
        self.assertEqual(self.get(history).json()["itens"], saved)
        page = self.get(history, params={"limite": 1, "offset": 1}).json()
        self.assertEqual(page["total"], 3)
        self.assertEqual(page["itens"], [ineligible.json()])
        simulation = self.post("/api/oportunidades/milano/simulacoes")
        self.assertEqual(simulation.status_code, 201, simulation.text)
        self.assertEqual(self.get(history).json()["itens"], saved)

        database = self.client.app.state.database
        with database.connect() as connection:
            connection.execute("UPDATE oportunidades SET ativa = 0 WHERE id = ?", ("milano",))
        self.assertEqual(self.post(path).status_code, 409)
        self.assertEqual(self.get(history).json()["itens"], saved)

        account = {"email": "outra-avaliacao@example.com", "senha": "outra-senha"}
        self.client.post("/api/auth/cadastro", json={"nome": "Outra", **account})
        token = self.client.post("/api/auth/login", json=account).json()["access_token"]
        self.assertEqual(self.client.get(history, headers={"Authorization": f"Bearer {token}"}).json()["itens"], [])

    def test_transcript_is_private_and_required_by_presence(self):
        document = "/api/perfil/historico-escolar"
        eligibility = "/api/oportunidades/milano/elegibilidade"
        self.assertEqual(self.client.get(document).status_code, 401)
        self.assertEqual(self.get(document).status_code, 404)
        self.assertEqual(self.client.put("/api/perfil", headers=self.headers, json=complete_profile()).status_code, 200)
        self.assertEqual(self.get(eligibility).json()["situacao"], "incompleta")
        self.assertEqual(self.upload_transcript({"arquivo": ("falso.pdf", b"nao e um PDF", "application/pdf")}).status_code, 422)
        self.assertEqual(self.get(document).status_code, 404)

        upload = self.upload_transcript()
        self.assertEqual(upload.status_code, 200, upload.text)
        self.assertEqual(self.get("/api/perfil").json()["historico_escolar"], "histórico.pdf")
        self.assertEqual(self.get(eligibility).json()["situacao"], "elegivel")
        download = self.get(document)
        self.assertEqual(download.content, school_transcript_pdf())
        self.assertEqual(download.headers["content-type"], "application/pdf")
        self.assertIn("attachment", download.headers["content-disposition"])
        self.assertEqual(download.headers["cache-control"], "no-store")

        rejected = self.upload_transcript({"arquivo": ("histórico.txt", school_transcript_pdf(), "text/plain")})
        self.assertEqual(rejected.status_code, 422)
        self.assertEqual(rejected.json()["codigo"], "historico_invalido")
        oversized = self.upload_transcript({"arquivo": ("grande.pdf", bytes(10 * 1024 * 1024 + 1), "application/pdf")})
        self.assertEqual(oversized.status_code, 413)
        self.assertEqual(self.get(document).content, school_transcript_pdf())
        replacement = self.upload_transcript({"arquivo": ("novo.pdf", school_transcript_pdf() + b"\n", "application/pdf")})
        self.assertEqual(replacement.status_code, 200, replacement.text)
        self.assertEqual(self.get(document).content, school_transcript_pdf() + b"\n")

        other_account = {"email": "segundo@example.com", "senha": "outra-senha"}
        self.client.post("/api/auth/cadastro", json={"nome": "Outro", **other_account})
        token = self.client.post("/api/auth/login", json=other_account).json()["access_token"]
        other_headers = {"Authorization": f"Bearer {token}"}
        self.assertEqual(self.client.get(document, headers=other_headers).status_code, 404)
        self.assertIsNone(self.client.get("/api/perfil", headers=other_headers).json()["historico_escolar"])

    def test_extension_hours_tell_absence_from_insufficient_hours(self):
        path = "/api/oportunidades/demo-extensao/elegibilidade"
        simulation = "/api/oportunidades/demo-extensao/simulacoes"
        self.assertEqual(self.upload_transcript().status_code, 200)

        cases = (
            (8, None, "incompleta", "ausente"),
            (6.5, None, "nao_elegivel", "ausente"),
            (8, 0, "nao_elegivel", "não atendido"),
            (8, 99.5, "nao_elegivel", "não atendido"),
            (8, 100, "elegivel", "atendido"),
        )
        for i3, hours, status, criterion_state in cases:
            with self.subTest(i3=i3, hours=hours):
                profile = complete_profile(i3=i3, horas_extensao=hours)
                if hours is None:
                    del profile["horas_extensao"]
                updated = self.client.put("/api/perfil", headers=self.headers, json=profile)
                self.assertEqual(updated.status_code, 200, updated.text)
                self.assertEqual(self.get("/api/perfil").json()["horas_extensao"], hours)
                checked = self.post(path)
                self.assertEqual(checked.status_code, 201, checked.text)
                result = checked.json()
                self.assertEqual(result["situacao"], status)
                criterion = next(c for c in result["criterios"] if c["campo"] == "horas_extensao")
                self.assertEqual(criterion["esperado"], 100)
                self.assertEqual(criterion["valor"], hours)
                self.assertEqual(criterion["estado"], criterion_state)
                if i3 < 7:
                    self.assertEqual([c["campo"] for c in result["nao_atendidos"]], ["i3"])
                    self.assertEqual([c["campo"] for c in result["ausentes"]], ["horas_extensao"])
                if status != "elegivel":
                    self.assertEqual(self.post(simulation).status_code, 409)

        self.assertEqual(self.get("/api/simulacoes").json()["total"], 0)
        self.assertEqual(self.get("/api/avaliacoes-elegibilidade").json()["total"], len(cases))
        simulated = self.post(simulation)
        self.assertEqual(simulated.status_code, 201, simulated.text)
        self.assertEqual(simulated.json()["perfil_snapshot"]["horas_extensao"], 100)
        self.assertEqual(simulated.json()["indice"], 0)

    def test_other_user_cannot_read_saved_simulation(self):
        self.client.put("/api/perfil", headers=self.headers, json=complete_profile())
        self.assertEqual(self.upload_transcript().status_code, 200)
        identifier = self.post("/api/oportunidades/milano/simulacoes").json()["id"]
        self.client.post("/api/auth/cadastro", json={
            "nome": "Outra", "email": "outra@example.com", "senha": "outra-senha",
        })
        token = self.client.post("/api/auth/login", json={
            "email": "outra@example.com", "senha": "outra-senha",
        }).json()["access_token"]
        response = self.client.get(f"/api/simulacoes/{identifier}", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(response.status_code, 404)

    def test_missing_opportunity_and_simulation(self):
        self.assertEqual(self.get("/api/oportunidades/inexistente").status_code, 404)
        self.assertEqual(self.post("/api/oportunidades/inexistente/simulacoes").status_code, 404)
        self.assertEqual(self.get("/api/simulacoes/inexistente").status_code, 404)

    def test_cors_for_local_frontend(self):
        response = self.client.options("/api/perfil", headers={
            "Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "Authorization,Content-Type",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "http://127.0.0.1:8000")


if __name__ == "__main__":
    unittest.main()

