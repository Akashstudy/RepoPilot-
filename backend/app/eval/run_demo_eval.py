"""Record answers, citation coverage, and latency from the public chat contract."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


def run_case(url, dataset, case, mode):
    payload = {
        "question": case["question"], "repo_url": dataset["repository"], "mode": mode,
    }
    request = Request(url, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "Accept": "text/event-stream",
    })
    start = perf_counter()
    first_token = None
    with urlopen(request, timeout=120) as response:
        for line in response:
            if not line.startswith(b"data: "):
                continue
            event = json.loads(line[6:])
            if event["type"] == "token" and first_token is None:
                first_token = round(perf_counter() - start, 3)
            if event["type"] == "error":
                raise ValueError(event["message"])
            if event["type"] == "done":
                break
        else:
            raise ValueError("Stream ended before the final answer")

    cited = set()
    prefix = urlsplit(dataset["repository"]).path + "/blob/" + dataset["commit"] + "/"
    for citation in event["citations"]:
        link = urlsplit(citation["url"])
        if link.hostname == "github.com" and link.path.startswith(prefix):
            cited.add(unquote(link.path[len(prefix):]))
    expected = set(case["sources"])
    return {
        "case": case["id"],
        "mode": mode,
        "expected": case["expected"],
        "answer": event["answer"],
        "citations": event["citations"],
        "pinned_source_hit": bool(cited & expected) if expected else None,
        "app_verified": event.get("verified"),
        "cached": event.get("cached", False),
        "first_token_seconds": first_token,
        "total_seconds": round(perf_counter() - start, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="RepoPilot frontend base URL, without /backend")
    parser.add_argument("--mode", choices=("fast", "balanced"), default="balanced")
    parser.add_argument("--limit", type=int, default=3, choices=range(1, 11), metavar="1-10")
    args = parser.parse_args()
    dataset = json.loads(Path(__file__).with_name("demo_cases.json").read_text(encoding="utf-8"))
    failed = False
    for case in dataset["cases"][: args.limit]:
        try:
            result = run_case(args.url.rstrip("/") + "/backend/ask/stream", dataset, case, args.mode)
        except HTTPError as error:
            result = {"case": case["id"], "error": f"HTTP {error.code}"}
            failed = True
        except (URLError, OSError, ValueError) as error:
            result = {"case": case["id"], "error": str(error)}
            failed = True
        print(json.dumps(result, ensure_ascii=False), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
