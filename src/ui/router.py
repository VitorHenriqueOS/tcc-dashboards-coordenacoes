import atexit
import base64
import binascii
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import webview

from core.file_selector import FileService
from dashboards import oferta_logic, enade_logic, evadidos_logic
from dashboards.alunos_logic import salvar_csv
from ui.templates import get_menu_template

def _pasta_downloads():
    """Pasta Downloads do usuário, mesmo que ele a tenha mudado de lugar."""
    if sys.platform == 'win32':
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            # FOLDERID_Downloads
            guid = uuid.UUID('{374DE290-123F-4565-9164-39C4925E467B}')
            caminho = ctypes.c_wchar_p()
            shell32 = ctypes.windll.shell32
            shell32.SHGetKnownFolderPath.argtypes = [
                ctypes.c_char_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
            if shell32.SHGetKnownFolderPath(guid.bytes_le, 0, None, ctypes.byref(caminho)) == 0:
                try:
                    return Path(caminho.value)
                finally:
                    ctypes.windll.ole32.CoTaskMemFree(caminho)
        except Exception:
            pass
    else:
        try:
            saida = subprocess.run(['xdg-user-dir', 'DOWNLOAD'], capture_output=True,
                                   text=True, timeout=2).stdout.strip()
            # Sem a pasta configurada, o xdg-user-dir devolve a própria home
            if saida and Path(saida) != Path.home():
                return Path(saida)
        except (OSError, subprocess.SubprocessError):
            pass
    return Path.home() / 'Downloads'


class AppRouter:
    """
    Roteador que gerencia a navegação entre as telas do Dashboard (Controller).
    """
    def __init__(self, data_manager):
        self.data_manager = data_manager
        self._window = None
        self._api_oferta = None
        self._api_enade = None
        self._api_evadidos = None
        self._pasta_paginas = None
        self._contador_paginas = itertools.count(1)
        self._pagina_atual = None

    def set_window(self, window):
        self._window = window

    def pedir_novo_arquivo(self):
        return FileService().selecionar_arquivo(self._window)

    def get_menu_html(self):
        return get_menu_template()

    def carregar_arquivo(self):
        """
        Abre o seletor de arquivos (permitindo múltiplos arquivos) e pede 
        ao DataManager para processar as planilhas.
        Retorna um dicionário com o status da operação para o JavaScript.
        """
        caminhos_arquivos = self.pedir_novo_arquivo()
        if not caminhos_arquivos:
            return {"sucesso": False, "mensagem": "Seleção cancelada"}

        # Envia a lista de caminhos para processamento em lote
        sucesso, mensagem = self.data_manager.carregar_arquivos(caminhos_arquivos)
        return {"sucesso": sucesso, "mensagem": mensagem}

    def _exportar_csv(self, df, nome_base):
        """Pergunta onde salvar e grava o recorte em CSV. Retorna o status para o JavaScript."""
        if df is None or df.empty:
            return {"sucesso": False, "mensagem": "Nenhum aluno para exportar."}

        nome_sugerido = re.sub(r'[^\w\-]+', '_', nome_base).strip('_') + '.csv'
        caminho = self._window.create_file_dialog(
            dialog_type=webview.FileDialog.SAVE,
            save_filename=nome_sugerido,
            file_types=('Arquivos CSV (*.csv)', 'Todos os arquivos (*.*)')
        )
        if isinstance(caminho, (list, tuple)):
            caminho = caminho[0] if caminho else None
        if not caminho:
            return {"sucesso": False, "mensagem": "Exportação cancelada."}
        if not caminho.lower().endswith('.csv'):
            caminho += '.csv'

        try:
            salvar_csv(df, caminho)
        except Exception as e:
            return {"sucesso": False, "mensagem": f"Erro ao salvar o arquivo: {e}"}
        return {"sucesso": True, "mensagem": f"{len(df)} aluno(s) exportado(s) para {os.path.basename(caminho)}."}

    def salvar_grafico_png(self, titulo, data_url):
        """
        Grava na pasta Downloads o PNG gerado pelo botão de câmera dos gráficos
        (ver web/comum/graficos.js). O download padrão do Plotly não funciona
        dentro da janela do pywebview. Retorna o status para o JavaScript.
        """
        prefixo = 'data:image/png;base64,'
        if not isinstance(data_url, str) or not data_url.startswith(prefixo):
            return {"sucesso": False, "mensagem": "Imagem inválida."}
        try:
            conteudo = base64.b64decode(data_url[len(prefixo):], validate=True)
        except (binascii.Error, ValueError):
            return {"sucesso": False, "mensagem": "Imagem inválida."}

        nome = re.sub(r'[^\w\-]+', '_', str(titulo or '')).strip('_')[:80] or 'grafico'
        try:
            pasta = _pasta_downloads()
            pasta.mkdir(parents=True, exist_ok=True)
            caminho = pasta / f"{nome}.png"
            n = 1
            while caminho.exists():
                caminho = pasta / f"{nome} ({n}).png"
                n += 1
            caminho.write_bytes(conteudo)
        except OSError as e:
            return {"sucesso": False, "mensagem": f"Erro ao salvar a imagem: {e}"}
        return {"sucesso": True, "mensagem": f"Imagem salva em {caminho}"}

    def limpar_dados(self):
        """Pede confirmação e descarta todas as planilhas carregadas (memória e disco)."""
        confirmado = self._window.create_confirmation_dialog(
            'Limpar dados',
            'Descartar todas as planilhas carregadas?\n\n'
            'Os dashboards ficarão indisponíveis até que os relatórios sejam enviados novamente.'
        )
        if not confirmado:
            return {"sucesso": False, "mensagem": "Limpeza cancelada"}
        self._api_oferta = self._api_enade = self._api_evadidos = None
        sucesso, mensagem = self.data_manager.limpar_dados()
        return {"sucesso": sucesso, "mensagem": mensagem}

    def get_status_arquivos(self):
        return self.data_manager.obter_status_arquivos()

    def _gravar_pagina(self, html_content):
        """
        Grava a página num arquivo temporário e devolve o endereço file:///.
        Não usamos load_html porque o WebView2 (Windows) e o Qt (Linux) recusam
        HTML acima de 2 MB, e as páginas carregam o Plotly.js local (~3,6 MB)
        por <script src="file:///...">, o que só funciona numa página file://.
        Cada navegação usa um nome novo (abrir o mesmo endereço pode não recarregar).
        """
        if self._pasta_paginas is None:
            self._pasta_paginas = tempfile.mkdtemp(prefix='DashboardsCoordenacoes-')
            atexit.register(shutil.rmtree, self._pasta_paginas, ignore_errors=True)
        caminho = os.path.join(self._pasta_paginas, f'pagina-{next(self._contador_paginas)}.html')
        # utf-8-sig: páginas de erro sem <meta charset> também mostram acentos
        with open(caminho, 'w', encoding='utf-8-sig') as f:
            f.write(html_content)
        if self._pagina_atual:
            try:
                os.remove(self._pagina_atual)
            except OSError:
                pass
        self._pagina_atual = caminho
        return Path(caminho).as_uri()

    def _navegar(self, html_content):
        url = self._gravar_pagina(html_content)

        def transicao():
            time.sleep(0.1)
            self._window.load_url(url)

        threading.Thread(target=transicao, daemon=True).start()

    def abrir_oferta(self):
        if not self.data_manager.esta_pronto('oferta'):
            return  

        try:
            df_oferta = self.data_manager.obter_dados('oferta')
            df_reprovados = self.data_manager.obter_dados('reprovados')
            
            self._api_oferta, html = oferta_logic.preparar_dashboard(df_oferta, df_reprovados)
            self._navegar(html)
        except Exception as e:
            self._navegar(f"<h2>Erro de processamento da Oferta: {e}</h2><button onclick='pywebview.api.voltar_menu()'>Voltar</button>")

    def abrir_enade(self):
        if not self.data_manager.esta_pronto('enade'):
            return

        try:
            df_enade = self.data_manager.obter_dados('enade')
            self._api_enade, html = enade_logic.preparar_dashboard(df_enade)
            self._navegar(html)
        except Exception as e:
            self._navegar(f"<h2>Erro de processamento do ENADE: {e}</h2><button onclick='pywebview.api.voltar_menu()'>Voltar</button>")

    def abrir_evadidos(self):
        if not self.data_manager.esta_pronto('evadidos'):
            return

        try:
            df_evadidos = self.data_manager.obter_dados('evadidos')
            self._api_evadidos, html = evadidos_logic.preparar_dashboard(df_evadidos)
            self._navegar(html)
        except Exception as e:
            self._navegar(f"<h2>Erro de processamento da Evasão: {e}</h2><button onclick='pywebview.api.voltar_menu()'>Voltar</button>")

    def voltar_menu(self):
        self._navegar(self.get_menu_html())

    # ==========================================
    # DELEGAÇÃO DE MÉTODOS PARA O JAVASCRIPT
    # ==========================================

    # --- Dashboard de Oferta ---
    def get_unidades(self):
        if self._api_oferta and self.data_manager.esta_pronto('oferta'): 
            return self._api_oferta.get_unidades()
        return []
    
    def get_cursos(self, unidade):
        if self._api_oferta and self.data_manager.esta_pronto('oferta'):
             return self._api_oferta.get_cursos(unidade)
        return []

    def obter_dados(self, unidade, curso, docente=None, dia=None, horario=None):
        if self._api_oferta and self.data_manager.esta_pronto('oferta'):
             return self._api_oferta.obter_dados(unidade, curso, docente, dia, horario)
        return {}

    # --- Dashboard de Percentual ENADE ---
    def get_cursos_enade(self):
        if self._api_enade:
            return self._api_enade.get_cursos()
        return []

    def get_sexos_enade(self):
        if self._api_enade:
            return self._api_enade.get_sexos()
        return []

    def obter_dados_enade(self, curso="Todos", sexo="Todos", filtros=None):
        if self._api_enade:
            return self._api_enade.obter_dados(curso, sexo, filtros)
        return {}

    def obter_alunos_enade(self, curso="Todos", sexo="Todos", filtros=None):
        if self._api_enade:
            return self._api_enade.obter_alunos(curso, sexo, filtros)
        return {"colunas": [], "alunos": [], "aviso": None}

    def exportar_alunos_enade(self, curso="Todos", sexo="Todos", filtros=None):
        if not self._api_enade:
            return {"sucesso": False, "mensagem": "Painel não carregado."}
        df = self._api_enade.recorte_original(curso, sexo, filtros)
        sufixo = "" if curso == "Todos" else f"_{curso}"
        return self._exportar_csv(df, f"alunos_enade{sufixo}")

    # --- Dashboard de Evasão e Titulação ---
    def get_cursos_evadidos(self):
        if self._api_evadidos:
            return self._api_evadidos.get_cursos()
        return []

    def get_sexos_evadidos(self):
        if self._api_evadidos:
            return self._api_evadidos.get_sexos()
        return []

    def obter_dados_evadidos(self, curso="Todos", sexo="Todos", filtros=None):
        if self._api_evadidos:
            return self._api_evadidos.obter_dados(curso, sexo, filtros)
        return {}

    def obter_alunos_evadidos(self, curso="Todos", sexo="Todos", filtros=None):
        if self._api_evadidos:
            return self._api_evadidos.obter_alunos(curso, sexo, filtros)
        return {"colunas": [], "alunos": [], "aviso": None}

    def exportar_alunos_evadidos(self, curso="Todos", sexo="Todos", filtros=None):
        if not self._api_evadidos:
            return {"sucesso": False, "mensagem": "Painel não carregado."}
        df = self._api_evadidos.recorte_original(curso, sexo, filtros)
        sufixo = "" if curso == "Todos" else f"_{curso}"
        return self._exportar_csv(df, f"alunos_evasao{sufixo}")
