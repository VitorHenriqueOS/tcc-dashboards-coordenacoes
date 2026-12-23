let estadoFiltro = { unidade: null, curso: "Todos", docente: null, dia: null, horario: null };

// Variável global para guardar os dados originais recebidos do backend
window.dadosOriginais = { docente: null, taxa: null, heatmap: null };
function abrirModal() { document.getElementById('modal-ajuda').style.display = 'block'; }
function fecharModal() { document.getElementById('modal-ajuda').style.display = 'none'; }
window.onclick = function(event) { if (event.target == document.getElementById('modal-ajuda')) fecharModal(); }

function textoLimpo(str) {
    if (!str) return '';
    return str.replace(/[áàãâä]/g, 'a').replace(/[éèêë]/g, 'e').replace(/[íìîï]/g, 'i')
              .replace(/[óòõôö]/g, 'o').replace(/[úùûü]/g, 'u').replace(/[ç]/g, 'c')
              .replace(/<[^>]*>?/gm, ' ').trim().toLowerCase();
}

function renderizarFiltrosAtivos() {
    const container = document.getElementById('filtros-ativos-container');
    const badges = document.getElementById('badges-filtros');
    badges.innerHTML = '';

    let temFiltro = false;

    if (estadoFiltro.docente) {
        temFiltro = true;
        badges.innerHTML += `<div style="background: #3498db; color: white; padding: 4px 10px; border-radius: 12px; font-size: 12px; display: flex; align-items: center; gap: 6px;">
            Docente: ${estadoFiltro.docente} <span style="cursor: pointer; font-weight: bold; font-size: 14px;" onclick="removerFiltro('docente')">&times;</span>
        </div>`;
    }

    if (estadoFiltro.dia && estadoFiltro.horario) {
        temFiltro = true;
        badges.innerHTML += `<div style="background: #9b59b6; color: white; padding: 4px 10px; border-radius: 12px; font-size: 12px; display: flex; align-items: center; gap: 6px;">
            Data/Hora: ${estadoFiltro.dia} às ${estadoFiltro.horario} <span style="cursor: pointer; font-weight: bold; font-size: 14px;" onclick="removerFiltro('horario')">&times;</span>
        </div>`;
    }

    container.style.display = temFiltro ? 'flex' : 'none';
}

function removerFiltro(tipo) {
    if (tipo === 'docente') estadoFiltro.docente = null;
    if (tipo === 'horario') { estadoFiltro.dia = null; estadoFiltro.horario = null; }
    carregarPainel();
}

function limparFiltrosCruzados() {
    estadoFiltro.docente = null;
    estadoFiltro.dia = null;
    estadoFiltro.horario = null;
    carregarPainel();
}

window.addEventListener('pywebviewready', async function() {
    const unidades = await pywebview.api.get_unidades();
    const seletorUnidade = document.getElementById('seletor-unidade');
    if (unidades.length > 0) {
        unidades.forEach(uni => {
            const opt = document.createElement('option');
            opt.value = uni; opt.textContent = uni;
            seletorUnidade.appendChild(opt);
        });

        document.getElementById('container-filtros').style.display = 'flex';
        estadoFiltro.unidade = unidades[0];

        seletorUnidade.addEventListener('change', async (e) => { 
            estadoFiltro.unidade = e.target.value;
            estadoFiltro.curso = "Todos"; 
            limparFiltrosCruzados(); // Dispara o carregarPainel nativamente sem acúmulo
            await atualizarListaCursos();
        });
        iniciarBuscaCurso((curso) => {
            estadoFiltro.curso = curso;
            limparFiltrosCruzados();
        });
        await atualizarListaCursos();
        await carregarPainel();
    } else {
        document.getElementById('grafico-trabalho').innerHTML = "<p style='padding:20px'>Nenhum dado encontrado.</p>";
    }
});

async function atualizarListaCursos() {
    const cursos = await pywebview.api.get_cursos(estadoFiltro.unidade);
    definirCursos(cursos);
}

