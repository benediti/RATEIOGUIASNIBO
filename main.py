"""
Sistema Integrado de Rateio NIBO - Novo Fluxo com 5 Abas
Fluxo: 1) Fornecedor -> 2) Categoria -> 3) Datas -> 4) Planilha -> 5) JSON
Versao: 2.5 - Geração correta de JSON com categories e costCenters mapeados
"""

import streamlit as st
import pandas as pd
import json
import io
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
import sys
import os
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

# Adicionar diretório ao path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Importar módulos customizados
from modulo_importacao_excel import (
    listar_abas_excel, 
    importar_dados_projeto, 
    validar_estrutura_planilha,
    converter_valor_numerico
)
from modulo_consolidacao_rateio import (
    processar_rateios,
    validar_rateio,
    exportar_rateios_json,
    exportar_rateios_individuais
)

# ========================================
# CONFIGURAÇÃO DA PÁGINA
# ========================================
st.set_page_config(
    page_title="Rateio NIBO - Novo Fluxo",
    page_icon="$",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ========================================
# INICIALIZAR VARIÁVEIS DE SESSÃO
# ========================================
if "etapa_atual" not in st.session_state:
    st.session_state.etapa_atual = 0
    st.session_state.fornecedor_selecionado = None
    st.session_state.categoria_selecionada = None
    st.session_state.categoria_uuid = None
    st.session_state.data_agendamento = datetime.now()
    st.session_state.data_vencimento = datetime.now() + timedelta(days=30)
    st.session_state.data_competencia = datetime.now()
    st.session_state.arquivo_enviado = None
    st.session_state.df_processado = None
    st.session_state.rateios = None
    st.session_state.processado = False

# ========================================
# FUNÇÕES AUXILIARES
# ========================================

def _versao_arquivo(nome_arquivo):
    """Data de modificação da planilha. Entra na chave do cache, para que
    uma planilha nova no GitHub seja recarregada sem reiniciar o app."""
    for pasta in (os.getcwd(), os.path.dirname(os.path.abspath(__file__))):
        caminho = os.path.join(pasta, nome_arquivo)
        if os.path.exists(caminho):
            return os.path.getmtime(caminho)
    return None

@st.cache_data
def carregar_fornecedores_nibo(versao_arquivo=None):
    """Carrega lista de fornecedores Nibo"""
    try:
        # Procurar fornecedores_nibo.xlsx em diferentes caminhos
        caminhos_possiveis = [
            os.path.join(os.getcwd(), "fornecedores_nibo.xlsx"),
            os.path.join(os.path.dirname(__file__), "fornecedores_nibo.xlsx"),
        ]
        
        for caminho in caminhos_possiveis:
            if os.path.exists(caminho):
                df = pd.read_excel(caminho)
                if len(df.columns) >= 2:
                    return df
        
        # Retornar exemplo padrão
        return pd.DataFrame({
            'Nome': ['Nibo Supplier 1', 'Nibo Supplier 2', 'Nibo Supplier 3', 'Nibo Supplier 4'],
            'ID': ['1b5c6808-754b-4842-8c0d-ee064a695688', 
                   'e00a5c53-1234-5678-9abc-def012345678',
                   'abc12345-6789-abcd-ef01-234567890123',
                   'def67890-1234-5678-9abc-def012345678']
        })
    except Exception as e:
        return pd.DataFrame({
            'Nome': ['Nibo Supplier 1', 'Nibo Supplier 2', 'Nibo Supplier 3', 'Nibo Supplier 4'],
            'ID': ['1b5c6808-754b-4842-8c0d-ee064a695688', 
                   'e00a5c53-1234-5678-9abc-def012345678',
                   'abc12345-6789-abcd-ef01-234567890123',
                   'def67890-1234-5678-9abc-def012345678']
        })

@st.cache_data
def carregar_centros_custo_nibo(versao_arquivo=None):
    """Carrega lista completa de centros de custo com IDs de cliente"""
    try:
        caminhos_possiveis = [
            os.path.join(os.getcwd(), "centros_de_custo.xlsx"),
            os.path.join(os.path.dirname(__file__), "centros_de_custo.xlsx"),
        ]
        
        for caminho in caminhos_possiveis:
            if os.path.exists(caminho):
                try:
                    df = pd.read_excel(caminho)
                    # Esperado: colunas 'ID EMPRESA', 'Nome Centro de Custo', 'ID Cliente'
                    if 'ID EMPRESA' in df.columns and 'ID Cliente' in df.columns:
                        return df
                except Exception as e:
                    pass
        
        # Retornar empty se não encontrar
        return pd.DataFrame(columns=['ID EMPRESA', 'Nome Centro de Custo', 'ID Cliente'])
    except Exception as e:
        return pd.DataFrame(columns=['ID EMPRESA', 'Nome Centro de Custo', 'ID Cliente'])

@st.cache_data
def carregar_categorias_mapeadas(versao_arquivo=None):
    """Carrega lista de categorias com IDs"""
    try:
        caminhos_possiveis = [
            os.path.join(os.getcwd(), "categorias_nibo.xlsx"),
            os.path.join(os.path.dirname(__file__), "categorias_nibo.xlsx"),
        ]
        
        for caminho in caminhos_possiveis:
            if os.path.exists(caminho):
                df = pd.read_excel(caminho)
                if 'Nome' in df.columns and 'ID' in df.columns:
                    return df
        
        # Retornar exemplo padrão
        return pd.DataFrame({
            'Nome': ['13º Salário 3212104', '14º Salário 3212105', 'Férias 3212106', 'FGTS 3212107'],
            'ID': ['3212104', '3212105', '3212106', '3212107']
        })
    except Exception as e:
        return pd.DataFrame({
            'Nome': ['13º Salário 3212104', '14º Salário 3212105', 'Férias 3212106', 'FGTS 3212107'],
            'ID': ['3212104', '3212105', '3212106', '3212107']
        })

def gerar_json_postman_correto_com_clientes(
    fornecedor_id: str,
    descricao: str,
    categoria_id: str,
    data_inicio: str,
    data_vencimento: str,
    data_accrual: str,
    centros_custo_df: pd.DataFrame,
    centros_nibo_df: pd.DataFrame,
    referencia: str = "ITAU",
    cost_center_value_type: int = 0
) -> Dict:
    """
    Gera JSON Postman correto mapeando os centros com IDs de cliente.
    
    Structure:
    - categories[].categoryId: UUID da categoria
    - categories[].value: SOMA de todos os costCenters
    - costCenters[].costCenterId: ID Cliente (UUID) ← CORRETO!
    - costCenters[].value: Valor individual desse centro
    
    Args:
        fornecedor_id: stakeholderId (UUID do fornecedor)
        descricao: Descrição do documento
        categoria_id: UUID da categoria
        data_inicio: scheduleDate (YYYY-MM-DD)
        data_vencimento: dueDate (YYYY-MM-DD)
        data_accrual: accrualDate (YYYY-MM-DD)
        centros_custo_df: DataFrame com centros consolidados (colunas: 'costCenterId', 'value')
        centros_nibo_df: DataFrame com mapeamento Nibo (colunas: 'ID EMPRESA', 'ID Cliente')
        referencia: reference (padrão: "ITAU")
        cost_center_value_type: tipo de valor (padrão: 0)
    
    Returns:
        Dict com JSON estruturado corretamente
    """
    
    # Preparar lista de centros de custo com mapeamento de cliente
    centros_lista = []
    valor_total_calculado = 0.0  # Usar acumulador ao invés de .sum()
    
    for _, row in centros_custo_df.iterrows():
        centro_id_empresa = int(row['costCenterId'])
        valor_centro = float(row['value'])
        
        # Arredondar para 2 casas decimais AQUI para evitar problemas de precision
        valor_centro_arredondado = round(valor_centro, 2)
        valor_total_calculado += valor_centro_arredondado
        
        # Procurar ID Cliente no mapeamento Nibo
        cliente_id = None
        if not centros_nibo_df.empty:
            match = centros_nibo_df[centros_nibo_df['ID EMPRESA'] == centro_id_empresa]
            if not match.empty:
                cliente_id = match.iloc[0]['ID Cliente']
        
        # costCenterId = ID Cliente (UUID), não ID EMPRESA!
        centro = {
            "costCenterId": cliente_id if cliente_id else str(centro_id_empresa),  # UUID do cliente
            "value": valor_centro_arredondado  # Arredondado!
        }
        
        centros_lista.append(centro)
    
    # Usar o valor calculado (já arredondado) ao invés de .sum()
    valor_total = valor_total_calculado
    
    # Montar JSON estruturado
    json_postman = {
        "stakeholderId": fornecedor_id,
        "description": descricao,
        "reference": referencia,
        "scheduleDate": data_inicio,
        "dueDate": data_vencimento,
        "accrualDate": data_accrual,
        "scheduleValue": round(valor_total, 2),  # Valor total do agendamento (NIBO espera isso!)
        "categories": [
            {
                "categoryId": categoria_id,
                "value": round(valor_total, 2)
            }
        ],
        "costCenterValueType": cost_center_value_type,
        "costCenters": centros_lista
    }
    
    return json_postman

def validar_json_postman(json_obj: Dict) -> Tuple[bool, List[str]]:
    """
    Valida se o JSON Postman está estruturado corretamente.
    
    Validações:
    - categories[].value == SUM(costCenters[].value)
    - Todos os campos obrigatórios presentes
    - IDs em formato correto
    
    Returns:
        Tuple[bool, List[str]]: (é_válido, lista_de_erros)
    """
    
    erros = []
    
    # Validar estrutura básica
    if 'categories' not in json_obj:
        erros.append("❌ Campo 'categories' não encontrado")
    if 'costCenters' not in json_obj:
        erros.append("❌ Campo 'costCenters' não encontrado")
    
    if not erros:  # Se houver erros estruturais, retornar agora
        # Validar soma de valores
        categoria_value = json_obj['categories'][0]['value']
        soma_centros = sum(cc['value'] for cc in json_obj['costCenters'])
        
        if abs(categoria_value - soma_centros) > 0.01:  # Tolerância para arredondamento
            erros.append(
                f"❌ Soma dos costCenters ({soma_centros:.2f}) != "
                f"categoryValue ({categoria_value:.2f})"
            )
        
        # Validar campos obrigatórios
        campos_obrigatorios = [
            'stakeholderId', 'description', 'reference',
            'scheduleDate', 'dueDate', 'accrualDate'
        ]
        
        for campo in campos_obrigatorios:
            if campo not in json_obj or not json_obj[campo]:
                erros.append(f"❌ Campo obrigatório '{campo}' vazio ou ausente")
    
    return len(erros) == 0, erros

def gerar_template_excel(fornecedor_id: str, fornecedor_nome: str, categoria: str, 
                        data_vencimento: str, data_pagamento: str, data_competencia: str):
    """Gera template Excel para envio para fornecedor"""
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rateio"
    
    # ========== SEÇÃO DE INFORMAÇÕES (Linhas 1-8) ==========
    # Linha 1: Títulos
    ws['A1'] = "INFORMAÇÕES DO RATEIO"
    ws['A1'].font = Font(bold=True, size=12)
    
    # Linha 3: Fornecedor
    ws['A3'] = "Fornecedor:"
    ws['B3'] = fornecedor_nome
    ws['B3'].font = Font(bold=True)
    
    # Linha 4: ID Fornecedor
    ws['A4'] = "ID Fornecedor:"
    ws['B4'] = fornecedor_id
    
    # Linha 5: Categoria
    ws['A5'] = "Categoria:"
    ws['B5'] = categoria
    
    # Linha 6: Data Vencimento
    ws['A6'] = "Data Vencimento:"
    ws['B6'] = data_vencimento
    
    # Linha 7: Data Pagamento
    ws['A7'] = "Data Pagamento:"
    ws['B7'] = data_pagamento
    
    # Linha 8: Data Competência
    ws['A8'] = "Data Competência:"
    ws['B8'] = data_competencia
    
    # ========== CABEÇALHOS (Linha 9) ==========
    ws['A9'] = "idsetor"
    ws['B9'] = "valor"
    
    # Formatação cabeçalhos
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    
    for col in ['A', 'B']:
        cell = ws[f'{col}9']
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    
    # ========== DADOS (Linhas 10+) ==========
    # Adicionar 20 linhas vazias para preenchimento
    for row in range(10, 30):
        ws[f'A{row}'].alignment = Alignment(horizontal="center")
        ws[f'B{row}'].alignment = Alignment(horizontal="right")
        ws[f'B{row}'].number_format = '0.00'
    
    # Larguras das colunas
    ws.column_dimensions['A'].width = 20
    ws.column_dimensions['B'].width = 15
    
    return wb

def processar_resposta_fornecedor(arquivo, fornecedor_id: str, categoria: str, 
                                  data_vencimento: str, data_pagamento: str, data_competencia: str):
    """
    Processa resposta do fornecedor e gera JSON com estrutura correta.
    
    Estrutura correta:
    - categories[].categoryId: UUID da categoria
    - categories[].value: SOMA de todos os costCenters
    - costCenters[].costCenterId: ID EMPRESA (numérico)
    - costCenters[].costCenterClientId: ID Cliente (UUID)
    - costCenters[].value: Valor individual desse centro
    """
    
    try:
        # Tentar encontrar a aba automaticamente
        try:
            abas = listar_abas_excel(arquivo)
            aba_selecionada = None
            
            # Procurar por aba com nomes comuns
            for nome_aba in ['projeto', 'rateio', 'dados', 'plan', 'sheet1']:
                if nome_aba.lower() in [a.lower() for a in abas]:
                    aba_selecionada = [a for a in abas if a.lower() == nome_aba.lower()][0]
                    break
            
            # Se não encontrou, usar primeira aba
            if aba_selecionada is None:
                aba_selecionada = abas[0]
            
            # Importar dados
            df, erros_import = importar_dados_projeto(arquivo, sheet_name=aba_selecionada)
            
            if df.empty:
                mensagens = ["Erro ao importar dados:"] + erros_import
                return None, mensagens
            
        except Exception as e:
            return None, [f"Erro ao importar arquivo: {str(e)}"]
        
        # Consolidar por centro de custo
        consolidado = df.groupby('centro de custo')['valor'].sum().reset_index()
        consolidado.columns = ['costCenterId', 'value']
        
        # Garantir que todos os valores estão arredondados para 2 casas decimais
        consolidado['value'] = consolidado['value'].apply(lambda x: round(x, 2))
        
        # Carregar mapeamentos
        centros_nibo_df = carregar_centros_custo_nibo(_versao_arquivo("centros_de_custo.xlsx"))
        
        # Validar centros de custo
        centros_invalidos = []
        centros_sem_cliente = []
        
        for _, row in consolidado.iterrows():
            try:
                cost_center_id = int(row['costCenterId'])
            except:
                centros_invalidos.append(str(row['costCenterId']))
                continue
            
            # Verificar se existe em Nibo
            if not centros_nibo_df.empty:
                match = centros_nibo_df[centros_nibo_df['ID EMPRESA'] == cost_center_id]
                if match.empty:
                    centros_invalidos.append(str(cost_center_id))
                elif pd.isna(match.iloc[0]['ID Cliente']):
                    centros_sem_cliente.append(str(cost_center_id))
        
        if consolidado.empty:
            return None, ["Erro: Nenhum dado válido encontrado na planilha"]
        
        # Gerar JSON usando a função com mapeamento de clientes
        json_rateio = gerar_json_postman_correto_com_clientes(
            fornecedor_id=fornecedor_id,
            descricao=f"Rateio - {categoria}",
            categoria_id=categoria,
            data_inicio=data_pagamento,
            data_vencimento=data_vencimento,
            data_accrual=data_competencia,
            centros_custo_df=consolidado,
            centros_nibo_df=centros_nibo_df,
            referencia="ITAU",
            cost_center_value_type=0
        )
        
        # Validar JSON gerado
        json_valido, erros_validacao = validar_json_postman(json_rateio)
        
        # Montar mensagens
        mensagens = []
        
        # Se há centros inválidos, adicionar aviso
        if centros_invalidos:
            mensagens.append("⚠️ ATENÇÃO: Centros de custo não encontrados no Nibo!")
            mensagens.append(f"   Inválidos: {', '.join(centros_invalidos)}")
            mensagens.append("   ⚠️ RISCO: Enviar para Nibo pode resultar em erro!")
        
        if centros_sem_cliente:
            mensagens.append("⚠️ AVISO: Centros sem ID Cliente mapeado:")
            mensagens.append(f"   {', '.join(centros_sem_cliente)}")
        
        # Adicionar resultado de validação JSON
        if json_valido:
            total = json_rateio['categories'][0]['value']
            num_centros = len(json_rateio['costCenters'])
            mensagens.append(f"✅ JSON válido: {num_centros} centros de custo. Total: R$ {total:,.2f}")
        else:
            mensagens.extend(erros_validacao)
        
        return json_rateio, mensagens
        
    except Exception as e:
        return None, [f"Erro ao processar: {str(e)}"]

# ========================================
# HEADER
# ========================================
st.markdown("""
<style>
    .header-main {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        padding: 2rem;
        border-radius: 10px;
        color: white;
    }
    .header-main h1 {
        margin: 0;
    }
</style>
<div class="header-main">
    <h1> Sistema de Rateio NIBO - Novo Fluxo</h1>
    <p>Gestão Integrada: Fornecedor → Categoria → Datas → Planilha → JSON</p>
</div>
""", unsafe_allow_html=True)

st.markdown("---")

# ========================================
# SIDEBAR - RESUMO DO FLUXO
# ========================================
with st.sidebar:
    st.subheader(" Resumo do Fluxo")
    
    # Indicador de progresso
    etapas = [
        "1⃣ Fornecedor",
        "2⃣ Categoria",
        "3⃣ Datas",
        "4⃣ Planilha",
        "5⃣ JSON"
    ]
    
    for i, etapa in enumerate(etapas):
        if i <= st.session_state.etapa_atual:
            st.markdown(f" {etapa}")
        else:
            st.markdown(f" {etapa}")
    
    st.markdown("---")
    
    # Botão Reset
    if st.button(" Reiniciar Fluxo", use_container_width=True):
        for key in st.session_state.keys():
            del st.session_state[key]
        st.rerun()

# ========================================
# ABA 1: SELECIONAR FORNECEDOR
# ========================================
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "1⃣ Fornecedor",
    "2⃣ Categoria",
    "3⃣ Datas",
    "4⃣ Planilha",
    "5⃣ JSON"
])

