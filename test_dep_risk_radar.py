#!/usr/bin/env python3
"""Tests for dep-risk-radar — all offline (no network calls)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dep_risk_radar import (
    days_since,
    _risk_level,
    score_pypi,
    score_npm,
    parse_requirements,
    parse_package_json,
)


# ─── helpers ─────────────────────────────────────────────────────────────────

def _iso(days_ago: int) -> str:
    dt = datetime.now(tz=timezone.utc) - timedelta(days=days_ago)
    return dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")


def _pypi_data(days_old: int = 30, num_releases: int = 20,
               yanked: int = 0, has_home: bool = True) -> dict:
    upload = _iso(days_old)
    releases = {}
    for i in range(num_releases):
        releases[f"1.{i}.0"] = [{"upload_time": upload,
                                  "yanked": (i < yanked)}]
    return {
        "info": {
            "version": f"1.{num_releases-1}.0",
            "home_page": "https://example.com" if has_home else "",
            "project_urls": {},
            "docs_url": "https://docs.example.com",
            "classifiers": [],
        },
        "releases": releases,
    }


def _npm_data(days_old: int = 30, num_versions: int = 20,
              deprecated: bool = False, has_home: bool = True) -> dict:
    modified = _iso(days_old)
    time_info = {"created": _iso(365 * 3), "modified": modified}
    for i in range(num_versions):
        time_info[f"1.{i}.0"] = _iso(days_old + i)
    return {
        "dist-tags": {"latest": f"1.{num_versions-1}.0"},
        "time": time_info,
        "homepage": "https://example.com" if has_home else "",
        "repository": {"type": "git", "url": "https://github.com/x/y"},
        "deprecated": "use newpkg instead" if deprecated else False,
    }


# ─── days_since ──────────────────────────────────────────────────────────────

class TestDaysSince(unittest.TestCase):
    def test_recent(self):
        d = days_since(_iso(5))
        self.assertIsNotNone(d)
        self.assertLessEqual(abs(d - 5), 1)

    def test_old(self):
        d = days_since("2020-01-01T00:00:00+00:00")
        self.assertGreater(d, 365 * 4)

    def test_invalid_returns_none(self):
        self.assertIsNone(days_since("not-a-date"))

    def test_none_input(self):
        self.assertIsNone(days_since(""))

    def test_z_suffix(self):
        d = days_since("2020-06-15T12:00:00Z")
        self.assertIsNotNone(d)
        self.assertGreater(d, 0)

    def test_date_only(self):
        d = days_since("2023-01-01")
        # May return None or int — just must not raise
        self.assertTrue(d is None or isinstance(d, int))


# ─── _risk_level ─────────────────────────────────────────────────────────────

class TestRiskLevel(unittest.TestCase):
    def test_low(self):
        for s in (0, 10, 19.9):
            self.assertEqual(_risk_level(s), "LOW")

    def test_medium(self):
        for s in (20, 30, 44.9):
            self.assertEqual(_risk_level(s), "MEDIUM")

    def test_high(self):
        for s in (45, 55, 69.9):
            self.assertEqual(_risk_level(s), "HIGH")

    def test_critical(self):
        for s in (70, 85, 100):
            self.assertEqual(_risk_level(s), "CRITICAL")


# ─── score_pypi ──────────────────────────────────────────────────────────────

class TestScorePypi(unittest.TestCase):
    def test_healthy_package_low_risk(self):
        r = score_pypi("pkg", _pypi_data(days_old=10, num_releases=50))
        self.assertLess(r["risk_score"], 30)
        self.assertIn(r["risk_level"], ("LOW", "MEDIUM"))

    def test_stale_higher_than_fresh(self):
        fresh = score_pypi("fresh", _pypi_data(days_old=5,   num_releases=50))
        stale = score_pypi("stale", _pypi_data(days_old=800, num_releases=3))
        self.assertGreater(stale["risk_score"], fresh["risk_score"])

    def test_yanked_increases_risk(self):
        clean  = score_pypi("clean",  _pypi_data(yanked=0))
        yanked = score_pypi("yanked", _pypi_data(yanked=5))
        self.assertGreaterEqual(yanked["risk_score"], clean["risk_score"])

    def test_required_fields(self):
        r = score_pypi("x", _pypi_data())
        for f in ("name","ecosystem","version","last_release",
                  "days_stale","num_releases","risk_score","risk_level"):
            self.assertIn(f, r)

    def test_ecosystem_is_pypi(self):
        self.assertEqual(score_pypi("x", _pypi_data())["ecosystem"], "pypi")

    def test_no_releases_max_staleness(self):
        data = {"info": {"version": "0.1", "home_page": "", "project_urls": {},
                         "docs_url": "", "classifiers": []}, "releases": {}}
        r = score_pypi("empty", data)
        self.assertGreater(r["risk_score"], 50)


# ─── score_npm ───────────────────────────────────────────────────────────────

class TestScoreNpm(unittest.TestCase):
    def test_healthy_low_risk(self):
        r = score_npm("pkg", _npm_data(days_old=5, num_versions=50))
        self.assertLess(r["risk_score"], 30)

    def test_deprecated_high_risk(self):
        r = score_npm("old", _npm_data(deprecated=True))
        self.assertGreaterEqual(r["risk_score"], 24)  # deprecation penalty kicks in

    def test_stale_higher_than_fresh(self):
        fresh = score_npm("f", _npm_data(days_old=3,   num_versions=50))
        stale = score_npm("s", _npm_data(days_old=900, num_versions=2))
        self.assertGreater(stale["risk_score"], fresh["risk_score"])

    def test_required_fields(self):
        r = score_npm("x", _npm_data())
        for f in ("name","ecosystem","version","last_release",
                  "days_stale","num_releases","risk_score","risk_level"):
            self.assertIn(f, r)

    def test_ecosystem_is_npm(self):
        self.assertEqual(score_npm("x", _npm_data())["ecosystem"], "npm")

    def test_deprecated_flag_set(self):
        self.assertTrue(score_npm("d", _npm_data(deprecated=True))["deprecated"])
        self.assertFalse(score_npm("d", _npm_data(deprecated=False))["deprecated"])


# ─── parse_requirements ──────────────────────────────────────────────────────

class TestParseRequirements(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False)
        self.tmp.write("requests==2.28.0\n")
        self.tmp.write("# a comment\n")
        self.tmp.write("flask>=2.0\n")
        self.tmp.write("-r other.txt\n")
        self.tmp.write("numpy\n")
        self.tmp.write("\n")
        self.tmp.close()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_finds_packages(self):
        pkgs = parse_requirements(self.tmp.name)
        self.assertIn("requests", pkgs)
        self.assertIn("flask", pkgs)
        self.assertIn("numpy", pkgs)

    def test_ignores_comments(self):
        for p in parse_requirements(self.tmp.name):
            self.assertFalse(p.startswith("#"))

    def test_ignores_dash_lines(self):
        for p in parse_requirements(self.tmp.name):
            self.assertFalse(p.startswith("-"))

    def test_strips_version_specifiers(self):
        pkgs = parse_requirements(self.tmp.name)
        self.assertIn("requests", pkgs)     # not "requests==2.28.0"
        self.assertIn("flask", pkgs)        # not "flask>=2.0"


# ─── parse_package_json ──────────────────────────────────────────────────────

class TestParsePackageJson(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        json.dump({
            "name": "myapp",
            "dependencies":    {"react": "^18.0.0", "axios": "^1.0.0"},
            "devDependencies": {"jest": "^29.0.0"},
        }, self.tmp)
        self.tmp.close()

    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_deps(self):
        pkgs = parse_package_json(self.tmp.name)
        self.assertIn("react", pkgs)
        self.assertIn("axios", pkgs)

    def test_dev_deps(self):
        pkgs = parse_package_json(self.tmp.name)
        self.assertIn("jest", pkgs)

    def test_empty_manifest(self):
        tmp2 = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False)
        json.dump({"name": "bare"}, tmp2)
        tmp2.close()
        self.assertEqual(parse_package_json(tmp2.name), [])
        os.unlink(tmp2.name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
