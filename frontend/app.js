import { areas, idiomas, niveisIdioma } from './dados.js';
import { imagens } from './imagens.js';
import { api, ApiError, lerToken, salvarToken, limparSessao, pedirLogin, destinoSeguro } from './api.js';

import { FORMULAS, dimensoesDoCriterio } from './compatibilidade.js';

const $ = seletor => document.querySelector(seletor);
const $$ = (seletor, raiz = document) => [...raiz.querySelectorAll(seletor)];
const params = new URLSearchParams(location.search);
const pagina = document.body.dataset.page;
const chavesFiltros = ['busca', 'nivel', 'area', 'idioma', 'pais', 'bolsa', 'min', 'max'];
const rotulosElegibilidade = {
  elegivel: 'Elegível', nao_elegivel: 'Não elegível', incompleta: 'Avaliação incompleta',
};
const numero = new Intl.NumberFormat('pt-BR');
const numeroHoras = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 20 });
const dataHora = valor => new Date(valor).toLocaleString('pt-BR');
let edital;
let perfil;

function mostrarErro(elemento, erro) {
  elemento.textContent = erro.message;
  elemento.hidden = false;
}

function url(destino, id = edital?.id) {
  const consulta = new URLSearchParams();
  if (id && destino !== 'index') consulta.set('edital', id);
  const origem = pagina === 'index' ? location.search.slice(1) : params.get('catalogo');
  const filtros = new URLSearchParams(origem ?? '');
  const catalogo = new URLSearchParams();
  for (const campo of [...chavesFiltros, 'offset']) {
    if (filtros.has(campo)) catalogo.set(campo, filtros.get(campo));
  }
  if (destino === 'index') return `index.html${catalogo.size ? '?' + catalogo : ''}`;
  if (catalogo.size) consulta.set('catalogo', catalogo.toString());
  if (destino === 'perfil' && pagina !== 'perfil') {
    consulta.set('voltar', pagina);
    if (pagina === 'resultado' && params.get('simulacao')) consulta.set('simulacao', params.get('simulacao'));
  }
  return `${destino}.html${consulta.size ? '?' + consulta : ''}`;
}

function urlResultado(resultado) {
  const destino = new URL(url('resultado', resultado.oportunidade_id), location.href);
  destino.searchParams.set('simulacao', resultado.id);
  return destino.pathname.split('/').pop() + destino.search;
}

function atualizarSlots(raiz, valores) {
  for (const elemento of $$('[data-slot]', raiz)) {
    const valor = valores[elemento.dataset.slot];
    if (valor === undefined) continue;
    if (elemento instanceof HTMLImageElement) {
      elemento.hidden = !valor;
      if (valor) elemento.src = valor;
      else elemento.removeAttribute('src');
      continue;
    }
    const icone = elemento.firstElementChild;
    if (icone?.classList.contains('material-symbols-outlined')) {
      elemento.replaceChildren(icone, document.createTextNode(' ' + valor));
    } else elemento.textContent = valor;
  }
}

function valoresEdital(item) {
  return {
    ...item,
    nivel: item.nivel === 'graduação' ? 'Graduação' : 'Pós-graduação',
    meses: `${item.meses} meses`,
    idioma: item.proficiencia ? `${item.idioma} ${item.proficiencia}` : item.idioma,
    local: `${item.cidade}, ${item.pais}`, vagas: `${item.vagas} vagas`,
    inscricoes: item.data_limite ? item.data_limite.split('-').reverse().join('/') : '',
    imagem: imagens[item.id] || '',
  };
}

function links() {
  for (const a of $$('[data-catalogo]')) a.href = url('index');
  for (const a of $$('[data-perfil]')) a.href = url('perfil');
}

function opcoes(select, valores) {
  for (const valor of valores) select.append(new Option(valor, valor));
}

function iniciarTituloAnimado() {
  const alvo = document.getElementById('titulo-animado');
  if (!alvo) return;
  const frases = [
    'Para onde sua formação irá te levar?',
    'Descubra novas oportunidades acadêmicas.',
    'Explore universidades ao redor do mundo.',
    'Encontre oportunidades alinhadas ao seu perfil.',
  ];
  const reduzir = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  let indice = 0;
  setInterval(() => {
    indice = (indice + 1) % frases.length;
    if (reduzir) { alvo.textContent = frases[indice]; return; }
    alvo.classList.add('is-saindo');
    setTimeout(() => {
      alvo.textContent = frases[indice];
      alvo.classList.remove('is-saindo');
      alvo.classList.add('is-entrando');
      void alvo.offsetWidth; // força reflow para a transição de entrada
      alvo.classList.remove('is-entrando');
    }, 450);
  }, 3800);
}