with tab1:
    st.header("Passo 1: Selecionar Fornecedor")
    st.write("Escolha o fornecedor que receberá a planilha de rateio")
    
    st.markdown("---")
    
    df_fornecedores = carregar_fornecedores_nibo(_versao_arquivo("fornecedores_nibo.xlsx"))
    
    if not df_fornecedores.empty:
        # Criar lista de opções
        col_nome = df_fornecedores.columns[0]
        col_id = df_fornecedores.columns[1]
        
        opcoes = [f"{row[col_nome]} ({row[col_id][:8]}...)" 
                  for idx, row in df_fornecedores.iterrows()]
        
        idx_selecionado = st.selectbox(
            "Selecione o fornecedor:",
            range(len(df_fornecedores)),
            format_func=lambda x: opcoes[x],
            key="select_fornecedor"
        )
        
        fornecedor_selecionado = df_fornecedores.iloc[idx_selecionado]
        # Armazenar como dicionário simples
        st.session_state.fornecedor_selecionado = {
            'nome': str(fornecedor_selecionado[col_nome]),
            'id': str(fornecedor_selecionado[col_id])
        }
        st.session_state.etapa_atual = max(0, st.session_state.etapa_atual)
        
        # Mostrar detalhes
        st.markdown("### Detalhes do Fornecedor")
        col1, col2 = st.columns(2)
        
        with col1:
            st.write(f"**Nome:** {st.session_state.fornecedor_selecionado['nome']}")
        
        with col2:
            st.write(f"**ID:** `{st.session_state.fornecedor_selecionado['id']}`")
        
        # Botão para próxima etapa
        if st.button(" Confirmar e Próxima Etapa", type="primary", use_container_width=True):
            st.session_state.etapa_atual = 1
            st.rerun()
    else:
        st.warning("Nenhum fornecedor disponível. Verifique o arquivo fornecedores_nibo.xlsx")

