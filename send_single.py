"""
Send a single invoice email — targets only INV-2024-008 in LIVE mode.
Run: python send_single.py
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from src.agent import FinanceEmailAgent

if __name__ == "__main__":
    agent = FinanceEmailAgent(
        data_path="data/pending_credits.csv",
        audit_log_path="logs/audit_trail.json",
        output_path="output/emails_generated.json",
        dry_run=False,           # LIVE — real email will be sent
        invoice_filter="INV-2024-008",  # Only process Lokesh Reddy's invoice
    )
    results = agent.run()
    print("\n" + "="*60)
    print("SEND COMPLETE")
    print("="*60)
    if results["emails_generated"]:
        e = results["emails_generated"][0]
        print(f"Invoice  : {e['invoice_no']}")
        print(f"Subject  : {e['subject']}")
        print(f"Status   : {e['send_status']}")
        print(f"Sent to  : {e['recipient_masked']}")
    if results["errors"]:
        print(f"\nERROR: {results['errors'][0]['error']}")