async function iniciarCatalogo() {
  iniciarTituloAnimado();
  const opcoesApi = await api('/oportunidades/filtros');
  const grade = $('#opportunities-grid');
  const modelo = $('#modelo-edital').content.firstElementChild.cloneNode(true);
  grade.replaceChildren();
  const entrada = Object.fromEntries(chavesFiltros.map(campo => [campo, $('#' + campo)]));
  const proficienciaFiltro = $('#proficiencia-filtro');
  const dropdownDestino = $('#dropdown-destino');
  const btnDestino = $('#btn-destino');
  const menuDestino = $('#menu-destino');
  const rotuloDestino = $('#rotulo-destino');
  const badgeTipoDestino = $('#badge-tipo-destino');
  const iconeDestino = $('#icone-destino');
  const listaPaisesOpcoes = $('#lista-paises-opcoes');
  const blocoFiltrosEstruturados = $('#bloco-filtros-estruturados');
  const btnAlternarFiltros = $('#btn-alternar-filtros');
  const textoAlternarFiltros = $('#texto-alternar-filtros');
  const iconeAlternarFiltros = $('#icone-alternar-filtros');
  const resumoFiltrosAtivos = $('#resumo-filtros-ativos');
  const limparVazio = $('#limpar-vazio');
  let regiaoSelecionada = '';
  let offset = /^\d+$/.test(params.get('offset') || '') && Number.isSafeInteger(Number(params.get('offset'))) ? Number(params.get('offset')) : 0;
  let total = 0;
  const limite = 20;
  let controller;
  let temporizador;
  let geracao = 0;

  for (const campo of ['area', 'idioma']) {
    opcoes(entrada[campo], opcoesApi[campo]);
    // Um filtro da URL pode já não existir nas opções atuais. Mantém a busca explícita.
    const valor = params.get(campo);
    if (valor && !opcoesApi[campo].includes(valor)) opcoes(entrada[campo], [valor]);
  }
  opcoes(entrada.bolsa, opcoesApi.bolsa);
  const bolsaUrl = params.get('bolsa')?.trim();
  if (bolsaUrl?.localeCompare('Auxílio mensal', 'pt-BR', { sensitivity: 'base' }) === 0) {
    params.set('bolsa', 'Sem bolsa');
  }

  // Popula países no dropdown customizado de destino
  const paisesDisponiveis = [...opcoesApi.pais];
  const paisUrl = (params.get('pais') || '').slice(0, 200);
  if (paisUrl && !paisesDisponiveis.includes(paisUrl)) paisesDisponiveis.push(paisUrl);
  for (const nomePais of paisesDisponiveis) {
    const btnOpcao = document.createElement('button');
    btnOpcao.type = 'button';
    btnOpcao.className = 'radar-destino-opcao radar-destino-opcao--pais';
    btnOpcao.setAttribute('role', 'option');
    btnOpcao.setAttribute('aria-selected', 'false');
    btnOpcao.dataset.destinoTipo = 'pais';
    btnOpcao.dataset.destinoValor = nomePais;
    const icone = document.createElement('span');
    icone.className = 'material-symbols-outlined text-[18px]';
    icone.setAttribute('aria-hidden', 'true');
    icone.textContent = 'location_on';
    const texto = document.createElement('span');
    texto.className = 'radar-destino-opcao-texto';
    texto.textContent = nomePais;
    btnOpcao.append(icone, texto);
    listaPaisesOpcoes.append(btnOpcao);
  }

  for (const [campo, input] of Object.entries(entrada)) {
    if (campo === 'nivel') {
      input.value = ['graduação', 'pós-graduação'].includes(params.get('nivel')) ? params.get('nivel') : '';
    } else {
      input.value = (params.get(campo) || '').slice(0, 200);
    }
  }

  function sincronizarVisualDestino() {
    const valorPais = entrada.pais.value.trim();
    const valorAtivo = regiaoSelecionada || valorPais;
    const tipoAtivo = regiaoSelecionada ? 'regiao' : valorPais ? 'pais' : 'todos';
    rotuloDestino.textContent = valorAtivo || 'Todos os destinos';
    badgeTipoDestino.hidden = tipoAtivo !== 'regiao';
    iconeDestino.textContent = tipoAtivo === 'regiao' ? 'travel_explore' : tipoAtivo === 'pais' ? 'location_on' : 'public';
    for (const opcao of $$('[data-destino-tipo]', menuDestino)) {
      const selecionada = opcao.dataset.destinoTipo === tipoAtivo && opcao.dataset.destinoValor === valorAtivo;
      opcao.classList.toggle('is-ativa', selecionada);
      opcao.setAttribute('aria-selected', String(selecionada));
    }
  }

  function fecharMenuDestino(devolverFoco = false) {
    if (menuDestino.hidden) return;
    menuDestino.hidden = true;
    btnDestino.setAttribute('aria-expanded', 'false');
    if (devolverFoco) btnDestino.focus();
  }

  sincronizarVisualDestino();

  function contarFiltrosEstruturadosAtivos() {
    let contagem = 0;
    if (entrada.pais.value.trim() || regiaoSelecionada) contagem++;
    if (entrada.bolsa.value.trim()) contagem++;
    if (entrada.area.value.trim()) contagem++;
    if (entrada.nivel.value.trim()) contagem++;
    if (entrada.idioma.value.trim()) contagem++;
    if (proficienciaFiltro?.value) contagem++;
    if (entrada.min.value.trim()) contagem++;
    if (entrada.max.value.trim()) contagem++;
    return contagem;
  }

  function atualizarEstadoPainelFiltros() {
    const recolhido = blocoFiltrosEstruturados.hidden;
    const ativos = contarFiltrosEstruturadosAtivos();
    textoAlternarFiltros.textContent = recolhido ? 'Mostrar filtros' : 'Ocultar filtros';
    iconeAlternarFiltros.textContent = recolhido ? 'expand_more' : 'expand_less';
    btnAlternarFiltros.setAttribute('aria-expanded', String(!recolhido));
    if (recolhido && ativos > 0) {
      resumoFiltrosAtivos.textContent = ativos === 1 ? '1 filtro aplicado' : `${ativos} filtros aplicados`;
      resumoFiltrosAtivos.hidden = false;
    } else {
      resumoFiltrosAtivos.hidden = true;
    }
  }

  function paginacao(carregando = false) {
    $('#pagina-anterior').disabled = carregando || offset === 0;
    $('#pagina-seguinte').disabled = carregando || offset + limite >= total;
    $('#pagina-atual').textContent = total ? `Página ${Math.floor(offset / limite) + 1} de ${Math.ceil(total / limite)}` : '';
  }

  async function carregar(consulta, versao) {
    controller = new AbortController();
    const sinal = controller.signal;
    const pedido = new URLSearchParams(consulta);
    pedido.set('limite', limite);
    try {
      const resposta = await api(`/oportunidades?${pedido}`, { signal: sinal });
      if (versao !== geracao) return;
      total = resposta.total;
      for (const item of resposta.itens) {
        const card = modelo.cloneNode(true);
        card.dataset.edital = item.id;
        atualizarSlots(card, { ...valoresEdital(item), indice: 'Simular', estado: 'Confira sua compatibilidade' });
        card.querySelector('.radar-estado').dataset.tom = 'alerta';
        card.querySelector('.radar-estado .material-symbols-outlined').textContent = 'info';
        card.querySelector('a').href = url('detalhes', item.id);
        grade.append(card);
      }
      $('#results-count').textContent = total;
      $('#sem-resultados').hidden = total !== 0;
      if (total === 0) {
        $('#sem-resultados p').textContent = resposta.mensagem;
        const temBusca = consulta.has('busca');
        const temFiltros = chavesFiltros.some(campo => campo !== 'busca' && consulta.has(campo));
        limparVazio.hidden = !temBusca && !temFiltros;
        limparVazio.textContent = temBusca ? (temFiltros ? 'Limpar busca e filtros' : 'Limpar busca') : 'Limpar filtros';
      }
      if (total > 0 && resposta.itens.length === 0) {
        $('#catalogo-status').textContent = 'Esta página não possui resultados. Volte à página anterior ou limpe os filtros.';
      } else $('#catalogo-status').hidden = true;
    } catch (erro) {
      if (sinal.aborted || versao !== geracao) return;
      mostrarErro($('#erro-catalogo p'), erro);
      $('#erro-catalogo').hidden = false;
      $('#catalogo-status').hidden = true;
    } finally {
      if (versao === geracao) {
        grade.setAttribute('aria-busy', 'false');
        paginacao();
      }
    }
  }

  function atualizar({ manterPagina = false, adiar = false } = {}) {
    if (!manterPagina) offset = 0;
    controller?.abort();
    clearTimeout(temporizador);
    const versao = ++geracao;
    const filtros = {};
    for (const [campo, input] of Object.entries(entrada)) filtros[campo] = input.value.trim();
    const erro = !entrada.min.validity.valid || !entrada.max.validity.valid ||
      (filtros.min && filtros.max && Number(filtros.min) > Number(filtros.max));
    $('#erro-duracao').hidden = !erro;
    for (const campo of ['min', 'max']) entrada[campo].setAttribute('aria-invalid', String(Boolean(erro)));
    const consulta = new URLSearchParams(Object.entries(filtros).filter(([, valor]) => valor));
    if (offset) consulta.set('offset', offset);
    history.replaceState(null, '', `index.html${consulta.size ? '?' + consulta : ''}`);
    links();
    grade.replaceChildren();
    $('#results-count').textContent = '—';
    $('#sem-resultados').hidden = true;
    $('#erro-catalogo').hidden = true;
    $('#catalogo-status').hidden = Boolean(erro);
    $('#catalogo-status').textContent = 'Buscando oportunidades…';
    grade.setAttribute('aria-busy', String(!erro));
    paginacao(true);

    function atualizarDestaquesCampos() {
      for (const campoEl of $$('[data-campo-filtro]')) {
        const chave = campoEl.dataset.campoFiltro;
        const ativo = chave === 'pais'
          ? Boolean(entrada.pais.value.trim() || regiaoSelecionada)
          : chave === 'proficiencia'
            ? Boolean(proficienciaFiltro?.value)
            : Boolean(entrada[chave]?.value.trim());
        campoEl.classList.toggle('is-selecionado', ativo);
      }
    }
    atualizarDestaquesCampos();
    atualizarEstadoPainelFiltros();

    if (erro) return;
    if (adiar) temporizador = setTimeout(() => carregar(consulta, versao), 250);
    else return carregar(consulta, versao);
  }

  btnDestino.addEventListener('click', () => {
    const abrir = menuDestino.hidden;
    menuDestino.hidden = !abrir;
    btnDestino.setAttribute('aria-expanded', String(abrir));
  });
  menuDestino.addEventListener('click', evento => {
    const opcao = evento.target.closest('[data-destino-tipo]');
    if (!opcao) return;
    const { destinoTipo, destinoValor } = opcao.dataset;
    const paisAnterior = entrada.pais.value;
    if (destinoTipo === 'regiao') {
      regiaoSelecionada = destinoValor;
      entrada.pais.value = '';
    } else if (destinoTipo === 'pais') {
      regiaoSelecionada = '';
      entrada.pais.value = destinoValor;
    } else {
      regiaoSelecionada = '';
      entrada.pais.value = '';
    }
    sincronizarVisualDestino();
    fecharMenuDestino(true);
    if (entrada.pais.value !== paisAnterior) {
      atualizar();
    } else {
      dropdownDestino.classList.toggle('is-selecionado', Boolean(regiaoSelecionada));
      atualizarEstadoPainelFiltros();
    }
  });
  document.addEventListener('click', evento => {
    if (!evento.target.closest('#dropdown-destino')) fecharMenuDestino();
  });
  document.addEventListener('keydown', evento => {
    if (evento.key === 'Escape') fecharMenuDestino(true);
  });

  if (proficienciaFiltro) {
    proficienciaFiltro.addEventListener('change', () => {
      const campoProf = $('[data-campo-filtro="proficiencia"]');
      campoProf?.classList.toggle('is-selecionado', Boolean(proficienciaFiltro.value));
      atualizarEstadoPainelFiltros();
    });
  }

  btnAlternarFiltros.addEventListener('click', () => {
    fecharMenuDestino();
    blocoFiltrosEstruturados.hidden = !blocoFiltrosEstruturados.hidden;
    atualizarEstadoPainelFiltros();
  });
  for (const [campo, input] of Object.entries(entrada)) {
    if (campo === 'pais') continue;
    const evento = input.tagName === 'SELECT' ? 'change' : 'input';
    input.addEventListener(evento, () => atualizar({ adiar: evento === 'input' }));
  }
  $('#form-filtros').addEventListener('submit', evento => {
    evento.preventDefault();
    atualizar();
  });
  for (const botao of [$('#btn-reset-all-filters'), limparVazio]) {
    botao.addEventListener('click', () => {
      for (const input of Object.values(entrada)) input.value = '';
      regiaoSelecionada = '';
      if (proficienciaFiltro) proficienciaFiltro.value = '';
      sincronizarVisualDestino();
      fecharMenuDestino();
      atualizar();
      if (botao.id === 'limpar-vazio') entrada.busca.focus();
    });
  }
  $('#pagina-anterior').addEventListener('click', () => {
    offset = Math.max(0, offset - limite);
    atualizar({ manterPagina: true });
  });
  $('#pagina-seguinte').addEventListener('click', () => {
    offset += limite;
    atualizar({ manterPagina: true });
  });
  $('#tentar-catalogo').addEventListener('click', () => atualizar({ manterPagina: true }));
  await atualizar({ manterPagina: true });
}

