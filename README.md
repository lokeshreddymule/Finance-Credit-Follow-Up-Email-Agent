Finance Credit Follow-Up Email Agent

AI Enablement Internship – Task 2

Project Overview

Finance teams often spend a lot of time manually following up on overdue invoices. This process can become inconsistent, slow, and error-prone. This AI agent automates the process of generating professional payment reminder emails based on how overdue an invoice is.

The system:

* Reads pending credit records from CSV or Excel files
* Calculates overdue stages automatically
* Uses Claude Sonnet 4 to generate personalised follow-up emails
* Maintains a secure audit log with masked personal data
* Flags highly overdue invoices for human review
* Runs in dry-run mode by default for safety

Agent Workflow

1. Data Ingestion and Validation

* Loads pending invoice data from CSV or Excel
* Validates email formats and data types
* Sanitises text inputs to prevent prompt injection attacks

2. Tone Escalation Engine
   Based on overdue days:

* 1–7 days → Warm and Friendly
* 8–14 days → Polite but Firm
* 15–21 days → Formal and Serious
* 22–30 days → Stern and Urgent
* More than 30 days → Escalated to finance/legal team (no email sent)

3. Prompt Builder

* Inserts validated invoice details into prompts
* Applies strict formatting and tone rules
* Enforces JSON output structure

4. Claude API Email Generation

* Uses claude-sonnet-4 through Anthropic SDK
* Generates professional follow-up emails
* Validates output structure to reduce hallucinations

5. Output and Delivery

* Dry-run mode logs generated emails without sending
* Live mode can send emails through SMTP or SendGrid

6. Audit Logging

* Stores timestamps, invoice numbers, stages, and status
* Masks names and email addresses
* Stores only SHA-256 hashes of email bodies for integrity

Key Features

* CSV/Excel data ingestion
* Automatic tone escalation
* Claude-powered email generation
* Personalised invoice reminders
* Automatic escalation after 30+ overdue days
* Dry-run safety mode
* PII-masked audit logging
* Prompt injection protection
* Structured JSON validation
* Environment-variable API security
* 20 unit tests with full pass status

Setup and Installation

Prerequisites

* Python 3.10 or higher
* Groq API key

Installation Steps

1. Clone repository
   git clone [https://github.com/lokeshreddymule/finance-email-agent](https://github.com/lokeshreddymule/finance-email-agent)

2. Move into project directory
   cd finance-email-agent

3. Install dependencies
   pip install -r requirements.txt

4. Configure environment variables
   cp .env.example .env

5. Add your API key inside .env
   Groq API: Your API

6. Run tests
   python -m pytest tests/ -v

7. Run the agent
   python run_agent.py

Running the Agent

Default Mode

* Dry-run mode is enabled automatically
* Emails are generated but not sent

Commands
python run_agent.py

Check outputs
cat output/emails_generated.json
cat logs/audit_trail.json

To enable live sending:

* Set DRY_RUN=false in .env
* Configure SMTP credentials

Technical Decisions

* Reliable structured JSON output
* Large 200k token context window
* Cost-effective compared to Opus
* Better safety behaviour for finance communication
* Reduced hallucination risk

Why Custom Python Instead of LangChain or CrewAI

* Workflow is linear and deterministic
* Simpler debugging and auditing
* Lower token and framework overhead
* Easier testing and maintenance

Architecture Style
Plan-and-Execute Pipeline

* Load records
* Classify overdue stage
* Generate emails
* Log outputs

Prompt Engineering Strategy

Important Prompt Design Rules

1. Professional finance communication role
2. Strict numbered instructions
3. JSON-only response format
4. Explicit tone injection
5. All invoice details passed directly from validated data

Security Risk Mitigations

1. Prompt Injection Protection
   Risk:
   Malicious CSV values could manipulate prompts.

Mitigation:

* Regex-based sanitisation
* Dangerous keywords replaced with [REDACTED]
* Character length limits
* JSON schema enforcement

2. Data Privacy Protection
   Risk:
   Sensitive customer data exposure.

Mitigation:

* Masked names and emails
* Logs exclude full email bodies
* SHA-256 body hashing
* Sensitive outputs stored separately
* Logs excluded from Git tracking

3. API Key Security
   Risk:
   Leaked credentials.

Mitigation:

* Environment variables only
* .env excluded from Git
* Missing-key fail-safe validation

4. Hallucination Prevention
   Risk:
   Incorrect invoice data generation.

Mitigation:

* Invoice details injected from validated CSV
* Explicit anti-hallucination prompt rules
* JSON schema validation
* Dry-run human review process

5. Unauthorised Access
   Risk:
   External misuse of the system.

Mitigation:

* CLI-based architecture
* No public API exposure
* Optional API authentication if deployed online

6. Email Spoofing Prevention
   Risk:
   Fake sender domains.

Mitigation:

* Dry-run default mode
* SPF, DKIM, and DMARC documentation
* Verified sender domains required

Sample Email Outputs

Stage 1 – Warm and Friendly

Subject:
Quick Reminder – Invoice #INV-2024-006 | ₹55,000 Due

Body:
Dear Ms. Shah,

I hope you're doing well. This is a friendly reminder that Invoice #INV-2024-006 for ₹55,000 was due on 25 Apr 2025 and is now 4 days overdue.

If payment has already been processed, please ignore this message.

Payment Link:
[https://pay.example.com/INV-2024-006](https://pay.example.com/INV-2024-006)

Warm regards,
Priya Sharma
Finance Manager

Stage 4 – Stern and Urgent

Subject:
FINAL NOTICE – Invoice #INV-2024-002 – Immediate Action Required

Body:
Dear Ms. Mehta,

This is our final reminder regarding Invoice #INV-2024-002 for ₹1,28,500, due on 15 Apr 2025. The invoice is now 24 days overdue.

Failure to complete payment within 24 hours may result in escalation to our legal team.

Payment Link:
[https://pay.example.com/INV-2024-002](https://pay.example.com/INV-2024-002)

Lokesh Reddy
Finance Manager

Escalation Example

ACTION:
FLAGGED FOR LEGAL/FINANCE REVIEW

No automatic email sent.

Project Structure

finance-email-agent/

src/

* agent.py → Main agent logic

data/

* pending_credits.csv → Sample invoice data

tests/

* test_agent.py → Unit tests

output/

* emails_generated.json → Generated email samples

logs/

* audit_trail.json → Masked audit logs

run_agent.py
requirements.txt
.env.example
.gitignore
README.md

Conclusion

This Finance Credit Follow-Up Email Agent automates overdue payment reminders using Claude Sonnet 4 while maintaining strong security, privacy, and auditability standards. The system balances automation with safety through escalation rules, dry-run protection, structured validation, and prompt sanitisation.
