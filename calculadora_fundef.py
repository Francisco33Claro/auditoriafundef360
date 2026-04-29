import streamlit as st
import pandas as pd
import numpy as np
import io

# =====================================================================
# 1. CONFIGURAÇÃO DA INTERFACE (Aparência Corporativa)
# =====================================================================
st.set_page_config(page_title="Auditoria FUNDEF 360º", page_icon="🏛️", layout="wide")

st.markdown("""
    <style>
    .metric-box { background-color: #f8f9fa; padding: 15px; border-radius: 8px; text-align: center; box-shadow: 1px 1px 5px rgba(0,0,0,0.1); }
    .metric-title { font-size: 12px; color: #6c757d; font-weight: bold; text-transform: uppercase; }
    .metric-value { font-size: 20px; color: #0f3057; font-weight: bold; }
    .highlight { color: #d9534f; border-left: 4px solid #d9534f;} 
    .success-box { border-left: 4px solid #28a745; }
    </style>
""", unsafe_allow_html=True)

# =====================================================================
# 2. MOTORES DE CÁLCULO (Funções Internas)
# =====================================================================
def calcular_irrf_mensal(base_mensal):
    """Regra de Transição IRRF 2026 (Isenção 5k e parcela a deduzir)"""
    if base_mensal <= 5000.00:
        return 0.00
    elif 5000.00 < base_mensal <= 7350.00:
        imposto_base = (base_mensal * 0.275) - 908.73
        desconto_adicional = max(0, 978.62 - (0.133145 * base_mensal))
        return max(0, imposto_base - desconto_adicional)
    else:
        return max(0, (base_mensal * 0.275) - 908.73)

def processar_arquivo_sip(uploaded_file):
    """Lê o arquivo enviado pela interface e conserta as quebras de linha"""
    conteudo = uploaded_file.getvalue().decode('utf-8', errors='replace').splitlines()
    registros_validos = []
    registro_atual = ""
    
    for linha in conteudo:
        linha = linha.strip()
        if not linha: continue
        if not registro_atual:
            registro_atual = linha
        else:
            registro_atual += " " + linha
            
        if registro_atual.count('|') >= 8:
            registros_validos.append(registro_atual.split('|')[:9])
            registro_atual = ""
            
    colunas = ['Nome', 'CPF', 'Data_Admissao', 'Data_Desligamento', 'Cod_Cargo_Inicial', 'Nome_Cargo_Inicial', 'Cod_Cargo_Atual', 'Nome_Cargo_Atual', 'Horas_Semanas']
    return pd.DataFrame(registros_validos, columns=colunas)

# =====================================================================
# 3. INTERFACE DO USUÁRIO (O Sistema Web)
# =====================================================================
st.title("🏛️ Plataforma Integrada de Rateio FUNDEF")
st.caption("Processamento SIP > Apuração de Cotas > Retenção de IRRF (RRA)")
st.markdown("---")

# Painel Superior: Upload e Valores Globais
col1, col2 = st.columns([1, 2])

with col1:
    st.subheader("1. Base de Dados (SIP)")
    arquivo_txt = st.file_uploader("Anexe o arquivo .txt extraído do SIP", type=['txt'])

with col2:
    st.subheader("2. Valores Globais do Precatório (Os 60%)")
    c1, c2 = st.columns(2)
    with c1:
        valor_principal_global = st.number_input("Valor Principal (R$)", min_value=0.0, value=3000000.0, step=10000.0)
    with c2:
        valor_juros_global = st.number_input("Valor Juros de Mora (R$) - Isento", min_value=0.0, value=500000.0, step=10000.0)
        
    valor_total_pot = valor_principal_global + valor_juros_global
    proporcao_juros = valor_juros_global / valor_total_pot if valor_total_pot > 0 else 0

st.markdown("<br>", unsafe_allow_html=True)

