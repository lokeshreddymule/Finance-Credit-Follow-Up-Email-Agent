"""
Finance Credit Follow-Up Email Agent
Core Agent Module

Handles data ingestion, tone escalation, email generation, and audit logging.
"""

import os
import json
import csv
import re
import hashlib
import logging
from datetime import datetime, date
from typing import Optional
from dataclasses import dataclass, asdict
from enum import Enum

try:
    from pydantic import BaseModel, field_validator, ValidationError
    PYDANTIC_AVAILABLE = True
except ImportError:
    PYDANTIC_AVAILABLE = False

# ─── Logging Setup ────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger("FinanceEmailAgent")


# ─── Enums & Constants ────────────────────────────────────────────────────────
class FollowUpStage(str, Enum):
    STAGE_1 = "1st Follow-Up"
    STAGE_2 = "2nd Follow-Up"
    STAGE_3 = "3rd Follow-Up"
    STAGE_4 = "4th Follow-Up"
    ESCALATION = "Escalation Flag"


STAGE_CONFIG = {
    FollowUpStage.STAGE_1:  {"days": (1, 7),   "tone": "Warm & Friendly",   "follow_up_no": 0},
    FollowUpStage.STAGE_2:  {"days": (8, 14),  "tone": "Polite but Firm",   "follow_up_no": 1},
    FollowUpStage.STAGE_3:  {"days": (15, 21), "tone": "Formal & Serious",  "follow_up_no": 2},
    FollowUpStage.STAGE_4:  {"days": (22, 30), "tone": "Stern & Urgent",    "follow_up_no": 3},
    FollowUpStage.ESCALATION: {"days": (31, 9999), "tone": "Legal Escalation", "follow_up_no": 4},
}


# ─── Data Models ─────────────────────────────────────────────────────────────
@dataclass
class CreditRecord:
    invoice_no: str
    client_name: str
    client_salutation: str
    amount: float
    currency: str
    due_date: str
    contact_email: str
    follow_up_count: int
    days_overdue: int
    payment_link: str
    finance_manager: str

    def masked_email(self) -> str:
        """Mask email for logging."""
        parts = self.contact_email.split("@")
        if len(parts) == 2:
            local = parts[0]
            masked_local = local[:2] + "*" * (len(local) - 2) if len(local) > 2 else "**"
            return f"{masked_local}@{parts[1]}"
        return "***@***.***"

    def masked_name(self) -> str:
        """Mask client name for log privacy."""
        words = self.client_name.split()
        return words[0] + " " + ("*" * len(words[-1])) if len(words) > 1 else words[0][:3] + "***"


@dataclass
class GeneratedEmail:
    invoice_no: str
    client_name_masked: str
    stage: str
    tone: str
    subject: str
    body: str
    days_overdue: int
    amount: float
    currency: str
    timestamp: str
    send_status: str  # "dry_run" | "sent" | "failed"
    is_escalation: bool


# ─── Input Sanitisation ───────────────────────────────────────────────────────────────
PROMPT_INJECTION_PATTERNS = [
    r"ignore\s+previous\s+instructions",
    r"system\s*prompt",
    r"you\s+are\s+now",
    r"forget\s+everything",
    r"act\s+as\s+(?:a\s+)?(?:different|new)",
    r"jailbreak",
    r"<\s*script",
    r"```",
    r"\beval\b",
    r"prompt\s+injection",
]

def sanitise_input(value: str) -> str:
    """
    Strips potentially harmful patterns from user-supplied fields
    before they are used in prompt construction.
    """
    if not isinstance(value, str):
        return str(value)
    cleaned = value.strip()
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, cleaned, re.IGNORECASE):
            logger.warning(f"Suspicious pattern detected and stripped: '{pattern}'")
            cleaned = re.sub(pattern, "[REDACTED]", cleaned, flags=re.IGNORECASE)
    # Strip HTML/script tags
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    return cleaned[:500]  # Hard truncate to prevent oversized injections


def sanitise_record(record: CreditRecord) -> CreditRecord:
    """Sanitise all string fields of a credit record."""
    record.client_name = sanitise_input(record.client_name)
    record.client_salutation = sanitise_input(record.client_salutation)
    record.invoice_no = sanitise_input(record.invoice_no)
    record.payment_link = sanitise_input(record.payment_link)
    return record


