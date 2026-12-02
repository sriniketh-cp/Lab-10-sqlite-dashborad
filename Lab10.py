import re
import sqlite3
import pandas as pd
import streamlit as st

# Optional MySQL DB-API connector
try:
    import mysql.connector
    MYSQL_AVAILABLE = True
except ImportError:
    MYSQL_AVAILABLE = False

# =========================================================
# 1. PAGE CONFIGURATION & DOMAIN CONSTANTS
# =========================================================
st.set_page_config(
    page_title="Green AI Telemetry DB Manager",
    page_icon="🌱",
    layout="wide"
)

VALID_SERVER_TYPES = [
    "AI-GPU-Cluster",
    "Compute-Blade",
    "AI-TPU-Pod",
    "Storage-Server",
    "Edge-Inference"
]
VALID_COOLING_TYPES = [
    "Liquid Immersion",
    "Air Cooling",
    "Direct-to-Chip",
    "Geothermal"
]
DEFAULT_FACILITIES = ["FAC-US1", "FAC-EU1", "FAC-AP1", "FAC-SA1", "FAC-UNASSIGNED"]

# =========================================================
# 2. DATABASE CONNECTIVITY & SCHEMA INITIALIZATION
# =========================================================
def get_placeholder(db_engine: str) -> str:
    """Returns the DB-API parameter placeholder for SQLite (?) or MySQL (%s)."""
    return "?" if db_engine == "SQLite" else "%s"

def get_db_connection():
    """Establishes and returns a fresh DB-API connection based on sidebar selection."""
    engine = st.session_state.get("db_engine", "SQLite")
    if engine == "SQLite":
        return sqlite3.connect("green_ai_dc.db")
    else:
        if not MYSQL_AVAILABLE:
            raise RuntimeError("mysql-connector-python is not installed. Run: pip install mysql-connector-python")
        cfg = st.session_state.get("mysql_cfg", {})
        host = cfg.get("host", "localhost")
        user = cfg.get("user", "root")
        password = cfg.get("password", "")
        database = cfg.get("database", "green_ai_db")

        # Ensure database exists on MySQL server
        temp_conn = mysql.connector.connect(host=host, user=user, password=password)
        temp_cur = temp_conn.cursor()
        temp_cur.execute(f"CREATE DATABASE IF NOT EXISTS {database}")
        temp_cur.close()
        temp_conn.close()

        return mysql.connector.connect(
            host=host, user=user, password=password, database=database
        )