# ========================================
# ABA 2: SELECIONAR CATEGORIA
# ========================================
with tab2:
    st.header("Passo 2: Selecionar Categoria")
    st.write("Escolha a categoria de rateio (ex: 13º Salário, Férias, etc.)")
    
    st.markdown("---")
    
    if st.session_state.fornecedor_selecionado is not None:
        df_categorias = carregar_categorias_mapeadas(_versao_arquivo("categorias_nibo.xlsx"))
        
        if not df_categorias.empty:
            col_nome = 'Nome'
            col_id = 'ID'
            
            opcoes_categoria = [str(row[col_nome]) for idx, row in df_categorias.iterrows()]
            
            categoria_idx = st.selectbox(
                "Selecione a categoria:",
                range(len(df_categorias)),
                format_func=lambda x: opcoes_categoria[x],
                key="select_categoria"
            )
            
            categoria_row = df_categorias.iloc[categoria_idx]
            categoria_nome = str(categoria_row[col_nome])
            categoria_uuid = str(categoria_row[col_id])
            
            st.session_state.categoria_selecionada = categoria_nome
            st.session_state.categoria_uuid = categoria_uuid
            st.session_state.etapa_atual = max(1, st.session_state.etapa_atual)
            
            # Mostrar detalhes
            st.markdown("### Detalhes da Categoria")
            col1, col2 = st.columns(2)
            
            with col1:
                st.write(f"**Categoria:** {categoria_nome}")
            
            with col2:
                st.write(f"**ID:** `{categoria_uuid}`")
            
            # Botão para próxima etapa
            if st.button(" Confirmar e Próxima Etapa", type="primary", use_container_width=True, key="btn_cat"):
                st.session_state.etapa_atual = 2
                st.rerun()
        else:
            st.warning("Nenhuma categoria disponível")
    else:
        st.info(" Selecione um fornecedor na aba anterior primeiro")