# ─── Data Ingestion ───────────────────────────────────────────────────────────
def load_credit_records(filepath: str) -> list[CreditRecord]:
    """
    Load and validate pending credit records from CSV.
    Performs type coercion and basic validation.
    """
    records = []
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Data file not found: {filepath}")

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, 1):
            try:
                record = CreditRecord(
                    invoice_no=row["invoice_no"].strip(),
                    client_name=row["client_name"].strip(),
                    client_salutation=row["client_salutation"].strip(),
                    amount=float(row["amount"]),
                    currency=row["currency"].strip(),
                    due_date=row["due_date"].strip(),
                    contact_email=row["contact_email"].strip().lower(),
                    follow_up_count=int(row["follow_up_count"]),
                    days_overdue=int(row["days_overdue"]),
                    payment_link=row["payment_link"].strip(),
                    finance_manager=row["finance_manager"].strip(),
                )
                # Validate email format
                if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", record.contact_email):
                    logger.warning(f"Row {i}: Invalid email skipped for invoice {record.invoice_no}")
                    continue
                records.append(sanitise_record(record))
            except (KeyError, ValueError) as e:
                logger.error(f"Row {i}: Skipped due to parse error — {e}")

    logger.info(f"Loaded {len(records)} valid credit records from {filepath}")
    return records


# ─── Tone Escalation Engine ───────────────────────────────────────────────────
def determine_stage(record: CreditRecord) -> FollowUpStage:
    """
    Determine the correct follow-up stage based on days overdue.
    Escalation cap: Stage 4 is the last auto-email; 30+ days → flag for legal.
    """
    days = record.days_overdue
    if days > 30:
        return FollowUpStage.ESCALATION
    elif days >= 22:
        return FollowUpStage.STAGE_4
    elif days >= 15:
        return FollowUpStage.STAGE_3
    elif days >= 8:
        return FollowUpStage.STAGE_2
    else:
        return FollowUpStage.STAGE_1


def build_llm_prompt(record: CreditRecord, stage: FollowUpStage) -> tuple[str, str]:
    """
    Build system + user prompts for the LLM.
    Structured to prevent injection and enforce JSON output.
    """
    config = STAGE_CONFIG[stage]
    tone = config["tone"]

    system_prompt = f"""You are a professional finance communications AI for a company's credit control team.
Your task is to generate a follow-up payment reminder email.

STRICT RULES:
1. You MUST use ONLY the data fields provided. Do NOT invent, assume, or hallucinate any information.
2. Respond ONLY with a valid JSON object — no markdown, no preamble, no explanation.
3. The tone MUST be: {tone}
4. All fields (client_name, invoice_no, amount, due_date, days_overdue, payment_link) must appear in the email body.
5. Keep the email professional and under 200 words.
6. Never make legal threats unless Stage is "Stern & Urgent" or beyond.

Output JSON schema (strict):
{{
  "subject": "<email subject line>",
  "body": "<full email body as plain text, with proper greeting and sign-off>"
}}"""

    user_prompt = f"""Generate a {tone} payment reminder email using EXACTLY these details:

Client Salutation: {record.client_salutation}
Invoice Number: {record.invoice_no}
Amount Due: {record.currency}{record.amount:,.0f}
Due Date: {record.due_date}
Days Overdue: {record.days_overdue}
Follow-Up Stage: {stage.value}
Payment Link: {record.payment_link}
Finance Manager: {record.finance_manager}

Follow-Up Stage Context:
- Stage 1 (1-7 days): Warm, assume oversight, gentle reminder
- Stage 2 (8-14 days): Polite but firm, request payment confirmation date
- Stage 3 (15-21 days): Formal and serious, mention impact on credit terms, respond within 48 hours
- Stage 4 (22-30 days): Stern and urgent, final reminder, escalation warning within 24 hours

Current stage is: {stage.value}

Return ONLY the JSON object."""

    return system_prompt, user_prompt


