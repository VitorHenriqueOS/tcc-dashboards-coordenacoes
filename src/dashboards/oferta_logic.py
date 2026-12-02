import pandas as pd
import textwrap
import re
from ui.templates import get_oferta_template

class DashboardApi:
    """
    Classe contendo a lógica de processamento dos dados (Controller / Model)
    """
    # Horários de início das aulas de 50 minutos da grade padrão
    SLOTS_INICIO = ['07:10', '08:00', '08:50', '09:50', '10:40', '11:30', '13:10', '14:00', '14:50',
                    '16:00', '16:50', '17:40', '18:10', '19:00', '19:50', '20:50', '21:40']

    def __init__(self, df, df_reprovados=None):
        self._df = df
        self._df_reprovados = df_reprovados
        self._unidades = sorted([u for u in df['SIGLA_UNIDADE'].unique() if pd.notna(u)])
        
        # Consolida e limpa a base de reprovados (se fornecida)
        if self._df_reprovados is not None:
            s_nota = pd.to_numeric(self._df_reprovados['TOTAL_REPROVADOS_NOTA'], errors='coerce').fillna(0) if 'TOTAL_REPROVADOS_NOTA' in self._df_reprovados.columns else 0
            s_falta = pd.to_numeric(self._df_reprovados['TOTAL_REPROVADOS_FALTA'], errors='coerce').fillna(0) if 'TOTAL_REPROVADOS_FALTA' in self._df_reprovados.columns else 0
            s_outros = pd.to_numeric(self._df_reprovados['TOTAL_OUTROS'], errors='coerce').fillna(0) if 'TOTAL_OUTROS' in self._df_reprovados.columns else 0
            
            self._df_reprovados['QTDE_REPROVADOS'] = s_nota + s_falta + s_outros
            
            for col in ['COD_ATIV_CURRIC', 'COD_TURMA', 'COD_CURSO']:
                if col in self._df_reprovados.columns:
                    self._df_reprovados[col] = self._df_reprovados[col].astype(str).str.replace(r'\.0$', '', regex=True).str.strip().str.upper()

    def get_unidades(self):
        return self._unidades

    def get_cursos(self, unidade):
        df_uni = self._df[self._df['SIGLA_UNIDADE'] == unidade]
        if 'NOME_CURSO' in df_uni.columns:
            cursos = sorted([c for c in df_uni['NOME_CURSO'].unique() if pd.notna(c)])
            return ["Todos"] + cursos
        return ["Todos"]

    def _quebrar_texto(self, texto, limite=35):
        if not isinstance(texto, str):
            texto = str(texto)
        return '<br>'.join(textwrap.wrap(texto, width=limite))

    def obter_dados(self, unidade, curso="Todos", docente_filtro=None, dia_filtro=None, horario_filtro=None):
        df_filtrado = self._df[self._df['SIGLA_UNIDADE'] == unidade].copy()
        
        # --- PROTEÇÃO CONTRA VALORES NULOS (NaN) QUE QUEBRAM O JAVASCRIPT ---
        if 'NOME_DOCENTE' in df_filtrado.columns:
            df_filtrado['NOME_DOCENTE'] = df_filtrado['NOME_DOCENTE'].fillna('Não Informado')
        if 'NOME_DISCIPLINA' in df_filtrado.columns:
            df_filtrado['NOME_DISCIPLINA'] = df_filtrado['NOME_DISCIPLINA'].fillna('Disciplina Sem Nome')
        if 'COD_TURMA' in df_filtrado.columns:
            df_filtrado['COD_TURMA'] = df_filtrado['COD_TURMA'].fillna('S/T')
            
        # Filtra por curso apenas se a coluna existir e o curso selecionado não for "Todos"
        if 'NOME_CURSO' in df_filtrado.columns and curso != "Todos":
            df_filtrado = df_filtrado[df_filtrado['NOME_CURSO'] == curso]
            
        df_filtrado['VAGAS_OCUPADAS'] = pd.to_numeric(df_filtrado['VAGAS_OCUPADAS'], errors='coerce').fillna(0)
        
        if 'VAGAS_OFERECIDAS' in df_filtrado.columns:
            df_filtrado['VAGAS_OFERECIDAS'] = pd.to_numeric(df_filtrado['VAGAS_OFERECIDAS'], errors='coerce').fillna(0)
        else:
            df_filtrado['VAGAS_OFERECIDAS'] = 0

        # Trata o bug do "1970-01-01" pegando apenas HH:MM
        def format_time_global(val):
            if pd.isna(val) or str(val).lower() in ['nan', 'nat', 'none', '<na>']: return None
            val_str = str(val).strip()
            if ' ' in val_str: 
                val_str = val_str.split(' ')[-1] # Pega apenas o final (hora)
            partes = val_str.split(':')
            if len(partes) >= 2:
                return f"{partes[0].zfill(2)}:{partes[1].zfill(2)}"
            return val_str

        if 'HR_INICIO' in df_filtrado.columns:
            df_filtrado['_HR_INICIO'] = df_filtrado['HR_INICIO'].apply(format_time_global)
        else:
            df_filtrado['_HR_INICIO'] = None

        if 'HR_FIM' in df_filtrado.columns:
            df_filtrado['_HR_FIM'] = df_filtrado['HR_FIM'].apply(format_time_global)
        else:
            df_filtrado['_HR_FIM'] = None

        # --- Expansão de cada linha nos horários-aula (slots) entre HR_INICIO e HR_FIM ---
        def hhmm_para_min(val):
            if not isinstance(val, str): return None
            m = re.match(r'^(\d{1,2}):(\d{2})$', val.strip())
            if not m: return None
            return int(m.group(1)) * 60 + int(m.group(2))

        inicios_dataset = [h for h in df_filtrado['_HR_INICIO'].dropna().unique() if hhmm_para_min(h) is not None]
        slots_grade = sorted(set(self.SLOTS_INICIO) | set(inicios_dataset), key=hhmm_para_min)
        slots_grade_min = [(sl, hhmm_para_min(sl)) for sl in slots_grade]

        def slots_ocupados(hr_inicio, hr_fim):
            if hr_inicio is None or pd.isna(hr_inicio): return [None]
            min_ini, min_fim = hhmm_para_min(hr_inicio), hhmm_para_min(hr_fim)
            if min_ini is None or min_fim is None or min_fim <= min_ini:
                return [hr_inicio]
            slots = [sl for sl, m in slots_grade_min if min_ini <= m < min_fim]
            return slots or [hr_inicio]

        def expandir_slots(df):
            """Retorna uma cópia com uma linha por slot ocupado (coluna _SLOT_HORARIO)."""
            df = df.copy()
            df['_SLOT_HORARIO'] = [slots_ocupados(i, f) for i, f in zip(df['_HR_INICIO'], df['_HR_FIM'])]
            return df.explode('_SLOT_HORARIO')
            
        def parse_dia(d):
            if pd.isna(d) or str(d).lower() in ['nan', 'nat', 'none', '<na>']: return None
            d_lower = str(d).lower().strip()
            if d_lower.startswith('seg'): return 'Seg'
            if d_lower.startswith('ter'): return 'Ter'
            if d_lower.startswith('qua'): return 'Qua'
            if d_lower.startswith('qui'): return 'Qui'
            if d_lower.startswith('sex'): return 'Sex'
            if d_lower.startswith('sáb') or d_lower.startswith('sab'): return 'Sáb'
            if d_lower.startswith('dom'): return 'Dom'
            return str(d).title()[:3]

        if 'DIA_SEMANA' in df_filtrado.columns:
            df_filtrado['_DIA_ABREV'] = df_filtrado['DIA_SEMANA'].apply(parse_dia)
        else:
            df_filtrado['_DIA_ABREV'] = None

        if docente_filtro:
            df_filtrado = df_filtrado[df_filtrado['NOME_DOCENTE'] == docente_filtro]
            
        # Salva o panorama atual para gerar o Heatmap sem que ele mesmo colapse para 1 célula
        df_heatmap_base = df_filtrado.copy()
            
        # Chave composta de identificação de turma única: evita colapsar turmas de cursos
        # distintos (ex.: Mestrado/Doutorado) com mesmo nome de disciplina e código de turma.
        cols_turma_unica = [c for c in ['COD_CURSO', 'COD_DISCIPLINA', 'COD_TURMA', 'NOME_DISCIPLINA'] if c in df_filtrado.columns]
        # Identificador da turma: ID_TURMA (único no SG). Sem ele, usa a chave composta.
        # Uma turma aparece em várias linhas (uma por horário e uma por docente) e deve contar uma vez.
        if 'ID_TURMA' in df_filtrado.columns and df_filtrado['ID_TURMA'].notna().all():
            chave_turma = ['ID_TURMA']
        else:
            chave_turma = cols_turma_unica

        if dia_filtro and horario_filtro:
            # Encontra as turmas únicas que acontecem nesse dia e horário
            # (considera todo o intervalo [HR_INICIO, HR_FIM) de cada linha, não apenas o início)
            df_slots = expandir_slots(df_filtrado[df_filtrado['_DIA_ABREV'] == dia_filtro])
            turmas_alvo = df_slots[df_slots['_SLOT_HORARIO'] == horario_filtro][chave_turma].drop_duplicates()
            # Mantém a grade integral da classe (inner join) para visualizar o card de detalhes corretamente
            df_filtrado = df_filtrado.merge(turmas_alvo, on=chave_turma, how='inner')

        # --- Lógica de Lançamento de Notas (KPI e Status) ---
        def is_lancado(sit):
            if pd.isna(sit): return False
            return 'LAN' in str(sit).strip().upper()

        if 'SITUACAO' in df_filtrado.columns:
            df_filtrado['_LANCADO'] = df_filtrado['SITUACAO'].apply(is_lancado)
        else:
            df_filtrado['_LANCADO'] = False
            
        # Base de turmas únicas para o KPI e painel lateral usando chave composta rigorosa
        colunas_status = ['COD_CURSO', 'NOME_DOCENTE', 'COD_DISCIPLINA', 'COD_TURMA', 'NOME_DISCIPLINA']
        col_pres_status = [col for col in colunas_status if col in df_filtrado.columns]
        
        # df_status: uma linha por turma e docente (painel lateral lista cada docente da turma)
        df_status = df_filtrado.sort_values(by='_LANCADO', ascending=False).drop_duplicates(subset=col_pres_status)
        # df_turmas: uma linha por turma (KPIs não podem contar a turma uma vez por docente)
        df_turmas = df_filtrado.sort_values(by='_LANCADO', ascending=False).drop_duplicates(subset=chave_turma)

        total_turmas_kpi = len(df_turmas)
        turmas_lancadas_kpi = int(df_turmas['_LANCADO'].astype(bool).sum())
        pct_lancadas = (turmas_lancadas_kpi / total_turmas_kpi * 100) if total_turmas_kpi > 0 else 0
        kpi_notas_html = f"{turmas_lancadas_kpi}/{total_turmas_kpi} <span style='font-size: 18px; color: #7f8c8d;'>({pct_lancadas:.1f}%)</span>"

        # Cada docente recebe todos os alunos das turmas em que leciona (co-docência conta para todos)
        df_docente = df_filtrado.drop_duplicates(subset=chave_turma + ['NOME_DOCENTE'])

        trabalho_docente = df_docente.groupby('NOME_DOCENTE', as_index=False)['VAGAS_OCUPADAS'].sum()
        trabalho_docente = trabalho_docente.sort_values(by='VAGAS_OCUPADAS', ascending=True)
        
        nomes_originais = trabalho_docente['NOME_DOCENTE'].tolist()
        y_data1 = trabalho_docente['NOME_DOCENTE'].apply(lambda x: self._quebrar_texto(x, 30)).tolist()
        x_data1 = trabalho_docente['VAGAS_OCUPADAS'].astype(int).tolist()
        altura_grafico1 = max(400, len(y_data1) * 35 + 50)
        
        grafico1_data = [{
            "type": "bar", "x": x_data1, "y": y_data1, "customdata": nomes_originais,
            "orientation": "h", "marker": {"color": "#636efa"},
            "hovertemplate": "%{x}<extra></extra>"
        }]
        
        grafico1_layout = {
            "title": None, "xaxis": {"title": "Vagas Ocupadas"},
            "yaxis": {"automargin": True, "tickfont": {"size": 11}, "tickpad": 15},
            "margin": {"l": 15, "r": 35, "t": 20, "b": 45}, "height": altura_grafico1 
        }

        # Uma linha por turma; disciplinas distintas com o mesmo nome (códigos diferentes) ficam separadas
        df_disc = df_turmas
        chave_disc = ['COD_DISCIPLINA', 'NOME_DISCIPLINA'] if 'COD_DISCIPLINA' in df_disc.columns else ['NOME_DISCIPLINA']

        agg_dict = {'VAGAS_OCUPADAS': 'sum', 'VAGAS_OFERECIDAS': 'sum'}
        if 'COD_TURMA' in df_disc.columns:
            agg_dict['COD_TURMA'] = lambda x: ', '.join(x.dropna().astype(str).unique())

        taxa_disc = df_disc.groupby(chave_disc, as_index=False, dropna=False).agg(agg_dict)
        # Nomes repetidos recebem o código no rótulo para não se fundirem no eixo do gráfico
        nomes_repetidos = set(taxa_disc['NOME_DISCIPLINA'][taxa_disc['NOME_DISCIPLINA'].duplicated(keep=False)])
        
        taxa_disc['TAXA_OCUPACAO'] = taxa_disc.apply(
            lambda row: (row['VAGAS_OCUPADAS'] / row['VAGAS_OFERECIDAS'] * 100) if row['VAGAS_OFERECIDAS'] > 0 else 0,
            axis=1
        )
        taxa_disc['TAXA_OCUPACAO'] = taxa_disc['TAXA_OCUPACAO'].fillna(0) # Proteção extra para taxa
        taxa_disc = taxa_disc.sort_values(by='TAXA_OCUPACAO', ascending=True)

        y_data2, hover_text2, detalhes_disciplinas = [], [], {}
        
        for _, row in taxa_disc.iterrows():
            nome_disc = row['NOME_DISCIPLINA']
            cod_disc_row = row.get('COD_DISCIPLINA')
            mask_disc = df_status['NOME_DISCIPLINA'] == nome_disc
            mask_disc_t = df_turmas['NOME_DISCIPLINA'] == nome_disc
            if 'COD_DISCIPLINA' in chave_disc:
                mask_disc &= df_status['COD_DISCIPLINA'] == cod_disc_row
                mask_disc_t &= df_turmas['COD_DISCIPLINA'] == cod_disc_row
            turmas_da_disc = df_status[mask_disc]          # turma x docente (painel lateral)
            turmas_unicas_disc = df_turmas[mask_disc_t]    # turmas (contagem de lançamentos)

            rotulo = f"{nome_disc} ({cod_disc_row})" if nome_disc in nomes_repetidos else nome_disc
            label_final = self._quebrar_texto(rotulo, 35)
            y_data2.append(label_final)
            
            lista_turmas = []
            for _, t_row in turmas_da_disc.iterrows():
                turma = str(t_row.get('COD_TURMA', 'N/A'))
                prof = str(t_row.get('NOME_DOCENTE', 'N/A'))
                curso_nome = str(t_row.get('NOME_CURSO', t_row.get('COD_CURSO', 'N/A')))
                status = "Lançado" if t_row.get('_LANCADO', False) else "Pendente"
                
                # Resgata Horários limitados àquela turma e disciplina
                mask_turma = (df_filtrado['NOME_DISCIPLINA'] == nome_disc)
                for col in ['COD_TURMA', 'NOME_DOCENTE', 'COD_CURSO', 'COD_DISCIPLINA']:
                    if col in t_row and pd.notna(t_row[col]):
                        mask_turma &= (df_filtrado[col] == t_row[col])
                
                horarios_df = df_filtrado[mask_turma]
                cols_horario = [c for c in ['DIA_DA_SEMANA', '_DIA_ABREV', '_HR_INICIO', 'HR_FIM'] if c in horarios_df.columns]
                
                horarios_lista = []
                if cols_horario:
                    horarios_unicos = horarios_df[cols_horario].drop_duplicates()
                    for _, h_row in horarios_unicos.iterrows():
                        dia_num = h_row.get('DIA_DA_SEMANA')
                        dia_nome = h_row.get('_DIA_ABREV')
                        hr_inicio = h_row.get('_HR_INICIO')
                        hr_fim = format_time_global(h_row.get('HR_FIM')) # Aplica formatação on-the-fly para o fim
                        
                        def safe_str(val, is_num=False):
                            if pd.isna(val) or str(val).lower() in ['nan', 'nat', 'none', '<na>']: return ""
                            if is_num:
                                try: return str(int(float(val)))
                                except: return str(val)
                            return str(val).strip()

                        inicio_val = str(hr_inicio) if pd.notna(hr_inicio) and hr_inicio else ""
                        fim_val = str(hr_fim) if pd.notna(hr_fim) and hr_fim else ""

                        if safe_str(dia_nome) or safe_str(dia_num) or inicio_val or fim_val:
                            horarios_lista.append({
                                "dia_num": safe_str(dia_num, is_num=True),
                                "dia_nome": safe_str(dia_nome),
                                "inicio": inicio_val,
                                "fim": fim_val
                            })

                reprovados_val = None
                detalhe_reprovados = None

                if self._df_reprovados is not None:
                    cod_disc_raw = t_row.get('COD_DISCIPLINA', t_row.get('COD_ATIV_CURRIC', 'DESCONHECIDO'))
                    
                    if cod_disc_raw == 'DESCONHECIDO':
                        rep_match = re.search(r'Disciplina-(.+?)-\d{4}', str(nome_disc), re.IGNORECASE)
                        if rep_match: cod_disc_raw = rep_match.group(1)
                    
                    cod_disc = str(cod_disc_raw).replace('.0', '').strip().upper()
                    cod_curso_oferta = str(t_row.get('COD_CURSO', '')).replace('.0', '').strip().upper()
                    turma_clean = str(turma).replace('.0', '').strip().upper()
                    
                    mask = (self._df_reprovados.get('COD_ATIV_CURRIC', '') == cod_disc) & \
                           (self._df_reprovados.get('COD_TURMA', '') == turma_clean) & \
                           (self._df_reprovados.get('COD_CURSO', '') == cod_curso_oferta)
                    
                    match_df = self._df_reprovados[mask]
                    
                    if 'ANO' in t_row and 'ANO' in match_df.columns:
                        ano_oferta = str(t_row.get('ANO', '')).replace('.0', '').strip()
                        match_ano = match_df[match_df['ANO'].astype(str).str.replace(r'\.0$', '', regex=True).str.strip() == ano_oferta]
                        if not match_ano.empty:
                            match_df = match_ano
                    
                    if not match_df.empty:
                        reprovados_val = int(match_df['QTDE_REPROVADOS'].sum())
                        detalhe_reprovados = {
                            "nota": int(match_df['TOTAL_REPROVADOS_NOTA'].sum()),
                            "falta": int(match_df['TOTAL_REPROVADOS_FALTA'].sum()),
                            "outros": int(match_df['TOTAL_OUTROS'].sum())
                        }

                turma_dict = {
                    "turma": turma, "docente": prof, "curso": curso_nome, 
                    "status": status, "horarios": horarios_lista
                }
                if reprovados_val is not None:
                    turma_dict["reprovados"] = reprovados_val
                    turma_dict["detalhe_reprovados"] = detalhe_reprovados
                    
                lista_turmas.append(turma_dict)
            
            detalhes_disciplinas[label_final] = lista_turmas
            
            codigo = row.get('COD_DISCIPLINA', row.get('COD_TURMA', 'N/A'))
            hover_base = f"Código: {codigo}<br>Vagas Oferecidas: {int(row['VAGAS_OFERECIDAS'])}<br>Vagas Ocupadas: {int(row['VAGAS_OCUPADAS'])}"
            hover_status = f"<br><b>Status de Lançamento:</b> {int(turmas_unicas_disc['_LANCADO'].astype(bool).sum())}/{len(turmas_unicas_disc)} turmas"
            hover_text2.append(hover_base + hover_status)

        x_data2 = taxa_disc['TAXA_OCUPACAO'].round(1).tolist()

        grafico2_data = [{
            "type": "bar", "x": x_data2, "y": y_data2, "text": [f"{v}%" for v in x_data2],
            "textposition": "auto", "orientation": "h", "marker": {"color": "#00cc96"},
            "hovertext": hover_text2, "hovertemplate": "%{hovertext}<extra></extra>"
        }]
        
        grafico2_layout = {
            "title": None, 
            "xaxis": {"title": "Taxa (%)", "range": [0, max([100] + x_data2) + 5]},
            "yaxis": {"automargin": True, "tickfont": {"size": 11}, "tickpad": 15},
            "margin": {"l": 10, "r": 30, "t": 20, "b": 40}, "height": max(400, len(y_data2) * 45 + 50)
        }

        nota_horarios = ""
        grafico3_data = []
        grafico3_layout = {
            "title": None,
            "xaxis": {"title": None, "side": "top", "tickfont": {"size": 12}, "showgrid": False},
            "yaxis": {"title": None, "type": "category", "autorange": "reversed", "tickfont": {"size": 12}, "showgrid": False},
            "margin": {"l": 45, "r": 15, "t": 35, "b": 10}, 
            "height": 200
        }
        
        # Base de turmas para a notificação de preenchimento
        total_turmas_unicas = df_heatmap_base[chave_turma].drop_duplicates().shape[0]
        df_heat = expandir_slots(df_heatmap_base.dropna(subset=['_DIA_ABREV', '_HR_INICIO']))
        df_heat = df_heat.dropna(subset=['_SLOT_HORARIO'])
        
        if not df_heat.empty:
            turmas_com_horario = df_heat[chave_turma].drop_duplicates().shape[0]
            nota_horarios = f"{turmas_com_horario} de {total_turmas_unicas} turmas possuem horário informado."
            
            # Agrupa por (dia, slot) e deduplica turmas dentro de cada célula:
            # uma aula contínua conta em todos os slots que cobre; linhas repetidas ou
            # fracionadas que caem no mesmo dia/slot (ex.: co-docência) contam uma única vez.
            heat_agg = (
                df_heat.drop_duplicates(subset=['_DIA_ABREV', '_SLOT_HORARIO'] + chave_turma)
                .groupby(['_DIA_ABREV', '_SLOT_HORARIO'])
                .size()
                .reset_index(name='COUNT')
            )
            pivot_heat = heat_agg.pivot(index='_SLOT_HORARIO', columns='_DIA_ABREV', values='COUNT').fillna(0)
            
            map_dias_sort = {'Seg': 1, 'Ter': 2, 'Qua': 3, 'Qui': 4, 'Sex': 5, 'Sáb': 6, 'Dom': 7}
            dias_presentes = sorted(pivot_heat.columns, key=lambda d: map_dias_sort.get(d, 99))
            pivot_heat = pivot_heat.reindex(columns=dias_presentes)
            pivot_heat = pivot_heat.sort_index(ascending=True)
            
            z_data = pivot_heat.values.tolist()
            x_data = pivot_heat.columns.tolist()
            y_data = pivot_heat.index.tolist()
            
            # --- CORREÇÃO AQUI: Cast de numpy.int64 para int padrão ---
            max_z = int(pivot_heat.values.max()) if pivot_heat.values.size > 0 else 1
            
            hover_text3, text_data = [], []
            for i, row in enumerate(z_data):
                hover_row, text_row = [], []
                for j, val in enumerate(row):
                    if val > 0:
                        hover_row.append(f"<b>{x_data[j]}</b><br>Horário: {y_data[i]}<br>Turmas: {int(val)}")
                        text_row.append(str(int(val)))
                    else:
                        hover_row.append("Sem turmas")
                        text_row.append("") # Deixa o visual limpo no zero
                hover_text3.append(hover_row)
                text_data.append(text_row)

            grafico3_data = [{
                "type": "heatmap",
                "x": x_data,
                "y": y_data,
                "z": z_data,
                "colorscale": [[0.0, '#f4f7f6'], [0.01, '#d6eaf8'], [0.5, '#3498db'], [1.0, '#154360']],
                "text": text_data,
                "texttemplate": "%{text}",
                "textfont": {"color": "auto", "size": 13},
                "hovertemplate": "%{text}<extra></extra>" if "text" else "%{hovertext}<extra></extra>",
                "hovertext": hover_text3,
                "showscale": True,
                "colorbar": {
                    "thickness": 10,
                    "len": 0.7,
                    "tickmode": "array",
                    "tickvals": [0, max_z],
                    "ticktext": ["Menos", "Mais"],
                    "outlinewidth": 0,
                    "tickfont": {"size": 11, "color": "#7f8c8d"}
                }
            }]
            
            # Adiciona o contorno de seleção vermelha (interativo)
            if dia_filtro and horario_filtro:
                grafico3_data.append({
                    "type": "scatter",
                    "x": [dia_filtro], "y": [horario_filtro],
                    "mode": "markers",
                    "marker": {"symbol": "square", "size": 32, "color": "rgba(0,0,0,0)", "line": {"color": "#e74c3c", "width": 3}},
                    "hoverinfo": "skip", "showlegend": False
                })

            grafico3_layout["height"] = max(180, len(y_data) * 35 + 40)

        # Vagas contadas uma vez por turma (a soma do gráfico de docentes repete turmas com co-docência)
        total_vagas = int(df_turmas['VAGAS_OCUPADAS'].sum())
        total_docentes = len(y_data1)
        
        return {
            "total_vagas": total_vagas,
            "total_docentes": total_docentes,
            "media_vagas_por_docente": round(total_vagas / total_docentes, 1) if total_docentes > 0 else 0,
            "kpi_notas": kpi_notas_html,
            "detalhes_disciplinas": detalhes_disciplinas,
            "nota_horarios": nota_horarios,
            "grafico1_data": grafico1_data, "grafico1_layout": grafico1_layout,
            "grafico2_data": grafico2_data, "grafico2_layout": grafico2_layout,
            "grafico3_data": grafico3_data, "grafico3_layout": grafico3_layout
        }

def preparar_dashboard(df_oferta, df_reprovados=None):
    """
    Inicializa os dados a partir de um DataFrame de oferta pré-carregado
    e opcionalmente o de reprovados.
    """
    df_dashboard = df_oferta.copy()
    
    replaces = {
        'Graduação em': 'G', 'Bacharelado': 'B',
        'Integral': 'I', 'Noturno': 'N', 'Monte Carmelo': 'MC',
        'Curso de': '', 'Mestrado': 'M', 'Doutorado': 'D',
        'Patos de Minas': 'PM', 'Licenciatura': 'L',
        'Acadêmico': 'A'
    }
    
    if 'NOME_CURSO' in df_dashboard.columns:
        df_dashboard['NOME_CURSO'] = df_dashboard['NOME_CURSO'].replace(replaces, regex=True)
        
    api = DashboardApi(df_dashboard, df_reprovados)
    html = get_oferta_template()
    
    return api, html