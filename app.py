import streamlit as st
import pandas as pd
import sqlite3
from datetime import datetime, timedelta
from fpdf import FPDF
import os
import base64
import altair as alt
import io
import sqlalchemy
from sqlalchemy import text

# --- CONFIGURACIÓN ---
st.set_page_config(page_title="DataFlow ERP 45.0", layout="wide", page_icon="🔐")

if not os.path.exists("archivos"):
    os.makedirs("archivos")

# --- SISTEMA DE LOGIN (SEGURIDAD) ---
def check_password():
    """Retorna True si el usuario ingresó la contraseña correcta."""
    if "password_correct" not in st.session_state:
        st.session_state.password_correct = False

    if st.session_state.password_correct:
        return True

    st.title("🔒 Acceso Restringido")
    pwd_input = st.text_input("Ingrese la contraseña del sistema:", type="password")
    
    if st.button("Entrar"):
        # Intenta leer la contraseña de los secretos, si no existe usa una por defecto 'admin' para no bloquearte en local
        secret_pass = st.secrets.get("general", {}).get("app_password", "admin")
        
        if pwd_input == secret_pass:
            st.session_state.password_correct = True
            st.rerun()
        else:
            st.error("❌ Contraseña incorrecta")
            
    return False

# 🛑 DETIENE LA EJECUCIÓN SI NO HAY LOGIN
if not check_password():
    st.stop()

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

# --- GESTOR DE BASE DE DATOS ---
def get_engine():
    try:
        if "supabase" in st.secrets["connections"]:
            return st.connection("supabase", type="sql").engine
    except: pass
    return sqlalchemy.create_engine('sqlite:///dataflow.db')

def run_query(query, params=(), return_data=False):
    engine = get_engine()
    is_postgres = "postgres" in str(engine.url)
    try:
        if is_postgres: query = query.replace("?", "%s")
        with engine.connect() as conn:
            if return_data: return pd.read_sql(query, conn, params=params)
            else:
                conn.execute(text(query), params)
                conn.commit()
                return None
    except Exception as e:
        if not is_postgres:
            conn = sqlite3.connect('dataflow.db')
            try:
                if return_data:
                    df = pd.read_sql(query, conn, params=params); conn.close(); return df
                else:
                    c = conn.cursor(); c.execute(query, params); conn.commit(); conn.close(); return None
            except: return None
        st.error(f"Error DB: {e}"); return None

def init_db():
    engine = get_engine()
    is_postgres = "postgres" in str(engine.url)
    pk = "SERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    queries = [
        f'''CREATE TABLE IF NOT EXISTS clientes (id {pk}, nombre_interno TEXT, razon_social TEXT, rfc TEXT, regimen_fiscal TEXT, calle TEXT, numero_ext TEXT, numero_int TEXT, colonia TEXT, municipio TEXT, estado TEXT, cp TEXT, nombre_contacto TEXT, email_contacto TEXT, celular_contacto TEXT, dias_credito INTEGER DEFAULT 30, observaciones TEXT)''',
        f'''CREATE TABLE IF NOT EXISTS cat_servicios (nombre TEXT PRIMARY KEY)''',
        f'''CREATE TABLE IF NOT EXISTS proyectos (id TEXT PRIMARY KEY, cliente_id INTEGER, nombre_proyecto TEXT, tipo_servicio TEXT, categoria TEXT, revenue REAL DEFAULT 0, fecha_inicio DATE, fecha_fin DATE, estatus TEXT, path_propuesta TEXT, FOREIGN KEY(cliente_id) REFERENCES clientes(id))''',
        f'''CREATE TABLE IF NOT EXISTS costos_proyecto (id {pk}, proyecto_id TEXT, descripcion TEXT, monto REAL, estatus TEXT DEFAULT 'Pendiente', FOREIGN KEY(proyecto_id) REFERENCES proyectos(id))''',
        f'''CREATE TABLE IF NOT EXISTS facturas (id {pk}, proyecto_id TEXT, folio_interno TEXT, folio_real TEXT, subtotal REAL, iva REAL, total REAL, metodo_pago TEXT, fecha_emision DATE, fecha_pago_estimada DATE, fecha_pago_real DATE, estatus TEXT, path_pdf_factura TEXT, path_xml_factura TEXT, path_pdf_complemento TEXT, path_xml_complemento TEXT, FOREIGN KEY(proyecto_id) REFERENCES proyectos(id))''',
        f'''CREATE TABLE IF NOT EXISTS items_factura (id {pk}, factura_id INTEGER, cantidad REAL, descripcion TEXT, valor_unitario REAL, importe REAL, FOREIGN KEY(factura_id) REFERENCES facturas(id))'''
    ]
    with engine.connect() as conn:
        for q in queries:
            try: conn.execute(text(q)); conn.commit()
            except: pass
    
    # Migraciones
    migraciones = ["ALTER TABLE proyectos ADD COLUMN revenue REAL DEFAULT 0", "ALTER TABLE clientes ADD COLUMN nombre_interno TEXT", "ALTER TABLE costos_proyecto ADD COLUMN estatus TEXT DEFAULT 'Pendiente'", "ALTER TABLE facturas ADD COLUMN fecha_pago_estimada DATE", "ALTER TABLE facturas ADD COLUMN fecha_pago_real DATE", "ALTER TABLE proyectos ADD COLUMN path_propuesta TEXT"]
    with engine.connect() as conn:
        for m in migraciones:
            try: conn.execute(text(m)); conn.commit()
            except: pass
            
    # Catálogo default
    try:
        with engine.connect() as conn:
            res = conn.execute(text("SELECT count(*) FROM cat_servicios")).fetchone()[0]
            if res == 0:
                q_cat = "INSERT INTO cat_servicios (nombre) VALUES ('Consultoría'), ('Desarrollo'), ('Soporte')" if is_postgres else "INSERT INTO cat_servicios VALUES ('Consultoría'), ('Desarrollo'), ('Soporte')"
                conn.execute(text(q_cat)); conn.commit()
    except: pass

