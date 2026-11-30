// Configuração comum dos gráficos Plotly.
// O botão de câmera padrão do Plotly baixa o PNG por um link de download do
// navegador, que a janela do pywebview (WebView2/Qt) não salva em lugar nenhum.
// Ele é trocado por um botão que gera o PNG e pede ao Python para gravá-lo na
// pasta Downloads do usuário (ver AppRouter.salvar_grafico_png).

function avisoDownload(texto, erro) {
    let el = document.getElementById('aviso-download');
    if (!el) {
        el = document.createElement('div');
        el.id = 'aviso-download';
        el.style.cssText = 'position:fixed;right:20px;bottom:20px;z-index:10000;max-width:420px;' +
            'padding:10px 14px;border-radius:6px;color:#fff;font:13px sans-serif;' +
            'box-shadow:0 2px 8px rgba(0,0,0,.25);transition:opacity .3s;word-break:break-all;';
        document.body.appendChild(el);
    }
    el.textContent = texto;
    el.style.background = erro ? '#c0392b' : '#2e7d32';
    el.style.opacity = '1';
    clearTimeout(el._timer);
    el._timer = setTimeout(() => { el.style.opacity = '0'; }, 5000);
}

function tituloGrafico(gd) {
    const t = gd.layout && gd.layout.title;
    const texto = (typeof t === 'string' ? t : (t && t.text)) || gd.id || 'grafico';
    return texto.replace(/<[^>]*>/g, ' ');
}

async function baixarGraficoPng(gd) {
    try {
        const dataUrl = await Plotly.toImage(gd, {
            format: 'png', scale: 2,
            width: gd._fullLayout.width, height: gd._fullLayout.height
        });
        const res = await pywebview.api.salvar_grafico_png(tituloGrafico(gd), dataUrl);
        avisoDownload(res.mensagem, !res.sucesso);
    } catch (error) {
        console.error('Erro ao salvar o gráfico:', error);
        avisoDownload('Erro ao salvar o gráfico.', true);
    }
}

const CONFIG_PLOTLY = {
    responsive: true,
    modeBarButtonsToRemove: ['toImage'],
    modeBarButtonsToAdd: [{
        name: 'baixarPng',
        title: 'Baixar como PNG (pasta Downloads)',
        icon: Plotly.Icons.camera,
        click: baixarGraficoPng
    }]
};
