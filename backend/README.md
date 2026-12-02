# Backend — Radar Acadêmico

API em **Python + FastAPI + PostgreSQL** para simular compatibilidade (UC01) e
filtrar oportunidades (UC02). Inclui cadastro, login, perfil individual,
histórico escolar em PDF e históricos de avaliações e simulações.

As regras estão em [specs](specs/); o relato de SDD das duas funcionalidades
está em [SDD.txt](SDD.txt).

## Executar

Use Python 3.12 ou superior, com `venv` e `pip`. Inicie o PostgreSQL conforme o
[guia do projeto](../README.md#executar-localmente). No terminal onde configurou a conexão, execute:

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```

Abra **http://127.0.0.1:8001/docs** para executar as operações pela documentação
interativa. OpenAPI: `/openapi.json`. Saúde: `/api/saude`. Encerre com `Ctrl+C`.

A aplicação inicializa o schema no PostgreSQL e insere oito editais fictícios. Os prazos
são de 90 dias a partir da inserção; reiniciar não renova prazos. Os requisitos
obrigatórios determinam a elegibilidade; os adicionais e a fórmula de compatibilidade
são configurados por edital no banco. Não há conta ou senha predefinida.

A porta 8001 evita conflito com o servidor Node do frontend na porta 8000.
O frontend está integrado à API, incluindo cadastro, login, perfil, filtros,
simulações e histórico. Para testar pela interface, siga o [guia do projeto](../README.md).
Também é possível demonstrar a API pelo `/docs`.

## Demonstrar as funcionalidades

1. Em `/docs`, execute `POST /api/auth/cadastro` com nome, e-mail e senha
   de 8–128 caracteres.
2. Execute `POST /api/auth/login`. Copie `access_token`, clique em **Authorize**
   e cole apenas o token; o Swagger adiciona o prefixo Bearer.
3. Consulte `GET /api/oportunidades` combinando país Itália, idioma Inglês,
   nível graduação e duração mínima/máxima 6: retorna Milão. Troque o país
   por Japão: retorna lista vazia e orientação para alterar os filtros.
4. Execute `POST /api/oportunidades/milano/elegibilidade` para registrar uma
   avaliação incompleta. Consulte as informações pendentes no resultado.
5. Preencha `PUT /api/perfil` com [examples/perfil.json](examples/perfil.json).
   Em `PUT /api/perfil/historico-escolar`, envie um PDF no campo `arquivo`.
   O primeiro PUT substitui os dados acadêmicos. O anexo é atualizado separadamente.
6. Verifique a elegibilidade novamente e execute `POST /api/oportunidades/milano/simulacoes`:
   resultado `compativel`, índice **97%** e candidatura habilitada. O cálculo usa
   experiência na área (100, peso 3), disciplina cursada (100, peso 2) e conceito B (80, peso 1).
7. Troque I3 por `6.5` para obter `nao_elegivel` na avaliação. Deixe o I3
   em branco para obter `incompleta`, com orientação para completar o perfil.
   Nos dois casos, tentar simular retorna HTTP 409 sem criar resultado.
   I3 exatamente 7 e créditos exatamente 40 atendem aos mínimos.
8. Consulte as avaliações em `GET /api/avaliacoes-elegibilidade` e as simulações
   em `GET /api/simulacoes`. Finalize com `POST /api/auth/logout`.

Requisições prontas: [examples/requisicoes.http](examples/requisicoes.http).

## Endpoints

| Método | Caminho | Finalidade |
| --- | --- | --- |
| GET | /api/saude | Público; verifica a conexão com o banco |
| POST | /api/auth/cadastro | Público; cria usuário e perfil incompleto |
| POST | /api/auth/login | Público; retorna sessão Bearer válida por 8 horas |
| GET | /api/auth/me | Usuário atual |
| POST | /api/auth/logout | Revoga a sessão atual |
| GET / PUT | /api/perfil | Consulta/substitui o próprio perfil |
| GET / PUT | /api/perfil/historico-escolar | Baixa/anexa o próprio histórico escolar em PDF de até 10 MB |
| GET | /api/oportunidades/filtros | Opções disponíveis nos editais ativos |
| GET | /api/oportunidades | Catálogo com filtros e paginação |
| GET | /api/oportunidades/{id} | Detalhes e requisitos |
| GET | /api/oportunidades/{id}/elegibilidade | Prévia da elegibilidade sem gravar uma avaliação |
| POST | /api/oportunidades/{id}/elegibilidade | Calcula e registra a avaliação com os critérios e justificativas |
| GET | /api/avaliacoes-elegibilidade | Histórico paginado das avaliações do próprio usuário |
| POST | /api/oportunidades/{id}/simulacoes | Reavalia o perfil atual e calcula e registra o resultado se o aluno for elegível |
| GET | /api/simulacoes | Histórico do próprio usuário |
| GET | /api/simulacoes/{id} | Resultado e snapshots preservados |

Com exceção de cadastro, login e saúde, todas as rotas acima exigem
`Authorization: Bearer SEU_TOKEN`. O dono é obtido da sessão; não é escolhido
pelo cliente. Consultar simulação de outro usuário retorna 404.

## Filtros e regras

Filtros: `area`, `min`, `max`, `idioma`, `regiao`, `proficiencia`, `bolsa`, `nivel`.
Complemento `busca`: universidade, título do edital, cidade e país, com todos os termos.
Textos ignoram caixa/acentos, exceto `nivel`, que usa os valores canônicos
`graduação` e `pós-graduação`. Todos os filtros se combinam com AND.
Filtros vazios são ignorados; duração é em meses inteiros positivos e inclusiva.
O filtro de proficiência compara o nível registrado no edital. Por exemplo, `B2` corresponde apenas a editais com `B2`.
Paginação: `limite` 1–100 (padrão 20), `offset` >=0 (padrão 0).
`total` precede a paginação; ordenação estável por ID.

Parâmetro desconhecido, como `orientador`, gera 422 com orientação. Combinação
válida sem correspondência retorna 200, lista vazia e mensagem. Valores de
região/área/bolsa sem editais correspondentes também resultam em lista vazia.

O perfil contém curso, área, nível, I3 (0–10), proficiências A1–C2, experiências,
horas de extensão, disciplinas, conceitos por disciplina e referências documentais. Créditos podem ser percentual (0–100)
ou `creditos_concluidos` e `creditos_totais` juntos, nunca as duas fontes.
Na contagem, o percentual é calculado sem arredondar antes da comparação.
`horas_extensao` aceita horas não negativas, incluindo frações. `null` significa
carga horária não informada. `0` significa que o estudante declarou zero horas.
`experiencias=null` significa não informado; `[]` significa nenhuma experiência.
O mesmo vale para disciplinas. O histórico escolar é enviado separadamente como
PDF em `multipart/form-data`, no campo `arquivo`. A elegibilidade usa a presença
do anexo para esse requisito. Referências de texto antigas ficam no perfil e não
comprovam a presença do arquivo. O conteúdo e a autenticidade do PDF não são avaliados.

Cada requisito declara `campo`, `rotulo`, `esperado`, `obrigatorio`, `peso`
e eventualmente `chave`. Campos: `nivel`, `i3`, `creditos`, `idioma`,
`experiencia`, `disciplina`, `documento`, `horas_extensao`. Para horas de extensão,
`esperado` indica o mínimo inclusivo. A chave identifica a disciplina,
o documento ou uma língua específica. Obrigatoriedade é explícita.

O perfil aceita `conceitos`, um mapa de disciplina cursada para A, B, C, D ou FF.
Nomes são comparados sem diferenciar acentos e maiúsculas; conceitos para disciplinas
não cursadas são rejeitados. Perfis antigos sem o campo continuam válidos.

O edital pode informar `compatibilidade` com `formula` (`aritmetica`, `ponderada`
ou `geometrica`) e `criterios`. Um critério `area` define `rotulo` e `peso`.
Um critério `disciplina` define `rotulo`, a disciplina principal, a lista opcional
`disciplinas_relacionadas`, `pesoExperiencia` e `pesoDesempenho`.
O sistema compara os nomes sem diferenciar acentos ou maiúsculas e avalia cada
disciplina distinta encontrada. A experiência vale 100 para disciplina cursada.
O desempenho usa A=100, B=80, C=60 e D/FF=0. Conceito ausente vale 0. Sem
disciplina correspondente, ambas as dimensões valem 0. Na média ponderada, o
peso configurado de cada dimensão é dividido entre as disciplinas encontradas.

A pontuação usa apenas os critérios adicionais, arredondando meio ponto para cima.
Sem adicionais, o índice é nulo (não aplicável); na média geométrica, qualquer
pontuação zero resulta em índice zero. O resultado inclui `formula` e `calculo`.
Um requisito obrigatório não atendido tem prioridade sobre informações pendentes.
A avaliação retorna `nao_elegivel` e apresenta os dois tipos de motivo.
Uma ausência sem reprovação gera `incompleta`. Se todos os critérios forem atendidos,
o resultado é `elegivel`. A simulação usa a avaliação do perfil atual. A API
retorna HTTP 409 com `nao_elegivel` ou `avaliacao_incompleta` quando a simulação
é bloqueada, sem calcular a pontuação ou gravar uma entrada no histórico.
Editais antigos sem configuração usam os adicionais de `requisitos` e média ponderada.
Simulações antigas mantêm seus valores e snapshots originais, sem recálculo.
O índice mede aderência; não estima probabilidade de aprovação. A API retorna
a habilitação, sem executar o processo de candidatura.

O último dia de inscrição é inclusivo, no fuso America/Sao_Paulo. Edital
inexistente retorna 404; inativo/vencido retorna 409 em detalhes/simulação e
fica fora do catálogo. Resultados guardam instante UTC e snapshots de perfil
e edital; editar dados não modifica simulações passadas.

## Configuração e persistência

| Variável | Padrão | Efeito |
| --- | --- | --- |
| DATABASE_URL | banco `radar_academico` no socket `backend/data/pgsocket` | Passe outra URL PostgreSQL 18+ para substituir a conexão local. Use a URL do Neon com TLS na publicação |
| RADAR_REQUIRE_POSTGRES | 0 | Com valor 1, exige que `DATABASE_URL` seja informada explicitamente |
| RADAR_SEED | 1 | Use 0 para banco vazio sem exemplos |
| RADAR_CORS_ORIGINS | http://127.0.0.1:8000,http://localhost:8000 | Origens autorizadas, separadas por vírgula |

O PostgreSQL usa transações, chaves estrangeiras e validação de JSON. As tabelas
são `usuarios`, `perfis`, `historicos_escolares`, `sessoes`, `oportunidades`,
`avaliacoes_elegibilidade` e `simulacoes`. As avaliações guardam o estado, os
critérios avaliados e suas justificativas em registros próprios, vinculados ao
usuário e ao edital. Uma simulação usa o perfil atual e tem seu próprio registro.
O PDF fica em uma coluna binária `BYTEA`, com um anexo por perfil. O seed preenche
configurações ausentes dos editais iniciais e preserva as já cadastradas, os prazos
e os demais atributos. Senhas usam PBKDF2-SHA256
com 600.000 iterações e salt individual. Somente o hash dos tokens fica no
banco. Os arquivos do banco local e `.venv` são ignorados pelo Git. Recuperação de senha,
confirmação de e-mail e administração de editais ficam fora do recorte acadêmico.

Na publicação gratuita, o banco fica no Neon e a aplicação roda no Render,
conforme o [guia de publicação](../README.md#publicar-no-render). A normalização
Unicode dos filtros é feita no servidor SQL sem instalar extensões. As credenciais ficam em `DATABASE_URL` no
ambiente do serviço. A aplicação não lê arquivos `.env` automaticamente.
Para importar dados do SQLite antigo, siga o [guia local](../README.md#executar-localmente).

## Testes

```bash
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

Para executar também o contrato HTTP e as verificações de persistência em
PostgreSQL 18+, defina `RADAR_TEST_POSTGRES_URL` com a URL de um banco exclusivo
para testes antes do mesmo comando. Cada teste cria um schema isolado, que é
removido ao final; não use um banco de produção. Sem essa variável, esses testes
ficam explicitamente ignorados. Os testes de regressão com SQLite usam arquivos temporários.

Testes de domínio, validação, serviços, SQLite real temporário e HTTP com
TestClient (sem abrir portas). O RNF01 mede a execução da simulação em até 3 s
no ambiente de testes; RNF02, de responsividade visual, depende do frontend.

Na validação da integração, **65 testes passaram**, incluindo os 13 testes HTTP,
sem testes ignorados. Neste ambiente restrito foi necessário limitar a espera
do seletor asyncio no executor de testes para permitir as notificações entre
threads. A aplicação não foi alterada para isso. A abertura de portas locais
foi bloqueada pelo ambiente; o teste visual com Uvicorn e o servidor Node
deve seguir o roteiro do [guia do projeto](../README.md).

## Referências técnicas

Regras do negócio: PDFs fornecidos na pasta superior ao repositório.
Documentação oficial consultada:
[testes FastAPI](https://fastapi.tiangolo.com/tutorial/testing/),
[modelos de query](https://fastapi.tiangolo.com/tutorial/query-param-models/),
[sqlite3 do Python](https://docs.python.org/3/library/sqlite3.html).

