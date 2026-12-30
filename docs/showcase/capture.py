import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
LEAKY, FIXED = "7e6acaf", "f650135"
JUNIE_LOG = ROOT / ".cache" / "junie" / "task-06.txt"
JUNIE_TEST = "test_site_reads_exclude_a_league_that_failed_its_check"
SHOTS = ROOT / ".cache" / "shots"
SCENE = "team=demo-v1&us=demo-v2&map=haven"
STYLE = """
body { margin: 0; background: #dfe7ec; color: #14243d; font: 16px/1.5 system-ui, sans-serif; }
main { width: 1100px; padding: 28px; } h1 { font-size: 24px; margin: 0 0 4px; } h2 { font-size: 16px; margin: 20px 0 6px; }
p { margin: 0; color: #51637a; } img { display: block; width: 100%; } .pair { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; }
.crop { max-height: 640px; overflow: hidden; }
pre { margin: 0; padding: 16px 18px; background: #14243d; color: #eef3f6; font: 14px/1.5 Consolas, monospace; white-space: pre-wrap; }
"""


def run(*command, cwd=ROOT, fine=(0,)):
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode not in fine or not done.stdout.strip():
        raise SystemExit(f"{' '.join(map(str, command))} failed, so its picture was left alone.\n{done.stderr.strip()[-2000:]}")
    return done.stdout.strip()


def require_made_up(site):
    """Refuses to photograph a server unless every team on it is made up, since real results must never reach the repo."""
    with urlopen(f"{site}/api/options", timeout=30) as reply:
        teams = json.load(reply)["teams"]
    if not teams or not all(team["id"].startswith("demo-") for team in teams):
        raise SystemExit(f"{site} isn't showing made-up matches. Start one with python -m tells demo.")


def summary(text):
    """Keeps pytest's own list of failures and its totals."""
    return "\n".join(line for line in text.splitlines() if re.match(r"FAILED|\d+ (passed|failed)", line))


def tests_at(code, room):
    """Runs Junie's backtest tests against the program as it was at one commit."""
    folder = room / code
    subprocess.run(["git", "worktree", "add", "--detach", str(folder), code], cwd=ROOT, capture_output=True, check=True)
    try:
        subprocess.run(["git", "checkout", FIXED, "--", "tests/test_backtest.py"], cwd=folder, capture_output=True, check=True)
        return summary(run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_backtest.py", cwd=folder, fine=(0, 1)))
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(folder)], cwd=ROOT, capture_output=True, check=False)


def junie_excerpt():
    """Takes Junie's own run of the test that caught the league leak from its saved transcript."""
    plain = re.sub(r"\x1b\[[0-9;]*m", "", JUNIE_LOG.read_text(encoding="utf-8", errors="replace")).splitlines()
    start = next(i for i, line in enumerate(plain) if JUNIE_TEST in line and "--runxfail" in line)
    end = next(i for i, line in enumerate(plain) if i > start and "1 failed" in line)
    return "\n".join(plain[start:end + 1])


def page(name, title, note, *parts):
    body = "".join(f"<h2>{html.escape(label)}</h2><pre>{html.escape(text)}</pre>" for label, text in parts)
    return write(name, title, note, body)


def write(name, title, note, body):
    out = SHOTS / f"{name}.html"
    out.write_text(f"<!doctype html><meta charset=utf-8><style>{STYLE}</style><main><h1>{html.escape(title)}</h1><p>{html.escape(note)}</p>{body}</main>",
                   encoding="utf-8")
    return out


def shoot(browser, url, name, *more, folder=HERE):
    print(run(shutil.which("node"), str(HERE / "shoot.mjs"), browser, url, str(folder / f"{name}.png"), *more), flush=True)


def leak():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as room:
        before, after = (tests_at(code, Path(room)) for code in (LEAKY, FIXED))
    return page("leak", "Junie's tests against Claude's backtest", "Rerun from git history. The same test file, before and after the fix.",
                (f"Claude's first version, commit {LEAKY}", before), (f"After the fix, commit {FIXED}", after))


def known_answers():
    return page("known-answers", "Can the checks be fooled?", "Six made-up seasons with real and empty patterns planted in them.",
                ("python -m tells.known_answers", run(sys.executable, "-m", "tells.known_answers")))


def junie_league_leak():
    return page("junie-league-leak", "Junie proves the Brief leaks a failed forecast",
                "Copied from Junie's saved transcript, 28 December. The flawed version was never committed.", ("Junie CLI, task 06", junie_excerpt()))


def before_after(browser, old, new):
    for name, site in (("old", old), ("new", new)):
        shoot(browser, f"{site}/?view=answers&side=attacker&{SCENE}", f"answer-{name}", "1360", "", ".split > :last-child", folder=SHOTS)
    halves = "".join(f"<div><h2>{label}</h2><div class=crop><img src=answer-{name}.png></div></div>" for name, label in
                     (("old", "25 December, commit 4967cdd"), ("new", "Now")))
    both = write("answer-before-after", "Answer it, before and after Codex's review", "The same made-up matches on both sides, top of the panel.",
                 f"<div class=pair>{halves}</div>")
    shoot(browser, both.as_uri(), "answer-before-after", "1156", "", "main")


def main():
    parser = argparse.ArgumentParser(description="Rerun the evidence behind the AI showcase and photograph it")
    parser.add_argument("browser", help="Path to Edge or Chrome")
    parser.add_argument("--demo", default="http://localhost:8777", help="Where python -m tells demo is running")
    parser.add_argument("--old", help="Where the 25 December version (4967cdd) is running on the same made-up data")
    parser.add_argument("--only", nargs="+", help="Names of the pictures to take, all of them by default")
    args = parser.parse_args()
    screens = [view for view in ("brief", "mirror", "utility") if wanted(args, f"demo-{view}")]
    compared = args.old and wanted(args, "answer-before-after")
    for site in ([args.demo] if screens or compared else []) + ([args.old] if compared else []):
        require_made_up(site)
    SHOTS.mkdir(parents=True, exist_ok=True)
    evidence = {"leak": leak, "known-answers": known_answers} | ({"junie-league-leak": junie_league_leak} if JUNIE_LOG.exists() else {})
    jobs = [lambda name=name, make=make: shoot(args.browser, make().as_uri(), name, "1156", "", "main") for name, make in evidence.items() if wanted(args, name)]
    jobs += [lambda view=view: shoot(args.browser, f"{args.demo}/?view={view}&side=defender&{SCENE}", f"demo-{view}") for view in screens]
    if compared:
        jobs.append(lambda: before_after(args.browser, args.old, args.demo))
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda job: job(), jobs))


def wanted(args, name):
    return not args.only or name in args.only


if __name__ == "__main__":
    main()
