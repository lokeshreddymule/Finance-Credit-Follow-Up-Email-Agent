"""Finance Credit Follow-Up Agent — Dashboard
Run: streamlit run app.py
"""

import io, os, csv, json, sys
from datetime import datetime, date

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# Add project root to path so we can import src.agent
sys.path.insert(0, os.path.dirname(__file__))
from src.agent import (
    CreditRecord, FinanceEmailAgent, AuditLogger,
    build_llm_prompt, call_claude_api, send_email_smtp,
    determine_stage, STAGE_CONFIG, sanitise_record,
    load_credit_records, FollowUpStage,
)

# Optional PDF export
try:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    REPORTLAB_OK = True
except Exception:
    REPORTLAB_OK = False

# ── Page Config ──
st.set_page_config(page_title="Finance Credit Follow-Up Agent", page_icon="💼", layout="wide", initial_sidebar_state="expanded")

# ── CSS Theme ──
CUSTOM_CSS = """
<style>
:root{--brand:#0F4C81;--brand-2:#1B6CA8;--accent:#11998e;--bg-soft:#F4F7FB;--card:#ffffff;--text:#0E1B2C;--muted:#64748B;}
html,body,[class*="css"]{font-family:'Inter','Segoe UI',sans-serif;}
.main{background:var(--bg-soft);} .block-container{padding-top:1.5rem;}
.hero{background:linear-gradient(135deg,var(--brand) 0%,var(--brand-2) 100%);color:white;padding:28px 32px;border-radius:16px;box-shadow:0 10px 30px -10px rgba(15,76,129,0.45);margin-bottom:1.25rem;}
.hero h1{color:white;margin:0;font-size:1.9rem;font-weight:700;} .hero p{color:#E2EAF5;margin:6px 0 0;font-size:0.97rem;}
.card{background:var(--card);border:1px solid #E5EAF2;border-radius:14px;padding:18px 20px;box-shadow:0 2px 8px rgba(15,23,42,0.04);margin-bottom:1rem;}
.card h3{margin-top:0;color:var(--brand);font-size:1.1rem;}
.metric-pill{background:linear-gradient(135deg,#0F4C81,#11998e);color:white;padding:14px 16px;border-radius:12px;margin-bottom:10px;}
.metric-pill .label{font-size:.78rem;opacity:.85;text-transform:uppercase;letter-spacing:.5px;} .metric-pill .value{font-size:1.45rem;font-weight:700;margin-top:2px;}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;} .dot.ok{background:#10B981;} .dot.warn{background:#F59E0B;}
.badge{padding:3px 10px;border-radius:999px;font-size:.75rem;font-weight:600;}
.badge.soft{background:#DCFCE7;color:#166534;} .badge.firm{background:#FEF3C7;color:#92400E;} .badge.escalation{background:#FEE2E2;color:#991B1B;}
.stButton>button{border-radius:10px;font-weight:600;padding:.5rem 1rem;}
/* Hide Deploy button and hamburger menu */
.stDeployButton, #MainMenu, header[data-testid="stHeader"] button[kind="header"] {display:none !important;}
header {visibility:hidden !important;} div[data-testid="stToolbar"] {display:none !important;}
.stAppDeployButton {display:none !important;}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ── Session State ──
def init_state():
    defaults = {
        "customers": [], "uploaded_invoices": pd.DataFrame(),
        "audit_logs": [], "generated_email": "", "generated_subject": "",
        "smtp_config": {}, "llm_provider": "Groq", "llm_model": "llama3-70b-8192",
        "llm_api_key": os.environ.get("GROQ_API_KEY", ""),
        "dry_run": os.environ.get("DRY_RUN", "true").lower() == "true",

    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v
    # Pre-load CSV data at startup so sidebar metrics are always correct
    if st.session_state.uploaded_invoices.empty and os.path.exists("data/pending_credits.csv"):
        df = pd.read_csv("data/pending_credits.csv")
        col_map = {"invoice_no":"Invoice Number","client_name":"Customer Name","client_salutation":"Customer Salutation",
                   "amount":"Amount Due","currency":"Currency","due_date":"Due Date","contact_email":"Customer Email",
                   "follow_up_count":"Follow-Up Count","days_overdue":"Days Overdue","payment_link":"Payment Link","finance_manager":"Finance Manager Name"}
        df.rename(columns=col_map, inplace=True)
        st.session_state.uploaded_invoices = df
init_state()

# ── Helpers ──
def compute_overdue(df):
    if df.empty or "Days Overdue" not in df.columns: return pd.DataFrame()
    return df[df["Days Overdue"].astype(int) > 0].copy()

def tone_for_stage(days):
    if days <= 7: return "Soft"
    if days <= 30: return "Firm"
    return "Escalation"

def stage_for_followup(count):
    return ["Initial","Reminder","Final Notice","Escalation"][min(count, 3)]

def dict_to_credit_record(cust):
    """Convert frontend dict to backend CreditRecord."""
    return CreditRecord(
        invoice_no=str(cust.get("Invoice Number", "")),
        client_name=str(cust.get("Customer Name", "")),
        client_salutation=str(cust.get("Customer Salutation", "")),
        amount=float(cust.get("Amount Due", 0)),
        currency=str(cust.get("Currency", "₹")),
        due_date=str(cust.get("Due Date", "")),
        contact_email=str(cust.get("Customer Email", "")),
        follow_up_count=int(cust.get("Follow-Up Count", 0)),
        days_overdue=int(cust.get("Days Overdue", 0)),
        payment_link=str(cust.get("Payment Link", "")),
        finance_manager=str(cust.get("Finance Manager Name", "")),
    )

def generate_email_via_backend(cust):
    """Generate email using the configured provider."""
    record = dict_to_credit_record(cust)
    record = sanitise_record(record)
    stage = determine_stage(record)
    system_prompt, user_prompt = build_llm_prompt(record, stage)
    result = call_claude_api(system_prompt, user_prompt)
    return result["subject"], result["body"], stage

def email_to_pdf_bytes(subject, body):
    if not REPORTLAB_OK: return b""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER)
    styles = getSampleStyleSheet()
    story = [Paragraph(f"<b>Subject:</b> {subject}", styles["Title"]), Spacer(1, 14)]
    for line in body.split("\n"):
        story.append(Paragraph(line.replace(" ", "&nbsp;") or "&nbsp;", styles["BodyText"]))
        story.append(Spacer(1, 4))
    doc.build(story)
    return buf.getvalue()

def logs_to_csv_bytes(logs):
    if not logs: return b""
    # Collect ALL unique keys from every log dict to avoid ValueError
    all_keys = []
    seen = set()
    for log in logs:
        for k in log.keys():
            if k not in seen:
                all_keys.append(k)
                seen.add(k)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=all_keys, extrasaction='ignore')
    writer.writeheader()
    writer.writerows(logs)
    return out.getvalue().encode("utf-8")

# ── Load existing results ──
def load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f: return json.load(f)
    return None
existing_results = load_json("output/emails_generated.json")
existing_audit = load_json("logs/audit_trail.json")

# ── Sidebar ──
with st.sidebar:
    st.markdown("### 📊 Overview")
    df_all = pd.DataFrame(st.session_state.customers)
    if not st.session_state.uploaded_invoices.empty:
        df_all = pd.concat([df_all, st.session_state.uploaded_invoices], ignore_index=True)
    overdue_df = compute_overdue(df_all)
    total_overdue = len(overdue_df)
    pending_amt = overdue_df["Amount Due"].astype(float).sum() if not overdue_df.empty else 0.0
    escalated = int((overdue_df["Days Overdue"].astype(int) > 30).sum()) if not overdue_df.empty else 0

    st.markdown(f"""
    <div class="metric-pill"><div class="label">Total Overdue Customers</div><div class="value">{total_overdue}</div></div>
    <div class="metric-pill"><div class="label">Total Pending Amount</div><div class="value">{pending_amt:,.2f}</div></div>
    <div class="metric-pill"><div class="label">Escalated Cases</div><div class="value">{escalated}</div></div>
    """, unsafe_allow_html=True)
    st.markdown("---")
    st.markdown("### ⚙️ Engine Status")
    st.write(f"**Provider:** {st.session_state.llm_provider}")
    st.write(f"**Model:** `{st.session_state.llm_model}`")
    is_local = st.session_state.llm_provider == "Ollama"
    st.markdown(f'<span class="dot {"ok" if is_local else "warn"}"></span> {"Local" if is_local else "Cloud"} runtime', unsafe_allow_html=True)
    st.markdown("---")
    if existing_results:
        s = existing_results.get("summary", {})
        st.metric("Last Run Emails", s.get("emails_generated", 0))
        st.metric("Last Run Escalations", s.get("escalations_flagged", 0))


# ── Header ──
st.markdown("""<div class="hero"><h1>💼 Finance Credit Follow-Up Agent</h1>
<p>Automate overdue payment reminders with tone-aware, escalation-based emails — from soft nudges to formal notices.</p></div>""", unsafe_allow_html=True)

# ── Tabs ──
tab_entry, tab_config, tab_upload, tab_overdue, tab_email, tab_logs = st.tabs([
    "👤 Customer Entry", "⚙️ Configuration", "📤 Upload Invoices",
    "⏰ Overdue Detection", "✉️ Email Generation", "📜 Audit Logs",
])

# TAB 1: Customer Entry
with tab_entry:
    st.markdown('<div class="card"><h3>Add a Customer / Invoice</h3>', unsafe_allow_html=True)
    with st.form("customer_form", clear_on_submit=False):
        c1, c2, c3 = st.columns(3)
        with c1:
            invoice_no = st.text_input("Invoice Number", placeholder="INV-00123")
            customer_name = st.text_input("Customer Name")
            salutation = st.selectbox("Customer Salutation", ["Dear","Mr.","Ms.","Mrs.","Dr."])
            email = st.text_input("Customer Email")
        with c2:
            amount = st.number_input("Amount Due", min_value=0.0, step=100.0, format="%.2f")
            currency = st.selectbox("Currency", ["INR","USD","EUR","GBP","AED"])
            due_date = st.date_input("Due Date", value=date.today())
            followup_count = st.number_input("Follow-Up Count", min_value=0, step=1)
        with c3:
            days_overdue = st.number_input("Days Overdue", min_value=0, step=1)
            payment_link = st.text_input("Payment Link", placeholder="https://pay.example.com/...")
            fm_name = st.text_input("Finance Manager Name")
        b1, b2 = st.columns(2)
        submit = b1.form_submit_button("➕ Add Customer", type="primary", use_container_width=True)
        clear = b2.form_submit_button("🧹 Clear Form", use_container_width=True)
        if submit:
            if not (invoice_no and customer_name and email):
                st.error("Invoice Number, Customer Name, and Email are required.")
            else:
                st.session_state.customers.append({
                    "Invoice Number": invoice_no, "Customer Name": customer_name,
                    "Customer Salutation": salutation, "Customer Email": email,
                    "Amount Due": float(amount), "Currency": currency,
                    "Due Date": str(due_date), "Follow-Up Count": int(followup_count),
                    "Days Overdue": int(days_overdue), "Payment Link": payment_link,
                    "Finance Manager Name": fm_name,
                })
                st.success(f"Added invoice {invoice_no} for {customer_name}.")
        if clear:
            st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)
    if st.session_state.customers:
        st.markdown('<div class="card"><h3>Manually Added Customers</h3>', unsafe_allow_html=True)
        st.dataframe(pd.DataFrame(st.session_state.customers), use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

# TAB 2: Configuration
with tab_config:
    col_smtp, col_llm = st.columns(2)
    with col_smtp:
        st.markdown('<div class="card"><h3>📧 Sender Email Configuration</h3>', unsafe_allow_html=True)
        sender_email = st.text_input("Sender Email", value=os.environ.get("SMTP_USER", ""))
        smtp_server = st.text_input("SMTP Server", value=os.environ.get("SMTP_HOST", "smtp.gmail.com"))
        smtp_port = st.number_input("SMTP Port", value=int(os.environ.get("SMTP_PORT", 587)), step=1)
        app_password = st.text_input("App Password", type="password", value=os.environ.get("SMTP_PASSWORD", ""))
        dry_run = st.toggle("Dry Run Mode", value=st.session_state.dry_run)
        st.session_state.dry_run = dry_run
        st.session_state.smtp_config = {"sender": sender_email, "server": smtp_server, "port": int(smtp_port), "password": app_password}
        st.caption("🔒 Credentials stay in session memory only.")
        st.markdown('</div>', unsafe_allow_html=True)
    with col_llm:
        st.markdown('<div class="card"><h3>🧠 Email Engine Configuration</h3>', unsafe_allow_html=True)
        provider = st.selectbox("Provider", ["Ollama","Groq","Gemini"], index=["Ollama","Groq","Gemini"].index(st.session_state.llm_provider))
        model_options = {"Ollama": ["phi3","llama3","mistral","gemma"], "Groq": ["llama-3.3-70b-versatile","llama3-70b-8192","mixtral-8x7b","gemma-7b-it"], "Gemini": ["gemini-1.5-pro","gemini-1.5-flash"]}
        model = st.selectbox("Model", model_options[provider])
        if provider in ("Groq","Gemini"):
            api_key = st.text_input(f"{provider} API Key", type="password", value=os.environ.get("GROQ_API_KEY","") if provider == "Groq" else "")
            st.session_state.llm_api_key = api_key
        st.session_state.llm_provider = provider
        st.session_state.llm_model = model
        st.info(f"**Active model:** `{model}` | **Provider:** {provider}")
        st.markdown('</div>', unsafe_allow_html=True)

# TAB 3: Upload
with tab_upload:
    st.markdown('<div class="card"><h3>📤 Upload Invoices (CSV / Excel)</h3>', unsafe_allow_html=True)
    up = st.file_uploader("Choose a file", type=["csv","xlsx","xls"])
    if up:
        try:
            df = pd.read_csv(up) if up.name.endswith(".csv") else pd.read_excel(up)
            # Rename columns to match frontend format
            col_map = {"invoice_no":"Invoice Number","client_name":"Customer Name","client_salutation":"Customer Salutation",
                       "amount":"Amount Due","currency":"Currency","due_date":"Due Date","contact_email":"Customer Email",
                       "follow_up_count":"Follow-Up Count","days_overdue":"Days Overdue","payment_link":"Payment Link","finance_manager":"Finance Manager Name"}
            df.rename(columns=col_map, inplace=True)
            st.session_state.uploaded_invoices = df
            st.success(f"Loaded {len(df)} rows from {up.name}")
        except Exception as e:
            st.error(f"Could not read file: {e}")
    elif os.path.exists("data/pending_credits.csv"):
        df = pd.read_csv("data/pending_credits.csv")
        col_map = {"invoice_no":"Invoice Number","client_name":"Customer Name","client_salutation":"Customer Salutation",
                   "amount":"Amount Due","currency":"Currency","due_date":"Due Date","contact_email":"Customer Email",
                   "follow_up_count":"Follow-Up Count","days_overdue":"Days Overdue","payment_link":"Payment Link","finance_manager":"Finance Manager Name"}
        df.rename(columns=col_map, inplace=True)
        st.session_state.uploaded_invoices = df
        st.info("📂 Loaded existing data from `data/pending_credits.csv`")
    if not st.session_state.uploaded_invoices.empty:
        st.dataframe(st.session_state.uploaded_invoices, use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

# TAB 4: Overdue Detection
with tab_overdue:
    st.markdown('<div class="card"><h3>⏰ Overdue Customers</h3>', unsafe_allow_html=True)
    df_all = pd.DataFrame(st.session_state.customers)
    if not st.session_state.uploaded_invoices.empty:
        df_all = pd.concat([df_all, st.session_state.uploaded_invoices], ignore_index=True)
    overdue = compute_overdue(df_all)
    if overdue.empty:
        st.info("No overdue invoices detected. 🎉")
    else:
        overdue["Tone"] = overdue["Days Overdue"].astype(int).apply(tone_for_stage)
        if "Follow-Up Count" in overdue.columns:
            overdue["Stage"] = overdue["Follow-Up Count"].astype(int).apply(stage_for_followup)
        view_cols = [c for c in ["Customer Name","Invoice Number","Days Overdue","Stage","Tone"] if c in overdue.columns]
        st.dataframe(overdue[view_cols], use_container_width=True)
    st.markdown('</div>', unsafe_allow_html=True)

# TAB 5: Email Generation
with tab_email:
    st.markdown('<div class="card"><h3>✉️ Generate Reminder Email</h3>', unsafe_allow_html=True)
    df_all = pd.DataFrame(st.session_state.customers)
    if not st.session_state.uploaded_invoices.empty:
        df_all = pd.concat([df_all, st.session_state.uploaded_invoices], ignore_index=True)
    if df_all.empty:
        st.info("Add or upload at least one invoice to generate emails.")
    else:
        labels = [f"{r.get('Invoice Number','?')} — {r.get('Customer Name','?')}" for _, r in df_all.iterrows()]
        idx = st.selectbox("Select an invoice", range(len(labels)), format_func=lambda i: labels[i])
        cust = df_all.iloc[idx].to_dict()
        tone = tone_for_stage(int(cust.get("Days Overdue", 0) or 0))
        st.markdown(f'Tone: <span class="badge {tone.lower()}">{tone}</span>', unsafe_allow_html=True)

        bcol1, bcol2, bcol3, bcol4 = st.columns(4)
        if bcol1.button("✨ Generate Email", type="primary", use_container_width=True):
            with st.spinner("Generating email..."):
                try:
                    subj, body, stage = generate_email_via_backend(cust)
                    st.session_state.generated_subject = subj
                    st.session_state.generated_email = body
                    st.success(f"Email generated via {st.session_state.llm_provider} — Stage: {stage.value}")
                except Exception as e:
                    st.error(f"Generation failed: {e}")


        if bcol2.button("🔁 Regenerate", use_container_width=True):
            with st.spinner("Regenerating..."):
                try:
                    subj, body, stage = generate_email_via_backend(cust)
                    st.session_state.generated_subject = subj
                    st.session_state.generated_email = body
                    st.success("Regenerated successfully.")
                except Exception as e:
                    st.error(f"Regeneration failed: {e}")

        send_clicked = bcol3.button("📨 Send Email", use_container_width=True)
        save_clicked = bcol4.button("💾 Save Log", use_container_width=True)

        st.session_state.generated_subject = st.text_input("Subject", value=st.session_state.generated_subject)
        st.session_state.generated_email = st.text_area("Email Body", value=st.session_state.generated_email, height=320)

        with st.expander("👁️ Real-time Email Preview", expanded=False):
            st.markdown(f"**To:** {cust.get('Customer Email','')}")
            st.markdown(f"**Subject:** {st.session_state.generated_subject}")
            st.markdown("---")
            st.markdown(st.session_state.generated_email.replace("\n", "  \n"))

        # SEND — calls real SMTP backend
        if send_clicked:
            if not st.session_state.generated_email.strip():
                st.warning("Generate an email first.")
            elif st.session_state.dry_run:
                st.session_state.audit_logs.append({
                    "Timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "Customer Name": cust.get("Customer Name",""),
                    "Invoice Number": cust.get("Invoice Number",""),
                    "Email Status": "Dry-Run (not sent)", "Tone Used": tone,
                })
                st.info("🟡 Dry Run — email NOT sent. Toggle off in Configuration to send live.")
            else:
                try:
                    send_email_smtp(
                        to_address=cust.get("Customer Email",""),
                        subject=st.session_state.generated_subject,
                        body=st.session_state.generated_email,
                    )
                    st.session_state.audit_logs.append({
                        "Timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "Customer Name": cust.get("Customer Name",""),
                        "Invoice Number": cust.get("Invoice Number",""),
                        "Email Status": "Sent ✅", "Tone Used": tone,
                    })
                    st.success(f"✅ Email sent to {cust.get('Customer Email','')}!")
                except Exception as e:
                    st.error(f"Send failed: {e}")

        if save_clicked and st.session_state.generated_email.strip():
            st.session_state.audit_logs.append({
                "Timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "Customer Name": cust.get("Customer Name",""),
                "Invoice Number": cust.get("Invoice Number",""),
                "Email Status": "Saved (draft)", "Tone Used": tone,
            })
            st.toast("Draft saved to audit log.")

        if st.session_state.generated_email.strip() and REPORTLAB_OK:
            pdf_bytes = email_to_pdf_bytes(st.session_state.generated_subject, st.session_state.generated_email)
            st.download_button("⬇️ Download Email as PDF", pdf_bytes, file_name=f"email_{cust.get('Invoice Number','draft')}.pdf", mime="application/pdf")
    st.markdown('</div>', unsafe_allow_html=True)

# TAB 6: Audit Logs
with tab_logs:
    st.markdown('<div class="card"><h3>📜 Audit Logs</h3>', unsafe_allow_html=True)
    all_logs = st.session_state.audit_logs[:]
    if existing_audit:
        all_logs = existing_audit + all_logs
    if not all_logs:
        st.info("No activity yet. Send or save an email to populate logs.")
    else:
        st.dataframe(pd.DataFrame(all_logs), use_container_width=True)
        st.download_button("⬇️ Export Logs as CSV", data=logs_to_csv_bytes(all_logs), file_name="audit_logs.csv", mime="text/csv")
    st.markdown('</div>', unsafe_allow_html=True)

# Footer
st.markdown("<p style='text-align:center;color:#94A3B8;margin-top:30px;font-size:.85rem;'>Finance Credit Follow-Up Agent v2.0</p>", unsafe_allow_html=True)
