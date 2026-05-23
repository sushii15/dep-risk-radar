#!/usr/bin/env python3
"""
dep-risk-radar: Score your Python and Node.js dependencies for abandonment risk.

Queries the free public PyPI JSON API and npm registry — zero external
dependencies, no API keys required.

Risk score (0–100):
  < 20  → LOW       package is healthy and actively maintained
  20–44 → MEDIUM    some signs of slowing activity
  45–69 → HIGH      stale or sparsely maintained
  70+   → CRITICAL  likely abandoned or deprecated
"""
import json
import math
import os
import re
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone
from typing import Dict, List, Optional


# ─── data fetching ────────────────────────────────────────────────────────────

def fetch_url(url: str, timeout: int = 10) -> Optional[dict]:
    """GET a JSON URL; return parsed dict or None on any error."""
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                    "User-Agent": "dep-risk-radar/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except Exception:
        return None


def fetch_pypi(package: str) -> Optional[dict]:
    return fetch_url(f"https://pypi.org/pypi/{package}/json")


def fetch_npm(package: str) -> Optional[dict]:
    encoded = urllib.parse.quote(package, safe="@")
    return fetch_url(f"https://registry.npmjs.org/{encoded}")


# ─── date helpers ─────────────────────────────────────────────────────────────

def days_since(iso_date: str) -> Optional[int]:
    """Return days elapsed since *iso_date* (UTC) or None if unparseable."""
    if not iso_date:
        return None
    try:
        s = iso_date.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            dt = datetime.strptime(s[:10], "%Y-%m-%d")
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (datetime.now(tz=timezone.utc) - dt).days)
    except Exception:
        return None


# ─── scoring ──────────────────────────────────────────────────────────────────

def _risk_level(score: float) -> str:
    if score < 20:
        return "LOW"
    if score < 45:
        return "MEDIUM"
    if score < 70:
        return "HIGH"
    return "CRITICAL"


def score_pypi(name: str, data: dict) -> dict:
    info = data.get("info", {})
    releases = data.get("releases", {})

    # Collect all upload timestamps
    all_dates = [
        f["upload_time"]
        for files in releases.values()
        for f in files
        if f.get("upload_time")
    ]
    last_date = max(all_dates) if all_dates else None
    stale = days_since(last_date) if last_date else 9999

    num_releases = len(releases)
    yanked = sum(1 for files in releases.values() for f in files if f.get("yanked"))

    # Component scores (each 0–100)
    staleness  = min(100.0, stale / 3.65)          # 365 d → 100
    activity   = max(0.0, 100 - num_releases * 1.5) # more releases = healthier
    yank_pen   = min(40.0, yanked * 8.0)
    no_home    = 0.0 if (info.get("home_page") or info.get("project_urls")) else 20.0
    no_docs    = 0.0 if info.get("docs_url") else 10.0

    risk = staleness * 0.50 + activity * 0.20 + yank_pen * 0.10 + no_home * 0.10 + no_docs * 0.10

    return {
        "name": name,
        "ecosystem": "pypi",
        "version": info.get("version", "?"),
        "last_release": (last_date or "")[:10] or "unknown",
        "days_stale": stale,
        "num_releases": num_releases,
        "deprecated": bool(info.get("classifiers") and
                           any("Development Status :: 7" in c for c in info.get("classifiers", []))),
        "risk_score": round(risk, 1),
        "risk_level": _risk_level(risk),
    }


def score_npm(name: str, data: dict) -> dict:
    time_info = data.get("time", {})
    modified  = time_info.get("modified", "")
    stale     = days_since(modified) if modified else 9999

    version_keys = [k for k in time_info if k not in ("created", "modified")]
    num_releases = len(version_keys)
    deprecated   = bool(data.get("deprecated"))

    staleness  = min(100.0, stale / 3.65)
    activity   = max(0.0, 100 - num_releases * 1.5)
    dep_pen    = 80.0 if deprecated else 0.0
    no_home    = 0.0 if data.get("homepage") else 15.0
    no_repo    = 0.0 if data.get("repository") else 15.0

    risk = staleness * 0.40 + activity * 0.15 + dep_pen * 0.30 + no_home * 0.075 + no_repo * 0.075

    return {
        "name": name,
        "ecosystem": "npm",
        "version": data.get("dist-tags", {}).get("latest", "?"),
        "last_release": (modified or "")[:10] or "unknown",
        "days_stale": stale,
        "num_releases": num_releases,
        "deprecated": deprecated,
        "risk_score": round(risk, 1),
        "risk_level": _risk_level(risk),
    }


# ─── file parsers ─────────────────────────────────────────────────────────────

def parse_requirements(path: str) -> List[str]:
    """Return package names from a requirements.txt."""
    pkgs = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith(("#", "-", "http")):
                continue
            m = re.match(r"^([A-Za-z0-9_\-\.]+)", line)
            if m:
                pkgs.append(m.group(1))
    return pkgs


def parse_package_json(path: str) -> List[str]:
    """Return dependency names from a package.json."""
    with open(path) as fh:
        data = json.load(fh)
    pkgs = list(data.get("dependencies", {}).keys())
    pkgs += list(data.get("devDependencies", {}).keys())
    return pkgs


