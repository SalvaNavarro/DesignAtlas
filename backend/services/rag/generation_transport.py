"""One Azure request in a killable process: no retries and a wall-clock deadline."""
import json
from pathlib import Path
import subprocess
import sys


def complete(profile, payload, api_key, timeout):
    result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())],
                            input=json.dumps({"profile": profile, "payload": payload, "key": api_key, "operation": "complete"}),
                            text=True, encoding="utf-8", capture_output=True, timeout=timeout,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("Model request unavailable")
    return json.loads(result.stdout)



def reserve_allowance(profile, input_tokens, output_tokens, *, timeout):
    from flask import current_app
    from backend.services.rag.generation_budget import BudgetLedger, BudgetUnavailable, profile_key
    from urllib.parse import urlparse
    if current_app.config.get("RAG_BUDGET_AUTHORITY") is True:
        path = current_app.config.get("RAG_BUDGET_LEDGER_PATH")
        if not path:
            raise BudgetUnavailable("Missing ledger")
        return BudgetLedger(path, timeout=timeout).reserve(profile, input_tokens, output_tokens)
    url = current_app.config.get("RAG_BUDGET_URL", "")
    parsed = urlparse(url)
    key = current_app.config.get("RAG_BUDGET_API_KEY", "")
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or len(key) < 32:
        raise BudgetUnavailable("A shared HTTPS budget authority is required")
    body = {"profile_key": profile_key(profile), "input_tokens": input_tokens, "output_tokens": output_tokens}
    try:
        result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve())],
                                input=json.dumps({"operation": "reserve", "url": url, "key": key, "body": body}),
                                text=True, encoding="utf-8", capture_output=True, timeout=timeout,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        data = json.loads(result.stdout)
        if result.returncode or data["profile_key"] != body["profile_key"] or not data["reservation_id"]:
            raise ValueError()
        return data
    except Exception:
        raise BudgetUnavailable("Shared budget accounting is unavailable") from None

def _worker():
    import requests
    try:
        args = json.load(sys.stdin)
        if args["operation"] == "reserve":
            with requests.post(args["url"], headers={"Authorization": "Bearer " + args["key"]},
                               json=args["body"], timeout=(1, 1), allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    return 1
                raw = response.raw.read(4097, decode_content=True)
                if len(raw) > 4096:
                    return 1
                print(json.dumps(json.loads(raw)))
            return 0
        profile = args["profile"]
        url = profile["endpoint"] + "/openai/deployments/" + profile["deployment"] + "/chat/completions?api-version=2024-10-21"
        # No redirects (which could disclose evidence), retries, streaming to UI, or SDK logging.
        with requests.post(url, headers={"api-key": args["key"]}, json=args["payload"],
                           timeout=(3, 8), allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                return 1
            raw = response.raw.read(65537, decode_content=True)
            if len(raw) > 65536:
                return 1
            data = json.loads(raw)
            print(json.dumps({"choices": data["choices"], "usage": data.get("usage", {})}))
        return 0
    except Exception:
        return 1


if __name__ == "__main__":
    raise SystemExit(_worker())