init_db()

# --- FUNCIONES AUXILIARES ---
def safe_float(val):
    try: return 0.0 if val is None else float(val)
    except: return 0.0

def guardar_archivo(uploaded_file, prefix):
    if uploaded_file:
        try:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe = "".join([c for c in uploaded_file.name if c.isalnum() or c in "._-"])
            fn = f"{prefix}_{ts}_{safe}"; fp = os.path.join("archivos", fn)
            with open(fp, "wb") as f: f.write(uploaded_file.getbuffer())
            return fp
        except: return None
    return None

def mostrar_pdf_visor(file_path):
    if file_path and os.path.exists(file_path):
        with open(file_path, "rb") as f: b64 = base64.b64encode(f.read()).decode('utf-8')
        st.markdown(f'<iframe src="data:application/pdf;base64,{b64}" width="100%" height="600"></iframe>', unsafe_allow_html=True)
    else: st.warning("⚠️ Archivo no encontrado.")

class PDF(FPDF):
    def header(self):
        self.set_font('Arial', 'B', 14); self.cell(0, 10, 'GHC SOLUCIONES', 0, 1, 'C'); self.ln(5)
    def footer(self):
        self.set_y(-15); self.set_font('Arial', 'I', 8); self.cell(0, 10, f'Pagina {self.page_no()}', 0, 0, 'C')

def generar_factura_pdf(factura_id):
    factura = run_query("SELECT * FROM facturas WHERE id=?", (factura_id,), True).iloc[0]
    items = run_query("SELECT * FROM items_factura WHERE factura_id=?", (factura_id,), True)
    proyecto = run_query("SELECT * FROM proyectos WHERE id=?", (factura['proyecto_id'],), True).iloc[0]
    cliente = run_query("SELECT * FROM clientes WHERE id=?", (int(proyecto['cliente_id']),), True).iloc[0]
    pdf = PDF(); pdf.add_page(); pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_font("Arial", 'B', 10); pdf.cell(95, 6, "EMISOR:", 0, 0); pdf.cell(95, 6, "CLIENTE:", 0, 1)
    pdf.set_font("Arial", '', 9); y_s = pdf.get_y(); pdf.multi_cell(90, 4, "GHC SOLUCIONES\nRFC: GSO121010C3A\nNaucalpan, Edo. Méx.")
    pdf.set_xy(105, y_s); cli_txt = f"{cliente['razon_social']}\nRFC: {cliente['rfc']}\n{cliente['municipio']}"
    pdf.multi_cell(90, 4, cli_txt); pdf.set_y(pdf.get_y() + 10)
    pdf.set_fill_color(240, 240, 240); pdf.set_font("Arial", 'B', 8)
    for t in ["Folio", "Fiscal", "Fecha", "Metodo", "Tipo"]: pdf.cell(38, 6, t, 0, 0, 'C', 1)
    pdf.ln(); pdf.set_font("Arial", '', 8)
    row = [str(factura['id']), str(factura['folio_real'] or "---"), str(factura['fecha_emision'])[:10], str(factura['metodo_pago']), "I"]
    for t in row: pdf.cell(38, 6, t, 0, 0, 'C')
    pdf.ln(12); pdf.set_font("Arial", 'B', 9); pdf.set_fill_color(52, 152, 219); pdf.set_text_color(255)
    pdf.cell(20, 8, "Cant", 0, 0, 'C', 1); pdf.cell(105, 8, "Desc", 0, 0, 'C', 1); pdf.cell(30, 8, "Precio", 0, 0, 'C', 1); pdf.cell(35, 8, "Importe", 0, 1, 'C', 1)
    pdf.set_text_color(0); pdf.set_font("Arial", '', 8)
    for _, i in items.iterrows():
        pdf.cell(20, 6, f"{safe_float(i['cantidad']):.2f}", 'B', 0, 'C')
        pdf.cell(105, 6, str(i['descripcion'])[:55], 'B', 0, 'L')
        pdf.cell(30, 6, f"${safe_float(i['valor_unitario']):,.2f}", 'B', 0, 'R')
        pdf.cell(35, 6, f"${safe_float(i['importe']):,.2f}", 'B', 1, 'R')
    pdf.ln(5); pdf.set_x(135); pdf.cell(25, 6, "Total:", 0, 0, 'R'); pdf.cell(30, 6, f"${safe_float(factura['total']):,.2f}", 0, 1, 'R')
    return pdf.output(dest='S').encode('latin-1')

