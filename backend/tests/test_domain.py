from copy import deepcopy
from datetime import timedelta
import unittest

from app.domain import credit_percentage, is_active, simulate, today
from tests.helpers import complete_profile as profile_input, opportunity


def complete_profile(**changes):
    return {**profile_input(), "historico_escolar": "historico-escolar.pdf", **changes}


class SimulationTests(unittest.TestCase):
    """SIM01–SIM06/SIM10; seção 8.1 do planejamento."""

    def test_all_criteria_met_gives_100(self):
        edital = opportunity()
        result = simulate(complete_profile(experiencias=[edital["area"]],
                                           disciplinas=["Aprendizado de Máquina"],
                                           conceitos={"Aprendizado de Máquina": "A"}), edital)
        self.assertEqual(result["situacao"], "compativel")
        self.assertEqual(result["indice"], 100)
        self.assertTrue(result["candidatura_habilitada"])

    def test_optional_criteria_missing_do_not_block_eligibility(self):
        result = simulate(complete_profile(), opportunity())
        self.assertEqual(result["indice"], 0)
        self.assertEqual(result["situacao"], "compativel")
        self.assertTrue(result["elegivel"])
        criterion = result["nao_atendidos"][0]
        self.assertEqual(criterion["campo"], "experiencia")
        self.assertFalse(criterion["obrigatorio"])

    def test_unreported_optional_experience_is_absent_not_failed(self):
        result = simulate(complete_profile(experiencias=None), opportunity())
        self.assertEqual(result["indice"], 0)
        self.assertTrue(result["elegivel"])
        self.assertEqual(result["ausentes"][0]["campo"], "experiencia")

    def test_missing_required_document(self):
        result = simulate(complete_profile(historico_escolar=None), opportunity())
        self.assertEqual(result["situacao"], "incompleta")
        self.assertIsNone(result["indice"])
        self.assertTrue(result["completar_perfil"])
        self.assertFalse(result["candidatura_habilitada"])
        self.assertIn("Histórico escolar não informado", result["ausentes"][0]["justificativa"])

    def test_missing_language_is_incomplete(self):
        result = simulate(complete_profile(idiomas={}), opportunity())
        self.assertTrue(result["incompleta"])
        self.assertIsNone(result["indice"])

    def test_insufficient_i3_is_incompatible_not_incomplete(self):
        result = simulate(complete_profile(i3=6.5), opportunity())
        self.assertEqual(result["situacao"], "incompativel")
        self.assertFalse(result["incompleta"])
        self.assertFalse(result["completar_perfil"])
        self.assertFalse(result["candidatura_habilitada"])
        self.assertIn("6.5", result["nao_atendidos"][0]["justificativa"])

    def test_academic_level_mismatch(self):
        result = simulate(complete_profile(nivel="pós-graduação"), opportunity())
        self.assertEqual(result["situacao"], "incompativel")
        self.assertEqual(result["nao_atendidos"][0]["campo"], "nivel")

    def test_i3_boundaries(self):
        for value, eligible in ((6.99, False), (7, True), (7.01, True)):
            with self.subTest(i3=value):
                result = simulate(complete_profile(i3=value), opportunity())
                self.assertEqual(result["elegivel"], eligible)

    def test_credit_boundaries(self):
        for value, eligible in ((39.99, False), (40, True), (40.01, True), (100, True), (0, False)):
            with self.subTest(creditos=value):
                result = simulate(complete_profile(creditos=value), opportunity())
                self.assertEqual(result["elegivel"], eligible)
                self.assertFalse(result["incompleta"])

    def test_credit_percentage_from_counts(self):
        for count, eligible in ((39, False), (40, True), (41, True)):
            with self.subTest(concluidos=count):
                profile = complete_profile(creditos=None, creditos_concluidos=count, creditos_totais=100)
                self.assertEqual(credit_percentage(profile), count)
                self.assertEqual(simulate(profile, opportunity())["elegivel"], eligible)

    def test_credit_percentage_not_rounded_before_comparison(self):
        profile = complete_profile(creditos=None, creditos_concluidos=39999, creditos_totais=100000)
        self.assertFalse(simulate(profile, opportunity())["elegivel"])

    def test_language_order_boundaries(self):
        for level, eligible in (("A1", False), ("B1", False), ("B2", True), ("C1", True), ("C2", True)):
            with self.subTest(idioma=level):
                result = simulate(complete_profile(idiomas={"Inglês": level}), opportunity())
                self.assertEqual(result["elegivel"], eligible)

    def test_zero_i3_is_known_not_absent(self):
        result = simulate(complete_profile(i3=0), opportunity())
        self.assertFalse(result["incompleta"])
        self.assertEqual(result["nao_atendidos"][0]["valor"], 0)

    def test_missing_and_failed_required_criteria_keep_both_reasons(self):
        result = simulate(complete_profile(i3=6.5, idiomas={}), opportunity())
        self.assertEqual(result["situacao"], "incompativel")
        self.assertFalse(result["incompleta"])
        self.assertFalse(result["candidatura_habilitada"])
        self.assertTrue(result["completar_perfil"])
        self.assertIsNone(result["indice"])
        self.assertEqual([c["campo"] for c in result["ausentes"] if c["obrigatorio"]], ["idioma"])
        self.assertEqual([c["campo"] for c in result["nao_atendidos"] if c["obrigatorio"]], ["i3"])

    def test_zero_total_weight_has_no_percentage(self):
        edital = opportunity()
        edital["compatibilidade"]["criterios"] = []
        result = simulate(complete_profile(), edital)
        self.assertIsNone(result["indice"])
        self.assertTrue(result["elegivel"])
        self.assertTrue(all(c["contribuicao_percentual"] == 0 for c in result["criterios"]))

    def test_weights_are_configured_by_opportunity_and_round_half_up(self):
        edital = opportunity()
        config = edital["compatibilidade"]["criterios"]
        config[0]["peso"] = 5
        config[1]["pesoExperiencia"] = 2
        config[1]["pesoDesempenho"] = 1
        result = simulate(complete_profile(experiencias=[edital["area"]]), edital)
        self.assertEqual(result["indice"], 63)  # 62,5 arredonda para cima.

    def test_per_criterion_points_and_contribution(self):
        result = simulate(complete_profile(experiencias=["Engenharia e Tecnologia"],
                          disciplinas=["Aprendizado de Máquina"],
                          conceitos={"Aprendizado de Máquina": "B"}), opportunity())
        language = next(c for c in result["criterios"] if c["campo"] == "idioma")
        self.assertEqual(language["pontos_obtidos"], 0)
        self.assertEqual(language["contribuicao_percentual"], 0)
        grade = next(c for c in result["criterios"] if c["campo"] == "desempenho")
        self.assertEqual(grade["percentual"], 80)
        self.assertEqual(grade["pontos_obtidos"], 0.8)
        self.assertEqual(result["indice"], 97)

    def test_discipline_from_structured_history(self):
        result = simulate(complete_profile(disciplinas=["aprendizado de maquina"]), opportunity())
        self.assertEqual(result["indice"], 33)
        self.assertTrue(result["elegivel"])

    def test_related_subject_matches_the_group_with_its_own_grade(self):
        edital = opportunity()
        subject = edital["compatibilidade"]["criterios"][1]
        edital["compatibilidade"] = {"formula": "aritmetica", "criterios": [subject]}
        alias = "Introducao ao Aprendizado de Maquina"
        for name, score in ((alias, 100), ("Introdução à Física", 0)):
            with self.subTest(name=name):
                profile = complete_profile(disciplinas=[name], conceitos={name: "A"})
                result = simulate(profile, edital)
                criteria = [c for c in result["criterios"] if not c["obrigatorio"]]
                self.assertEqual(result["indice"], score)
                self.assertTrue(result["elegivel"])
                self.assertEqual([c["percentual"] for c in criteria], [score, score])
                self.assertTrue(all(c["disciplina_cursada"] == (name if score else None) for c in criteria))

    def test_related_subjects_are_scored_once_per_normalized_name(self):
        edital = opportunity()
        subject = edital["compatibilidade"]["criterios"][1]
        edital["compatibilidade"] = {"formula": "aritmetica", "criterios": [subject]}
        main = "Aprendizado de Máquina"
        alias = "Introdução ao Aprendizado de Máquina"
        profile = complete_profile(disciplinas=[main, alias, "INTRODUCAO AO APRENDIZADO DE MAQUINA"],
                                   conceitos={main: "A", alias: "B"})
        result = simulate(profile, edital)
        self.assertEqual(result["indice"], 95)
        scored = [c for c in result["criterios"] if not c["obrigatorio"]]
        self.assertEqual([(c["disciplina_cursada"], c["percentual"]) for c in scored],
                         [(main, 100), (main, 100), (alias, 100), (alias, 80)])
        edital["compatibilidade"]["formula"] = "geometrica"
        profile["conceitos"][alias] = "D"
        self.assertEqual(simulate(profile, edital)["indice"], 0)

    def test_related_subjects_split_weights_without_losing_precision(self):
        edital = opportunity()
        area, subject = edital["compatibilidade"]["criterios"]
        area["peso"] = 5
        subject["disciplinas_relacionadas"].append("Tópicos de Aprendizado de Máquina")
        names = [subject["disciplina"], *subject["disciplinas_relacionadas"]]
        profile = complete_profile(experiencias=[edital["area"]], disciplinas=names,
                                   conceitos=dict(zip(names, ("A", "B", "C"))))
        result = simulate(profile, edital)
        self.assertEqual(result["peso_total"], 8)
        self.assertEqual(result["pontos_obtidos"], 7.8)
        self.assertEqual(result["indice"], 98)  # 97,5 arredonda para cima.
        subject_weights = [c["peso"] for c in result["criterios"] if c.get("disciplina_cursada")]
        self.assertEqual(subject_weights, [2 / 3, 1 / 3] * 3)

    def test_arithmetic_and_geometric_formulas_use_saved_grades(self):
        profile = complete_profile(experiencias=["Engenharia e Tecnologia"],
                                   disciplinas=["Aprendizado de Máquina"],
                                   conceitos={"Aprendizado de Máquina": "C"})
        edital = opportunity()
        for formula, expected in (("aritmetica", 87), ("geometrica", 84), ("ponderada", 93)):
            with self.subTest(formula=formula):
                edital["compatibilidade"]["formula"] = formula
                self.assertEqual(simulate(profile, edital)["indice"], expected)
        edital["compatibilidade"]["formula"] = "geometrica"
        profile["conceitos"]["Aprendizado de Máquina"] = "D"
        self.assertEqual(simulate(profile, edital)["indice"], 0)

    def test_grades_and_subject_names_are_normalized_and_missing_grades_score_zero(self):
        profile = complete_profile(disciplinas=["aprendizado de maquina"],
                                   conceitos={"APRENDIZADO DE MAQUINA": "B"})
        result = simulate(profile, opportunity())
        self.assertEqual(result["indice"], 47)
        profile["conceitos"] = {}
        self.assertEqual(simulate(profile, opportunity())["indice"], 33)
        profile["disciplinas"] = []
        self.assertEqual(simulate(profile, opportunity())["indice"], 0)

    def test_legacy_opportunity_uses_only_additional_weights(self):
        edital = opportunity()
        edital.pop("compatibilidade")
        edital["requisitos"][3]["peso"] = 80
        edital["requisitos"].append({"campo": "experiencia", "rotulo": "Experiência",
                                    "esperado": "Sim", "obrigatorio": False, "peso": 20})
        result = simulate(complete_profile(), edital)
        self.assertEqual(result["indice"], 0)
        self.assertEqual(result["peso_total"], 20)

    def test_language_criterion_can_use_its_own_language(self):
        edital = opportunity()
        edital["requisitos"][3]["chave"] = "Francês"
        result = simulate(complete_profile(idiomas={"Francês": "C1"}), edital)
        self.assertTrue(result["elegivel"])

    def test_simulation_does_not_mutate_inputs(self):
        profile, edital = complete_profile(), opportunity()
        original = deepcopy((profile, edital))
        simulate(profile, edital)
        self.assertEqual((profile, edital), original)

    def test_deadline_inclusive_and_inactive(self):
        edital = opportunity()
        edital["data_limite"] = today().isoformat()
        self.assertTrue(is_active(edital))
        self.assertFalse(is_active(edital, today() + timedelta(days=1)))
        edital["ativa"] = False
        self.assertFalse(is_active(edital))


if __name__ == "__main__":
    unittest.main()