# ─── LLM Email Generation ─────────────────────────────────────────────────────
def call_claude_api(system_prompt: str, user_prompt: str) -> dict:
    """
    Call Groq API for email generation.
    API key loaded from environment variable.
    """
    from groq import Groq

    # Load API key from environment
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "GROQ_API_KEY not set. "
            "Set it in your .env file."
        )

    client = Groq(api_key=api_key)

    completion = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        temperature=0.3,
        max_tokens=600,
        response_format={"type": "json_object"},  # Force JSON output
    )

    raw_text = completion.choices[0].message.content.strip()

    # Strip any accidental markdown fences from response
    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
    raw_text = re.sub(r"\s*```$", "", raw_text)

    try:
        parsed = json.loads(raw_text)
        if "subject" not in parsed or "body" not in parsed:
            raise ValueError("Missing required keys in LLM response")
        logger.info("[LLM] Email generated via Groq / llama-3.3-70b-versatile")
        return parsed
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f"LLM output validation failed: {e}\nRaw output: {raw_text[:200]}")
        raise RuntimeError(f"Email generation failed: invalid response format — {e}")


# ─── Audit Trail ──────────────────────────────────────────────────────────────
class AuditLogger:
    """
    Logs every generated email to a JSON audit trail.
    Email addresses and names are masked in the log.
    """

    def __init__(self, log_path: str):
        self.log_path = log_path
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        self._entries = []
        # Load existing log if present
        if os.path.exists(log_path):
            try:
                with open(log_path) as f:
                    self._entries = json.load(f)
            except Exception:
                self._entries = []

    def log(self, email: GeneratedEmail, record: CreditRecord):
        entry = {
            "timestamp": email.timestamp,
            "invoice_no": email.invoice_no,
            "client_masked": record.masked_name(),
            "email_masked": record.masked_email(),
            "stage": email.stage,
            "tone": email.tone,
            "days_overdue": email.days_overdue,
            "amount": f"{email.currency}{email.amount:,.0f}",
            "subject": email.subject,
            "send_status": email.send_status,
            "is_escalation": email.is_escalation,
            # Store a hash of the body for integrity verification — not the body itself
            "body_hash": hashlib.sha256(email.body.encode()).hexdigest()[:16],
        }
        self._entries.append(entry)
        with open(self.log_path, "w") as f:
            json.dump(self._entries, f, indent=2)

    def get_entries(self) -> list:
        return self._entries


# ─── Real SMTP Email Sender ──────────────────────────────────────────────────
def send_email_smtp(to_address: str, subject: str, body: str) -> bool:
    """
    Send an email via SMTP (TLS on port 587).
    Credentials loaded from environment variables.
    """
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart

    smtp_host     = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    smtp_port     = int(os.environ.get("SMTP_PORT", 587))
    smtp_user     = os.environ.get("SMTP_USER", "")
    smtp_password = os.environ.get("SMTP_PASSWORD", "")
    email_from    = os.environ.get("EMAIL_FROM", smtp_user)
    from_name     = os.environ.get("EMAIL_FROM_NAME", "Finance Team")

    if not smtp_user or not smtp_password:
        raise EnvironmentError(
            "SMTP_USER and SMTP_PASSWORD must be set in .env to send live emails."
        )

    msg = MIMEMultipart()
    msg["From"]    = f"{from_name} <{email_from}>"
    msg["To"]      = to_address
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.ehlo()
        server.starttls()
        server.login(smtp_user, smtp_password)
        server.sendmail(email_from, to_address, msg.as_string())

    logger.info(f"[SMTP] Email sent → {to_address} | Subject: {subject}")
    return True