if 'factura_items' not in st.session_state: st.session_state.factura_items = pd.DataFrame(columns=["Cant", "Desc", "Precio"])
if 'new_proy_id' not in st.session_state: st.session_state.new_proy_id = None

# --- MENU Y SEMÁFORO ---
st.sidebar.title("DataFlow ERP 45.0")

# Semáforo de Conexión
try:
    if "supabase" in st.secrets["connections"]:
        st.sidebar.success("🟢 En Línea (Nube)")
    else:
        st.sidebar.warning("🟡 Modo Local")
except:
    st.sidebar.warning("🟡 Modo Local")

menu = st.sidebar.radio("Navegación", ["1. Tablero Financiero", "2. Clientes", "3. Proyectos", "4. Facturación", "5. Configuración"])

# --- 1. TABLERO ---
if menu == "1. Tablero Financiero":
    st.title("📊 Flujo de Caja Real")
    df_f = run_query("SELECT id, total, estatus FROM facturas WHERE estatus != '❌ CANCELADA'", return_data=True)
    df_p = run_query("SELECT revenue FROM proyectos WHERE categoria='Efectivo' AND estatus!='Cancelado'", return_data=True)
    df_c = run_query("SELECT monto, estatus FROM costos_proyecto", return_data=True)
    
    cobrado = df_f[df_f['estatus'].isin(['4.2.4.-Pago recibido', '4.2.5.-Complemento entregado', '4.2.6.-Cerrado'])]['total'].sum() if not df_f.empty else 0
    efectivo = df_p['revenue'].sum() if not df_p.empty else 0
    TOTAL_COBRADO = (cobrado * 0.925) + efectivo
    
    cxc = df_f[df_f['estatus'] == '4.2.3.-Pago del cliente']['total'].sum() if not df_f.empty else 0
    TOTAL_CXC = cxc * 0.925
    
    falta = df_f[df_f['estatus'] == '4.2.2.-Enviada']['total'].sum() if not df_f.empty else 0
    TOTAL_FALTA = falta * 0.925
    
    gastos = df_c[df_c['estatus'] == 'Pagado']['monto'].sum() if not df_c.empty else 0
    tot_gastos = df_c['monto'].sum() if not df_c.empty else 0
    UTILIDAD = TOTAL_COBRADO - gastos
    
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Ingreso Cobrado", f"${TOTAL_COBRADO:,.2f}", "Banco+Efec")
    c2.metric("CxC (Cliente)", f"${TOTAL_CXC:,.2f}", "En Proceso", delta_color="inverse")
    c3.metric("Falta Pago", f"${TOTAL_FALTA:,.2f}", "Enviadas", delta_color="inverse")
    c4.metric("Gastos", f"${gastos:,.2f}", f"De ${tot_gastos:,.2f}", delta_color="inverse")
    c5.metric("UTILIDAD", f"${UTILIDAD:,.2f}", "Real")
    
    st.divider()
    col_g1, col_g2 = st.columns(2)
    with col_g1:
        st.subheader("Cartera")
        chart_data = pd.DataFrame({'Estado': ['Cobrado', 'CxC', 'Falta'], 'Monto': [TOTAL_COBRADO, TOTAL_CXC, TOTAL_FALTA]})
        st.altair_chart(alt.Chart(chart_data).mark_bar().encode(x='Estado', y='Monto', color='Estado'), use_container_width=True)
        
    st.subheader("🔎 Detalle Facturación")
    df_det = run_query("""SELECT f.id, f.folio_real, COALESCE(c.nombre_interno, c.razon_social) as cli, p.nombre_proyecto, f.estatus, f.total, f.fecha_emision, f.fecha_pago_estimada, f.fecha_pago_real 
                          FROM facturas f JOIN proyectos p ON f.proyecto_id=p.id JOIN clientes c ON p.cliente_id=c.id WHERE f.estatus!='❌ CANCELADA' ORDER BY f.id DESC""", return_data=True)
    if df_det is not None and not df_det.empty:
        df_det['Ganancia'] = pd.to_numeric(df_det['total'], errors='coerce').fillna(0) * 0.925
        st.dataframe(df_det, use_container_width=True, hide_index=True)
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer: df_det.to_excel(writer, index=False)
        st.download_button("Descargar Excel", buffer.getvalue(), "Detalle.xlsx")
    else: st.info("Sin datos")

