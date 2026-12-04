import json
import sys


payload = json.load(sys.stdin)
if "approved_sentences" not in payload:
    raise SystemExit("Approved sentences are required.")

print(
    json.dumps(
        {
            "sentence_ids": [
                "usage",
                "cycle_time",
                "association",
                "confidence",
            ]
        }
    )
)