# ========================================
# ABA 3: SELECIONAR DATAS
# ========================================
with tab3:
    st.header("Passo 3: Definir Datas")
    st.write("Configure as datas de agendamento, vencimento e competência")
    
    st.markdown("---")
    
    if st.session_state.categoria_selecionada is not None:
        col1, col2, col3 = st.columns(3)
        
        with col1:
            data_agendamento = st.date_input(
                " Data de Agendamento:",
                value=st.session_state.data_agendamento,
                key="date_agendamento"
            )
            st.session_state.data_agendamento = data_agendamento
        
        with col2:
            data_vencimento = st.date_input(
                " Data de Vencimento:",
                value=st.session_state.data_vencimento,
                key="date_vencimento"
            )
            st.session_state.data_vencimento = data_vencimento
        
        with col3:
            data_competencia = st.date_input(
                " Data de Competência:",
                value=st.session_state.data_competencia,
                key="date_competencia"
            )
            st.session_state.data_competencia = data_competencia
        
        st.session_state.etapa_atual = max(2, st.session_state.etapa_atual)
        
        # Resumo
        st.markdown("### Resumo das Datas")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.write(f"**Agendamento:** {data_agendamento.strftime('%d/%m/%Y')}")
        
        with col2:
            st.write(f"**Vencimento:** {data_vencimento.strftime('%d/%m/%Y')}")
        
        with col3:
            st.write(f"**Competência:** {data_competencia.strftime('%d/%m/%Y')}")
        
        # Botão para próxima etapa
        if st.button(" Confirmar e Próxima Etapa", type="primary", use_container_width=True, key="btn_data"):
            st.session_state.etapa_atual = 3
            st.rerun()
    else:
        st.info(" Selecione a categoria na aba anterior primeiro")