def initialize_tables_and_seed():
    """Creates datacenter_nodes (8 cols) & datacenter_facilities (4 cols) and seeds sample rows if empty."""
    engine = st.session_state.get("db_engine", "SQLite")
    ph = get_placeholder(engine)
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS datacenter_nodes (
                node_id VARCHAR(20) PRIMARY KEY,
                facility_id VARCHAR(20) NOT NULL,
                server_type VARCHAR(50) NOT NULL,
                cooling_type VARCHAR(50) NOT NULL,
                cpu_utilization INT NOT NULL,
                power_kw INT NOT NULL,
                pue FLOAT NOT NULL,
                carbon_kg INT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS datacenter_facilities (
                facility_id VARCHAR(20) PRIMARY KEY,
                region_name VARCHAR(50) NOT NULL,
                grid_source VARCHAR(50) NOT NULL,
                carbon_tax_rate FLOAT NOT NULL
            )
        """)

        # Seed sample facilities if table is empty
        cursor.execute("SELECT COUNT(*) FROM datacenter_facilities")
        if cursor.fetchone()[0] == 0:
            sample_facilities = [
                ("FAC-US1", "US-West (Oregon)", "Hydro & Wind", 0.05),
                ("FAC-EU1", "EU-Central (Frankfurt)", "Solar & Grid Mix", 0.12),
                ("FAC-AP1", "AP-South (Bengaluru)", "Thermal & Solar", 0.04),
                ("FAC-SA1", "SA-East (Sao Paulo)", "Hydroelectric", 0.06)
            ]
            cursor.executemany(
                f"INSERT INTO datacenter_facilities VALUES ({ph}, {ph}, {ph}, {ph})",
                sample_facilities
            )

        # Seed sample nodes if table is empty
        cursor.execute("SELECT COUNT(*) FROM datacenter_nodes")
        if cursor.fetchone()[0] == 0:
            sample_nodes = [
                ("NODE-101", "FAC-US1", "AI-GPU-Cluster", "Liquid Immersion", 88, 42, 1.12, 18),
                ("NODE-102", "FAC-EU1", "Compute-Blade", "Air Cooling", 64, 20, 1.38, 11),
                ("NODE-103", "FAC-AP1", "AI-TPU-Pod", "Direct-to-Chip", 92, 55, 1.16, 23),
                ("NODE-104", "FAC-US1", "Storage-Server", "Air Cooling", 41, 12, 1.41, 8),
                ("NODE-105", "FAC-UNASSIGNED", "Edge-Inference", "Air Cooling", 53, 10, 1.35, 5)
            ]
            cursor.executemany(
                f"INSERT INTO datacenter_nodes VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})",
                sample_nodes
            )

        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# =========================================================
# 3. VALIDATION & CRUD HELPER FUNCTIONS
# =========================================================
def validate_node_inputs(node_id, facility_id, server_type, cooling_type, cpu_raw, power_raw, pue_raw, carbon_raw, check_duplicate=True):
    """Validates all 8 fields matching Lab 9 strict integer, float, and regex rules."""
    errors = []
    node_id = node_id.strip().upper()
    facility_id = facility_id.strip().upper()

    if not re.match(r"^NODE-\d{3,}$", node_id):
        errors.append("Node ID must follow format 'NODE-XXX' (e.g., NODE-106).")

    if not re.match(r"^FAC-[A-Z0-9]{2,10}$", facility_id):
        errors.append("Facility ID must start with 'FAC-' followed by 2–10 alphanumeric characters.")

    if server_type not in VALID_SERVER_TYPES:
        errors.append(f"Invalid Server Type. Must be one of: {', '.join(VALID_SERVER_TYPES)}.")

    if cooling_type not in VALID_COOLING_TYPES:
        errors.append(f"Invalid Cooling Type. Must be one of: {', '.join(VALID_COOLING_TYPES)}.")

    # Strict Integer Validation (rejects decimals like 42.5 and non-numeric strings)
    parsed_ints = {}
    int_specs = [
        ("CPU Utilization (%)", cpu_raw, 0, 100),
        ("Power Consumption (kW)", power_raw, 1, 10000),
        ("Carbon Emission (kg)", carbon_raw, 1, 50000),
    ]
    for label, raw_val, min_v, max_v in int_specs:
        raw_str = str(raw_val).strip()
        if not re.match(r"^-?\d+$", raw_str):
            errors.append(f"{label} must be a whole INTEGER (decimals/text rejected).")
        else:
            val = int(raw_str)
            if not (min_v <= val <= max_v):
                errors.append(f"{label} must be between {min_v} and {max_v}.")
            else:
                parsed_ints[label] = val

    # Strict Float Validation for PUE
    pue_val = None
    pue_str = str(pue_raw).strip()
    if "." not in pue_str:
        errors.append("PUE must be entered as a decimal FLOAT (e.g., 1.15).")
    else:
        try:
            pue_val = float(pue_str)
            if not (1.0 <= pue_val <= 3.0):
                errors.append("PUE must be between 1.00 and 3.00.")
            else:
                pue_val = round(pue_val, 3)
        except ValueError:
            errors.append("PUE must be a valid floating-point number.")

    # Check Primary Key Uniqueness in DB
    if check_duplicate and not errors:
        engine = st.session_state.get("db_engine", "SQLite")
        ph = get_placeholder(engine)
        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute(f"SELECT 1 FROM datacenter_nodes WHERE node_id = {ph}", (node_id,))
            if cursor.fetchone():
                errors.append(f"Node ID '{node_id}' already exists in the database.")
        except Exception as e:
            errors.append(f"Database uniqueness check failed: {e}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

    if errors:
        return False, errors, None

    cleaned = (
        node_id,
        facility_id,
        server_type,
        cooling_type,
        parsed_ints["CPU Utilization (%)"],
        parsed_ints["Power Consumption (kW)"],
        pue_val,
        parsed_ints["Carbon Emission (kg)"]
    )
    return True, [], cleaned

def insert_node_record(record_tuple):
    """CREATE: Inserts a validated 8-column server telemetry record."""
    engine = st.session_state.get("db_engine", "SQLite")
    ph = get_placeholder(engine)
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        sql = f"""
            INSERT INTO datacenter_nodes
            (node_id, facility_id, server_type, cooling_type, cpu_utilization, power_kw, pue, carbon_kg)
            VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})
        """
        cursor.execute(sql, record_tuple)
        conn.commit()
    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def fetch_all_nodes():
    """READ: Retrieves all records from datacenter_nodes as a DataFrame."""
    columns = ["node_id", "facility_id", "server_type", "cooling_type", "cpu_utilization", "power_kw", "pue", "carbon_kg"]
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM datacenter_nodes ORDER BY node_id")
        rows = cursor.fetchall()
        return pd.DataFrame(rows, columns=columns)
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def fetch_filtered_nodes(search_id="", cooling_filter="All", min_power=0):
    """READ (Conditional): Retrieves filtered records using parameterized SQL."""
    engine = st.session_state.get("db_engine", "SQLite")
    ph = get_placeholder(engine)
    columns = ["node_id", "facility_id", "server_type", "cooling_type", "cpu_utilization", "power_kw", "pue", "carbon_kg"]

    conditions = [f"power_kw >= {ph}"]
    params = [int(min_power)]

    if search_id.strip():
        conditions.append(f"node_id LIKE {ph}")
        params.append(f"%{search_id.strip().upper()}%")

    if cooling_filter != "All":
        conditions.append(f"cooling_type = {ph}")
        params.append(cooling_filter)

    where_clause = " AND ".join(conditions)
    query = f"SELECT * FROM datacenter_nodes WHERE {where_clause} ORDER BY node_id"

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()
        return pd.DataFrame(rows, columns=columns)
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def fetch_joined_report():
    """READ (Relational JOIN): Combines datacenter_nodes with regional grid & carbon tax data."""
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        sql = """
            SELECT n.node_id, n.server_type, n.cooling_type, n.power_kw, n.carbon_kg,
                   COALESCE(f.region_name, 'Unmapped Facility') AS region_name,
                   COALESCE(f.grid_source, 'Unknown Grid') AS grid_source,
                   ROUND(n.carbon_kg * COALESCE(f.carbon_tax_rate, 0.0), 3) AS carbon_tax_usd
            FROM datacenter_nodes n
            LEFT JOIN datacenter_facilities f
            ON n.facility_id = f.facility_id
            ORDER BY n.node_id
        """
        cursor.execute(sql)
        rows = cursor.fetchall()
        cols = ["Node ID", "Server Type", "Cooling", "Power (kW)", "Carbon (kg)", "Region", "Grid Source", "Carbon Tax ($)"]
        return pd.DataFrame(rows, columns=cols)
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def update_node_record(node_id, facility_id, server_type, cooling_type, cpu_util, power_kw, pue, carbon_kg):
    """UPDATE: Modifies an existing server node record by Node ID."""
    engine = st.session_state.get("db_engine", "SQLite")
    ph = get_placeholder(engine)
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        sql = f"""
            UPDATE datacenter_nodes
            SET facility_id = {ph}, server_type = {ph}, cooling_type = {ph},
                cpu_utilization = {ph}, power_kw = {ph}, pue = {ph}, carbon_kg = {ph}
            WHERE node_id = {ph}
        """
        cursor.execute(sql, (facility_id, server_type, cooling_type, cpu_util, power_kw, pue, carbon_kg, node_id))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def delete_node_record(node_id):
    """DELETE: Removes a server node record by Node ID with transaction handling."""
    engine = st.session_state.get("db_engine", "SQLite")
    ph = get_placeholder(engine)
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(f"DELETE FROM datacenter_nodes WHERE node_id = {ph}", (node_id,))
        conn.commit()
        return cursor.rowcount > 0
    except Exception as e:
        if conn:
            conn.rollback()
        raise e
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# =========================================================
# 4. SIDEBAR: DATABASE ENGINE SELECTOR & NAVIGATION
# =========================================================
st.sidebar.title("🌱 Green AI Telemetry")
st.sidebar.markdown("Manage hyperscale server nodes, cooling efficiency, and carbon metrics.")

db_engine = st.sidebar.radio(
    "1. Select Database Engine",
    options=["SQLite", "MySQL"],
    index=0
)
st.session_state["db_engine"] = db_engine

if db_engine == "MySQL":
    with st.sidebar.expander("MySQL Server Credentials", expanded=True):
        m_host = st.text_input("Host", value="localhost")
        m_user = st.text_input("User", value="root")
        m_pass = st.text_input("Password", type="password")
        m_db = st.text_input("Database Name", value="green_ai_db")
        st.session_state["mysql_cfg"] = {
            "host": m_host,
            "user": m_user,
            "password": m_pass,
            "database": m_db
        }

st.sidebar.divider()
operation = st.sidebar.radio(
    "2. Select CRUD Operation",
    options=[
        "Read & Search Telemetry",
        "Create Server Node",
        "Update Server Node",
        "Delete Server Node"
    ]
)

# Initialize tables and seed data automatically upon valid connection
db_ready = False
try:
    initialize_tables_and_seed()
    db_ready = True
    st.sidebar.success(f"Connected to {db_engine}")
except Exception as err:
    st.sidebar.error(f"Connection Failed: {err}")

# =========================================================
# 5. MAIN WORKSPACE UI
# =========================================================
st.title("Green AI & Data Center Telemetry Manager")
st.caption(f"Active Backend: **{db_engine}** | Relational Schema: `datacenter_nodes` (8 columns) & `datacenter_facilities` (4 columns)")

if not db_ready:
    st.warning("Please verify your database connection settings in the left sidebar to continue.")
    st.stop()

# ---------------------------------------------------------
# VIEW A: READ & SEARCH TELEMETRY
# ---------------------------------------------------------
if operation == "Read & Search Telemetry":
    st.subheader("Telemetry Inventory & Conditional Filtering")

    # Top KPI Summary Row
    all_df = fetch_all_nodes()
    if not all_df.empty:
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Active Compute Nodes", len(all_df))
        k2.metric("Total Power Draw", f"{int(all_df['power_kw'].sum())} kW")
        k3.metric("Fleet Average PUE", f"{all_df['pue'].mean():.2f}")
        k4.metric("Total Carbon Output", f"{int(all_df['carbon_kg'].sum())} kg")

    st.markdown("---")
    # Search & Filter Bar
    f1, f2, f3 = st.columns([2, 2, 2])
    with f1:
        search_query = st.text_input("Search by Node ID (e.g., NODE-101)", placeholder="Type Node ID...")
    with f2:
        selected_cooling = st.selectbox("Filter by Cooling Technology", ["All"] + VALID_COOLING_TYPES)
    with f3:
        min_pwr_threshold = st.slider("Minimum Power Draw (kW)", min_value=0, max_value=100, value=0, step=5)

    filtered_df = fetch_filtered_nodes(search_query, selected_cooling, min_pwr_threshold)

    if filtered_df.empty:
        st.info("No server telemetry records match the specified search criteria.")
    else:
        st.dataframe(filtered_df, use_container_width=True, hide_index=True)

    with st.expander("View Regional Carbon Tax & Grid Report (SQL LEFT JOIN)"):
        joined_df = fetch_joined_report()
        st.dataframe(joined_df, use_container_width=True, hide_index=True)

# ---------------------------------------------------------
# VIEW B: CREATE SERVER NODE
# ---------------------------------------------------------
elif operation == "Create Server Node":
    st.subheader("Register New Server Node Telemetry")
    st.markdown("All numeric workload metrics require **whole integers**, and PUE requires a **decimal float** (`1.00–3.00`).")

    with st.form("create_node_form", clear_on_submit=False):
        col1, col2 = st.columns(2)
        with col1:
            in_node_id = st.text_input("Unique Node ID *", placeholder="NODE-106")
            in_facility_id = st.selectbox("Facility ID *", DEFAULT_FACILITIES)
            in_server_type = st.selectbox("Server Architecture *", VALID_SERVER_TYPES)
            in_cooling_type = st.selectbox("Cooling Technology *", VALID_COOLING_TYPES)
        with col2:
            in_cpu = st.number_input("CPU Utilization % (Integer 0–100) *", min_value=0, max_value=100, value=75, step=1)
            in_power = st.number_input("Power Consumption in kW (Integer) *", min_value=1, max_value=10000, value=35, step=1)
            in_pue = st.number_input("Power Usage Effectiveness / PUE (Float) *", min_value=1.0, max_value=3.0, value=1.18, step=0.01, format="%.2f")
            in_carbon = st.number_input("Carbon Emission in kg (Integer) *", min_value=1, max_value=50000, value=15, step=1)

        submitted = st.form_submit_button("Insert Server Node Record", type="primary")

        if submitted:
            is_valid, err_list, cleaned_tuple = validate_node_inputs(
                in_node_id, in_facility_id, in_server_type, in_cooling_type,
                in_cpu, in_power, in_pue, in_carbon, check_duplicate=True
            )
            if not is_valid:
                for err in err_list:
                    st.error(err)
            else:
                try:
                    insert_node_record(cleaned_tuple)
                    st.success(f"Server node '{cleaned_tuple[0]}' successfully inserted into {db_engine}!")
                except Exception as ex:
                    st.error(f"Database insertion error: {ex}")

# ---------------------------------------------------------
# VIEW C: UPDATE SERVER NODE
# ---------------------------------------------------------
elif operation == "Update Server Node":
    st.subheader("Modify Existing Server Node Telemetry")

    all_df = fetch_all_nodes()
    if all_df.empty:
        st.info("No records available to update. Please create a server node first.")
    else:
        node_ids = all_df["node_id"].tolist()
        target_id = st.selectbox("Select Node ID to Edit", node_ids)

        current_row = all_df[all_df["node_id"] == target_id].iloc[0]

        with st.form("update_node_form"):
            col1, col2 = st.columns(2)
            with col1:
                st.text_input("Node ID (Primary Key - Locked)", value=target_id, disabled=True)
                fac_idx = DEFAULT_FACILITIES.index(current_row["facility_id"]) if current_row["facility_id"] in DEFAULT_FACILITIES else 0
                upd_facility = st.selectbox("Facility ID", DEFAULT_FACILITIES, index=fac_idx)

                srv_idx = VALID_SERVER_TYPES.index(current_row["server_type"]) if current_row["server_type"] in VALID_SERVER_TYPES else 0
                upd_server = st.selectbox("Server Architecture", VALID_SERVER_TYPES, index=srv_idx)

                cool_idx = VALID_COOLING_TYPES.index(current_row["cooling_type"]) if current_row["cooling_type"] in VALID_COOLING_TYPES else 0
                upd_cooling = st.selectbox("Cooling Technology", VALID_COOLING_TYPES, index=cool_idx)

            with col2:
                upd_cpu = st.number_input("CPU Utilization % (Integer 0–100)", min_value=0, max_value=100, value=int(current_row["cpu_utilization"]), step=1)
                upd_power = st.number_input("Power Consumption in kW (Integer)", min_value=1, max_value=10000, value=int(current_row["power_kw"]), step=1)
                upd_pue = st.number_input("PUE (Float 1.00–3.00)", min_value=1.0, max_value=3.0, value=float(current_row["pue"]), step=0.01, format="%.2f")
                upd_carbon = st.number_input("Carbon Emission in kg (Integer)", min_value=1, max_value=50000, value=int(current_row["carbon_kg"]), step=1)

            upd_submit = st.form_submit_button("Save Updated Telemetry", type="primary")

            if upd_submit:
                is_valid, err_list, cleaned = validate_node_inputs(
                    target_id, upd_facility, upd_server, upd_cooling,
                    upd_cpu, upd_power, upd_pue, upd_carbon, check_duplicate=False
                )
                if not is_valid:
                    for err in err_list:
                        st.error(err)
                else:
                    try:
                        updated = update_node_record(*cleaned)
                        if updated:
                            st.success(f"Record '{target_id}' updated successfully in {db_engine}!")
                        else:
                            st.warning(f"No changes were applied to '{target_id}'.")
                    except Exception as ex:
                        st.error(f"Database update error: {ex}")

# ---------------------------------------------------------
# VIEW D: DELETE SERVER NODE
# ---------------------------------------------------------
elif operation == "Delete Server Node":
    st.subheader("Decommission / Remove Server Node Record")

    all_df = fetch_all_nodes()
    if all_df.empty:
        st.info("No server node records found in the database.")
    else:
        node_ids = all_df["node_id"].tolist()
        del_id = st.selectbox("Select Node ID to Remove", node_ids)

        selected_preview = all_df[all_df["node_id"] == del_id]
        st.markdown("**Selected Record Preview:**")
        st.dataframe(selected_preview, use_container_width=True, hide_index=True)

        confirm_delete = st.checkbox(f"I confirm that I want to permanently delete telemetry record '{del_id}'.")

        if st.button("Delete Selected Record", type="primary", disabled=not confirm_delete):
            try:
                deleted = delete_node_record(del_id)
                if deleted:
                    st.success(f"Record '{del_id}' permanently removed from {db_engine}.")
                    st.rerun()
                else:
                    st.error(f"Record '{del_id}' could not be found.")
            except Exception as ex:
                st.error(f"Database deletion error: {ex}")