# ─── scanning ─────────────────────────────────────────────────────────────────

def scan(pypi_pkgs: List[str] = None, npm_pkgs: List[str] = None) -> List[dict]:
    results = []
    for pkg in (pypi_pkgs or []):
        _progress(f"PyPI  {pkg}")
        data = fetch_pypi(pkg)
        if data:
            results.append(score_pypi(pkg, data))
        else:
            results.append({"name": pkg, "ecosystem": "pypi", "error": "fetch failed",
                             "risk_score": 50.0, "risk_level": "MEDIUM"})
    for pkg in (npm_pkgs or []):
        _progress(f"npm   {pkg}")
        data = fetch_npm(pkg)
        if data:
            results.append(score_npm(pkg, data))
        else:
            results.append({"name": pkg, "ecosystem": "npm", "error": "fetch failed",
                             "risk_score": 50.0, "risk_level": "MEDIUM"})
    _progress("")
    return results


def _progress(msg: str) -> None:
    print(f"\r  🔍 {msg:<50}", end="", file=sys.stderr, flush=True)


# ─── display ──────────────────────────────────────────────────────────────────

_COLORS = {
    "red": "\033[91m", "yellow": "\033[93m", "green": "\033[92m",
    "magenta": "\033[95m", "cyan": "\033[96m", "dim": "\033[2m",
    "bold": "\033[1m", "reset": "\033[0m",
}
_LEVEL_COLOR = {"LOW": "green", "MEDIUM": "yellow", "HIGH": "red", "CRITICAL": "magenta"}


def _c(text: str, color: str) -> str:
    return f"{_COLORS.get(color,'')}{text}{_COLORS['reset']}"


def print_report(results: List[dict]) -> None:
    w = 70
    print(f"\n{_c('━' * w, 'cyan')}")
    print(f"  {_c('⚡ dep-risk-radar — Dependency Abandonment Report', 'bold')}")
    print(f"{_c('━' * w, 'cyan')}\n")

    header = f"  {'Package':<32} {'Eco':<5} {'Version':<12} {'Last Release':<13} {'Stale':>6}  {'Score':>6}  Risk"
    print(header)
    print(f"  {'─'*32} {'─'*5} {'─'*12} {'─'*13} {'─'*6}  {'─'*6}  {'─'*8}")

    by_score = sorted(results, key=lambda r: r.get("risk_score", 0), reverse=True)
    for r in by_score:
        if r.get("error"):
            print(f"  {_c(r['name'][:32], 'dim'):<41}  {_c('FETCH FAILED', 'dim')}")
            continue
        lvl   = r["risk_level"]
        col   = _LEVEL_COLOR[lvl]
        stale = f"{r['days_stale']}d" if r.get("days_stale", 9999) < 9999 else "???"
        dep   = _c(" ⚠ DEPRECATED", "magenta") if r.get("deprecated") else ""
        print(
            f"  {r['name'][:32]:<32} {r['ecosystem']:<5} {r['version'][:12]:<12} "
            f"{r['last_release']:<13} {stale:>6}  "
            f"{_c(str(r['risk_score']), col):>15}  {_c(lvl, col)}{dep}"
        )

    counts = {lvl: sum(1 for r in results if r.get("risk_level") == lvl)
              for lvl in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}
    parts = [_c(f"{v} {k}", _LEVEL_COLOR[k]) for k, v in counts.items() if v]
    print(f"\n{_c('━' * w, 'cyan')}")
    print(f"  {' | '.join(parts)} | {len(results)} packages scanned")
    print(f"{_c('━' * w, 'cyan')}\n")


# ─── CLI ──────────────────────────────────────────────────────────────────────

import urllib.parse  # noqa: E402 — imported here to avoid circular at top


def main() -> None:
    import argparse
    p = argparse.ArgumentParser(
        description="⚡ dep-risk-radar — score your dependencies for abandonment risk"
    )
    p.add_argument("--requirements",  help="Path to requirements.txt")
    p.add_argument("--package-json",  help="Path to package.json")
    p.add_argument("--pypi",  nargs="+", metavar="PKG", help="PyPI package names")
    p.add_argument("--npm",   nargs="+", metavar="PKG", help="npm package names")
    p.add_argument("--json",  action="store_true",      help="Output raw JSON")
    args = p.parse_args()

    pypi_pkgs: List[str] = list(args.pypi or [])
    npm_pkgs:  List[str] = list(args.npm  or [])

    if args.requirements:
        pypi_pkgs += parse_requirements(args.requirements)
    if args.package_json:
        npm_pkgs  += parse_package_json(args.package_json)

    # auto-detect
    if not pypi_pkgs and not npm_pkgs:
        if os.path.exists("requirements.txt"):
            pypi_pkgs = parse_requirements("requirements.txt")
        if os.path.exists("package.json"):
            npm_pkgs  = parse_package_json("package.json")
        if not pypi_pkgs and not npm_pkgs:
            p.error("No packages found. Use --requirements, --package-json, --pypi, or --npm")

    print(f"\n🔍 Scanning {len(pypi_pkgs)} PyPI + {len(npm_pkgs)} npm packages…",
          file=sys.stderr)
    results = scan(pypi_pkgs, npm_pkgs)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print_report(results)


if __name__ == "__main__":
    main()
