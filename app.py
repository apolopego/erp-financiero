import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime, timedelta
from fpdf import FPDF
import os
import base64
import altair as alt
import io

# --- CONFIGURACIÓN ---
st.set_page_config(page_title="DataFlow ERP 42.0", layout="wide", page_icon="🚀")

if not os.path.exists("archivos"):
    os.makedirs("archivos")

# --- ESTILOS ---
st.markdown("""
    <style>
    .stMetric {
        background-color: #f8f9fa;
        padding: 10px;
        border-radius: 5px;
        border-left: 5px solid #4CAF50;
    }
    div[data-testid="stExpander"] div[role="button"] p {
        font-size: 1.1rem;
        font-weight: bold;
    }
    </style>
""", unsafe_allow_html=True)

# --- BASE DE DATOS ---
def init_db():
    conn = sqlite3.connect('dataflow.db')
    c = conn.cursor()
    
    # Clientes
    c.execute('''CREATE TABLE IF NOT EXISTS clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT, nombre_interno TEXT, razon_social TEXT, rfc TEXT, regimen_fiscal TEXT, 
                calle TEXT, numero_ext TEXT, numero_int TEXT, colonia TEXT, municipio TEXT, estado TEXT, cp TEXT, 
                nombre_contacto TEXT, email_contacto TEXT, celular_contacto TEXT, dias_credito INTEGER DEFAULT 30, observaciones TEXT)''')
    
    # Catálogo
    c.execute('''CREATE TABLE IF NOT EXISTS cat_servicios (nombre TEXT PRIMARY KEY)''')
    
    # Proyectos (AHORA CON path_propuesta)
    c.execute('''CREATE TABLE IF NOT EXISTS proyectos (
                id TEXT PRIMARY KEY, cliente_id INTEGER, nombre_proyecto TEXT, tipo_servicio TEXT, categoria TEXT, 
                revenue REAL DEFAULT 0, fecha_inicio DATE, fecha_fin DATE, estatus TEXT, path_propuesta TEXT,
                FOREIGN KEY(cliente_id) REFERENCES clientes(id))''')

    # Costos
    c.execute('''CREATE TABLE IF NOT EXISTS costos_proyecto (
                id INTEGER PRIMARY KEY AUTOINCREMENT, proyecto_id TEXT, descripcion TEXT, monto REAL, estatus TEXT DEFAULT 'Pendiente',
                FOREIGN KEY(proyecto_id) REFERENCES proyectos(id))''')

    # Facturas
    c.execute('''CREATE TABLE IF NOT EXISTS facturas (
                id INTEGER PRIMARY KEY AUTOINCREMENT, proyecto_id TEXT, folio_interno TEXT, folio_real TEXT,
                subtotal REAL, iva REAL, total REAL, metodo_pago TEXT, fecha_emision DATE, 
                fecha_pago_estimada DATE, fecha_pago_real DATE, estatus TEXT,
                path_pdf_factura TEXT, path_xml_factura TEXT, path_pdf_complemento TEXT, path_xml_complemento TEXT,
                FOREIGN KEY(proyecto_id) REFERENCES proyectos(id))''')
    
    # Items
    c.execute('''CREATE TABLE IF NOT EXISTS items_factura (
                id INTEGER PRIMARY KEY AUTOINCREMENT, factura_id INTEGER, cantidad REAL, descripcion TEXT, 
                valor_unitario REAL, importe REAL, FOREIGN KEY(factura_id) REFERENCES facturas(id))''')
    
    # Migraciones Automáticas
    try: c.execute("ALTER TABLE proyectos ADD COLUMN revenue REAL DEFAULT 0"); 
    except: pass
    try: c.execute("ALTER TABLE clientes ADD COLUMN nombre_interno TEXT"); 
    except: pass
    try: c.execute("ALTER TABLE costos_proyecto ADD COLUMN estatus TEXT DEFAULT 'Pendiente'"); 
    except: pass
    try: c.execute("ALTER TABLE facturas ADD COLUMN fecha_pago_estimada DATE");
    except: pass
    try: c.execute("ALTER TABLE facturas ADD COLUMN fecha_pago_real DATE"); 
    except: pass
    # NUEVA MIGRACION PARA PROPUESTA
    try: c.execute("ALTER TABLE proyectos ADD COLUMN path_propuesta TEXT"); 
    except: pass

    conn.commit()
    conn.close()

init_db()
conn = sqlite3.connect('dataflow.db')
c = conn.cursor()
c.execute("SELECT count(*) FROM cat_servicios")
if c.fetchone()[0] == 0:
    c.executemany("INSERT INTO cat_servicios VALUES (?)", [('Consultoría',), ('Desarrollo',), ('Soporte',)])
    conn.commit()
conn.close()

# --- FUNCIONES ---
def run_query(query, params=(), return_data=False):
    conn = sqlite3.connect('dataflow.db')
    try:
        if return_data:
            df = pd.read_sql(query, conn, params=params)
            conn.close()
            return df
        else:
            c = conn.cursor()
            c.execute(query, params)
            conn.commit()
            conn.close()
            return None
    except Exception as e:
        conn.close()
        if return_data: return pd.DataFrame()
        return None

def safe_float(val):
    try:
        if val is None: return 0.0
        if isinstance(val, bytes): return 0.0
        return float(val)
    except: return 0.0

