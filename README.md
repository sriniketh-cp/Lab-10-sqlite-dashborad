# Green AI Telemetry Manager

A Streamlit dashboard for managing data-center server telemetry. It supports
creating, viewing, searching, filtering, updating, and deleting server-node
records, plus a regional grid and carbon-tax report.

## Requirements

- Python 3
- The packages listed in `requirements.txt`
- A MySQL server only if you choose the MySQL backend

## Setup

Run these commands from the repository directory.

### Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Run

```bash
streamlit run Lab10.py
```

Streamlit prints a local URL in the terminal; open it in a browser to use the
dashboard.

## Database configuration

Choose the database engine in the dashboard sidebar.

### SQLite

SQLite is selected by default and does not require a separate database server.
The app creates `green_ai_dc.db` in the current working directory, creates the
required tables, and inserts sample facilities and nodes when those tables are
empty.

### MySQL

Start a MySQL server before selecting **MySQL**. Enter the server host, MySQL
username, password, and database name in the sidebar. The default values are
`localhost`, `root`, and `green_ai_db`. The app uses MySQL's default port,
`3306`.

The configured MySQL account must be able to connect to the server and create
the database if it does not already exist. The app creates its tables and
initial sample records after connecting.

## Data notes

The app stores server-node telemetry and facility information in
`datacenter_nodes` and `datacenter_facilities`. SQLite data remains in the
local database file; MySQL data remains on the configured MySQL server.