# =====================================================================
# 4. PROCESSAMENTO E MÁGICA
# =====================================================================
if arquivo_txt is not None:
    if st.button("🚀 Processar Rateio Completo e Calcular Impostos"):
        with st.spinner('Auditando base do SIP, apurando cotas e processando malha fina do IRRF...'):
            
            # 1. Carregar Dados
            df = processar_arquivo_sip(arquivo_txt)
            
            # 2. Tratar Datas e Horas
            df['Data_Admissao'] = pd.to_datetime(df['Data_Admissao'], errors='coerce', dayfirst=True)
            df['Data_Desligamento'] = pd.to_datetime(df['Data_Desligamento'], errors='coerce', dayfirst=True)
            df['Horas_Semanas'] = pd.to_numeric(df['Horas_Semanas'], errors='coerce').fillna(20)
            
            # 3. Calcular Meses e Cotas (1998 a 2006)
            inicio_fundef = pd.to_datetime('1998-01-01')
            fim_fundef = pd.to_datetime('2006-12-31')
            
            df['Inicio_Calculo'] = df['Data_Admissao'].clip(lower=inicio_fundef)
            df['Fim_Calculo'] = df['Data_Desligamento'].fillna(fim_fundef).clip(upper=fim_fundef)
            
            mask_valido = df['Inicio_Calculo'] <= df['Fim_Calculo']
            anos = df['Fim_Calculo'].dt.year - df['Inicio_Calculo'].dt.year
            meses = df['Fim_Calculo'].dt.month - df['Inicio_Calculo'].dt.month
            df['Meses_FUNDEF'] = np.where(mask_valido, (anos * 12 + meses + 1), 0)
            
            df['Peso_Jornada'] = np.where(df['Horas_Semanas'] >= 40, 2, 1)
            df['Total_Cotas'] = df['Meses_FUNDEF'] * df['Peso_Jornada']
            
            # Filtro Magistério
            df['Valido_Magisterio'] = df['Nome_Cargo_Atual'].str.contains('PROFESSOR|SUPERVISOR|PEDAGOGO|DIRETOR', case=False, na=False) | \
                                      df['Nome_Cargo_Inicial'].str.contains('PROFESSOR|SUPERVISOR|PEDAGOGO|DIRETOR', case=False, na=False)
            
            # =========================================================
            # O PULO DO GATO: RATEIO FINANCEIRO E IMPOSTOS
            # =========================================================
            # Isolar apenas quem tem direito e trabalhou no período
            df_aprovados = df[(df['Valido_Magisterio'] == True) & (df['Total_Cotas'] > 0)].copy()
            
            total_cotas_municipio = df_aprovados['Total_Cotas'].sum()
            valor_por_cota = valor_total_pot / total_cotas_municipio if total_cotas_municipio > 0 else 0
            
            # Função para rodar o cálculo financeiro em cada professor
            def aplicar_financeiro(row):
                bruto = row['Total_Cotas'] * valor_por_cota
                juros_ind = bruto * proporcao_juros
                principal_trib = bruto - juros_ind
                base_mensal = principal_trib / row['Meses_FUNDEF']
                
                irrf_mensal = calcular_irrf_mensal(base_mensal)
                irrf_total = irrf_mensal * row['Meses_FUNDEF']
                liquido = bruto - irrf_total
                
                return pd.Series([bruto, juros_ind, principal_trib, irrf_total, liquido])
                
            df_aprovados[['Valor_Bruto', 'Juros_Isento', 'Principal_Trib', 'IRRF_Retido', 'Valor_Liquido']] = df_aprovados.apply(aplicar_financeiro, axis=1)

            # =========================================================
            # 5. DASHBOARD DE RESULTADOS
            # =========================================================
            st.markdown("---")
            st.subheader("📊 Resumo Executivo do Rateio")
            
            r1, r2, r3, r4 = st.columns(4)
            with r1: st.markdown(f"<div class='metric-box'><div class='metric-title'>Total de Servidores Aprovados</div><div class='metric-value'>{len(df_aprovados)}</div></div>", unsafe_allow_html=True)
            with r2: st.markdown(f"<div class='metric-box'><div class='metric-title'>Total de Cotas Apuradas</div><div class='metric-value'>{total_cotas_municipio:,.0f}</div></div>", unsafe_allow_html=True)
            with r3: st.markdown(f"<div class='metric-box'><div class='metric-title'>Valor Unitário da Cota</div><div class='metric-value'>R$ {valor_por_cota:,.2f}</div></div>", unsafe_allow_html=True)
            with r4: st.markdown(f"<div class='metric-box highlight'><div class='metric-title'>Total IRRF Retido p/ Município</div><div class='metric-value'>R$ {df_aprovados['IRRF_Retido'].sum():,.2f}</div></div>", unsafe_allow_html=True)
            
            st.markdown("<br>", unsafe_allow_html=True)
            
            # =========================================================
            # 6. PRÉVIA DA PLANILHA E DOWNLOAD
            # =========================================================
            st.subheader("📑 Prévia da Folha de Pagamento")
            
            # Limpar colunas de datas para exibição ficar mais bonita
            df_aprovados['Data_Admissao'] = df_aprovados['Data_Admissao'].dt.strftime('%d/%m/%Y')
            df_aprovados['Data_Desligamento'] = df_aprovados['Data_Desligamento'].dt.strftime('%d/%m/%Y')
            
            colunas_exibicao = ['Nome', 'CPF', 'Horas_Semanas', 'Meses_FUNDEF', 'Total_Cotas', 'Valor_Bruto', 'IRRF_Retido', 'Valor_Liquido']
            st.dataframe(df_aprovados[colunas_exibicao].style.format({'Valor_Bruto': 'R$ {:.2f}', 'IRRF_Retido': 'R$ {:.2f}', 'Valor_Liquido': 'R$ {:.2f}'}), use_container_width=True)

            # Botão de Download do Excel em Memória
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df_aprovados.to_excel(writer, index=False, sheet_name='Folha_FUNDEF')
            excel_data = output.getvalue()
            
            st.download_button(
                label="📥 BAIXAR FOLHA DE PAGAMENTO COMPLETA (EXCEL)",
                data=excel_data,
                file_name="Folha_Pagamento_FUNDEF_Auditada.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary"
            )