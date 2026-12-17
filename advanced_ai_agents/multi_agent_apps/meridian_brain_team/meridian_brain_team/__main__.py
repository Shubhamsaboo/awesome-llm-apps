import argparse, pathlib
from .client import ChatClient, OfflineClient
from .seats import run_team
from .brain import contradictions

def main():
    ap = argparse.ArgumentParser(prog="meridian-brain-team")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("team"); t.add_argument("task"); t.add_argument("--offline", action="store_true")
    b = sub.add_parser("brain"); b.add_argument("question"); b.add_argument("--notes", default="notes"); b.add_argument("--offline", action="store_true")
    w = sub.add_parser("wiki"); w.add_argument("notes")
    a = ap.parse_args()
    if a.cmd == "team":
        client = OfflineClient() if a.offline else ChatClient()
        for name, out in run_team(a.task, client):
            print(f"\n## {name}\n{out}")
    elif a.cmd == "wiki":
        flags = contradictions(a.notes)
        print(f"{len(flags)} possible contradiction(s)")
        for x, y in flags:
            print(f"- {x['source']}: {x['line']}  VS  {y['source']}: {y['line']}")
    else:
        notes = "\n".join(p.read_text(errors="ignore") for p in pathlib.Path(a.notes).rglob("*.md"))
        client = OfflineClient() if a.offline else ChatClient()
        print(client.complete("Brain: answer only from the notes, cite file names.",
                              f"Notes:\n{notes}\n\nQuestion: {a.question}"))

if __name__ == "__main__":
    main()
