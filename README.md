# Radar Acadêmico

Projeto da disciplina de Engenharia de Software que reúne editais fictícios de intercâmbio e ajuda estudantes a avaliar oportunidades de acordo com seu perfil acadêmico.

[Acessar o Radar Acadêmico](https://radar-academico-89lm.onrender.com/)

## O que a aplicação faz

- **Explorar editais** com filtros combináveis de região, área de estudo, idioma, proficiência, duração, modalidade de bolsa e nível acadêmico. A busca por palavras-chave considera universidade, título do edital, cidade e país.
- **Verificar a elegibilidade** com base nos requisitos obrigatórios do edital e nos dados do perfil. A avaliação informa se o estudante está elegível, se há requisitos não atendidos ou se faltam informações. Quando exigido, o histórico escolar deve ser anexado ao perfil em PDF.
- **Simular a compatibilidade** após obter um resultado elegível. A simulação calcula um percentual com os critérios adicionais e a fórmula do edital. As avaliações e as simulações ficam disponíveis no Histórico.

O Radar informa quando o estudante está apto a se candidatar. A inscrição segue as instruções do edital.

## Executar localmente

Com Python 3.12 e Docker Compose instalados, execute na raiz do repositório.

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
docker compose up -d --wait postgres
export DATABASE_URL='postgresql://radar:radar_local@127.0.0.1:5433/radar_academico'
backend/.venv/bin/python -m uvicorn app.web:app --app-dir backend --host 127.0.0.1 --port 8000
```

Abra [a aplicação local](http://127.0.0.1:8000/) e crie uma conta. Para experimentar o catálogo, busque **Itália** e combine os filtros **Europa** e **B2** para encontrar o edital de Milão.

## Desenvolvimento

A interface usa HTML, CSS e JavaScript. A API usa Python, FastAPI e PostgreSQL 18. Em produção, o Render serve a aplicação e o Neon hospeda o banco.

- [Documentação interativa da API (Swagger)](https://radar-academico-89lm.onrender.com/docs)
- [Guia do backend e testes](backend/README.md#testes)
- [Relato do projeto de software (SDD)](backend/SDD.txt)