def guardar_archivo(uploaded_file, prefix):
    if uploaded_file:
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe = "".join([c for c in uploaded_file.name if c.isalnum() or c in "._-"])
            fn = f"{prefix}_{ts}_{safe}"
            fp = os.path.join("archivos", fn)
            with open(fp, "wb") as f: f.write(uploaded_file.getbuffer())
            return fp
        except: return None
    return None

def mostrar_pdf_visor(file_path):
    if file_path and os.path.exists(file_path):
        with open(file_path, "rb") as f:
            base64_pdf = base64.b64encode(f.read()).decode('utf-8')
        pdf_display = f'<iframe src="data:application/pdf;base64,{base64_pdf}" width="100%" height="600" type="application/pdf"></iframe>'
        st.markdown(pdf_display, unsafe_allow_html=True)
    else:
        st.warning("⚠️ Archivo no encontrado.")

# --- GENERADOR PDF ---
class PDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 14)
        self.cell(0, 10, 'GHC SOLUCIONES', 0, 1, 'C')
        self.ln(5)
    def footer(self):
        self.set_y(-15)
        self.set_font('Arial', 'I', 8)
        self.cell(0, 10, f'Pagina {self.page_no()}', 0, 0, 'C')

def generar_factura_pdf(factura_id):
    factura = run_query("SELECT * FROM facturas WHERE id=?", (factura_id,), return_data=True).iloc[0]
    items = run_query("SELECT * FROM items_factura WHERE factura_id=?", (factura_id,), return_data=True)
    proyecto = run_query("SELECT * FROM proyectos WHERE id=?", (factura['proyecto_id'],), return_data=True).iloc[0]
    cliente = run_query("SELECT * FROM clientes WHERE id=?", (int(proyecto['cliente_id']),), return_data=True).iloc[0]
    
    pdf = PDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    
    pdf.set_font("Arial", 'B', 10)
    pdf.cell(95, 6, "EMISOR:", 0, 0)
    pdf.cell(95, 6, "CLIENTE:", 0, 1)
    
    pdf.set_font("Arial", '', 9)
    y_start = pdf.get_y()
    pdf.multi_cell(90, 4, "GHC SOLUCIONES\nRFC: GSO121010C3A\nRégimen: 601\nCP: 53100\nNaucalpan, Edo. Méx.")
    y_end_1 = pdf.get_y()
    
    pdf.set_xy(105, y_start)
    cli_display = cliente['razon_social']
    if cliente['nombre_interno']: cli_display += f" ({cliente['nombre_interno']})"
    cli_txt = f"{cli_display}\nRFC: {cliente['rfc']}\nCP: {cliente['cp']}\n{cliente['municipio']}, {cliente['estado']}"
    pdf.multi_cell(90, 4, cli_txt)
    y_end_2 = pdf.get_y()
    
    pdf.set_y(max(y_end_1, y_end_2) + 10)
    
    pdf.set_fill_color(240, 240, 240)
    pdf.set_font("Arial", 'B', 8)
    pdf.cell(30, 6, "Folio Int.", 0, 0, 'C', 1)
    pdf.cell(40, 6, "Folio Fiscal", 0, 0, 'C', 1)
    pdf.cell(40, 6, "Fecha", 0, 0, 'C', 1)
    pdf.cell(30, 6, "Metodo", 0, 0, 'C', 1)
    pdf.cell(50, 6, "Tipo", 0, 1, 'C', 1)
    
    pdf.set_font("Arial", '', 8)
    real = str(factura['folio_real']) if factura['folio_real'] else "---"
    pdf.cell(30, 6, str(factura['id']), 0, 0, 'C')
    pdf.cell(40, 6, real, 0, 0, 'C')
    pdf.cell(40, 6, str(factura['fecha_emision'])[:10], 0, 0, 'C')
    pdf.cell(30, 6, str(factura['metodo_pago']), 0, 0, 'C')
    pdf.cell(50, 6, "I - Ingreso", 0, 1, 'C')
    pdf.ln(12)
    
    pdf.set_font("Arial", 'B', 9)
    pdf.set_fill_color(52, 152, 219)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(20, 8, "Cant", 0, 0, 'C', 1)
    pdf.cell(105, 8, "Descripcion", 0, 0, 'C', 1)
    pdf.cell(30, 8, "Precio", 0, 0, 'C', 1)
    pdf.cell(35, 8, "Importe", 0, 1, 'C', 1)
    
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Arial", '', 8)
    
    if not items.empty:
        for _, item in items.iterrows():
            cant = f"{safe_float(item['cantidad']):.2f}"
            desc = str(item['descripcion'])
            prec = f"${safe_float(item['valor_unitario']):,.2f}"
            imp = f"${safe_float(item['importe']):,.2f}"
            lines = pdf.multi_cell(105, 5, desc, split_only=True)
            height = max(6, len(lines) * 5)
            if pdf.get_y() + height > 270: pdf.add_page()
            x_curr = pdf.get_x()
            y_curr = pdf.get_y()
            pdf.cell(20, height, cant, 'B', 0, 'C')
            pdf.set_xy(x_curr + 20, y_curr)
            pdf.multi_cell(105, 5, desc, 0, 'L')
            pdf.line(x_curr + 20, y_curr + height, x_curr + 125, y_curr + height)
            pdf.set_xy(x_curr + 125, y_curr)
            pdf.cell(30, height, prec, 'B', 0, 'R')
            pdf.cell(35, height, imp, 'B', 1, 'R')
    else:
        pdf.cell(190, 8, "--- Sin Conceptos ---", 1, 1, 'C')
        
    pdf.ln(5)
    stot = safe_float(factura['subtotal'])
    iva = safe_float(factura['iva'])
    tot = safe_float(factura['total'])
    
    pdf.set_x(135)
    pdf.cell(25, 6, "Subtotal:", 0, 0, 'R'); pdf.cell(30, 6, f"${stot:,.2f}", 0, 1, 'R');
    pdf.set_x(135)
    pdf.cell(25, 6, "IVA (16%):", 0, 0, 'R'); pdf.cell(30, 6, f"${iva:,.2f}", 0, 1, 'R');
    pdf.set_x(135)
    pdf.set_font("Arial", 'B', 10)
    pdf.cell(25, 8, "TOTAL:", 0, 0, 'R'); pdf.cell(30, 8, f"${tot:,.2f}", 0, 1, 'R')
    
    return pdf.output(dest='S').encode('latin-1')