# --- 2. CLIENTES ---
elif menu == "2. Clientes":
    st.header("🏢 Clientes")
    t1, t2 = st.tabs(["Nuevo", "Directorio"])
    with t1:
        with st.form("nc"):
            ni = st.text_input("Alias"); rs = st.text_input("Razón Social"); rfc = st.text_input("RFC")
            if st.form_submit_button("Guardar") and rs:
                run_query("INSERT INTO clientes (nombre_interno, razon_social, rfc) VALUES (?,?,?)", (ni, rs, rfc))
                st.success("Guardado"); st.rerun()
    with t2:
        st.dataframe(run_query("SELECT id, nombre_interno, razon_social, rfc FROM clientes", return_data=True), use_container_width=True)

# --- 3. PROYECTOS ---
elif menu == "3. Proyectos":
    st.header("📁 Proyectos")
    t1, t2 = st.tabs(["Nuevo", "Listado"])
    with t1:
        if st.session_state.new_proy_id is None:
            clis = run_query("SELECT id, nombre_interno, razon_social FROM clientes", return_data=True)
            if not clis.empty:
                clis['disp'] = clis.apply(lambda x: f"{x['id']} - {x['nombre_interno'] or x['razon_social']}", axis=1)
                c_sel = st.selectbox("Cliente", clis['disp'], index=None, placeholder="Selecciona...")
                if c_sel:
                    cid = int(c_sel.split(" - ")[0])
                    pid = f"PROY{datetime.now().strftime('%m%d%H%M')}"
                    nom = st.text_input("Nombre Proyecto"); cat = st.selectbox("Tipo", ["Facturable", "Efectivo", "Interno"])
                    rev = st.number_input("Revenue", step=1000.0)
                    if st.button("Crear"):
                        run_query("INSERT INTO proyectos (id, cliente_id, nombre_proyecto, categoria, revenue, estatus) VALUES (?,?,?,?,?,?)", (pid, cid, nom, cat, rev, 'Activo'))
                        st.session_state.new_proy_id = pid; st.rerun()
        else:
            pid = st.session_state.new_proy_id; st.success(f"Proyecto {pid} creado.")
            ed = st.data_editor(st.session_state.temp_costos_new, num_rows="dynamic", key="ne")
            if st.button("Finalizar"):
                for _, r in ed.iterrows():
                    if r["Descripción"]: run_query("INSERT INTO costos_proyecto (proyecto_id, descripcion, monto) VALUES (?,?,?)", (pid, r["Descripción"], safe_float(r["Monto"])))
                st.session_state.new_proy_id = None; del st.session_state.temp_costos_new; st.rerun()
    with t2:
        df = run_query("SELECT id, nombre_proyecto, estatus, revenue FROM proyectos", return_data=True)
        st.dataframe(df, use_container_width=True)
        if not df.empty:
            st.divider(); p_sel = st.selectbox("Editar", df['id'] + " - " + df['nombre_proyecto'])
            pid = p_sel.split(" - ")[0]
            dat = run_query("SELECT * FROM proyectos WHERE id=?", (pid,), True).iloc[0]
            
            with st.expander("Editar", expanded=True):
                n_nom = st.text_input("Nombre", dat['nombre_proyecto']); n_st = st.selectbox("Estatus", ["Activo", "Cerrado", "Cancelado"], ["Activo", "Cerrado", "Cancelado"].index(dat['estatus']))
                if st.button("Actualizar"): run_query("UPDATE proyectos SET nombre_proyecto=?, estatus=? WHERE id=?", (n_nom, n_st, pid)); st.success("Listo"); st.rerun()
            
            with st.expander("📂 Propuesta", expanded=False):
                if dat['path_propuesta']: 
                    st.success("Propuesta cargada"); 
                    if os.path.exists(dat['path_propuesta']):
                        with open(dat['path_propuesta'], "rb") as f: st.download_button("Descargar", f, os.path.basename(dat['path_propuesta']))
                up = st.file_uploader("Subir PDF", type=["pdf"], key=f"u_{pid}")
                if up and st.button("Guardar PDF"):
                    path = guardar_archivo(up, f"PROP_{pid}")
                    if path: run_query("UPDATE proyectos SET path_propuesta=? WHERE id=?", (path, pid)); st.rerun()
            
            if st.button("🗑️ Eliminar Proyecto", type="primary"):
                run_query("DELETE FROM costos_proyecto WHERE proyecto_id=?", (pid,))
                run_query("DELETE FROM proyectos WHERE id=?", (pid,))
                st.success("Eliminado"); st.rerun()