function textoCriterio(criterio, valor) {
  if (valor === null || valor === undefined || valor === '') return 'Não informado';
  if (criterio.campo === 'creditos') return numero.format(valor) + '%';
  if (criterio.campo === 'horas_extensao') return `${numeroHoras.format(valor)} h`;
  return typeof valor === 'number' ? numero.format(valor) : valor;
}

function normalizar(texto) {
  return String(texto || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

function cartaoDetalhesCriterio(criterio, avaliado = false) {
  const item = document.createElement('div');
  item.className = 'radar-card-criterio';

  const cabecalho = document.createElement('div');
  cabecalho.className = 'flex items-center justify-between gap-2 mb-2 flex-wrap';

  const titulo = document.createElement('h3');
  titulo.className = 'text-title-md font-bold text-on-surface';
  titulo.textContent = criterio.rotulo;

  const badgeTipo = document.createElement('span');
  badgeTipo.className = criterio.obrigatorio ? 'radar-badge radar-badge-obrigatorio' : 'radar-badge radar-badge-adicional';
  badgeTipo.textContent = criterio.obrigatorio ? 'Obrigatório' : 'Adicional';
  cabecalho.append(titulo, badgeTipo);

  const corpo = document.createElement('div');
  corpo.className = 'flex flex-col gap-1.5 text-body-sm text-on-surface-variant my-1';

  const linhaExigido = document.createElement('p');
  linhaExigido.textContent = `Exigência do edital: ${textoCriterio(criterio, criterio.esperado)}`;
  corpo.append(linhaExigido);

  if (criterio.peso && !criterio.obrigatorio) {
    const linhaPeso = document.createElement('p');
    linhaPeso.innerHTML = `<span class="radar-badge radar-badge-info text-[11px]">Peso na pontuação: ${criterio.peso}</span>`;
    corpo.append(linhaPeso);
  }

  // O estado e o valor comparado são fornecidos pela API.
  if (avaliado) {
    const valorPerfil = criterio.valor;
    const estado = criterio.estado;
    item.dataset.estado = estado;

    const linhaPerfil = document.createElement('div');
    linhaPerfil.className = 'mt-2 pt-2 border-t border-surface-container flex items-center justify-between gap-2 flex-wrap';

    const textoVal = document.createElement('span');
    textoVal.className = 'text-body-sm';
    textoVal.textContent = `No seu perfil: ${textoCriterio(criterio, valorPerfil)}`;

    const statusBadge = document.createElement('span');
    if (estado === 'atendido') {
      statusBadge.className = 'radar-badge radar-badge-sucesso';
      statusBadge.innerHTML = '<span class="material-symbols-outlined text-[14px]">check</span> Atendido';
    } else if (estado === 'não atendido') {
      statusBadge.className = 'radar-badge radar-badge-erro';
      statusBadge.innerHTML = `<span class="material-symbols-outlined text-[14px]">close</span> ${criterio.obrigatorio ? 'Impeditivo' : 'Não atende'}`;
    } else {
      statusBadge.className = 'radar-badge radar-badge-alerta';
      statusBadge.innerHTML = '<span class="material-symbols-outlined text-[14px]">warning</span> Pendente de preenchimento';
    }
    linhaPerfil.append(textoVal, statusBadge);
    corpo.append(linhaPerfil);

    if (estado === 'ausente' && criterio.obrigatorio) {
      const alerta = document.createElement('p');
      alerta.className = 'text-[11px] text-amber-800 bg-amber-50 p-1.5 rounded border border-amber-200 mt-1';
      alerta.innerHTML = '⚠️ <strong>Pendente:</strong> Informe este dado no seu perfil para habilitar sua elegibilidade.';
      corpo.append(alerta);
    }
  }

  item.append(cabecalho, corpo);
  return item;
}

function cartaoCriterio(criterio, avaliado = false) {
  const item = document.createElement(avaliado ? 'li' : 'div');
  item.className = 'bg-surface-container-lowest rounded-xl shadow-sm p-space-md border border-surface-container-high/50';
  const titulo = document.createElement('strong');
  titulo.className = 'text-title-md text-on-surface block';
  titulo.textContent = criterio.rotulo;
  const tipo = document.createElement('p');
  tipo.className = 'text-body-sm text-on-surface-variant mt-0.5';
  tipo.textContent = [criterio.obrigatorio ? 'Obrigatório (Elegibilidade)' : 'Adicional (Pontuação)', criterio.peso ? `Peso: ${criterio.peso}` : null].filter(Boolean).join(' · ');
  const detalhe = document.createElement('p');
  detalhe.className = 'text-body-sm mt-space-xs';
  detalhe.textContent = (['i3', 'creditos', 'idioma', 'horas_extensao'].includes(criterio.campo) ? 'Exigência mínima: ' : 'Critério: ') + textoCriterio(criterio, criterio.esperado);
  item.append(titulo, tipo, detalhe);
  if (avaliado) {
    detalhe.textContent += ` · Registrado no perfil: ${textoCriterio(criterio, criterio.valor)}`;
    const estado = document.createElement('p');
    estado.className = 'font-bold mt-space-xs';
    estado.textContent = ({ atendido: 'Atendido', 'não atendido': 'Não atendido', ausente: 'Pendente · Informação ausente' })[criterio.estado];
    const justificativa = document.createElement('p');
    justificativa.className = 'text-body-sm text-on-surface-variant mt-0.5';
    justificativa.textContent = criterio.justificativa;
    item.append(estado, justificativa);
  }
  return item;
}

function criarElemento(tag, classe, texto) {
  const el = document.createElement(tag);
  if (classe) el.className = classe;
  if (texto !== undefined) el.textContent = texto;
  return el;
}

function renderCriteriosAdicionaisInfo(config) {
  if (!config) {
    const adicionais = edital.requisitos.filter(c => !c.obrigatorio);
    $('#badge-formula-edital').textContent = adicionais.length ? 'Fórmula: Média aritmética ponderada' : 'Fórmula: não aplicável';
    $('#sem-adicionais').hidden = adicionais.length > 0;
    $('#requisitos-adicionais').replaceChildren(...adicionais.map(c => cartaoCriterio(c)));
    return;
  }
  const formula = FORMULAS[config.formula];
  $('#badge-formula-edital').textContent = config.criterios.length ? `Fórmula: ${formula.nome}` : 'Fórmula: não aplicável';
  $('#sem-adicionais').hidden = config.criterios.length > 0;
  $('#requisitos-adicionais').replaceChildren(...config.criterios.map(criterio => {
    const card = criarElemento('div', 'radar-card-criterio');
    card.append(criarElemento('h3', 'text-title-md font-bold text-on-surface', criterio.rotulo));
    if (criterio.tipo === 'disciplina') {
      const nomes = [criterio.disciplina, ...(criterio.disciplinas_relacionadas ?? [])];
      card.append(criarElemento('p', 'text-body-sm text-on-surface-variant mt-2', `Disciplinas aceitas: ${nomes.join(', ')}`));
    }
    const lista = criarElemento('ul', 'text-body-sm text-on-surface-variant mt-2 grid gap-1');
    for (const dim of dimensoesDoCriterio(criterio)) {
      const li = criarElemento('li', 'flex items-center justify-between gap-2');
      li.append(criarElemento('span', '', dim.rotulo));
      if (formula.usaPesos) li.append(criarElemento('span', 'radar-badge radar-badge-info', `Peso ${dim.peso}`));
      lista.append(li);
    }
    card.append(lista);
    return card;
  }));
}

function renderResultadoElegibilidade(resultado) {
  const painel = $('#painel-resultado-elegibilidade');
  const textos = {
    elegivel: { dado: 'compativel', badge: 'radar-badge radar-badge-sucesso', icone: 'check_circle', cor: 'text-emerald-600',
      texto: 'Todos os requisitos obrigatórios foram atendidos. Você pode se candidatar agora; simular a compatibilidade é opcional.' },
    nao_elegivel: { dado: 'incompativel', badge: 'radar-badge radar-badge-erro', icone: 'cancel', cor: 'text-red-600',
      texto: 'Pelo menos um requisito obrigatório não foi atendido. A candidatura e a simulação de compatibilidade estão indisponíveis.' },
    incompleta: { dado: 'incompleta', badge: 'radar-badge radar-badge-alerta', icone: 'pending_actions', cor: 'text-amber-600',
      texto: 'Faltam informações ou documentos para verificar algum requisito obrigatório. Complete o perfil e verifique novamente; até lá a candidatura e a simulação ficam indisponíveis.' },
  }[resultado.situacao];
  const rotulo = rotulosElegibilidade[resultado.situacao];
  painel.dataset.situacao = textos.dado;
  $('#badge-resultado-elegibilidade').className = textos.badge;
  $('#badge-resultado-elegibilidade').textContent = rotulo;
  $('#icone-resultado-elegibilidade').textContent = textos.icone;
  $('#icone-resultado-elegibilidade').className = `material-symbols-outlined text-[36px] shrink-0 ${textos.cor}`;
  $('#titulo-resultado-elegibilidade').textContent = rotulo;
  $('#texto-resultado-elegibilidade').textContent = textos.texto;
  const motivos = [
    ...resultado.nao_atendidos.map(i => `⛔ Não atendido: ${i.rotulo} (exigido: ${textoCriterio(i, i.esperado)}; seu perfil: ${textoCriterio(i, i.valor)}).`),
    ...resultado.ausentes.map(i => `⚠️ Pendente: ${i.rotulo}. Informe este dado ou documento no perfil.`),
    ...(resultado.situacao === 'elegivel' ? [`✓ ${resultado.atendidos.length} de ${resultado.atendidos.length} requisitos obrigatórios atendidos.`] : []),
  ];
  $('#lista-motivos-elegibilidade').replaceChildren(...motivos.map(m => criarElemento('li', '', m)));
  const atualizarPerfil = $('#atualizar-perfil-elegibilidade');
  const [pendencia] = resultado.ausentes;
  const somenteHistorico = resultado.ausentes.length === 1 && pendencia.campo === 'documento'
    && pendencia.chave === 'historico_escolar';
  atualizarPerfil.href = url('perfil') + (somenteHistorico ? '#secao-historico-escolar' : '');
  atualizarPerfil.textContent = somenteHistorico ? 'Anexar histórico escolar no perfil' : 'Atualizar informações do perfil';
  atualizarPerfil.hidden = resultado.ausentes.length === 0;
  const elegivel = resultado.situacao === 'elegivel';
  $('#btn-candidatar').disabled = !elegivel;
  $('#btn-simular-compatibilidade').disabled = !elegivel;
  $('#nota-acoes-elegibilidade').textContent = elegivel
    ? 'A candidatura não depende da simulação, e nenhuma pontuação mínima de compatibilidade é exigida.'
    : 'Ações indisponíveis até que todos os requisitos obrigatórios sejam atendidos.';
  $('#aviso-candidatura').hidden = true;
  $('#bloco-resultado-elegibilidade').hidden = false;
}

async function iniciarDetalhes() {
  if (!params.get('edital')) throw new Error('Escolha uma oportunidade no catálogo.');
  edital = await api(`/oportunidades/${encodeURIComponent(params.get('edital'))}`);
  atualizarSlots($('main'), valoresEdital(edital));
  const obrigatorios = edital.requisitos.filter(c => c.obrigatorio);
  const renderObrigatorios = (criterios = obrigatorios, avaliado = false) => $('#requisitos-obrigatorios')
    .replaceChildren(...criterios.map(c => cartaoDetalhesCriterio(c, avaliado)));
  renderObrigatorios();
  renderCriteriosAdicionaisInfo(edital.compatibilidade);

  const caminho = `/oportunidades/${encodeURIComponent(edital.id)}`;
  const verificar = $('#btn-verificar-elegibilidade');
  const simular = $('#btn-simular-compatibilidade');
  const candidatar = $('#btn-candidatar');
  const erroSimulacao = $('#erro-simulacao');
  let simulando = false;

  function limparElegibilidade() {
    $('#bloco-resultado-elegibilidade').hidden = true;
    candidatar.disabled = true;
    simular.disabled = true;
    renderObrigatorios();
  }

  verificar.addEventListener('click', async () => {
    if (verificar.disabled || simulando) return;
    verificar.disabled = true;
    verificar.setAttribute('aria-busy', 'true');
    erroSimulacao.hidden = true;
    limparElegibilidade();
    try {
      const resultado = await api(`${caminho}/elegibilidade`, { method: 'POST' });
      renderObrigatorios(resultado.criterios, true);
      renderResultadoElegibilidade(resultado);
      $('#bloco-resultado-elegibilidade').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (erro) { mostrarErro(erroSimulacao, erro); }
    finally {
      verificar.disabled = false;
      verificar.removeAttribute('aria-busy');
    }
  });
  simular.addEventListener('click', async () => {
    if (simular.disabled || simulando) return;
    simulando = true;
    simular.setAttribute('aria-disabled', 'true');
    simular.setAttribute('aria-busy', 'true');
    erroSimulacao.hidden = true;
    try {
      const resultado = await api(`${caminho}/simulacoes`, { method: 'POST' });
      location.assign(urlResultado(resultado));
    } catch (erro) {
      if (erro instanceof ApiError && erro.status === 409) {
        limparElegibilidade();
        verificar.focus();
      }
      mostrarErro(erroSimulacao, erro);
    } finally {
      simulando = false;
      simular.removeAttribute('aria-disabled');
      simular.removeAttribute('aria-busy');
    }
  });
  candidatar.addEventListener('click', () => {
    const aviso = $('#aviso-candidatura');
    aviso.textContent = 'Você está apto a se candidatar. Consulte as instruções do edital para enviar sua candidatura.';
    aviso.hidden = false;
  });
}

async function iniciarResultado() {
  if (!params.get('simulacao')) throw new Error('Abra os detalhes de um edital e clique em Simular Minha Compatibilidade.');
  const avaliacao = await api(`/simulacoes/${encodeURIComponent(params.get('simulacao'))}`);
  edital = avaliacao.oportunidade_snapshot;
  atualizarSlots($('main'), { ...valoresEdital(edital), estado: avaliacao.estado });
  for (const link of $$('[data-detalhes]')) link.href = url('detalhes');

  // --- 1. RESULTADO DA ELEGIBILIDADE ---
  const painelElegibilidade = $('#painel-elegibilidade');
  const badgeElegibilidade = $('#badge-elegibilidade');
  const iconeElegibilidade = $('#icone-elegibilidade');
  const tituloElegibilidade = $('#titulo-elegibilidade');
  const textoElegibilidade = $('#elegibilidade');
  const btnPerfil = $('#btn-acao-perfil') || $('main [data-perfil]');

  if (avaliacao.candidatura_habilitada) {
    painelElegibilidade.dataset.situacao = 'compativel';
    badgeElegibilidade.className = 'radar-badge radar-badge-sucesso';
    badgeElegibilidade.innerHTML = '<span class="material-symbols-outlined text-[16px]">check_circle</span> Candidatura Habilitada';
    iconeElegibilidade.textContent = 'check_circle';
    iconeElegibilidade.className = 'material-symbols-outlined text-[36px] text-emerald-600 shrink-0';
    tituloElegibilidade.textContent = 'Elegível';
    textoElegibilidade.textContent = 'Você atende a todos os critérios obrigatórios deste edital. Sua candidatura está autorizada.';
    if (btnPerfil) btnPerfil.textContent = 'Editar perfil';
  } else if (avaliacao.incompleta) {
    painelElegibilidade.dataset.situacao = 'incompleta';
    badgeElegibilidade.className = 'radar-badge radar-badge-alerta';
    badgeElegibilidade.innerHTML = '<span class="material-symbols-outlined text-[16px]">pending_actions</span> Avaliação Incompleta';
    iconeElegibilidade.textContent = 'pending_actions';
    iconeElegibilidade.className = 'material-symbols-outlined text-[36px] text-amber-600 shrink-0';
    tituloElegibilidade.textContent = 'Avaliação Incompleta';
    textoElegibilidade.textContent = 'Candidatura bloqueada. Existem informações ou documentos obrigatórios ausentes no seu perfil. Complete o perfil para viabilizar a análise.';
    if (btnPerfil) btnPerfil.textContent = 'Completar perfil';
  } else {
    painelElegibilidade.dataset.situacao = 'incompativel';
    badgeElegibilidade.className = 'radar-badge radar-badge-erro';
    badgeElegibilidade.innerHTML = '<span class="material-symbols-outlined text-[16px]">cancel</span> Não Elegível';
    iconeElegibilidade.textContent = 'cancel';
    iconeElegibilidade.className = 'material-symbols-outlined text-[36px] text-red-600 shrink-0';
    tituloElegibilidade.textContent = 'Não Elegível';
    textoElegibilidade.textContent = 'Candidatura bloqueada. Pelo menos um critério obrigatório mínimo não foi atendido. Critérios adicionais não substituem critérios obrigatórios.';
    if (btnPerfil) btnPerfil.textContent = 'Ajustar perfil';
  }

  // --- 2. COMPATIBILIDADE GERAL ---
  const adicionais = avaliacao.criterios.filter(c => !c.obrigatorio);
  const temAdicionais = adicionais.length > 0;
  const elementoIndice = $('#indice');
  const formulaExplicacao = $('#formula-explicacao');
  const badgeFormula = $('#badge-formula');
  const msgNaoAplicavel = $('#compatibilidade-nao-aplicavel');

  if (!temAdicionais) {
    elementoIndice.textContent = 'N/A';
    if (badgeFormula) badgeFormula.textContent = 'Fórmula: Não aplicável';
    if (formulaExplicacao) formulaExplicacao.hidden = true;
    if (msgNaoAplicavel) msgNaoAplicavel.hidden = false;
  } else {
    if (badgeFormula) badgeFormula.textContent = `Fórmula: ${FORMULAS[avaliacao.formula].nome}`;
    if (msgNaoAplicavel) msgNaoAplicavel.hidden = true;
    if (formulaExplicacao) formulaExplicacao.hidden = false;

    if (avaliacao.completar_perfil) {
      elementoIndice.textContent = '—';
      if (formulaExplicacao) {
        formulaExplicacao.textContent = 'O cálculo do percentual geral permanece suspenso até que as informações obrigatórias do perfil sejam preenchidas.';
      }
    } else {
      elementoIndice.textContent = avaliacao.indice === null ? '—' : `${avaliacao.indice}%`;
      if (formulaExplicacao) {
        formulaExplicacao.textContent = avaliacao.calculo
          ? `${FORMULAS[avaliacao.formula].descricao} Cálculo: ${avaliacao.calculo} = ${avaliacao.indice}%.`
          : `Resultado preservado da simulação original (${avaliacao.pontos_obtidos} de ${avaliacao.peso_total} pontos).`;
      }
    }
  }

  $('#data-simulacao').textContent = `Simulação realizada em ${dataHora(avaliacao.criado_em)}.`;

  // --- 3. SEÇÃO DE CRITÉRIOS OBRIGATÓRIOS (ELIMINATÓRIOS) ---
  const obrigatorios = avaliacao.criterios.filter(c => c.obrigatorio);
  const obAtendidos = obrigatorios.filter(c => c.estado === 'atendido');
  const obNaoAtendidos = obrigatorios.filter(c => c.estado === 'não atendido');
  const obAusentes = obrigatorios.filter(c => c.estado === 'ausente');

  $('#contagem-obrigatorios-atendidos').textContent = obAtendidos.length;
  $('#contagem-obrigatorios-nao-atendidos').textContent = obNaoAtendidos.length;
  $('#contagem-obrigatorios-ausentes').textContent = obAusentes.length;

  function renderCardObrigatorio(criterio, tipo) {
    const li = document.createElement('li');
    li.className = 'p-space-sm rounded-xl border flex flex-col gap-1 text-body-sm';
    if (tipo === 'atendido') {
      li.className += ' bg-emerald-50/60 border-emerald-200 text-emerald-950';
    } else if (tipo === 'nao_atendido') {
      li.className += ' bg-red-50/60 border-red-200 text-red-950';
    } else {
      li.className += ' bg-amber-50/60 border-amber-200 text-amber-950';
    }

    const topo = document.createElement('div');
    topo.className = 'flex items-center justify-between gap-1';
    const strong = document.createElement('strong');
    strong.textContent = criterio.rotulo;
    topo.append(strong);

    const detalhe = document.createElement('p');
    detalhe.className = 'text-[12px] opacity-90';
    detalhe.textContent = `Exigido: ${textoCriterio(criterio, criterio.esperado)} · Seu perfil: ${textoCriterio(criterio, criterio.valor)}`;

    const motivo = document.createElement('p');
    motivo.className = 'text-[11px] font-medium mt-0.5';
    if (tipo === 'nao_atendido') {
      motivo.textContent = '⛔ Requisito não atendido: impede a candidatura.';
    } else if (tipo === 'ausente') {
      motivo.textContent = '⚠️ Documento/informação ausente: impede a avaliação de elegibilidade.';
    } else {
      motivo.textContent = '✓ Requisito atendido com sucesso.';
    }

    li.append(topo, detalhe, motivo);
    return li;
  }

  function preencherListaObrigatorios(containerId, itens, tipo, vazioMsg) {
    const container = document.getElementById(containerId);
    if (!container) return;
    if (itens.length === 0) {
      const li = document.createElement('li');
      li.className = 'text-[12px] text-on-surface-variant italic p-2';
      li.textContent = vazioMsg;
      container.replaceChildren(li);
    } else {
      container.replaceChildren(...itens.map(c => renderCardObrigatorio(c, tipo)));
    }
  }

  preencherListaObrigatorios('obrigatorios-atendidos', obAtendidos, 'atendido', 'Nenhum requisito atendido.');
  preencherListaObrigatorios('obrigatorios-nao-atendidos', obNaoAtendidos, 'nao_atendido', 'Nenhum requisito impeditivo.');
  preencherListaObrigatorios('obrigatorios-ausentes', obAusentes, 'ausente', 'Nenhuma informação pendente.');

  // --- 4. SEÇÃO DE CRITÉRIOS ADICIONAIS (CLASSIFICATÓRIOS) ---
  const containerAdicionais = $('#lista-adicionais');
  const msgSemAdicionais = $('#sem-criterios-adicionais-msg');

  if (adicionais.length === 0) {
    if (msgSemAdicionais) msgSemAdicionais.hidden = false;
    if (containerAdicionais) containerAdicionais.replaceChildren();
  } else {
    if (msgSemAdicionais) msgSemAdicionais.hidden = true;
    containerAdicionais.replaceChildren(...adicionais.map(criterio => {
      const card = document.createElement('div');
      card.className = 'radar-card-criterio bg-surface-container-lowest border border-surface-container-high/60';

      const topo = document.createElement('div');
      topo.className = 'flex items-start justify-between gap-2 mb-2';

      const rotulo = document.createElement('h4');
      rotulo.className = 'text-title-md font-bold text-on-surface';
      rotulo.textContent = criterio.rotulo;

      const badges = document.createElement('div');
      badges.className = 'flex items-center gap-1.5 flex-wrap';

      const badgeAdicional = document.createElement('span');
      badgeAdicional.className = 'radar-badge radar-badge-adicional';
      badgeAdicional.textContent = 'Não impeditivo';
      badges.append(badgeAdicional);

      if (criterio.peso && FORMULAS[avaliacao.formula].usaPesos) {
        const badgePeso = document.createElement('span');
        badgePeso.className = 'radar-badge radar-badge-info';
        badgePeso.textContent = `Peso: ${numero.format(criterio.peso)}`;
        badges.append(badgePeso);
      }
      topo.append(rotulo, badges);

      // Pontuação individual (0% a 100%)
      const pontuacaoDiv = document.createElement('div');
      pontuacaoDiv.className = 'my-2';

      const pontuacaoRotulo = document.createElement('div');
      pontuacaoRotulo.className = 'flex justify-between items-center text-body-sm font-semibold mb-1';
      pontuacaoRotulo.innerHTML = `<span>Pontuação Individual:</span> <span class="font-bold text-primary">${criterio.percentual}%</span>`;

      const barraContainer = document.createElement('div');
      barraContainer.className = 'radar-barra-progresso';
      const barraValor = document.createElement('div');
      barraValor.className = 'radar-barra-valor';
      barraValor.style.width = `${criterio.percentual}%`;
      barraValor.dataset.pontuacao = String(criterio.percentual);
      barraContainer.append(barraValor);
      pontuacaoDiv.append(pontuacaoRotulo, barraContainer);

      // Detalhes da avaliação
      const corpo = document.createElement('div');
      corpo.className = 'text-body-sm text-on-surface-variant flex flex-col gap-1 mt-1';
      if (criterio.disciplina_cursada) {
        corpo.append(criarElemento('p', 'font-semibold', `Disciplina considerada: ${criterio.disciplina_cursada}`));
      }

      const linhaDados = document.createElement('p');
      linhaDados.className = 'text-[12px]';
      linhaDados.textContent = `Condição: ${textoCriterio(criterio, criterio.esperado)} · Seu perfil: ${textoCriterio(criterio, criterio.valor)}`;

      const justificativa = document.createElement('p');
      justificativa.className = 'text-[11px] text-on-surface-variant italic mt-1';
      justificativa.textContent = criterio.justificativa;

      corpo.append(linhaDados, justificativa);
      card.append(topo, pontuacaoDiv, corpo);
      return card;
    }));
  }

  // --- Suporte a Contêineres Legados (evita regressão) ---
  const listaAtendidos = $('#atendidos');
  const listaPendencias = $('#pendencias');
  if (listaAtendidos && listaPendencias) {
    listaAtendidos.replaceChildren(...avaliacao.atendidos.map(c => cartaoCriterio(c, true)));
    listaPendencias.replaceChildren(...[...avaliacao.nao_atendidos, ...avaliacao.ausentes].map(c => cartaoCriterio(c, true)));
  }
}

function iniciarHistoricoEscolar(nome) {
  const formulario = $('#form-historico-escolar');
  const entrada = $('#historico-escolar');
  const zona = $('#area-historico-escolar');
  const selecao = $('#selecao-historico-escolar');
  const enviar = $('#enviar-historico-escolar');
  const baixar = $('#baixar-historico-escolar');
  const erro = $('#erro-historico-escolar');
  const caminho = '/perfil/historico-escolar';

  function atualizarStatus() {
    $('#status-historico-escolar').textContent = nome ? `Anexado: ${nome}` : 'Nenhum histórico escolar anexado.';
    baixar.hidden = !nome;
  }

  function mostrarSelecao() {
    erro.hidden = true;
    const arquivo = entrada.files[0];
    if (arquivo && (!/\.pdf$/i.test(arquivo.name) || arquivo.size > 10 * 1024 * 1024)) {
      entrada.value = '';
      mostrarErro(erro, new Error('Selecione um arquivo PDF de até 10 MB.'));
    }
    const selecionado = entrada.files[0];
    selecao.hidden = !selecionado;
    selecao.textContent = selecionado ? `Selecionado: ${selecionado.name}` : '';
  }

  atualizarStatus();
  entrada.addEventListener('change', mostrarSelecao);
  zona.addEventListener('dragover', evento => {
    if (!evento.dataTransfer.types.includes('Files')) return;
    evento.preventDefault();
    evento.dataTransfer.dropEffect = entrada.disabled ? 'none' : 'copy';
    zona.classList.toggle('is-arrastando', !entrada.disabled);
  });
  zona.addEventListener('dragleave', () => zona.classList.remove('is-arrastando'));
  zona.addEventListener('drop', evento => {
    if (!evento.dataTransfer.types.includes('Files')) return;
    evento.preventDefault();
    zona.classList.remove('is-arrastando');
    if (entrada.disabled) return;
    if (evento.dataTransfer.files.length !== 1) {
      mostrarErro(erro, new Error('Solte um único arquivo PDF.'));
      return;
    }
    entrada.files = evento.dataTransfer.files;
    mostrarSelecao();
  });
  formulario.addEventListener('submit', async evento => {
    evento.preventDefault();
    if (enviar.disabled || !entrada.files.length) return;
    erro.hidden = true;
    const dados = new FormData(formulario);
    entrada.disabled = true;
    enviar.disabled = true;
    baixar.disabled = true;
    try {
      ({ nome } = await api(caminho, { method: 'PUT', body: dados }));
      formulario.reset();
      mostrarSelecao();
      atualizarStatus();
    } catch (falha) {
      mostrarErro(erro, falha);
    } finally {
      entrada.disabled = false;
      enviar.disabled = false;
      baixar.disabled = false;
    }
  });

  baixar.addEventListener('click', async () => {
    erro.hidden = true;
    enviar.disabled = true;
    baixar.disabled = true;
    try {
      const pdf = await api(caminho, { arquivo: true });
      const endereco = URL.createObjectURL(pdf);
      const link = document.createElement('a');
      link.href = endereco;
      link.download = nome;
      link.click();
      setTimeout(() => URL.revokeObjectURL(endereco), 1000);
    } catch (falha) {
      mostrarErro(erro, falha);
    } finally {
      enviar.disabled = false;
      baixar.disabled = false;
    }
  });
}

async function iniciarPerfil() {
  perfil = await api('/perfil');
  edital = params.get('edital') ? { id: params.get('edital') } : null;
  const retorno = params.get('voltar');
  const destinoAposSalvar = edital && ['resultado', 'detalhes'].includes(retorno) ? url('detalhes') : url('index');
  $('#cancelar-perfil').href = edital && retorno === 'resultado' && params.get('simulacao')
    ? urlResultado({ oportunidade_id: edital.id, id: params.get('simulacao') })
    : destinoAposSalvar;
  for (const campo of ['nome', 'curso', 'area', 'nivel']) $('#' + campo + '-perfil').value = perfil[campo] ?? '';
  $('#i3').value = perfil.i3 ?? '';
  $('#creditos').value = perfil.creditos ?? '';
  $('#creditos-concluidos').value = perfil.creditos_concluidos ?? '';
  $('#creditos-totais').value = perfil.creditos_totais ?? '';
  $('#horas-extensao').value = perfil.horas_extensao ?? '';
  $('#fonte-creditos').value = perfil.creditos_totais === null ? 'percentual' : 'contagem';
  opcoes($('#areas-perfil'), areas);
  iniciarHistoricoEscolar(perfil.historico_escolar);
  function fonteCreditos() {
    const contagem = $('#fonte-creditos').value === 'contagem';
    $('#campo-percentual').hidden = contagem;
    $('#creditos').disabled = contagem;
    $('#campos-contagem').hidden = !contagem;
    for (const campo of ['#creditos-concluidos', '#creditos-totais']) {
      $(campo).disabled = !contagem;
      $(campo).required = contagem;
    }
  }
  $('#fonte-creditos').addEventListener('change', fonteCreditos);
  fonteCreditos();
  for (const idioma of idiomas) {
    const campo = document.createElement('select');
    campo.className = 'radar-campo';
    campo.dataset.idioma = idioma;
    campo.append(new Option('Não informado', ''));
    opcoes(campo, niveisIdioma);
    campo.value = perfil.idiomas[idioma] ?? '';
    const label = document.createElement('label');
    label.append(idioma, campo);
    $('#idiomas-perfil').append(label);
  }
  for (const campo of ['experiencias', 'disciplinas']) {
    const informado = $('#' + campo + '-informadas');
    const texto = $('#' + campo + '-perfil');
    informado.checked = perfil[campo] !== null;
    texto.value = (perfil[campo] ?? []).join('\n');
    texto.disabled = !informado.checked;
    informado.addEventListener('change', () => { texto.disabled = !informado.checked; });
  }
  const conceitosEditados = new Map(Object.entries(perfil.conceitos ?? {})
    .map(([nome, conceito]) => [normalizar(nome), conceito]));
  const entradaDisciplinas = $('#disciplinas-perfil');
  const disciplinasInformadas = $('#disciplinas-informadas');
  function atualizarConceitos() {
    const nomes = disciplinasInformadas.checked
      ? [...new Set(entradaDisciplinas.value.split('\n').map(n => n.trim()).filter(Boolean))] : [];
    const vistos = new Set();
    const campos = nomes.filter(nome => {
      const chave = normalizar(nome);
      if (vistos.has(chave)) return false;
      vistos.add(chave);
      return true;
    }).map(nome => {
      const campo = document.createElement('select');
      campo.className = 'radar-campo';
      campo.dataset.disciplinaConceito = nome;
      campo.append(new Option('Não informado', ''));
      opcoes(campo, ['A', 'B', 'C', 'D', 'FF']);
      campo.value = conceitosEditados.get(normalizar(nome)) ?? '';
      campo.addEventListener('change', () => conceitosEditados.set(normalizar(nome), campo.value));
      const label = document.createElement('label');
      label.append(document.createTextNode(nome), campo);
      return label;
    });
    $('#conceitos-perfil').replaceChildren(...campos);
    $('#sem-disciplinas-conceitos').hidden = campos.length > 0;
  }
  entradaDisciplinas.addEventListener('input', atualizarConceitos);
  disciplinasInformadas.addEventListener('change', atualizarConceitos);
  atualizarConceitos();
  const botao = $('#salvar-perfil');
  let salvando = false;
  $('#form-perfil').addEventListener('submit', async evento => {
    evento.preventDefault();
    if (salvando) return;
    $('#erro-perfil').hidden = true;
    const lerNumero = id => $(id).value === '' ? null : $(id).valueAsNumber;
    const lista = campo => $('#' + campo + '-informadas').checked
      ? $('#' + campo + '-perfil').value.split('\n').map(linha => linha.trim()).filter(Boolean) : null;
    const contagem = $('#fonte-creditos').value === 'contagem';
    if (contagem && lerNumero('#creditos-concluidos') > lerNumero('#creditos-totais')) {
      mostrarErro($('#erro-perfil'), new Error('Créditos concluídos não podem exceder os créditos totais.'));
      return;
    }
    // PUT aceita apenas os campos de entrada; metadados da resposta não são reenviados.
    const atualizado = {
      nome: $('#nome-perfil').value.trim(), curso: $('#curso-perfil').value.trim() || null,
      area: $('#area-perfil').value.trim() || null, nivel: $('#nivel-perfil').value || null,
      i3: lerNumero('#i3'), creditos: contagem ? null : lerNumero('#creditos'),
      creditos_concluidos: contagem ? lerNumero('#creditos-concluidos') : null,
      creditos_totais: contagem ? lerNumero('#creditos-totais') : null,
      horas_extensao: lerNumero('#horas-extensao'),
      idiomas: Object.fromEntries($$('[data-idioma]').filter(e => e.value).map(e => [e.dataset.idioma, e.value])),
      experiencias: lista('experiencias'), disciplinas: lista('disciplinas'),
      conceitos: Object.fromEntries($$('[data-disciplina-conceito]').filter(c => c.value)
        .map(c => [c.dataset.disciplinaConceito, c.value])), documentos: perfil.documentos,
    };
    salvando = true;
    botao.disabled = true;
    try {
      perfil = await api('/perfil', { method: 'PUT', body: atualizado });
      location.assign(destinoAposSalvar);
    } catch (erro) {
      mostrarErro($('#erro-perfil'), erro);
    } finally { salvando = false; botao.disabled = false; }
  });
}

function cartaoHistoricoAvaliacao(resultado) {
  const item = criarElemento('article', 'bg-surface-container-lowest rounded-2xl p-space-lg shadow-sm');
  const titulo = criarElemento('h3', 'text-title-md font-bold', resultado.universidade);
  const editalAvaliado = criarElemento('p', 'text-body-sm text-on-surface-variant', resultado.titulo);
  const descricao = criarElemento('p', '', `${dataHora(resultado.criado_em)} · ${rotulosElegibilidade[resultado.situacao]}`);
  const detalhes = criarElemento('details', 'mt-space-sm');
  const resumo = criarElemento('summary', 'text-primary font-bold cursor-pointer', 'Ver critérios e justificativas');
  const criterios = criarElemento('ul', 'grid gap-space-sm mt-space-sm');
  criterios.append(...resultado.criterios.map(criterio => cartaoCriterio(criterio, true)));
  detalhes.append(resumo, criterios);
  item.append(titulo, editalAvaliado, descricao, detalhes);
  return item;
}

function cartaoHistoricoSimulacao(resultado) {
  const item = criarElemento('article', 'bg-surface-container-lowest rounded-2xl p-space-lg shadow-sm');
  const titulo = criarElemento('h3', 'text-title-md font-bold', resultado.oportunidade_snapshot.universidade);
  const indice = resultado.indice === null ? 'sem índice' : `${resultado.indice}%`;
  const descricao = criarElemento('p', '', `${dataHora(resultado.criado_em)} · ${resultado.estado} · Índice: ${indice}`);
  const link = criarElemento('a', 'inline-block mt-space-sm text-primary font-bold', 'Ver resultado salvo');
  link.href = urlResultado(resultado);
  item.append(titulo, descricao, link);
  return item;
}

function carregarListaHistorico(secao, caminho, nome, mensagemVazia, montarCartao) {
  const lista = secao.querySelector('[data-lista]');
  const estado = secao.querySelector('[data-estado]');
  const aviso = secao.querySelector('[data-erro]');
  const mais = secao.querySelector('[data-mais]');
  let offset = 0;
  let carregando = false;
  async function carregar() {
    if (carregando) return;
    carregando = true;
    mais.disabled = true;
    aviso.hidden = true;
    estado.textContent = `Carregando ${nome}…`;
    try {
      const resposta = await api(`${caminho}?limite=20&offset=${offset}`);
      lista.append(...resposta.itens.map(montarCartao));
      offset += resposta.itens.length;
      mais.hidden = offset >= resposta.total;
      estado.textContent = resposta.total ? `${offset} de ${resposta.total} ${nome}.` : mensagemVazia;
    } catch (erro) {
      mostrarErro(aviso.querySelector('p'), erro);
      aviso.hidden = false;
      estado.textContent = '';
    } finally { carregando = false; mais.disabled = false; }
  }
  mais.addEventListener('click', carregar);
  secao.querySelector('[data-tentar]').addEventListener('click', carregar);
  return carregar();
}

async function iniciarHistorico() {
  await Promise.all([
    carregarListaHistorico($('#historico-avaliacoes'), '/avaliacoes-elegibilidade', 'avaliações',
      'Você ainda não verificou a elegibilidade de um edital.', cartaoHistoricoAvaliacao),
    carregarListaHistorico($('#historico-simulacoes'), '/simulacoes', 'simulações',
      'Você ainda não realizou simulações.', cartaoHistoricoSimulacao),
  ]);
}

function iniciarLogin() {
  $('.radar-conta').hidden = true;
  $('.radar-navegacao').hidden = true;
  let cadastro = false;
  let enviando = false;
  if (params.get('expirada')) $('#aviso-login').textContent = 'Sua sessão expirou ou foi encerrada. Entre novamente para continuar.';
  $('#alternar-login').addEventListener('click', () => {
    cadastro = !cadastro;
    $('#campo-nome-login').hidden = !cadastro;
    $('#nome-login').required = cadastro;
    $('#titulo-login').textContent = cadastro ? 'Criar sua conta' : 'Entrar na sua conta';
    $('#enviar-login').textContent = cadastro ? 'Criar conta e entrar' : 'Entrar';
    $('#alternar-login').textContent = cadastro ? 'Já tenho uma conta' : 'Criar uma conta';
    $('#senha-login').autocomplete = cadastro ? 'new-password' : 'current-password';
    $('#erro-login').hidden = true;
  });
  $('#form-login').addEventListener('submit', async evento => {
    evento.preventDefault();
    if (enviando) return;
    enviando = true;
    $('#enviar-login').disabled = true;
    $('#alternar-login').disabled = true;
    $('#erro-login').hidden = true;
    const credenciais = { email: $('#email-login').value.trim(), senha: $('#senha-login').value };
    try {
      if (cadastro) {
        await api('/auth/cadastro', { method: 'POST', body: { ...credenciais, nome: $('#nome-login').value.trim() }, publico: true });
        // Se o login falhar após cadastrar, a próxima tentativa deve apenas entrar.
        cadastro = false;
        $('#campo-nome-login').hidden = true;
        $('#nome-login').required = false;
        $('#titulo-login').textContent = 'Entrar na sua conta';
        $('#enviar-login').textContent = 'Entrar';
        $('#alternar-login').textContent = 'Criar uma conta';
        $('#senha-login').autocomplete = 'current-password';
        $('#aviso-login').textContent = 'Conta criada. Você já pode entrar com seu e-mail e senha.';
      }
      const sessao = await api('/auth/login', { method: 'POST', body: credenciais, publico: true });
      salvarToken(sessao.access_token);
      $('#senha-login').value = '';
      location.assign(destinoSeguro(params.get('voltar')));
    } catch (erro) { mostrarErro($('#erro-login'), erro); }
    finally { enviando = false; $('#enviar-login').disabled = false; $('#alternar-login').disabled = false; }
  });
}

async function iniciar() {
  const principal = $('main');
  if (pagina === 'login') {
    iniciarLogin();
    principal.hidden = false;
    $('#estado-pagina').hidden = true;
    return;
  }
  if (!lerToken()) { pedirLogin(); return; }
  try {
    const usuario = await api('/auth/me');
    atualizarSlots(document, { nomePerfil: usuario.nome });
    const rotas = { index: iniciarCatalogo, perfil: iniciarPerfil, detalhes: iniciarDetalhes, resultado: iniciarResultado, historico: iniciarHistorico };
    await rotas[pagina]();
    // O nome acadêmico pode ser editado independentemente do nome de cadastro.
    if (perfil) atualizarSlots(document, { nomePerfil: perfil.nome });
    links();
    principal.hidden = false;
    if (pagina === 'perfil' && location.hash === '#secao-historico-escolar') {
      $('#secao-historico-escolar').scrollIntoView({ block: 'start' });
      $('#historico-escolar').focus({ preventScroll: true });
    }
    $('#estado-pagina').hidden = true;
  } catch (erro) {
    if (erro instanceof ApiError && erro.status === 401) return;
    const estado = $('#estado-pagina');
    estado.setAttribute('role', 'alert');
    estado.textContent = erro.message + ' ';
    const voltar = document.createElement('a');
    voltar.href = url('index');
    voltar.textContent = 'Voltar ao catálogo';
    const tentar = document.createElement('button');
    tentar.className = 'radar-botao';
    tentar.textContent = 'Tentar novamente';
    tentar.addEventListener('click', () => location.reload());
    estado.append(voltar, ' ', tentar);
  }
}

$('#sair').addEventListener('click', async () => {
  $('#sair').disabled = true;
  try {
    await api('/auth/logout', { method: 'POST' });
    limparSessao();
    location.replace('login.html');
  } catch (erro) {
    if (erro instanceof ApiError && erro.status === 401) return;
    let aviso = $('#erro-sair');
    if (!aviso) {
      aviso = document.createElement('p');
      aviso.id = 'erro-sair';
      aviso.className = 'radar-status-pagina';
      aviso.setAttribute('role', 'alert');
      $('main').before(aviso);
    }
    aviso.textContent = 'Não foi possível encerrar a sessão. ' + erro.message;
    $('#sair').disabled = false;
  }
});

iniciar();
