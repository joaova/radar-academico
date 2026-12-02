# Radar Acadêmico

Projeto de Engenharia de Software para explorar oportunidades de intercâmbio e simular a compatibilidade do perfil do estudante com os critérios de cada edital.

| Pasta | Conteúdo |
| --- | --- |
| [frontend](frontend/) | Interface HTML/JavaScript integrada à API: cadastro, login, catálogo, perfil, detalhes, simulações e histórico. |
| [backend](backend/) | API Python/FastAPI/PostgreSQL com autenticação, perfil individual, filtros e históricos de avaliações e simulações. |

## Executar localmente

Prepare o ambiente Python conforme o [guia do backend](backend/README.md#executar).
Na raiz do projeto, inicie o PostgreSQL 18 com Docker Compose e aponte a API para ele.

```bash
docker compose up -d --wait postgres
export DATABASE_URL='postgresql://radar:radar_local@127.0.0.1:5433/radar_academico'
backend/.venv/bin/python -m uvicorn app.web:app --app-dir backend --host 127.0.0.1 --port 8000
```

Abra **http://127.0.0.1:8000/**. O Docker usa um volume persistente próprio. Para
parar o contêiner, use `docker compose stop postgres`.

### Reutilizar o banco local via socket

Se você já usa o PostgreSQL nativo, inicie a aplicação com o socket do projeto.

```bash
bash backend/postgres-local.sh start
unset DATABASE_URL
backend/.venv/bin/python -m uvicorn app.web:app --app-dir backend --host 127.0.0.1 --port 8000
```

Para importar dados legados de `backend/data/radar.sqlite3` para esse banco,
inicie o PostgreSQL nativo e execute `backend/.venv/bin/python backend/migrate_sqlite.py`.
O arquivo SQLite é lido sem alterações. A importação cancela a transação se
encontrar dados diferentes já cadastrados para a mesma chave.

Para encerrar o Uvicorn, use `Ctrl+C`. Para parar o banco local, execute
`bash backend/postgres-local.sh stop`.

### Executar a interface e a API em processos separados

Com o PostgreSQL iniciado, rode no terminal onde configurou a conexão:

```bash
cd backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Em outro terminal, na raiz deste repositório, com Node.js instalado:

```bash
node frontend/servir.mjs
```

Abra **http://127.0.0.1:8000/**. A interface encaminha para o login quando não há sessão. Use **Criar uma conta** no primeiro acesso; não há usuário ou senha predefinidos. A API também pode ser testada em **http://127.0.0.1:8001/docs**; saúde: `/api/saude`.

Abra pelo servidor HTTP: abrir os HTML diretamente pela pasta pode bloquear módulos JavaScript. Não é necessário instalar pacotes npm para executar a interface. Imagens e fontes externas precisam de internet; os estilos estão no projeto.

## Testar o fluxo pela interface

1. Crie uma conta e entre. O perfil é individual e fica salvo no banco; não há preenchimento automático ao abrir um edital.
2. Combine país **Itália**, idioma **Inglês**, nível **Graduação** e duração de **6 a 6 meses**: o catálogo inicial retorna Milão.
3. Abra Milão e clique em **Verificar minha elegibilidade**. Uma conta nova apresenta informações pendentes. A avaliação é salva em **Histórico**, separada das simulações.
4. Em **Perfil**, anexe um histórico escolar em PDF de até 10 MB. Informe nível **Graduação**, I3 **8,6**, créditos **60%** e Inglês **B2**.
5. Marque as experiências como informadas e inclua **Engenharia e Tecnologia**. Marque as disciplinas como informadas, adicione **Aprendizado de Máquina** e selecione o conceito **B** no campo correspondente. Salve o perfil.
6. Volte a Milão e verifique a elegibilidade novamente. Os requisitos atendidos liberam **Candidatar-se** e **Simular compatibilidade**; a candidatura não exige pontuação mínima nem executar a simulação.
7. Clique em **Simular compatibilidade**. O resultado é calculado pela API, salvo no histórico e aberto na tela de resultado. Para os dados acima, o índice de Milão é **97%**: `(100×3 + 100×2 + 80×1) ÷ 6`, arredondado.
8. Troque o conceito por **D** e simule novamente: o índice passa a **83%**, mantendo a elegibilidade e preservando os **97%** da primeira simulação.
9. Troque I3 por **6,5** para demonstrar um requisito não atendido. Para demonstrar avaliação incompleta, deixe o I3 em branco. Em ambos os casos, a verificação bloqueia as ações na tela de detalhes.
10. Use **Sair** e entre novamente: perfil, conceitos e resultados continuam vinculados à conta.

Para testar o requisito de extensão, abra **Mobilidade em Extensão Universitária**.
Com o PDF anexado e I3 **8**, deixe **Horas de atividades de extensão** em branco
para obter **Avaliação incompleta**. Informe **0** ou um valor abaixo de **100**
para obter **Não elegível**. Com **100 h**, o requisito é atendido. Se o I3 for
**6,5** e as horas estiverem em branco, o resultado é **Não elegível**, com a
pendência de extensão indicada separadamente.

Para preparar uma conta de apresentação, cadastre uma conta comum e salve esses dados uma vez. O perfil completo sugerido está em [backend/examples/perfil.json](backend/examples/perfil.json), que também pode ser enviado pelo `PUT /api/perfil` na documentação da API. A aplicação não cria usuários nem define senhas automaticamente.

Os conceitos são declarados pelo aluno: **A = 100%, B = 80%, C = 60%, D/FF = 0%**. Sem conceito, o desempenho recebe 0%; a disciplina cursada ainda pontua na dimensão de experiência. Os critérios e a fórmula de cada edital vêm da API e ficam preservados no resultado. Milão usa média ponderada, Estocolmo geométrica e Salamanca simples. Paris não possui critérios adicionais e apresenta índice **não aplicável**.

Os critérios obrigatórios determinam apenas a elegibilidade. O índice considera os adicionais e mede aderência, sem estimar probabilidade de aprovação. Para o histórico escolar, a avaliação verifica se o PDF está anexado. O projeto não executa candidaturas. Os editais iniciais são fictícios, com prazo definido na primeira inserção.

## Configuração da conexão

### Publicar no Render

O [render.yaml](render.yaml) publica a interface e a API em um único serviço
Python, com verificação de saúde em `/api/saude`. O servidor integrado fornece
`config.js` usando a origem do navegador; não é necessário configurar CORS nem
alterar o endereço da API para a publicação.

O serviço usa o plano gratuito do Render, sem disco, e um banco PostgreSQL
18 ou superior no plano gratuito do Neon. Configure `DATABASE_URL` no
ambiente do serviço com a URL fornecida pelo Neon, incluindo as opções TLS.
A URL contém credenciais e não deve ser incluída no Git nem no frontend.
`RADAR_REQUIRE_POSTGRES=1` exige uma `DATABASE_URL` explícita na publicação.
O schema e os editais fictícios são inicializados automaticamente no banco do
ambiente em que o servidor está rodando.

Os dados no Neon sobrevivem aos deploys e reinícios da aplicação. A gratuidade
depende dos limites de uso de cada provedor: confira os
[limites do Render](https://render.com/docs/free) e o [plano Neon](https://neon.com/pricing).
O Render suspende o serviço após 15 minutos sem acesso e o primeiro acesso
seguinte pode demorar cerca de um minuto. O PostgreSQL gratuito do próprio
Render expira em 30 dias; o plano gratuito do Neon não é um teste com esse prazo.

### Usar dois servidores

O endereço da API está em [frontend/config.js](frontend/config.js), por padrão `http://127.0.0.1:8001`. Altere se executar o backend em outro endereço.

O backend já permite as origens `http://127.0.0.1:8000` e `http://localhost:8000` via CORS. Se mudar a porta/origem da interface, configure `RADAR_CORS_ORIGINS` antes de iniciar a API. Por exemplo, para servir a interface na porta 8002:

```bash
# No terminal do backend:
RADAR_CORS_ORIGINS=http://127.0.0.1:8002 python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
# No terminal do frontend, na raiz do repositório:
node frontend/servir.mjs 8002
```

O token de autenticação fica em `sessionStorage`, limitado à sessão da aba. Senhas não são armazenadas pela interface. A sessão da API dura oito horas; uma resposta 401 solicita login novamente. Dados do perfil e resultados ficam no PostgreSQL. Abrir detalhes e simular não altera o perfil da conta.

## Verificação automatizada

```bash
# Na raiz do repositório, Node.js 20 ou superior:
node --test frontend/tests/*.test.mjs

# No diretório backend, com o ambiente virtual ativado:
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

Os testes JavaScript verificam autenticação, requisições, falhas de conexão e redirecionamentos. Há também um teste que conecta o cliente JavaScript à API real por transporte em memória, com banco temporário, sem alterar seus dados. Ele usa `backend/.venv/bin/python` por padrão (ou `RADAR_TEST_PYTHON`) e é ignorado se as dependências Python não estiverem disponíveis. Os testes Python verificam regras, persistência, endpoints e CORS.

Os testes de PostgreSQL exigem um banco exclusivo em `RADAR_TEST_POSTGRES_URL`; sem essa variável, são ignorados. Para conferir as telas, siga o roteiro de demonstração acima.

O relato do SDD das duas funcionalidades está em [backend/SDD.txt](backend/SDD.txt).