# ========================================
# ABA 4: UPLOAD PLANILHA
# ========================================
with tab4:
    st.header("Passo 4: Enviar Planilha de Rateio")
    st.write("Faça upload da planilha preenchida pelo fornecedor com os centros de custo e valores")
    
    st.markdown("---")
    
    if st.session_state.data_competencia is not None:
        # Opção 1: Download do template
        st.subheader(" Baixar Template")
        st.write("Clique no botão abaixo para baixar um template pronto para enviar ao fornecedor:")
        
        if st.session_state.fornecedor_selecionado is not None and st.session_state.categoria_selecionada is not None:
            fornecedor_nome = st.session_state.fornecedor_selecionado['nome']
            fornecedor_id = st.session_state.fornecedor_selecionado['id']
            categoria = st.session_state.categoria_selecionada
            
            # Gerar template
            wb = gerar_template_excel(
                str(fornecedor_id),
                str(fornecedor_nome),
                str(categoria),
                st.session_state.data_vencimento.strftime('%d/%m/%Y'),
                st.session_state.data_agendamento.strftime('%d/%m/%Y'),
                st.session_state.data_competencia.strftime('%d/%m/%Y')
            )
            
            # Converter para bytes
            buffer = io.BytesIO()
            wb.save(buffer)
            buffer.seek(0)
            
            st.download_button(
                label=" Baixar Template Excel",
                data=buffer.getvalue(),
                file_name=f"Template_Rateio_{fornecedor_nome.replace(' ', '_')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
        
        st.markdown("---")
        
        # Opção 2: Upload do arquivo preenchido
        st.subheader(" Upload do Arquivo Preenchido")
        st.write("Envie a planilha preenchida pelo fornecedor:")
        
        arquivo_enviado = st.file_uploader(
            "Selecione o arquivo Excel preenchido",
            type=["xlsx", "xls"],
            key="upload_planilha"
        )
        
        if arquivo_enviado:
            st.session_state.arquivo_enviado = arquivo_enviado
            st.success(" Arquivo carregado com sucesso!")
            
            st.session_state.etapa_atual = max(3, st.session_state.etapa_atual)
            
            # Botão para próxima etapa
            if st.button(" Processar e Ir para Próxima Etapa", type="primary", use_container_width=True, key="btn_upload"):
                st.session_state.etapa_atual = 4
                st.rerun()
    else:
        st.info(" Defina as datas na aba anterior primeiro")

# ========================================
# ABA 5: GERAR E BAIXAR JSON
# ========================================
with tab5:
    st.header("Passo 5: Visualizar e Exportar JSON")
    st.write("Revise os dados e gere o JSON para envio à API Nibo")
    
    st.markdown("---")
    
    # Inicializar variável de descrição customizada se não existir
    if "descricao_customizada" not in st.session_state:
        st.session_state.descricao_customizada = None
    
    if st.session_state.arquivo_enviado is not None:
        # Processar arquivo
        with st.spinner("Processando arquivo..."):
            json_gerado, mensagens = processar_resposta_fornecedor(
                st.session_state.arquivo_enviado,
                st.session_state.fornecedor_selecionado['id'],
                st.session_state.categoria_uuid,  # Usar UUID ao invés do nome
                st.session_state.data_vencimento.strftime('%Y-%m-%d'),
                st.session_state.data_agendamento.strftime('%Y-%m-%d'),
                st.session_state.data_competencia.strftime('%Y-%m-%d')
            )
        
        # Exibir mensagens
        for msg in mensagens:
            if "Erro" in msg or "" in msg:
                st.error(msg)
            else:
                st.success(msg)
        
        if json_gerado:
            st.session_state.rateios = {
                st.session_state.fornecedor_selecionado['id']: json_gerado
            }
            st.session_state.processado = True
        else:
            st.stop()
    
    if st.session_state.processado and st.session_state.rateios:
        # Exibir JSON
        st.subheader(" Informações do Rateio")
        
        fornecedor_id = list(st.session_state.rateios.keys())[0]
        json_rateio = st.session_state.rateios[fornecedor_id]
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.write(f"**Fornecedor (Stakeholder):** {json_rateio.get('stakeholderId', 'N/A')}")
            st.write(f"**Descrição:** {json_rateio.get('description', 'N/A')}")
            st.write(f"**Referência:** {json_rateio.get('reference', 'N/A')}")
        
        with col2:
            st.write(f"**Data de Agendamento:** {json_rateio.get('scheduleDate', 'N/A')}")
            st.write(f"**Data de Vencimento:** {json_rateio.get('dueDate', 'N/A')}")
            st.write(f"**Data de Competência:** {json_rateio.get('accrualDate', 'N/A')}")
        
        # NOVO: Campo para editar descrição
        st.markdown("---")
        st.subheader(" Editar Descrição")
        descricao_original = json_rateio.get('description', '')
        descricao_editada = st.text_input(
            "Edite a descrição se necessário:",
            value=descricao_original,
            key="input_descricao",
            help="Deixe em branco para manter a descrição original"
        )
        
        # Se usuário editou a descrição, atualizar no JSON
        if descricao_editada and descricao_editada != descricao_original:
            json_rateio['description'] = descricao_editada
            st.success("✅ Descrição atualizada no JSON!")
        
        # Centros de custo
        st.subheader(" Centros de Custo")
        df_centros = pd.DataFrame(json_rateio.get('costCenters', []))
        st.dataframe(df_centros, use_container_width=True)
        
        # Total
        total_rateio = sum(cc['value'] for cc in json_rateio.get('costCenters', []))
        st.metric("Valor Total", f"R$ {total_rateio:,.2f}")
        
        # JSON formatado
        st.subheader(" JSON para API Nibo")
        json_formatado = json.dumps(json_rateio, indent=2, ensure_ascii=False)
        st.code(json_formatado, language="json")
        
        # Downloads
        st.markdown("---")
        st.subheader(" Download")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.download_button(
                label=" Download JSON",
                data=json_formatado,
                file_name=f"rateio_{fornecedor_id[:8]}.json",
                mime="application/json",
                use_container_width=True
            )
        
        with col2:
            # Preparar dados para download
            arquivo_data = st.session_state.arquivo_enviado.getvalue()
            if isinstance(arquivo_data, bytes):
                try:
                    arquivo_data = arquivo_data.decode('utf-8', errors='replace')
                except Exception:
                    arquivo_data = arquivo_data.decode('latin-1', errors='replace')
            
            st.download_button(
                label=" Download Planilha (CSV)",
                data=arquivo_data,
                file_name=f"rateio_dados_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv",
                use_container_width=True
            )
    else:
        st.info(" Envie a planilha preenchida na aba anterior")

# ========================================
# FOOTER
# ========================================
st.markdown("---")
st.markdown("""
**Dúvidas?**
-  Formato de data: DD/MM/YYYY
-  Valores: use ponto (.) ou vírgula (,) como separador decimal
-  ID Setor: copie exatamente do arquivo de centros de custo
-  Suporte: contato@equippe.com.br
""")