if 'factura_items' not in st.session_state:
    st.session_state.factura_items = pd.DataFrame(columns=["Cant", "Desc", "Precio"])
if 'new_proy_id' not in st.session_state:
    st.session_state.new_proy_id = None

# --- MENU ---
st.sidebar.title("DataFlow ERP 42.0")
menu = st.sidebar.radio("Navegación", 
    ["1. Tablero Financiero", "2. Clientes", "3. Proyectos", "4. Facturación", "5. Configuración"])

# --- 1. TABLERO FINANCIERO ---
if menu == "1. Tablero Financiero":
    st.title("📊 Flujo de Caja Real")
    
    # Datos Facturas
    df_facturas = run_query("""SELECT f.id, f.total, f.estatus, f.fecha_emision FROM facturas f WHERE f.estatus != '❌ CANCELADA'""", return_data=True)
    df_proy_efec = run_query("SELECT revenue FROM proyectos WHERE categoria = 'Efectivo' AND estatus != 'Cancelado'", return_data=True)
    df_costos = run_query("SELECT monto, estatus FROM costos_proyecto", return_data=True)
    
    # Cálculos KPIs
    mask_cobrado = df_facturas['estatus'].isin(['4.2.4.-Pago recibido', '4.2.5.-Complemento entregado', '4.2.6.-Cerrado']) if not df_facturas.empty else []
    cobrado_fiscal_bruto = df_facturas[mask_cobrado]['total'].sum() if not df_facturas.empty else 0.0
    cobrado_fiscal_real = cobrado_fiscal_bruto * 0.925 
    
    ingreso_efectivo = df_proy_efec['revenue'].sum() if not df_proy_efec.empty else 0.0
    TOTAL_COBRADO_REAL = cobrado_fiscal_real + ingreso_efectivo
    
    mask_cxc = df_facturas['estatus'] == '4.2.3.-Pago del cliente' if not df_facturas.empty else []
    cxc_bruto = df_facturas[mask_cxc]['total'].sum() if not df_facturas.empty else 0.0
    TOTAL_CXC_CLIENTE = cxc_bruto * 0.925
    
    mask_recibir = df_facturas['estatus'] == '4.2.2.-Enviada' if not df_facturas.empty else []
    recibir_bruto = df_facturas[mask_recibir]['total'].sum() if not df_facturas.empty else 0.0
    TOTAL_POR_RECIBIR = recibir_bruto * 0.925
    
    gastos_pagados = df_costos[df_costos['estatus'] == 'Pagado']['monto'].sum() if not df_costos.empty else 0.0
    gastos_totales = df_costos['monto'].sum() if not df_costos.empty else 0.0
    UTILIDAD_FLUJO = TOTAL_COBRADO_REAL - gastos_pagados
    
    # Tarjetas
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Ingreso Cobrado", f"${TOTAL_COBRADO_REAL:,.2f}", delta="Banco+Efectivo")
    c2.metric("Cuentas x Cobrar", f"${TOTAL_CXC_CLIENTE:,.2f}", delta="Pago Cliente (4.2.3)", delta_color="inverse")
    c3.metric("Facturas falta pago", f"${TOTAL_POR_RECIBIR:,.2f}", delta="Enviadas (4.2.2)", delta_color="inverse")
    c4.metric("Gastos Pagados", f"${gastos_pagados:,.2f}", delta=f"De ${gastos_totales:,.2f}", delta_color="inverse")
    c5.metric("UTILIDAD (FLUJO)", f"${UTILIDAD_FLUJO:,.2f}", delta="Real Disponible")
    
    st.divider()
    
    col_g1, col_g2 = st.columns(2)
    with col_g1:
        st.subheader("Estado de Cartera")
        df_chart = pd.DataFrame({
            'Estado': ['Ya Cobrado', 'CxC (Pago Cliente)', 'Falta de Pago (Enviada)'], 
            'Monto': [TOTAL_COBRADO_REAL, TOTAL_CXC_CLIENTE, TOTAL_POR_RECIBIR]
        })
        c = alt.Chart(df_chart).mark_bar().encode(x='Estado', y='Monto', color=alt.Color('Estado', scale=alt.Scale(range=['#2ecc71', '#f1c40f', '#e67e22'])))
        st.altair_chart(c, use_container_width=True)
    
    # -- TABLA DETALLADA --
    st.subheader("🔎 Detalle de Facturación")
    
    df_detalle = run_query("""
        SELECT 
            f.id as 'Folio Int.',
            f.folio_real as 'Folio Fiscal',
            COALESCE(c.nombre_interno, c.razon_social) as 'Cliente',
            p.nombre_proyecto as 'Proyecto',
            f.estatus as 'Status',
            f.total as 'Monto Total',
            f.fecha_emision as 'Fecha de emision',
            f.fecha_pago_estimada as 'Fecha Vencimiento',
            f.fecha_pago_real as 'Fecha Pago Cliente'
        FROM facturas f
        JOIN proyectos p ON f.proyecto_id = p.id
        JOIN clientes c ON p.cliente_id = c.id
        WHERE f.estatus != '❌ CANCELADA'
        ORDER BY f.id DESC
    """, return_data=True)
    
    if df_detalle is not None and not df_detalle.empty:
        col_fil1, col_fil2 = st.columns(2)
        estatus_uniques = df_detalle['Status'].unique().tolist()
        sel_estatus_tab = col_fil1.multiselect("Filtrar por Status", estatus_uniques)
        search_folio = col_fil2.text_input("Buscar por Folio Fiscal o Interno", key="search_folio_main")
        
        df_tab_view = df_detalle.copy()
        if sel_estatus_tab:
            df_tab_view = df_tab_view[df_tab_view['Status'].isin(sel_estatus_tab)]
        if search_folio:
            df_tab_view = df_tab_view[
                df_tab_view['Folio Fiscal'].astype(str).str.contains(search_folio, case=False) |
                df_tab_view['Folio Int.'].astype(str).str.contains(search_folio, case=False)
            ]
            
        df_tab_view['Monto Total'] = pd.to_numeric(df_tab_view['Monto Total'], errors='coerce').fillna(0)
        df_tab_view['Ganancia Real'] = df_tab_view['Monto Total'] * 0.925 
        
        column_order = ['Folio Int.', 'Folio Fiscal', 'Cliente', 'Proyecto', 'Status', 'Monto Total', 'Ganancia Real', 'Fecha de emision', 'Fecha Vencimiento', 'Fecha Pago Cliente']
        df_tab_view = df_tab_view[column_order]
        
        st.dataframe(
            df_tab_view.style.format({
                'Monto Total': "${:,.2f}", 
                'Ganancia Real': "${:,.2f}" 
            }), 
            use_container_width=True, 
            hide_index=True
        )
        
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer:
            df_tab_view.to_excel(writer, index=False, sheet_name='Facturas')
            workbook = writer.book
            worksheet = writer.sheets['Facturas']
            money_fmt = workbook.add_format({'num_format': '$#,##0.00'})
            worksheet.set_column('A:B', 10) 
            worksheet.set_column('C:D', 25) 
            worksheet.set_column('E:E', 20)
            worksheet.set_column('F:G', 15, money_fmt) 
            worksheet.set_column('H:J', 15) 
            
        st.download_button(label="⬇️ Descargar Tabla en Excel (.xlsx)", data=buffer.getvalue(), file_name="Detalle_Facturacion.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    else:
        st.info("No hay datos para mostrar.")


# --- 2. CLIENTES ---
elif menu == "2. Clientes":
    st.header("🏢 Clientes")
    t1, t2 = st.tabs(["➕ Nuevo", "📝 Directorio"])
    with t1:
        with st.form("new_cli", clear_on_submit=True):
            n_interno = st.text_input("Alias"); c1, c2 = st.columns(2); rs = c1.text_input("Razón Social"); rfc = c2.text_input("RFC"); reg = st.text_input("Régimen")
            st.markdown("---"); d1, d2, d3 = st.columns([2,1,1]); cal = d1.text_input("Calle"); ext = d2.text_input("Ext"); int_ = d3.text_input("Int"); d4, d5, d6, d7 = st.columns(4); col = d4.text_input("Col"); cp = d5.text_input("CP"); mun = d6.text_input("Mpio"); est = d7.text_input("Edo")
            st.markdown("---"); k1, k2, k3 = st.columns(3); nom = k1.text_input("Contacto"); mail = k2.text_input("Email"); cel = k3.text_input("Celular")
            dias_cred = st.number_input("Días de Crédito (para vencimientos)", value=30, step=1)
            if st.form_submit_button("Guardar"):
                if rs and rfc:
                    run_query("INSERT INTO clientes (nombre_interno, razon_social, rfc, regimen_fiscal, calle, numero_ext, numero_int, colonia, municipio, estado, cp, nombre_contacto, email_contacto, celular_contacto, dias_credito) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (n_interno, rs, rfc, reg, cal, ext, int_, col, mun, est, cp, nom, mail, cel, dias_cred))
                    st.success("Guardado"); st.rerun()
    with t2:
        df = run_query("SELECT * FROM clientes", return_data=True)
        if not df.empty:
            st.dataframe(df[['nombre_interno', 'razon_social', 'rfc', 'dias_credito']], use_container_width=True)
            opciones_cli = df.apply(lambda x: f"{x['nombre_interno']} ({x['razon_social']})" if x['nombre_interno'] else x['razon_social'], axis=1).tolist()
            seleccion = st.selectbox("Editar", opciones_cli)
            if "(" in seleccion: rs_search = seleccion.split("(")[1].replace(")", "")
            else: rs_search = seleccion
            dat = df[df['razon_social'] == rs_search].iloc[0]
            with st.expander("Editar Datos", expanded=True):
                with st.form("ed_cli"):
                    n_al = st.text_input("Alias", value=dat['nombre_interno']); n_rs = st.text_input("RS", value=dat['razon_social']); n_rfc = st.text_input("RFC", value=dat['rfc'])
                    n_dias = st.number_input("Días Crédito", value=int(dat['dias_credito']))
                    if st.form_submit_button("Actualizar"):
                        run_query("UPDATE clientes SET nombre_interno=?, razon_social=?, rfc=?, dias_credito=? WHERE id=?", (n_al, n_rs, n_rfc, n_dias, int(dat['id']))); st.success("Listo"); st.rerun()

# --- 3. PROYECTOS ---
elif menu == "3. Proyectos":
    st.header("📁 Proyectos")
    t1, t2 = st.tabs(["➕ Nuevo", "📋 Listado"])
    with t1:
        if st.session_state.new_proy_id is None:
            df_c = run_query("SELECT id, razon_social, nombre_interno FROM clientes", return_data=True)
            if not df_c.empty:
                df_c['display'] = df_c.apply(lambda x: f"{x['nombre_interno']} ({x['razon_social']})" if x['nombre_interno'] else x['razon_social'], axis=1)
                cli_sel = st.selectbox("Cliente", df_c['display'], index=None, placeholder="Selecciona un cliente...")
                if cli_sel:
                    cid = int(df_c[df_c['display']==cli_sel]['id'].values[0])
                    cliente_ref = df_c[df_c['id']==cid].iloc[0]
                    ref_name = cliente_ref['nombre_interno'] if cliente_ref['nombre_interno'] else cliente_ref['razon_social']
                    cnt = safe_float(run_query("SELECT count(*) FROM proyectos WHERE cliente_id=?", (cid,), return_data=True).iloc[0,0])
                    pid = f"{ref_name[:3].upper().replace(' ','')}{datetime.now().month:02d}{int(cnt)+1:03d}"
                    st.info(f"ID: {pid}")
                    nom = st.text_input("Nombre Proyecto"); cat = st.radio("Tipo", ["Facturable", "Efectivo", "Interno"], horizontal=True); rev = st.number_input("Revenue", step=1000.0)
                    if st.button("Crear y Seguir"):
                        run_query("INSERT INTO proyectos (id, cliente_id, nombre_proyecto, categoria, revenue, estatus) VALUES (?,?,?,?,?,?)", (pid, cid, nom, cat, rev, 'Activo'))
                        st.session_state.new_proy_id = pid; st.rerun()
            else: st.warning("Sin clientes")
        else:
            pid = st.session_state.new_proy_id
            st.success(f"Proyecto {pid} creado.")
            st.subheader("Costos")
            if 'temp_costos_new' not in st.session_state: st.session_state.temp_costos_new = pd.DataFrame(columns=["Descripción", "Monto"])
            edited = st.data_editor(st.session_state.temp_costos_new, num_rows="dynamic", key="new_cost_editor")
            if st.button("Finalizar"):
                for _, r in edited.iterrows():
                    if r["Descripción"]: run_query("INSERT INTO costos_proyecto (proyecto_id, descripcion, monto, estatus) VALUES (?,?,?,?)", (pid, r["Descripción"], safe_float(r["Monto"]), "Pendiente"))
                st.session_state.new_proy_id = None; del st.session_state.temp_costos_new; st.rerun()

    with t2:
        df = run_query("""SELECT p.id, COALESCE(c.nombre_interno, c.razon_social) as cliente, p.nombre_proyecto, p.categoria, p.revenue, p.estatus FROM proyectos p JOIN clientes c ON p.cliente_id = c.id""", return_data=True)
        st.dataframe(df, use_container_width=True)
        if not df.empty:
            st.divider()
            proy_sel = st.selectbox("Editar Proyecto", df['id'] + " - " + df['nombre_proyecto'])
            pid_ed = proy_sel.split(" - ")[0]
            p_data = run_query("SELECT * FROM proyectos WHERE id=?", (pid_ed,), return_data=True).iloc[0]
            
            all_clients = run_query("SELECT id, nombre_interno, razon_social FROM clientes", return_data=True)
            if not all_clients.empty:
                client_options = all_clients.apply(lambda x: f"{x['id']} - {x['nombre_interno'] if x['nombre_interno'] else x['razon_social']}", axis=1).tolist()
                current_cli_id = p_data['cliente_id']
                try: current_index = next(i for i, s in enumerate(client_options) if s.startswith(f"{current_cli_id} -"))
                except: current_index = 0
            else: client_options = []; current_index = 0

            with st.expander("Editar Datos", expanded=True):
                with st.form("ep"):
                    new_cli_str = st.selectbox("Cliente", client_options, index=current_index)
                    ep_nom = st.text_input("Nombre", value=p_data['nombre_proyecto'])
                    ep_rev = st.number_input("Revenue", value=float(p_data['revenue'] if p_data['revenue'] else 0))
                    est_opts = ["Activo", "En Pausa", "Cerrado", "Cancelado"]
                    try: est_idx = est_opts.index(p_data['estatus'])
                    except: est_idx = 0
                    ep_stat = st.selectbox("Estatus", est_opts, index=est_idx)
                    
                    c_btn1, c_btn2 = st.columns(2)
                    if c_btn1.form_submit_button("💾 Actualizar"):
                        if new_cli_str:
                            new_cli_id = int(new_cli_str.split(" - ")[0])
                            run_query("UPDATE proyectos SET nombre_proyecto=?, revenue=?, estatus=?, cliente_id=? WHERE id=?", (ep_nom, ep_rev, ep_stat, new_cli_id, pid_ed)); st.success("Listo"); st.rerun()
            
            # --- NUEVA SECCIÓN DE DOCUMENTOS (PROPUESTA) ---
            with st.expander("📂 Documentación (Propuesta)", expanded=False):
                col_doc1, col_doc2 = st.columns([2, 1])
                
                # Visualizar existente
                if p_data.get('path_propuesta') and os.path.exists(p_data['path_propuesta']):
                    col_doc1.success(f"✅ Propuesta cargada: {os.path.basename(p_data['path_propuesta'])}")
                    with open(p_data['path_propuesta'], "rb") as f:
                        col_doc1.download_button("⬇️ Descargar PDF", f, file_name=os.path.basename(p_data['path_propuesta']))
                else:
                    col_doc1.warning("⚠️ No hay propuesta cargada.")

                # Cargar nueva
                prop_file = col_doc2.file_uploader("Subir PDF", type=["pdf"], key=f"prop_up_{pid_ed}")
                if prop_file and col_doc2.button("Guardar Propuesta", key=f"btn_prop_{pid_ed}"):
                    path = guardar_archivo(prop_file, f"PROP_{pid_ed}")
                    if path:
                        run_query("UPDATE proyectos SET path_propuesta=? WHERE id=?", (path, pid_ed))
                        st.success("Propuesta guardada")
                        st.rerun()

            st.divider()
            if st.button("🗑️ Eliminar Proyecto Definitivamente", type="primary", key=f"del_proy_{pid_ed}"):
                run_query("DELETE FROM costos_proyecto WHERE proyecto_id=?", (pid_ed,))
                run_query("DELETE FROM proyectos WHERE id=?", (pid_ed,))
                st.success("Proyecto eliminado."); st.rerun()
            
            st.write("Gestionar Costos")
            costos = run_query("SELECT * FROM costos_proyecto WHERE proyecto_id=?", (pid_ed,), return_data=True)
            from streamlit.column_config import SelectboxColumn
            ed_cost = st.data_editor(
                costos, 
                num_rows="dynamic", 
                key=f"ce_{pid_ed}",
                column_config={"estatus": SelectboxColumn("Estatus", options=["Pendiente", "Pagado"], required=True)},
                hide_index=True
            )
            if st.button("Guardar Cambios en Costos", key=f"bs_{pid_ed}"):
                run_query("DELETE FROM costos_proyecto WHERE proyecto_id=?", (pid_ed,))
                for _, r in ed_cost.iterrows():
                    st_val = r['estatus'] if r['estatus'] else 'Pendiente'
                    if r['descripcion']: run_query("INSERT INTO costos_proyecto (proyecto_id, descripcion, monto, estatus) VALUES (?,?,?,?)", (pid_ed, r['descripcion'], r['monto'], st_val))
                st.success("Costos actualizados"); st.rerun()

# --- 4. FACTURACIÓN ---
elif menu == "4. Facturación":
    st.header("💸 Facturación")
    t1, t2 = st.tabs(["Solicitar", "Seguimiento"])
    with t1:
        df_c = run_query("SELECT id, razon_social, nombre_interno, dias_credito FROM clientes", return_data=True)
        if not df_c.empty:
            df_c['display'] = df_c.apply(lambda x: f"{x['nombre_interno']} ({x['razon_social']})" if x['nombre_interno'] else x['razon_social'], axis=1)
            cli_sel = st.selectbox("Cliente", df_c['display'])
            
            cliente_sel = df_c[df_c['display']==cli_sel].iloc[0]
            cid = int(cliente_sel['id'])
            dias_credito = int(cliente_sel['dias_credito'])
            
            proys = run_query("SELECT id, nombre_proyecto FROM proyectos WHERE cliente_id=? AND categoria='Facturable'", (cid,), True)
            if not proys.empty:
                opts = proys.apply(lambda x: f"{x['id']} - {x['nombre_proyecto']}", axis=1).tolist()
                pid_str = st.selectbox("Proyecto", opts, index=None, placeholder="Selecciona...")
                if pid_str:
                    pid = pid_str.split(" - ")[0]
                    st.write("Conceptos")
                    items_in = st.data_editor(st.session_state.factura_items, num_rows="dynamic", use_container_width=True, key="fi")
                    sub = 0.0
                    if not items_in.empty:
                        try:
                            c_ = pd.to_numeric(items_in['Cant'], errors='coerce').fillna(0)
                            p_ = pd.to_numeric(items_in['Precio'], errors='coerce').fillna(0)
                            sub = (c_ * p_).sum()
                        except: pass
                    iva = sub * 0.16
                    tot = sub + iva
                    c1,c2,c3 = st.columns(3); c1.metric("Subtotal", f"${sub:,.2f}"); c2.metric("IVA", f"${iva:,.2f}"); c3.metric("Total", f"${tot:,.2f}")
                    
                    if st.button("Generar Solicitud", type="primary"):
                        if sub > 0:
                            try:
                                conn = sqlite3.connect('dataflow.db')
                                c = conn.cursor()
                                fecha_hoy = datetime.now()
                                fecha_venc = fecha_hoy + timedelta(days=dias_credito)
                                c.execute("INSERT INTO facturas (proyecto_id, subtotal, iva, total, fecha_emision, fecha_pago_estimada, estatus, metodo_pago) VALUES (?,?,?,?,?,?,?,?)", 
                                          (pid, sub, iva, tot, fecha_hoy, fecha_venc, '4.2.1.-Solicitada', 'PPD'))
                                lid = c.lastrowid 
                                for _, r in items_in.iterrows():
                                    try: c.execute("INSERT INTO items_factura (factura_id, cantidad, descripcion, valor_unitario, importe) VALUES (?,?,?,?,?)", (lid, float(r['Cant']), r['Desc'], float(r['Precio']), float(r['Cant'])*float(r['Precio'])))
                                    except: pass
                                conn.commit(); conn.close()
                                st.session_state.factura_items = pd.DataFrame(columns=["Cant", "Desc", "Precio"]); st.success(f"Solicitud #{lid} Generada (Vence: {fecha_venc.date()})"); st.rerun()
                            except Exception as e: st.error(f"Error: {e}")
                        else: st.error("Total 0")
            else: st.info("Sin proyectos facturables")
    with t2:
        query = """SELECT f.id, COALESCE(c.nombre_interno, c.razon_social) as cliente, f.total, f.estatus, f.folio_real 
                   FROM facturas f 
                   JOIN proyectos p ON f.proyecto_id=p.id 
                   JOIN clientes c ON p.cliente_id=c.id 
                   WHERE f.estatus != '❌ CANCELADA'
                   ORDER BY f.id DESC"""
        df_all = run_query(query, return_data=True)
        if df_all is not None and not df_all.empty:
            with st.expander("🔎 Filtros", expanded=True):
                c_f1, c_f2, c_f3 = st.columns(3)
                sel_cli = c_f1.multiselect("Cliente", df_all['cliente'].unique())
                sel_st = c_f2.multiselect("Estatus", df_all['estatus'].unique())
                txt_fol = c_f3.text_input("Folio Fiscal", key="search_folio")
            
            df_view = df_all.copy()
            if sel_cli: df_view = df_view[df_view['cliente'].isin(sel_cli)]
            if sel_st: df_view = df_view[df_view['estatus'].isin(sel_st)]
            if txt_fol: df_view = df_view[df_view['folio_real'].astype(str).str.contains(txt_fol, case=False, na=False)]
            
            event = st.dataframe(df_view, use_container_width=True, hide_index=True, selection_mode="single-row", on_select="rerun", key="grid_f")
            
            fid_to_edit = None
            if event.selection and event.selection["rows"]: fid_to_edit = int(df_view.iloc[event.selection["rows"][0]]['id'])
            elif not event.selection["rows"]: 
                st.caption("Selecciona una fila arriba o usa el buscador manual:")
                fid_to_edit = st.selectbox("ID Manual", df_all['id'], key="manual_sel")

            if fid_to_edit:
                fid = fid_to_edit
                curr = run_query("SELECT * FROM facturas WHERE id=?", (fid,), return_data=True).iloc[0]
                st.divider(); st.subheader(f"Factura #{fid}")
                ts1, ts2, ts3, ts4 = st.tabs(["Estatus y Fechas", "Archivos", "Visualizar", "Editar Items"])
                with ts1:
                    c_st1, c_st2 = st.columns(2)
                    
                    opciones_estatus = ["4.2.1.-Solicitada", "4.2.2.-Enviada", "4.2.3.-Pago del cliente", "4.2.4.-Pago recibido", "4.2.5.-Complemento entregado", "4.2.6.-Cerrado", "❌ CANCELADA"]
                    try: idx = opciones_estatus.index(curr['estatus'])
                    except: idx = 0
                    
                    nst = c_st1.selectbox("Estatus", opciones_estatus, index=idx, key=f"edit_st_{fid}")
                    nfol = c_st1.text_input("Folio Fiscal", value=curr['folio_real'] if curr['folio_real'] else "", key=f"edit_folio_{fid}")
                    
                    f_venc_val = None
                    if curr['fecha_pago_estimada']:
                        try: f_venc_val = datetime.strptime(str(curr['fecha_pago_estimada'])[:10], '%Y-%m-%d').date()
                        except: pass
                    
                    f_pago_val = None
                    if curr['fecha_pago_real']:
                        try: f_pago_val = datetime.strptime(str(curr['fecha_pago_real'])[:10], '%Y-%m-%d').date()
                        except: pass
                        
                    nvenc = c_st2.date_input("Fecha Vencimiento", value=f_venc_val, key=f"edit_venc_{fid}")
                    npago = c_st2.date_input("Fecha Pago Cliente", value=f_pago_val, key=f"edit_pago_{fid}")
                    
                    # NUEVA LÓGICA PARA BORRAR FECHA PAGO
                    clear_pago = c_st2.checkbox("Borrar Fecha Pago?", key=f"clear_p_{fid}")
                    
                    if st.button("Actualizar Datos", key=f"btn_upd_{fid}"): 
                        final_pago = None if clear_pago else npago
                        run_query("UPDATE facturas SET estatus=?, folio_real=?, fecha_pago_estimada=?, fecha_pago_real=? WHERE id=?", (nst, nfol, nvenc, final_pago, fid))
                        st.success("Datos actualizados"); st.rerun()
                        
                with ts2:
                    st.write("Descargas:"); d1, d2, d3, d4 = st.columns(4)
                    if curr['path_pdf_factura'] and os.path.exists(curr['path_pdf_factura']): 
                        with open(curr['path_pdf_factura'], "rb") as f: d1.download_button("📄 Fact PDF", f, os.path.basename(curr['path_pdf_factura']), key=f"d1_{fid}")
                    if curr['path_xml_factura'] and os.path.exists(curr['path_xml_factura']):
                        with open(curr['path_xml_factura'], "rb") as f: d2.download_button("code Fact XML", f, os.path.basename(curr['path_xml_factura']), key=f"d2_{fid}")
                    if curr['path_pdf_complemento'] and os.path.exists(curr['path_pdf_complemento']):
                        with open(curr['path_pdf_complemento'], "rb") as f: d3.download_button("📄 Rep PDF", f, os.path.basename(curr['path_pdf_complemento']), key=f"d3_{fid}")
                    if curr['path_xml_complemento'] and os.path.exists(curr['path_xml_complemento']):
                        with open(curr['path_xml_complemento'], "rb") as f: d4.download_button("code Rep XML", f, os.path.basename(curr['path_xml_complemento']), key=f"d4_{fid}")
                    st.divider(); st.write("Subir:"); c1, c2 = st.columns(2)
                    f_pdf = c1.file_uploader("Factura PDF", key=f"fp_{fid}"); f_xml = c1.file_uploader("Factura XML", key=f"fx_{fid}")
                    c_pdf = c2.file_uploader("Comp. PDF", key=f"cp_{fid}"); c_xml = c2.file_uploader("Comp. XML", key=f"cx_{fid}")
                    if st.button("Guardar Archivos", key=f"btn_save_{fid}"):
                        p1 = guardar_archivo(f_pdf, f"FP_{fid}"); p2 = guardar_archivo(f_xml, f"FX_{fid}"); p3 = guardar_archivo(c_pdf, f"CP_{fid}"); p4 = guardar_archivo(c_xml, f"CX_{fid}")
                        upds = []; pars = []
                        if p1: upds.append("path_pdf_factura=?"); pars.append(p1)
                        if p2: upds.append("path_xml_factura=?"); pars.append(p2)
                        if p3: upds.append("path_pdf_complemento=?"); pars.append(p3)
                        if p4: upds.append("path_xml_complemento=?"); pars.append(p4)
                        if upds: sql = "UPDATE facturas SET " + ", ".join(upds) + " WHERE id=?"; pars.append(fid); run_query(sql, tuple(pars)); st.success("Guardado"); st.rerun()
                with ts3:
                    viz = st.radio("Ver:", ["Solicitud", "Factura Real", "Complemento"], horizontal=True, key=f"viz_{fid}")
                    if viz == "Solicitud":
                        try:
                            pdf_bytes = generar_factura_pdf(fid); b64 = base64.b64encode(pdf_bytes).decode()
                            st.markdown(f'<iframe src="data:application/pdf;base64,{b64}" width="100%" height="600"></iframe>', unsafe_allow_html=True)
                        except: st.error("Error PDF")
                    elif viz == "Factura Real": mostrar_pdf_visor(curr['path_pdf_factura'])
                    elif viz == "Complemento": mostrar_pdf_visor(curr['path_pdf_complemento'])
                with ts4:
                    items_exist = run_query("SELECT * FROM items_factura WHERE factura_id=?", (fid,), return_data=True)
                    if items_exist is not None and not items_exist.empty: df_edit = pd.DataFrame({'Cant': items_exist['cantidad'], 'Desc': items_exist['descripcion'], 'Precio': items_exist['valor_unitario']})
                    else: df_edit = pd.DataFrame(columns=['Cant', 'Desc', 'Precio'])
                    edited_f = st.data_editor(df_edit, num_rows="dynamic", key=f"edit_items_{fid}")
                    if st.button("Guardar Cambios Items", key=f"btn_items_{fid}"):
                        run_query("DELETE FROM items_factura WHERE factura_id=?", (fid,)); new_sub = 0
                        for _, r in edited_f.iterrows():
                            try: cant = float(r['Cant']); prec = float(r['Precio']); imp = cant * prec; new_sub += imp; run_query("INSERT INTO items_factura (factura_id, cantidad, descripcion, valor_unitario, importe) VALUES (?,?,?,?,?)", (fid, cant, r['Desc'], prec, imp))
                            except: pass
                        new_iva = new_sub * 0.16; new_tot = new_sub + new_iva
                        run_query("UPDATE facturas SET subtotal=?, iva=?, total=? WHERE id=?", (new_sub, new_iva, new_tot, fid)); st.success("Actualizado"); st.rerun()
                
                # ZONA DE PELIGRO FACTURAS
                st.divider()
                st.markdown("**Zona de Peligro**")
                if st.button("🗑️ Eliminar Factura Definitivamente", key=f"del_fact_{fid}", type="primary"):
                    run_query("DELETE FROM items_factura WHERE factura_id=?", (fid,))
                    run_query("DELETE FROM facturas WHERE id=?", (fid,))
                    st.success(f"Factura #{fid} eliminada.")
                    st.rerun()
        else: st.info("No hay facturas registradas.")

# --- 5. CONFIGURACIÓN ---
elif menu == "5. Configuración":
    st.header("Config"); s = st.text_input("Nuevo Servicio"); 
    if st.button("Add"): run_query("INSERT INTO cat_servicios VALUES (?)", (s,)); st.rerun()
    st.table(run_query("SELECT * FROM cat_servicios", return_data=True))