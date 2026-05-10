"""
Finance Email Agent — Streamlit Dashboard (Optional UI)
Run: streamlit run dashboard.py

Shows: queue status, generated emails, escalations, audit trail
"""
import streamlit as st
import json
import os
import pandas as pd
from datetime import datetime

st.set_page_config(
    page_title="Finance Email Agent",
    layout="wide",
)

st.title("Finance Credit Follow-Up Email Agent")
st.caption("Automated payment reminder system | Dashboard")

# ── Load Data ──────────────────────────────────────────────────────────────
OUTPUT_PATH = "output/emails_generated.json"
AUDIT_PATH = "logs/audit_trail.json"

def load_json(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None

results = load_json(OUTPUT_PATH)
audit = load_json(AUDIT_PATH)

if not results:
    st.warning("No agent output found. Run `python run_agent.py` first.")
    st.stop()

# ── Summary Metrics ────────────────────────────────────────────────────────
summary = results.get("summary", {})
col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Records", results.get("total_records", 0))
col2.metric("Emails Generated", summary.get("emails_generated", 0), delta=None)
col3.metric("Escalations Flagged", summary.get("escalations_flagged", 0), delta=None, delta_color="inverse")
col4.metric("Errors", summary.get("errors", 0), delta=None, delta_color="inverse")

mode_badge = "🟡 DRY-RUN MODE (No emails sent)" if results.get("dry_run") else "🟢 LIVE MODE"
st.info(mode_badge)

# ── Stage Breakdown ────────────────────────────────────────────────────────
st.subheader("Stage Breakdown")
stage_data = summary.get("stage_breakdown", {})
stage_df = pd.DataFrame([
    {"Stage": k, "Count": v, "Tone": {
        "1st Follow-Up": "Warm & Friendly",
        "2nd Follow-Up": "Polite but Firm",
        "3rd Follow-Up": "Formal & Serious",
        "4th Follow-Up": "Stern & Urgent",
        "Escalation Flag": "⚠️ Legal Review",
    }.get(k, "")}
    for k, v in stage_data.items() if v > 0
])
st.dataframe(stage_df, use_container_width=True, hide_index=True)

# ── Generated Emails ────────────────────────────────────────────────────────
st.subheader("📧 Generated Emails")
emails = results.get("emails_generated", [])
if emails:
    for email in emails:
        tone_emoji = {
            "Warm & Friendly": "😊",
            "Polite but Firm": "🤝",
            "Formal & Serious": "📋",
            "Stern & Urgent": "⚠️",
        }.get(email.get("tone", ""), "📧")

        with st.expander(f"{tone_emoji} {email['invoice_no']} | {email['stage']} | {email['amount']} | {email['days_overdue']} days overdue"):
            col_a, col_b = st.columns([1, 2])
            with col_a:
                st.markdown(f"**Invoice:** `{email['invoice_no']}`")
                st.markdown(f"**Stage:** {email['stage']}")
                st.markdown(f"**Tone:** {email['tone']}")
                st.markdown(f"**Amount:** {email['amount']}")
                st.markdown(f"**Days Overdue:** {email['days_overdue']}")
                st.markdown(f"**Status:** `{email['send_status']}`")
            with col_b:
                st.markdown(f"**Subject:** {email['subject']}")
                st.text_area("Email Body", email['body'], height=180, key=email['invoice_no'], disabled=True)
else:
    st.info("No emails generated yet.")

# ── Escalations ────────────────────────────────────────────────────────────
escalations = results.get("escalations", [])
if escalations:
    st.subheader("🚨 Escalations — Flagged for Manual Review")
    esc_df = pd.DataFrame(escalations)[["invoice_no", "client", "days_overdue", "amount", "finance_manager", "action"]]
    st.dataframe(esc_df, use_container_width=True, hide_index=True)

# ── Audit Trail ────────────────────────────────────────────────────────────
if audit:
    st.subheader(" Audit Trail (PII Masked)")
    audit_df = pd.DataFrame(audit)
    st.dataframe(audit_df, use_container_width=True, hide_index=True)

st.caption(f"Last run: {results.get('run_timestamp', 'Unknown')} | Agent: Finance Email Agent v1.0")
