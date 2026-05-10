"""
Runner script — generates sample output for submission.
Calls the agent in dry-run mode using the Anthropic API.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()  # Load .env before importing agent (reads GEMINI_API_KEY)

from src.agent import FinanceEmailAgent

if __name__ == "__main__":
    agent = FinanceEmailAgent(
        data_path="data/pending_credits.csv",
        audit_log_path="logs/audit_trail.json",
        output_path="output/emails_generated.json",
        dry_run=True,
    )
    results = agent.run()
    print("\n" + "="*60)
    print("AGENT RUN COMPLETE")
    print("="*60)
    print(f"Emails generated : {results['summary']['emails_generated']}")
    print(f"Escalations      : {results['summary']['escalations_flagged']}")
    print(f"Errors           : {results['summary']['errors']}")
    print(f"\nStage Breakdown:")
    for stage, count in results['summary']['stage_breakdown'].items():
        if count > 0:
            print(f"  {stage}: {count}")
    print(f"\nOutput saved to  : output/emails_generated.json")
    print(f"Audit log saved  : logs/audit_trail.json")
