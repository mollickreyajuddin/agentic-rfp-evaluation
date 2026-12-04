from pathlib import Path
import sqlite3
DB=Path(__file__).parent/'data'/'rfp_evaluation.db'
DB.parent.mkdir(parents=True,exist_ok=True)
c=sqlite3.connect(DB)
c.executescript("""CREATE TABLE IF NOT EXISTS evaluation_criteria(criterion_id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, weight REAL NOT NULL CHECK(weight>=0), max_score REAL NOT NULL CHECK(max_score>0), is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1))); CREATE TABLE IF NOT EXISTS rfp_runs(rfp_run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, status TEXT NOT NULL); CREATE TABLE IF NOT EXISTS supplier_results(rfp_run_id TEXT NOT NULL, supplier_name TEXT NOT NULL, submission_date TEXT NOT NULL, experience_rating REAL NOT NULL, absolute_score REAL NOT NULL, ppi REAL NOT NULL, final_rank INTEGER NOT NULL, result_json TEXT NOT NULL, PRIMARY KEY(rfp_run_id,supplier_name), FOREIGN KEY(rfp_run_id) REFERENCES rfp_runs(rfp_run_id));""")
rows=[(1,"Technical Capability","Architecture, integrations, scalability, and technical fit.",30,10,1),(2,"Implementation Plan","Timeline, milestones, staffing, and risk plan.",20,10,1),(3,"Commercial Value","Pricing clarity, total cost, and assumptions.",20,10,1),(4,"Security & Compliance","Controls, certifications, privacy, and auditability.",20,10,1),(5,"Support & Experience","Support model, similar projects, and references.",10,10,1)]
c.executemany("INSERT OR IGNORE INTO evaluation_criteria VALUES(?,?,?,?,?,?)",rows); c.commit(); c.close()
print(f"Initialized {DB}")
