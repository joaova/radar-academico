import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { api, salvarToken, limparSessao } from '../api.js';

const backend = fileURLToPath(new URL('../../backend/', import.meta.url));
const python = process.env.RADAR_TEST_PYTHON || backend + '.venv/bin/python';
const dependencias = spawnSync(python, ['-c', 'import fastapi, httpx, python_multipart'], { cwd: backend });

test('cliente JavaScript conversa com API real: conta, filtros, perfil, simulações e saída', {
  skip: dependencias.status !== 0 ? 'Ative as dependências do backend ou defina RADAR_TEST_PYTHON.' : false,
  timeout: 20000,
}, async () => {
  const originalFetch = globalThis.fetch;
  const armazenamento = new Map();
  globalThis.sessionStorage = {
    getItem: chave => armazenamento.get(chave) ?? null,
    setItem: (chave, valor) => armazenamento.set(chave, valor),
    removeItem: chave => armazenamento.delete(chave),
  };
  const ponte = spawn(python, ['-u', fileURLToPath(new URL('backend_bridge.py', import.meta.url))], {
    cwd: backend, env: { ...process.env, PYTHONPATH: backend }, stdio: ['pipe', 'pipe', 'pipe'],
  });
  const pendentes = new Map();
  let contador = 0;
  let pronto, falhou;
  const inicio = new Promise((resolve, reject) => { pronto = resolve; falhou = reject; });
  const fim = new Promise(resolve => ponte.on('exit', resolve));
  // stderr fica separado: somente mensagens JSON entram no transporte.
  let diagnostico = '';
  ponte.stderr.on('data', dados => { diagnostico += dados; });
  ponte.on('error', falhou);
  ponte.on('exit', codigo => {
    if (codigo !== 0) falhou(new Error(diagnostico || `Backend de testes encerrou com ${codigo}.`));
    for (const pedido of pendentes.values()) pedido.reject(new Error('Transporte de testes encerrado.'));
  });
  const linhas = createInterface({ input: ponte.stdout });
  linhas.on('line', linha => {
    const mensagem = JSON.parse(linha);
    if (mensagem.ready) { pronto(); return; }
    const pedido = pendentes.get(mensagem.id);
    pendentes.delete(mensagem.id);
    pedido.resolve(new Response(mensagem.status === 204 ? null : Buffer.from(mensagem.body, 'base64'), {
      status: mensagem.status, headers: mensagem.headers,
    }));
  });
  try {
    await inicio;
    globalThis.fetch = async (endereco, opcoes) => {
      const requisicao = new Request(endereco, opcoes);
      const corpo = Buffer.from(await requisicao.arrayBuffer()).toString('base64');
      return new Promise((resolve, reject) => {
        const id = ++contador;
        pendentes.set(id, { resolve, reject });
        const url = new URL(endereco);
        ponte.stdin.write(JSON.stringify({ id, method: opcoes.method, path: url.pathname + url.search,
          headers: Object.fromEntries(requisicao.headers), body: corpo }) + '\n');
      });
    };
    const credenciais = { email: 'integracao@example.com', senha: 'senha-para-teste' };
    const conta = await api('/auth/cadastro', { method: 'POST', publico: true, body: { ...credenciais, nome: 'Estudante' } });
    await assert.rejects(api('/auth/login', { method: 'POST', publico: true,
      body: { ...credenciais, senha: 'senha-incorreta' } }), erro => erro.status === 401);
    const sessao = await api('/auth/login', { method: 'POST', publico: true, body: credenciais });
    salvarToken(sessao.access_token);
    assert.equal((await api('/auth/me')).id, conta.id);
    const opcoes = await api('/oportunidades/filtros');
    assert.ok(opcoes.regiao.includes('América do Norte'));
    assert.equal(opcoes.pais, undefined);
    assert.deepEqual(opcoes.bolsa, ['Sem bolsa', 'Bolsa parcial', 'Bolsa integral']);
    const filtros = new URLSearchParams({ busca: 'Itália', regiao: 'Europa', proficiencia: 'B2', idioma: 'Inglês',
      nivel: 'graduação', bolsa: 'Sem bolsa', min: 6, max: 6 });
    const catalogo = await api(`/oportunidades?${filtros}`);
    assert.equal(catalogo.total, 1);
    assert.equal(catalogo.itens[0].id, 'milano');
    assert.equal(catalogo.itens[0].beneficio, 'Sem bolsa');
    assert.equal((await api('/oportunidades/milano')).universidade, 'Politecnico di Milano');
    assert.equal((await api('/oportunidades?busca=Jap%C3%A3o')).total, 0);
    assert.equal((await api('/oportunidades/milano/elegibilidade')).situacao, 'incompleta');
    assert.equal((await api('/avaliacoes-elegibilidade')).total, 0);
    const incompleta = await api('/oportunidades/milano/elegibilidade', { method: 'POST' });
    assert.equal(incompleta.situacao, 'incompleta');
    assert.equal((await api('/simulacoes')).total, 0);
    const simular = () => api('/oportunidades/milano/simulacoes', { method: 'POST' });
    await assert.rejects(simular, erro => erro.status === 409 && /informações obrigatórias/.test(erro.message));
    assert.equal((await api('/simulacoes')).total, 0);
    const perfil = { nome: 'Estudante', curso: 'Engenharia de Software', area: 'Engenharia e Tecnologia',
      nivel: 'graduação', i3: 8.4, creditos: 58, creditos_concluidos: null, creditos_totais: null,
      idiomas: { Inglês: 'B2' }, experiencias: ['Engenharia e Tecnologia'], disciplinas: ['Aprendizado de Máquina'],
      conceitos: { 'Aprendizado de Máquina': 'B' }, documentos: { historico_escolar: 'historico.pdf' } };
    await api('/perfil', { method: 'PUT', body: perfil });
    assert.equal((await api('/perfil')).i3, 8.4);
    assert.deepEqual((await api('/perfil')).conceitos, perfil.conceitos);
    assert.equal((await api('/oportunidades/milano/elegibilidade')).situacao, 'incompleta');
    let pdfText = '%PDF-1.4\n%\x80\x81\x82\x83\n';
    const objetos = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Kids [] /Count 0 >>'];
    const posicoes = objetos.map((objeto, indice) => {
      const posicao = pdfText.length;
      pdfText += `${indice + 1} 0 obj\n${objeto}\nendobj\n`;
      return `${String(posicao).padStart(10, '0')} 00000 n \n`;
    });
    const xref = pdfText.length;
    pdfText += `xref\n0 3\n0000000000 65535 f \n${posicoes.join('')}trailer\n<< /Size 3 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
    const pdf = Buffer.from(pdfText, 'latin1');
    const anexo = new FormData();
    anexo.set('arquivo', new Blob([pdf], { type: 'application/pdf' }), 'histórico.pdf');
    assert.deepEqual(await api('/perfil/historico-escolar', { method: 'PUT', body: anexo }), { nome: 'histórico.pdf' });
    const download = await api('/perfil/historico-escolar', { arquivo: true });
    assert.equal(download.type, 'application/pdf');
    assert.deepEqual(Buffer.from(await download.arrayBuffer()), pdf);
    assert.equal((await api('/oportunidades/milano/elegibilidade')).situacao, 'elegivel');
    const elegivel = await api('/oportunidades/milano/elegibilidade', { method: 'POST' });
    assert.equal(elegivel.situacao, 'elegivel');
    assert.deepEqual((await api('/avaliacoes-elegibilidade')).itens, [elegivel, incompleta]);
    assert.equal((await api('/simulacoes')).total, 0);
    const primeira = await simular();
    assert.equal(primeira.indice, 97);
    assert.equal(primeira.candidatura_habilitada, true);
    assert.equal((await api('/simulacoes')).total, 1);
    assert.deepEqual((await api('/avaliacoes-elegibilidade')).itens, [elegivel, incompleta]);
    await api('/perfil', { method: 'PUT', body: { ...perfil, i3: 6.5 } });
    await assert.rejects(simular, erro => erro.status === 409 && /não está elegível/.test(erro.message));
    await api('/perfil', { method: 'PUT', body: { ...perfil, i3: null, documentos: {} } });
    await assert.rejects(simular, erro => erro.status === 409 && /informações obrigatórias/.test(erro.message));
    assert.equal((await api('/simulacoes')).total, 1);
    assert.deepEqual(await api(`/simulacoes/${primeira.id}`), primeira);
    assert.equal(await api('/auth/logout', { method: 'POST' }), null);
    limparSessao();
    // Entrar novamente confirma a persistência do perfil e do histórico.
    salvarToken((await api('/auth/login', { method: 'POST', publico: true, body: credenciais })).access_token);
    assert.equal((await api('/simulacoes')).total, 1);
    assert.deepEqual((await api('/perfil')).documentos, {});
    assert.equal((await api('/perfil')).historico_escolar, 'histórico.pdf');
  } finally {
    globalThis.fetch = originalFetch;
    ponte.stdin.end();
    const timeout = setTimeout(() => ponte.kill(), 3000);
    await fim;
    clearTimeout(timeout);
    linhas.close();
  }
});