# ─── Agent Orchestrator ───────────────────────────────────────────────────────
class FinanceEmailAgent:
    """
    Main orchestrator agent.
    Implements: data ingestion → stage detection → email generation → audit → send.
    """

    def __init__(
        self,
        data_path: str,
        audit_log_path: str = "logs/audit_trail.json",
        output_path: str = "output/emails_generated.json",
        dry_run: bool = True,
        invoice_filter: Optional[str] = None,
    ):
        self.data_path = data_path
        self.dry_run = dry_run
        self.invoice_filter = invoice_filter  # If set, only process this invoice
        self.audit = AuditLogger(audit_log_path)
        self.output_path = output_path
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

        mode = "DRY-RUN (no emails sent)" if dry_run else "LIVE MODE"
        filter_msg = f" | Filter: {invoice_filter}" if invoice_filter else ""
        logger.info(f"FinanceEmailAgent initialised | Mode: {mode}{filter_msg}")

    def run(self) -> dict:
        """
        Execute the full agent pipeline.
        Returns a summary report dict.
        """
        records = load_credit_records(self.data_path)
        results = {
            "run_timestamp": datetime.now().isoformat(),
            "dry_run": self.dry_run,
            "total_records": len(records),
            "emails_generated": [],
            "escalations": [],
            "errors": [],
            "summary": {}
        }

        stage_counts = {s.value: 0 for s in FollowUpStage}

        # Apply invoice filter if set
        if self.invoice_filter:
            records = [r for r in records if r.invoice_no == self.invoice_filter]
            if not records:
                logger.warning(f"No record found for invoice filter: {self.invoice_filter}")

        for record in records:
            stage = determine_stage(record)
            stage_counts[stage.value] += 1

            logger.info(
                f"Processing {record.invoice_no} | "
                f"Client: {record.masked_name()} | "
                f"Days overdue: {record.days_overdue} | "
                f"Stage: {stage.value}"
            )

            # ── Escalation Cap: Flag for manual review, no email sent ──
            if stage == FollowUpStage.ESCALATION:
                escalation_entry = {
                    "invoice_no": record.invoice_no,
                    "client": record.masked_name(),
                    "days_overdue": record.days_overdue,
                    "amount": f"{record.currency}{record.amount:,.0f}",
                    "finance_manager": record.finance_manager,
                    "action": "FLAGGED FOR LEGAL/FINANCE REVIEW — No auto-email sent",
                    "timestamp": datetime.now().isoformat(),
                }
                results["escalations"].append(escalation_entry)
                logger.warning(
                    f"[ESCALATION] {record.invoice_no} flagged for manual review "
                    f"({record.days_overdue} days overdue) → Assigned to {record.finance_manager}"
                )
                continue

            # ── Generate Email via LLM ──
            try:
                system_prompt, user_prompt = build_llm_prompt(record, stage)
                llm_output = call_claude_api(system_prompt, user_prompt)

                email = GeneratedEmail(
                    invoice_no=record.invoice_no,
                    client_name_masked=record.masked_name(),
                    stage=stage.value,
                    tone=STAGE_CONFIG[stage]["tone"],
                    subject=llm_output["subject"],
                    body=llm_output["body"],
                    days_overdue=record.days_overdue,
                    amount=record.amount,
                    currency=record.currency,
                    timestamp=datetime.now().isoformat(),
                    send_status="dry_run" if self.dry_run else "sent",
                    is_escalation=False,
                )

                # ── Audit Log (PII-masked) ──
                self.audit.log(email, record)

                # ── Mock Send / Real Send ──
                if self.dry_run:
                    logger.info(f"[DRY-RUN] Would send to {record.masked_email()} | Subject: {email.subject}")
                else:
                    send_email_smtp(
                        to_address=record.contact_email,
                        subject=email.subject,
                        body=email.body,
                    )

                results["emails_generated"].append({
                    "invoice_no": record.invoice_no,
                    "stage": stage.value,
                    "tone": email.tone,
                    "subject": email.subject,
                    "body": email.body,
                    "days_overdue": record.days_overdue,
                    "amount": f"{record.currency}{record.amount:,.0f}",
                    "send_status": email.send_status,
                    "timestamp": email.timestamp,
                    "recipient_masked": record.masked_email(),
                })

            except Exception as e:
                logger.error(f"Failed to process {record.invoice_no}: {e}")
                results["errors"].append({"invoice_no": record.invoice_no, "error": str(e)})

        results["summary"] = {
            "emails_generated": len(results["emails_generated"]),
            "escalations_flagged": len(results["escalations"]),
            "errors": len(results["errors"]),
            "stage_breakdown": stage_counts,
        }

        # Save output
        with open(self.output_path, "w") as f:
            json.dump(results, f, indent=2)

        logger.info(f"Run complete. Output saved to {self.output_path}")
        logger.info(f"Summary: {results['summary']}")
        return results


if __name__ == "__main__":
    agent = FinanceEmailAgent(
        data_path="data/pending_credits.csv",
        audit_log_path="logs/audit_trail.json",
        output_path="output/emails_generated.json",
        dry_run=True,  # Always start in dry-run; set to False for live sends
    )
    agent.run()