// ================= BUSCA DE CURSO =================
function semAcento(str) {
    return (str || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}
function escaparHtml(str) {
    return (str || '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}
function destacar(texto, termos) {
    // Destaca os trechos pesquisados sem depender de acentos
    let html = escaparHtml(texto);
    const base = semAcento(texto);
    const marcas = [];
    termos.forEach(t => {
        let i = base.indexOf(t);
        while (t && i !== -1) { marcas.push([i, i + t.length]); i = base.indexOf(t, i + t.length); }
    });
    if (!marcas.length) return html;
    marcas.sort((a, b) => a[0] - b[0]);
    let out = '', pos = 0;
    marcas.forEach(([ini, fim]) => {
        if (ini < pos) return;
        out += escaparHtml(texto.slice(pos, ini)) + '<mark>' + escaparHtml(texto.slice(ini, fim)) + '</mark>';
        pos = fim;
    });
    return out + escaparHtml(texto.slice(pos));
}

// Substituída por iniciarBuscaCurso; recebe a lista de cursos da unidade atual
let definirCursos = () => {};

function iniciarBuscaCurso(aoEscolher) {
    const input = document.getElementById('busca-curso');
    const lista = document.getElementById('lista-cursos');
    const btnLimpar = document.getElementById('busca-limpar');
    let itens = [];
    let visiveis = [];
    let ativo = -1;

    function rotuloAtual() {
        const it = itens.find(i => i.valor === estadoFiltro.curso);
        return (!it || it.valor === 'Todos') ? '' : it.rotulo;
    }

    function renderizar() {
        // Cada palavra digitada precisa aparecer no nome, em qualquer ordem
        const termos = semAcento(input.value).split(/\s+/).filter(Boolean);
        visiveis = itens.filter(i => termos.every(t => i.chave.includes(t)));
        lista.innerHTML = '';
        if (!visiveis.length) {
            lista.innerHTML = '<li class="vazio">Nenhum curso encontrado</li>';
        }
        visiveis.forEach((it, idx) => {
            const li = document.createElement('li');
            li.setAttribute('role', 'option');
            if (it.valor === estadoFiltro.curso) li.classList.add('selecionado');
            if (idx === ativo) li.classList.add('ativo');
            li.innerHTML = destacar(it.rotulo, termos) +
                (it.valor !== it.rotulo ? '<small>' + destacar(it.valor, termos) + '</small>' : '');
            li.addEventListener('mousedown', (e) => { e.preventDefault(); escolher(it); });
            lista.appendChild(li);
        });
        const liAtivo = lista.querySelector('li.ativo');
        if (liAtivo) liAtivo.scrollIntoView({block: 'nearest'});
    }

    function abrir() {
        lista.style.display = 'block';
        input.setAttribute('aria-expanded', 'true');
        renderizar();
    }
    function fechar() {
        lista.style.display = 'none';
        input.setAttribute('aria-expanded', 'false');
        ativo = -1;
        input.value = rotuloAtual();
        input.title = estadoFiltro.curso;
        btnLimpar.style.display = estadoFiltro.curso !== 'Todos' ? 'block' : 'none';
    }
    function escolher(it) {
        const mudou = estadoFiltro.curso !== it.valor;
        if (mudou) aoEscolher(it.valor);
        fechar();
        input.blur();
    }

    input.addEventListener('focus', () => { input.select(); ativo = -1; abrir(); });
    input.addEventListener('input', () => { ativo = visiveis.length ? 0 : -1; abrir(); ativo = visiveis.length ? 0 : -1; renderizar(); });
    input.addEventListener('blur', fechar);
    input.addEventListener('keydown', (e) => {
        if (lista.style.display !== 'block' && (e.key === 'ArrowDown' || e.key === 'Enter')) { abrir(); return; }
        if (e.key === 'ArrowDown') { e.preventDefault(); ativo = Math.min(ativo + 1, visiveis.length - 1); renderizar(); }
        else if (e.key === 'ArrowUp') { e.preventDefault(); ativo = Math.max(ativo - 1, 0); renderizar(); }
        else if (e.key === 'Enter') {
            e.preventDefault();
            const it = visiveis[ativo >= 0 ? ativo : 0];
            if (it) escolher(it);
        }
        else if (e.key === 'Escape') { fechar(); input.blur(); }
    });
    btnLimpar.addEventListener('click', () => escolher(itens[0]));

    definirCursos = (cursos) => {
        itens = cursos.map(c => (typeof c === 'object') ? c : {valor: c, rotulo: c})
                      .map(c => ({...c, chave: semAcento(c.rotulo + ' ' + c.valor)}));
        fechar();
    };
}

async function carregarPainel() {
    try {
        renderizarFiltrosAtivos();
        const dados = await pywebview.api.obter_dados(
            estadoFiltro.unidade, estadoFiltro.curso, 
            estadoFiltro.docente, estadoFiltro.dia, estadoFiltro.horario
        );

        document.getElementById('kpi-vagas').textContent = dados.total_vagas;
        document.getElementById('kpi-docentes').textContent = dados.total_docentes;
        document.getElementById('kpi-media').textContent = dados.media_vagas_por_docente;
        document.getElementById('kpi-notas').innerHTML = dados.kpi_notas;

        const serie1 = dados.grafico1_series || {};
        const vagasDocente = [...(serie1.vagas || dados.grafico1_data[0].x)];
        window.dadosOriginais.docente = {
            x: vagasDocente,
            y: [...dados.grafico1_data[0].y],
            customdata: [...(dados.grafico1_data[0].customdata || [])],
            vagas: vagasDocente,
            // Planilhas sem ENC_DIDATICO: encargo zerado; turmas cai para 0 e o
            // seletor continua funcionando sem quebrar o gráfico
            encargo: [...(serie1.encargo || vagasDocente.map(() => 0))],
            turmas: [...(serie1.turmas || vagasDocente.map(() => 0))],
            hovertext: [...(serie1.hovertext || dados.grafico1_data[0].y)],
            layout: dados.grafico1_layout
        };
        const serie2 = dados.grafico2_series || {};
        const taxaBase = [...(serie2.taxa_base || dados.grafico2_data[0].x)];
        window.dadosOriginais.taxa = {
            x: taxaBase,
            y: [...dados.grafico2_data[0].y],
            text: [...dados.grafico2_data[0].text],
            hovertext: [...(serie2.hovertext || dados.grafico2_data[0].hovertext)],
            taxa_base: taxaBase,
            // Sem a coluna VAGAS_AUMENTADAS a taxa efetiva é igual à base e o ajuste é 0
            taxa_efetiva: [...(serie2.taxa_efetiva || taxaBase)],
            vagas_aumentadas: [...(serie2.vagas_aumentadas || taxaBase.map(() => 0))],
            cores: [...(serie2.cores || taxaBase.map(() => '#00cc96'))],
            layout: dados.grafico2_layout
        };
        window.detalhesDisciplinas = dados.detalhes_disciplinas;

        document.getElementById('search-docente').value = '';
        document.getElementById('search-taxa').value = '';
        // O gráfico de taxa sempre reabre na Taxa Base após recarregar os dados
        const seletorModoTaxa = document.getElementById('modo-taxa');
        if (seletorModoTaxa) seletorModoTaxa.value = 'base';
        const seletorModoDocente = document.getElementById('modo-docente');
        if (seletorModoDocente) seletorModoDocente.value = 'vagas';
        document.getElementById('kpi-horarios').textContent = dados.nota_horarios || "";

        // Renderiza Heatmap com Event Listener aprimorado (Filtro e Toggle)
        if (dados.grafico3_data && dados.grafico3_data.length > 0) {
            window.dadosOriginais.heatmap = {
                data: dados.grafico3_data,
                layout: dados.grafico3_layout,
                series: dados.grafico3_series || {}
            };
            const seletorTipoAula = document.getElementById('filtro-tipo-aula');
            if (seletorTipoAula) seletorTipoAula.value = 'todas';
            renderizarHeatmap();
        } else {
            window.dadosOriginais.heatmap = null;
            document.getElementById('grafico-heatmap').innerHTML = "<div style='text-align:center; padding:40px; color:#7f8c8d;'>Nenhuma turma formatada com dados de dia e horário validos encontrados para a seleção atual.</div>";
        }

        filtrarDocente();
        filtrarTaxa();
    } catch (error) {
        console.error("Erro ao carregar os dados:", error);
    }
}

function renderizarHeatmap() {
    const base = window.dadosOriginais.heatmap;
    if (!base) return;

    const seletor = document.getElementById('filtro-tipo-aula');
    const modo = seletor ? seletor.value : 'todas';
    const serie = base.series[modo] || base.series['todas'];

    // Troca apenas os valores da camada do heatmap; a marcação vermelha da
    // célula selecionada (trace de scatter) segue intacta, assim como o filtro cruzado
    const traces = base.data.map((trace, i) => {
        if (i !== 0 || !serie) return trace;
        return { ...trace, z: serie.z, text: serie.text, hovertext: serie.hovertext };
    });
    Plotly.react('grafico-heatmap', traces, base.layout, CONFIG_PLOTLY);

    const divHeat = document.getElementById('grafico-heatmap');
    if (divHeat.removeAllListeners) divHeat.removeAllListeners('plotly_click');
    divHeat.on('plotly_click', function(data) {
        if (data.points && data.points.length > 0) {
            // Se o usuário clicar em cima da borda vermelha (seleção atual) ou num vazio
            if (data.points[0].data.type === 'scatter' || data.points[0].z === 0 || data.points[0].z === undefined) {
                estadoFiltro.dia = null;
                estadoFiltro.horario = null;
                carregarPainel();
                return;
            }

            const clickedDia = data.points[0].x;
            const clickedHora = data.points[0].y;

            if (estadoFiltro.dia === clickedDia && estadoFiltro.horario === clickedHora) {
                estadoFiltro.dia = null;
                estadoFiltro.horario = null;
            } else {
                estadoFiltro.dia = clickedDia;
                estadoFiltro.horario = clickedHora;
            }
            carregarPainel();
        }
    });
}

// Rótulo do eixo X e formatação das barras para cada métrica do Trabalho Docente
const METRICAS_DOCENTE = {
    vagas:   { campo: 'vagas',   titulo: 'Vagas Ocupadas',       sufixo: ''   },
    encargo: { campo: 'encargo', titulo: 'Encargo Didático (h)', sufixo: ' h' },
    turmas:  { campo: 'turmas',  titulo: 'Nº de Turmas',         sufixo: ''   }
};

function filtrarDocente() {
    if (!window.dadosOriginais.docente) return;

    const termo = document.getElementById('search-docente').value;
    const ordem = document.getElementById('sort-docente').value;
    const seletorModo = document.getElementById('modo-docente');
    const modo = seletorModo ? seletorModo.value : 'vagas';
    const metrica = METRICAS_DOCENTE[modo] || METRICAS_DOCENTE.vagas;
    const base = window.dadosOriginais.docente;
    const valores = base[metrica.campo] || base.x;
    let items = [];
    for (let i = 0; i < valores.length; i++) {
        items.push({
            x: valores[i], y: base.y[i], customdata: base.customdata[i],
            text: `${valores[i]}${metrica.sufixo}`,
            hovertext: base.hovertext[i]
        });
    }
    if (termo) {
        const termoLimpo = textoLimpo(termo);
        items = items.filter(item => textoLimpo(item.y).includes(termoLimpo));
    }
    if (ordem === 'desc') {
        items.sort((a, b) => a.x - b.x);
    } else if (ordem === 'asc') {
        items.sort((a, b) => b.x - a.x);
    } else if (ordem === 'az') {
        items.sort((a, b) => textoLimpo(b.y).localeCompare(textoLimpo(a.y)));
    }
    let alturaDinamica = Math.max(250, items.length * 35 + 50);
    const maxValor = items.length ? Math.max(...items.map(i => i.x)) : 0;
    let layout = {
        ...base.layout, height: alturaDinamica,
        xaxis: { ...(base.layout.xaxis || {}), title: metrica.titulo, range: [0, maxValor * 1.1 + 1] }
    };

    let trace = {
        type: "bar", orientation: "h", marker: {color: "#636efa"},
        textposition: "auto", hovertemplate: "%{hovertext}<extra></extra>",
        x: items.map(i => i.x),
        y: items.map(i => i.y),
        text: items.map(i => i.text),
        hovertext: items.map(i => i.hovertext),
        customdata: items.map(i => i.customdata)
    };
    Plotly.react('grafico-trabalho', [trace], layout, CONFIG_PLOTLY);

    const divDocente = document.getElementById('grafico-trabalho');
    if (divDocente.removeAllListeners) divDocente.removeAllListeners('plotly_click');
    divDocente.on('plotly_click', function(data) {
        if (data.points && data.points.length > 0) {
            estadoFiltro.docente = data.points[0].customdata;
            carregarPainel();
        }
    });
}

function filtrarTaxa() {
    if (!window.dadosOriginais.taxa) return;

    const termo = document.getElementById('search-taxa').value;
    const ordem = document.getElementById('sort-taxa').value;
    const seletorModo = document.getElementById('modo-taxa');
    const modo = seletorModo ? seletorModo.value : 'base';
    const base = window.dadosOriginais.taxa;
    // 'base' usa as vagas oferecidas inicialmente; 'efetiva' considera o ajuste de vagas
    const valores = (modo === 'efetiva' && base.taxa_efetiva) ? base.taxa_efetiva : base.taxa_base;
    let items = [];
    for (let i = 0; i < valores.length; i++) {
        items.push({ 
            x: valores[i], y: base.y[i], 
            text: `${valores[i]}%`, hovertext: base.hovertext[i],
            cor: base.cores[i]
        });
    }
    if (termo) {
        const termoLimpo = textoLimpo(termo);
        items = items.filter(item => 
            textoLimpo(item.y).includes(termoLimpo) || 
            textoLimpo(item.hovertext).includes(termoLimpo)
        );
    }
    if (ordem === 'desc') {
        items.sort((a, b) => a.x - b.x);
    } else if (ordem === 'asc') {
        items.sort((a, b) => b.x - a.x);
    } else if (ordem === 'az') {
        items.sort((a, b) => textoLimpo(b.y).localeCompare(textoLimpo(a.y)));
    }
    let alturaDinamica = Math.max(300, items.length * 45 + 50);
    const maxValor = items.length ? Math.max(100, ...items.map(i => i.x)) : 100;
    let layout = {
        ...base.layout, height: alturaDinamica,
        xaxis: { ...(base.layout.xaxis || {}), range: [0, maxValor + 5] }
    };

    let trace = {
        type: "bar", orientation: "h", marker: {color: items.map(i => i.cor)},
        textposition: "auto", hovertemplate: "%{hovertext}<extra></extra>",
        x: items.map(i => i.x),
        y: items.map(i => i.y),
        text: items.map(i => i.text),
        hovertext: items.map(i => i.hovertext)
    };
    Plotly.react('grafico-taxa', [trace], layout, CONFIG_PLOTLY);

    const divTaxa = document.getElementById('grafico-taxa');
    if (divTaxa.removeAllListeners) divTaxa.removeAllListeners('plotly_click');

    document.getElementById('instrucao-detalhes').style.display = 'block';
    document.getElementById('lista-detalhes').innerHTML = '';

    divTaxa.on('plotly_click', function(data) {
        if (data.points && data.points.length > 0) {
            const disciplinaClicada = data.points[0].y;
            mostrarDetalhes(disciplinaClicada);
        }
    });
}

function mostrarDetalhes(disciplinaLabel) {
    const instrucao = document.getElementById('instrucao-detalhes');
    const lista = document.getElementById('lista-detalhes');

    const turmas = window.detalhesDisciplinas[disciplinaLabel];
    if (!turmas) return;

    instrucao.style.display = 'none';

    const tituloLimpo = disciplinaLabel.replace(/<br>/g, ' ');
    let html = `<div style="font-weight: bold; margin-bottom: 15px; font-size: 13px; color: #2c3e50;">${tituloLimpo}</div>`;

    turmas.forEach(t => {
        const isLancado = (t.status && t.status.toLowerCase().includes('lan'));
        const corBorda = isLancado ? '#2ecc71' : '#e74c3c';
        const corBg = isLancado ? '#f0fdf4' : '#fef2f2';
        const corTexto = isLancado ? '#166534' : '#991b1b';

        html += `
        <div class="turma-card" style="background: ${corBg}; border-left: 4px solid ${corBorda};">
            <div style="font-size: 12px; font-weight: bold; color: #333; margin-bottom: 4px;">Turma: ${t.turma}</div>
            <div style="font-size: 11px; color: #555; margin-bottom: 6px;">Docente: ${t.docente}</div>
            <div style="font-size: 11px; font-weight: bold; color: ${corTexto}; margin-bottom: 6px;">Status: ${t.status}</div>`;

        if (t.escopo) {
            // Turma aberta a qualquer aluno ganha destaque: costuma explicar
            // ocupações atípicas em optativas e disciplinas compartilhadas
            const aberta = textoLimpo(t.escopo).includes('qualquer aluno');
            const escopoSeguro = escaparHtml(t.escopo);
            html += `<div class="turma-escopo ${aberta ? 'aberta' : ''}" title="Escopo: ${escopoSeguro}">${escopoSeguro}</div>`;
        }

        if (t.vagas_oferecidas !== undefined && t.vagas_oferecidas !== null) {
            const ajuste = t.vagas_aumentadas || 0;
            const efetivas = (t.vagas_efetivas !== undefined && t.vagas_efetivas !== null)
                ? t.vagas_efetivas : Math.max(0, t.vagas_oferecidas + ajuste);
            const ocupadas = t.vagas_ocupadas || 0;
            html += `<div class="turma-vagas">Vagas: <strong>${ocupadas}/${efetivas}</strong>`;
            if (ajuste !== 0) {
                const classe = ajuste > 0 ? 'aumento' : 'reducao';
                const rotulo = ajuste > 0 ? `aumento: +${ajuste}` : `redução: ${ajuste}`;
                html += ` (inicial: ${t.vagas_oferecidas})<span class="badge-ajuste ${classe}" title="Ajuste líquido de vagas em relação à oferta inicial">${rotulo}</span>`;
            }
            html += `</div>`;
        }

        if (t.horarios && t.horarios.length > 0) {
            let hasVal = false;
            let horHtml = `<div style="font-size: 11px; color: #555; margin-bottom: 6px;"><strong>Horários:</strong><br>`;

            t.horarios.forEach(h => {
                let partes = [];
                if (h.dia_nome) partes.push(h.dia_nome);
                if (h.dia_num) partes.push(`(${h.dia_num})`);
                if (h.inicio) partes.push(`- ${h.inicio}`);
                if (h.fim) partes.push(`às ${h.fim}`);

                if (partes.length > 0) {
                    hasVal = true;
                    horHtml += `<span style="display:inline-block; margin-left: 5px;">&bull; ${partes.join(' ')}</span><br>`;
                }
            });

            horHtml += `</div>`;
            if (hasVal) {
                html += horHtml;
            }
        }

        if (t.reprovados !== undefined && t.reprovados !== null) {
            html += `<div style="font-size: 11px; font-weight: bold; color: #e67e22; margin-top: 6px; border-top: 1px dashed #e67e22; padding-top: 5px;">  Reprovações Totais: ${t.reprovados}</div>`;

            if (t.reprovados > 0 && t.detalhe_reprovados) {
                const det = t.detalhe_reprovados;
                const pctNota = ((det.nota / t.reprovados) * 100).toFixed(0);
                const pctFalta = ((det.falta / t.reprovados) * 100).toFixed(0);
                const pctOutros = ((det.outros / t.reprovados) * 100).toFixed(0);
                html += `
                <div style="font-size: 10px; color: #555; margin-top: 5px;">
                    <div style="display: flex; align-items: center; margin-bottom: 3px;">
                        <span style="width: 48px;">Por Nota:</span>
                        <div style="flex-grow: 1; background: #fceceb; height: 6px; border-radius: 3px; margin: 0 5px; overflow: hidden;">
                            <div style="width: ${pctNota}%; background: #e74c3c; height: 100%;"></div>
                        </div>
                        <span style="width: 45px; text-align: right;">${det.nota} (${pctNota}%)</span>
                    </div>
                    <div style="display: flex; align-items: center; margin-bottom: 3px;">
                        <span style="width: 48px;">Por Falta:</span>
                        <div style="flex-grow: 1; background: #fdf3e8; height: 6px; border-radius: 3px; margin: 0 5px; overflow: hidden;">
                            <div style="width: ${pctFalta}%; background: #e67e22; height: 100%;"></div>
                        </div>
                        <span style="width: 45px; text-align: right;">${det.falta} (${pctFalta}%)</span>
                    </div>
                    <div style="display: flex; align-items: center;">
                        <span style="width: 48px;">Outros:</span>
                        <div style="flex-grow: 1; background: #fef5e6; height: 6px; border-radius: 3px; margin: 0 5px; overflow: hidden;">
                            <div style="width: ${pctOutros}%; background: #f39c12; height: 100%;"></div>
                        </div>
                        <span style="width: 45px; text-align: right;">${det.outros} (${pctOutros}%)</span>
                    </div>
                </div>`;
            }
        }

        html += `</div>`;
    });

    lista.innerHTML = html;
}