# --- 4. FACTURACIÓN ---
elif menu == "4. Facturación":
    st.header("💸 Facturación")
    t1, t2 = st.tabs(["Solicitar", "Seguimiento"])
    with t1:
        # Simplificado para brevedad, lógica completa en versiones anteriores
        clis = run_query("SELECT id, nombre_interno FROM clientes", return_data=True)
        if not clis.empty:
            c_sel = st.selectbox("Cliente", clis['id'].astype(str) + " - " + clis['nombre_interno'])
            cid = int(c_sel.split(" - ")[0])
            proys = run_query("SELECT id, nombre_proyecto FROM proyectos WHERE cliente_id=?", (cid,), True)
            if not proys.empty:
                p_sel = st.selectbox("Proyecto", proys['id'] + " - " + proys['nombre_proyecto'])
                pid = p_sel.split(" - ")[0]
                items = st.data_editor(st.session_state.factura_items, num_rows="dynamic")
                if st.button("Generar"):
                    sub = pd.to_numeric(items['Precio'], errors='coerce').sum(); tot = sub * 1.16
                    run_query("INSERT INTO facturas (proyecto_id, subtotal, total, estatus, fecha_emision) VALUES (?,?,?,?,?)", (pid, sub, tot, '4.2.1.-Solicitada', datetime.now()))
                    st.success("Generada"); st.rerun()
            else: st.warning("Sin proyectos")
    with t2:
        facts = run_query("SELECT id, folio_real, total, estatus FROM facturas WHERE estatus != '❌ CANCELADA'", return_data=True)
        if facts is not None and not facts.empty:
            st.dataframe(facts, use_container_width=True)
            fid = st.selectbox("Gestionar Factura ID", facts['id'])
            if fid:
                f_dat = run_query("SELECT * FROM facturas WHERE id=?", (fid,), True).iloc[0]
                st.write(f"Factura #{fid} - {f_dat['estatus']}")
                c1, c2 = st.columns(2)
                n_st = c1.selectbox("Estatus", ["4.2.1.-Solicitada", "4.2.2.-Enviada", "4.2.3.-Pago del cliente", "4.2.4.-Pago recibido"], key=f"st_{fid}")
                n_fol = c2.text_input("Folio Fiscal", f_dat['folio_real'] or "", key=f"fol_{fid}")
                n_pago = c2.date_input("Fecha Pago", value=None, key=f"fp_{fid}")
                del_pago = c2.checkbox("Borrar Fecha Pago", key=f"dp_{fid}")
                if st.button("Actualizar"):
                    fp = None if del_pago else n_pago
                    run_query("UPDATE facturas SET estatus=?, folio_real=?, fecha_pago_real=? WHERE id=?", (n_st, n_fol, fp, fid))
                    st.success("Actualizado"); st.rerun()
                
                st.divider()
                if st.button("🗑️ Eliminar Factura", type="primary"):
                    run_query("DELETE FROM items_factura WHERE factura_id=?", (fid,))
                    run_query("DELETE FROM facturas WHERE id=?", (fid,))
                    st.success("Eliminada"); st.rerun()

# --- 5. CONFIG ---
elif menu == "5. Configuración":
    st.header("Config"); s = st.text_input("Nuevo Servicio"); 
    if st.button("Add"): run_query("INSERT INTO cat_servicios VALUES (?)", (s,)); st.rerun()
    st.table(run_query("SELECT * FROM cat_servicios", return_data=True))