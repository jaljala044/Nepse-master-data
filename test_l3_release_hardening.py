#!/usr/bin/env python3
"""L3 adversarial tests — bundle contract (T01), verified turnover
reader (T02) and release-hardening cases (T06)."""
import csv
import hashlib
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
import bundle_contract as bc
import verified_turnover as vt


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)


CANON_FIELDS = ["candidate_set", "security_id", "symbol",
                "trade_date", "price_basis", "open", "high", "low",
                "close", "volume", "source_id", "source_record",
                "provenance_ref", "available_at", "session_date"]
CANON_ROW = ["syn", "1", "TEST", "2015-01-01", "raw", "100", "101",
             "99", "100.5", "1000", "syn", "1", "aa:bb",
             "2015-01-01T00:00:00+00:00", "2015-01-01"]


def make_bundle(td, mutate=None):
    """Minimal contract-valid bundle: manifest + payload files."""
    root = Path(td)
    pdir = root / "payload"
    files = []

    def add(rel, fields=None, rows=None, raw=None):
        fp = pdir / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        if raw is not None:
            fp.write_text(raw)
        else:
            _write_csv(fp, fields, rows)
        files.append({"path": rel, "sha256": sha(fp),
                      "bytes": fp.stat().st_size,
                      "rows": (len(rows) if rows is not None else 1),
                      "present": True, "hash_ok": True})

    add("canonical/ohlcv_2015.csv", CANON_FIELDS, [CANON_ROW])
    add("archive_pre2011/ohlcv_pre2011.csv", CANON_FIELDS[:-1],
        [CANON_ROW[:-1]])
    add("datasets/floorsheet/floorsheet.csv",
        ["trade_date", "symbol", "security_id", "amount"],
        [["2015-01-01", "TEST", "1", "100"]])
    add("datasets/broker_aggregates/broker_aggregates.csv",
        ["date", "broker_id", "amount"],
        [["2015-01-01", "B1", "5"]])
    add("datasets/market_indices/market_indices.csv",
        ["date", "value"], [["2015-01-01", "1"]])
    add("datasets/sector_indices/sector_indices.csv",
        ["date", "sector", "value"], [["2015-01-01", "S", "1"]])
    add("datasets/sector_history/sector_history.csv",
        ["date", "sector", "value"], [["2015-01-01", "S", "1"]])
    add("datasets/corporate_actions/corporate_actions.csv",
        ["event_date", "security_id", "symbol", "action_type"],
        [["2015-06-01", "1", "TEST", "none"]])
    add("held/held_records.csv",
        ["security_id", "symbol", "trade_date", "reason"], [])
    add("held/duplicate_groups.csv",
        ["dup_group_id", "member_index"], [])
    add("held/duplicate_reconciliation.json", raw="{}")
    add("scanner_manifest.json", raw="{}")
    add("manifest.json", raw="{}")
    _led_row = {c: "VERIFIED" for c in bc.CERT_LEDGER_REQUIRED}
    _led_row.update({"symbol": "TEST", "security_id": "1",
                     "trade_date": "2015-01-01",
                     "price_basis": "RAW_UNADJUSTED",
                     "turnover_evidence":
                         "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                     "eligible": "ELIGIBLE"})
    add("certification/canonical_record_certification_t.csv",
        bc.CERT_LEDGER_REQUIRED,
        [[ _led_row[c] for c in bc.CERT_LEDGER_REQUIRED ]])
    add("certification/canonical_record_certification_summary_t.json",
        raw=json.dumps({"generation_id": "rel-x",
                        "dimension_counts": {"VERIFIED": 1},
                        "eligible_records": 1}))
    add("certification/canonical_record_turnover_t.csv",
        ["symbol", "security_id", "trade_date", "turnover"],
        [["TEST", "1", "2015-01-01", "50000"]])
    canon_sha = hashlib.sha256(
        "".join(f"{f['path']}:{f['sha256']}\n" for f in files
                if f["path"].startswith("canonical/")
                ).encode()).hexdigest()
    man = {"kind": "staging_release_bundle",
           "schema": "nepse-release-manifest/2",
           "schema_version": 1,
           "bundle_id": "staging_bundle_rel-x_t",
           "generation_id": "rel-x",
           "release_id": "rel-x",
           "staging_only": True, "research_only": True,
           "production_activation": False,
           "generation_immutable": True,
           "activation": {
               "requires_authenticated_release_gate": True,
               "self_activation": "FORBIDDEN"},
           "admitted_records": 0,
           "dataset_sha256": "0" * 64,
           "payload_sha256": {f["path"]: f["sha256"]
                              for f in files},
           "payload_roots": {"generation": "releases/generations/"
                                           "rel-x",
                             "certification": "evidence/x"},
           "release_manifest_sha256": sha(pdir / "manifest.json"),
           "record_eligibility": {
               "certification_ledger":
                   "certification/canonical_record_certification_t.csv",
               "certification_ledger_sha256":
                   sha(pdir / "certification"
                       / "canonical_record_certification_t.csv"),
               "certification_summary":
                   "certification/"
                   "canonical_record_certification_summary_t.json",
               "certification_summary_sha256":
                   sha(pdir / "certification"
                       / "canonical_record_certification_summary_t.json"),
               "turnover_sidecar":
                   "certification/canonical_record_turnover_t.csv",
               "turnover_sidecar_sha256":
                   sha(pdir / "certification"
                       / "canonical_record_turnover_t.csv"),
               "eligible_records": 1},
           "dataset_admission_states": {},
           "files": files}
    if mutate:
        mutate(man, pdir, root)
    mpath = root / "bundle.json"
    mpath.write_text(json.dumps(man))
    return mpath, pdir


class TestBundleContract(unittest.TestCase):
    def test_valid_bundle_passes(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            r = bc.validate_bundle(m, p)
            self.assertTrue(r["ok"], r["errors"])

    def test_empty_turnover_sidecar_preserves_schema_without_eligible_rows(self):
        rel = "certification/canonical_record_turnover_t.csv"
        for eligible, columns, expected in (
            (0, bc.TURNOVER_REQUIRED, []),
            (1, bc.TURNOVER_REQUIRED, ["turnover_empty_with_eligible_records"]),
            (0, ["symbol"], ["turnover_missing_columns"]),
        ):
            with self.subTest(eligible=eligible, columns=columns), tempfile.TemporaryDirectory() as td:
                def mutate(man, payload, root):
                    fp = payload / rel
                    _write_csv(fp, columns, [])
                    digest = sha(fp)
                    item = next(x for x in man["files"] if x["path"] == rel)
                    item.update(sha256=digest, bytes=fp.stat().st_size, rows=0)
                    man["payload_sha256"][rel] = digest
                    man["record_eligibility"].update(
                        eligible_records=eligible, turnover_sidecar_sha256=digest,
                    )
                manifest, payload = make_bundle(td, mutate)
                result = bc.validate_bundle(manifest, payload)
                self.assertEqual([e.split(":", 1)[0] for e in result["errors"]], expected)

    def test_unsupported_schema_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            def m(man, p, root):
                man["schema"] = "nepse-release-manifest/99"
            mp, p = make_bundle(td, m)
            # manifest rewritten after mutate? mutate runs before write
            r = bc.validate_bundle(mp, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("unsupported_bundle_schema" in e
                                for e in r["errors"]))

    def test_missing_payload_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            (p / "canonical/ohlcv_2015.csv").unlink()
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("missing_payload" in e
                                for e in r["errors"]))

    def test_tampered_payload_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            fp = p / "canonical/ohlcv_2015.csv"
            fp.write_text(fp.read_text() + "x\n")
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("sha256_mismatch" in e
                                for e in r["errors"]))

    def test_undeclared_payload_rejected(self):
        # F02: a file physically present but absent from the manifest
        # is rejected — smuggled datasets cannot ride along.
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            (p / "datasets/smuggled/smuggled.csv").parent.mkdir(
                parents=True)
            (p / "datasets/smuggled/smuggled.csv").write_text(
                "a,b\n1,2\n")
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("undeclared_payload" in e
                                for e in r["errors"]))

    def test_substituted_generation_manifest_rejected(self):
        # F02: payload manifest.json must equal the digest bound by
        # release_manifest_sha256 — a substituted generation manifest
        # is rejected even when every declared file verifies.
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            (p / "manifest.json").write_text('{"kind":"forged"}')
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("release_manifest_sha256_mismatch"
                                in e or "sha256_mismatch" in e
                                for e in r["errors"]))

    def test_absent_generation_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            (p / "manifest.json").unlink()
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("release_manifest_absent" in e
                                or "missing_payload" in e
                                for e in r["errors"]))

    def test_session_date_conflict_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            fp = p / "canonical/ohlcv_2015.csv"
            rows = list(csv.DictReader(open(fp)))
            rows[0]["session_date"] = "2015-01-02"
            _write_csv(fp, CANON_FIELDS, [list(r.values())
                                          for r in rows])
            # fix sha in manifest so only semantics fail
            man = json.loads(m.read_text())
            for f in man["files"]:
                if f["path"] == "canonical/ohlcv_2015.csv":
                    f["sha256"] = sha(fp)
                    f["bytes"] = fp.stat().st_size
            m.write_text(json.dumps(man))
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("session_date_conflict" in e
                                for e in r["errors"]))

    def test_session_date_absent_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            fp = p / "canonical/ohlcv_2015.csv"
            rows = list(csv.DictReader(open(fp)))
            for r_ in rows:
                r_.pop("session_date", None)
            _write_csv(fp, CANON_FIELDS[:-1],
                       [[r_.get(c, "") for c in CANON_FIELDS[:-1]]
                        for r_ in rows])
            man = json.loads(m.read_text())
            for f in man["files"]:
                if f["path"] == "canonical/ohlcv_2015.csv":
                    f["sha256"] = sha(fp)
                    f["bytes"] = fp.stat().st_size
            m.write_text(json.dumps(man))
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("session_date_absent" in e
                                for e in r["errors"]))

    def test_ohlcv_geometry_violation_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            fp = p / "canonical/ohlcv_2015.csv"
            bad = list(CANON_ROW)
            bad[7] = "50"  # low below... make high < open: set high=90
            bad[6] = "90"
            _write_csv(fp, CANON_FIELDS, [bad])
            man = json.loads(m.read_text())
            for f in man["files"]:
                if f["path"] == "canonical/ohlcv_2015.csv":
                    f["sha256"] = sha(fp)
                    f["bytes"] = fp.stat().st_size
            m.write_text(json.dumps(man))
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("ohlcv_geometry" in e
                                for e in r["errors"]))

    def test_production_activation_flagged(self):
        with tempfile.TemporaryDirectory() as td:
            def m(man, p, root):
                man["production_activation"] = True
            mp, p = make_bundle(td, m)
            r = bc.validate_bundle(mp, p)
            self.assertFalse(r["ok"])
            self.assertIn("production_activation_flagged",
                          r["errors"])

    def test_nonzero_admitted_records_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            def m(man, p, root):
                man["admitted_records"] = 5
            mp, p = make_bundle(td, m)
            r = bc.validate_bundle(mp, p)
            self.assertFalse(r["ok"])
            self.assertIn("nonzero_admitted_records", r["errors"])

    def test_self_activation_allowed_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            def m(man, p, root):
                man["activation"] = {
                    "requires_authenticated_release_gate": True,
                    "self_activation": "ALLOWED"}
            mp, p = make_bundle(td, m)
            r = bc.validate_bundle(mp, p)
            self.assertFalse(r["ok"])
            self.assertIn("self_activation_allowed", r["errors"])

    def test_missing_cert_ledger_column_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            m, p = make_bundle(td)
            fp = p / "certification/canonical_record_certification_t.csv"
            rows = list(csv.DictReader(open(fp)))
            rows[0].pop("ca_clearance")
            _write_csv(fp, [c for c in bc.CERT_LEDGER_REQUIRED
                            if c != "ca_clearance"],
                       [[r.get(c, "") for c in
                         bc.CERT_LEDGER_REQUIRED if c != "ca_clearance"]
                        for r in rows])
            man = json.loads(m.read_text())
            rel = "certification/canonical_record_certification_t.csv"
            for f in man["files"]:
                if f["path"] == rel:
                    f["sha256"] = sha(fp)
                    f["bytes"] = fp.stat().st_size
            man["record_eligibility"]["certification_ledger_sha256"] = \
                sha(fp)
            m.write_text(json.dumps(man))
            r = bc.validate_bundle(m, p)
            self.assertFalse(r["ok"])
            self.assertTrue(any("cert_ledger_missing_columns" in e
                                for e in r["errors"]))


class TestVerifiedTurnover(unittest.TestCase):
    def _sidecar(self, td, rows=None, fields=None):
        p = Path(td) / "to.csv"
        _write_csv(p, fields or ["symbol", "security_id",
                                 "trade_date", "turnover"],
                   rows if rows is not None else
                   [["TEST", "1", "2015-01-01", "50000"],
                    ["TEST", "1", "2015-01-02", "61200.50"]])
        return p

    def test_hash_verified_lookup(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td)
            v = vt.VerifiedTurnover(p, sha(p))
            self.assertEqual(v.get("test", "1", "2015-01-01"),
                             Decimal("50000"))
            self.assertIsNone(v.get("TEST", "1", "1999-01-01"))

    def test_sha_mismatch_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td)
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(p, "0" * 64)

    def test_tampered_file_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td)
            good = sha(p)
            with open(p, "a") as f:
                f.write("X,9,2020-01-01,1\n")
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(p, good)

    def test_duplicate_key_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td, rows=[
                ["TEST", "1", "2015-01-01", "50000"],
                ["TEST", "1", "2015-01-01", "50001"]])
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(p)

    def test_non_decimal_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td, rows=[
                ["TEST", "1", "2015-01-01", "abc"]])
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(p)
            p2 = self._sidecar(td, rows=[
                ["TEST", "1", "2015-01-01", "NaN"]])
            # NaN parses as Decimal but is non-finite -> reject
            p2 = Path(td) / "to2.csv"
            _write_csv(p2, ["symbol", "security_id", "trade_date",
                            "turnover"],
                       [["TEST", "1", "2015-01-01", "NaN"]])
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(p2)

    def test_missing_columns_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td, fields=["symbol", "trade_date"],
                              rows=[["TEST", "2015-01-01"]])
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(p)

    def test_eligible_only_excludes_unverified(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td)
            v = vt.VerifiedTurnover(p, eligible_keys={("TEST",
                                                      "2015-01-01")})
            self.assertEqual(v.rows, 1)
            self.assertIsNotNone(v.get("TEST", "1", "2015-01-01"))
            self.assertIsNone(v.get("TEST", "1", "2015-01-02"))

    def test_require_missing_raises_not_zero(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._sidecar(td)
            v = vt.VerifiedTurnover(p)
            with self.assertRaises(KeyError):
                v.require("TEST", "1", "1999-01-01")


if __name__ == "__main__":
    unittest.main()


class TestP349P350Crosswalk(unittest.TestCase):
    """L4 T08: record-level certification crosswalk."""

    def _write(self, td, name, artifact, recs):
        p = Path(td) / name
        p.write_text(json.dumps({"artifact": artifact,
                                 "records": recs}))
        return p

    def _rec(self, sym="AAA", date="2026-01-05", sid="1",
             p349_gates=None, p350_gates=None, elig=False):
        return {"date": date, "symbol": sym, "security_id": sid,
                "factual_gates_open": p349_gates or []}

    def test_bijective_join_and_layer_separation(self):
        import tools.p349_p350_crosswalk as cw  # noqa
        with tempfile.TemporaryDirectory() as td:
            r349 = [{"date": "2026-01-05", "symbol": "AAA",
                     "security_id": "1",
                     "factual_gates_open":
                         ["SUSPENSION_STATUS_UNVERIFIED"]}]
            r350 = [{"date": "2026-01-05", "symbol": "AAA",
                     "security_id": "1",
                     "factual_gates_open": [],
                     "factually_eligible_pre_authorization": True,
                     "owner_authorization": "NOT_GRANTED"}]
            p349 = self._write(td, "p349.json",
                               "p349_lifecycle_status_reconciliation",
                               r349)
            p350 = self._write(td, "p350.json",
                               "p350_record_factual_certification",
                               r350)
            s = cw.build_crosswalk(p349, p350)
            r = s["records"][0]
            self.assertEqual(r["factual_completeness"], "COMPLETE")
            self.assertEqual(r["mandatory_certification"],
                             "BLOCKED_MISSING_MANDATORY_EVIDENCE")
            self.assertEqual(r["admission"], "NOT_ADMITTED")
            self.assertEqual(s["admitted_records"], 0)

    def test_key_mismatch_aborts(self):
        import tools.p349_p350_crosswalk as cw  # noqa
        with tempfile.TemporaryDirectory() as td:
            p349 = self._write(td, "p349.json",
                               "p349_lifecycle_status_reconciliation",
                               [{"date": "d", "symbol": "A",
                                 "security_id": "1"}])
            p350 = self._write(td, "p350.json",
                               "p350_record_factual_certification",
                               [{"date": "d", "symbol": "B",
                                 "security_id": "1"}])
            with self.assertRaises(SystemExit):
                cw.build_crosswalk(p349, p350)

    def test_duplicate_key_aborts(self):
        import tools.p349_p350_crosswalk as cw  # noqa
        with tempfile.TemporaryDirectory() as td:
            rec = {"date": "d", "symbol": "A", "security_id": "1"}
            p349 = self._write(td, "p349.json",
                               "p349_lifecycle_status_reconciliation",
                               [rec, dict(rec)])
            p350 = self._write(td, "p350.json",
                               "p350_record_factual_certification",
                               [dict(rec,
                                     factually_eligible_pre_authorization=True)])
            with self.assertRaises(SystemExit):
                cw.build_crosswalk(p349, p350)

    def test_wrong_artifact_rejected(self):
        import tools.p349_p350_crosswalk as cw  # noqa
        with tempfile.TemporaryDirectory() as td:
            p = self._write(td, "x.json", "something_else", [{}])
            with self.assertRaises(SystemExit):
                cw._load_records(p, "p349_lifecycle_status_reconciliation")


class TestTurnoverCorroborationPackage(unittest.TestCase):
    """L4 T09: versioned corroboration packaging."""

    HDR = ("symbol,security_id,trade_date,agent8_source_turnover,"
           "official_turnover,official_evidence_sha256,verdict\n")
    SHA = "a" * 64

    def _csv(self, rows):
        return self.HDR + "".join(rows)

    def _row(self, sym="AAA", sid="1", d="2026-01-05",
             a8="10.5", off="10.5", v="EXACT_AGREE", sha=None):
        return (f"{sym},{sid},{d},{a8},{off},{sha or self.SHA},{v}\n")

    def _handoff(self, td, sha=None, exact=1, include_hash=True):
        p = Path(td) / "handoff.json"
        values = {"exact_agree": exact}
        if include_hash:
            import hashlib
            values["corroboration_csv_sha256"] = sha or hashlib.sha256(
                (Path(td) / "corr.csv").read_bytes()
            ).hexdigest()
        p.write_text(json.dumps({"agent8_turnover_present_not_carried": values}))
        return p

    def _write(self, td, content):
        p = Path(td) / "corr.csv"
        p.write_text(content)
        return p

    def test_valid_package(self):
        import tools.package_turnover_corroboration as pk  # noqa
        with tempfile.TemporaryDirectory() as td:
            csv_p = self._write(td, self._csv([self._row()]))
            import hashlib
            sha = hashlib.sha256(csv_p.read_bytes()).hexdigest()
            ho = self._handoff(td, sha=sha, exact=1)
            info = pk.validate_corroboration(csv_p, ho)
            self.assertEqual(info["rows"], 1)
            self.assertEqual(info["verdicts"], {"EXACT_AGREE": 1})

    def test_handoff_sha_mismatch_rejected(self):
        import tools.package_turnover_corroboration as pk  # noqa
        with tempfile.TemporaryDirectory() as td:
            csv_p = self._write(td, self._csv([self._row()]))
            ho = self._handoff(td, sha="0" * 64, exact=1)
            with self.assertRaises(SystemExit):
                pk.validate_corroboration(csv_p, ho)

    def test_handoff_must_bind_input_bytes(self):
        import tools.package_turnover_corroboration as pk
        with tempfile.TemporaryDirectory() as td:
            csv_p = self._write(td, self._csv([self._row()]))
            ho = self._handoff(td, include_hash=False)
            with self.assertRaisesRegex(SystemExit, "corroboration_handoff_sha256_missing"):
                pk.validate_corroboration(csv_p, ho)

    def test_impossible_turnover_is_not_exact_agreement(self):
        import tools.package_turnover_corroboration as pk
        for value in ("Infinity", "-0.01", "sNaN"):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as td:
                csv_p = self._write(td, self._csv([self._row(a8=value, off=value)]))
                ho = self._handoff(td)
                with self.assertRaisesRegex(SystemExit, "corroboration_exact_agree_violation"):
                    pk.validate_corroboration(csv_p, ho)

    def test_duplicate_key_rejected(self):
        import tools.package_turnover_corroboration as pk  # noqa
        with tempfile.TemporaryDirectory() as td:
            csv_p = self._write(td, self._csv(
                [self._row(), self._row()]))
            ho = self._handoff(td, sha=None, exact=2)
            with self.assertRaises(SystemExit):
                pk.validate_corroboration(csv_p, ho)

    def test_exact_agree_violation_rejected(self):
        import tools.package_turnover_corroboration as pk  # noqa
        with tempfile.TemporaryDirectory() as td:
            csv_p = self._write(td, self._csv(
                [self._row(a8="10.5", off="11.0")]))
            ho = self._handoff(td, sha=None, exact=1)
            with self.assertRaises(SystemExit):
                pk.validate_corroboration(csv_p, ho)

    def test_bad_verdict_and_sha_rejected(self):
        import tools.package_turnover_corroboration as pk  # noqa
        with tempfile.TemporaryDirectory() as td:
            csv_p = self._write(td, self._csv(
                [self._row(v="MAYBE", sha="xyz")]))
            ho = self._handoff(td, sha=None, exact=0)
            with self.assertRaises(SystemExit):
                pk.validate_corroboration(csv_p, ho)

    def test_bundle_id_pattern_enforced(self):
        import tools.package_turnover_corroboration as pk  # noqa
        with tempfile.TemporaryDirectory() as td:
            mp = Path(td) / "m.json"
            mp.write_text(json.dumps({"kind": "staging_release_bundle"}))
            pp = Path(td) / "p"
            pp.mkdir()
            with self.assertRaises(SystemExit):
                pk.repackage(mp, pp, "certification/corroboration_x.csv",
                             b"a,b\n1,2\n", Path(td) / "om.json",
                             Path(td) / "op", "bad+id")


class TestVerifiedTurnoverCertified(unittest.TestCase):
    """L4 T11: certified-mode turnover reader hardening."""

    def _sidecar(self, td, rows=None):
        p = Path(td) / "to.csv"
        rows = rows if rows is not None else [
            "symbol,security_id,trade_date,turnover\n",
            "AAA,1,2026-01-05,100.50\n"]
        p.write_text("".join(rows))
        return p

    def _ledger(self, td, eligible=True):
        p = Path(td) / "led.csv"
        p.write_text("symbol,security_id,trade_date,eligible\n"
                     f"AAA,1,2026-01-05,{'ELIGIBLE' if eligible else 'BLOCKED'}\n")
        return p

    def test_certified_requires_expected_sha(self):
        import tools.verified_turnover as vt  # noqa
        with tempfile.TemporaryDirectory() as td:
            sc = self._sidecar(td)
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(sc, require_certified=True)

    def test_certified_requires_ledger(self):
        import tools.verified_turnover as vt  # noqa
        import hashlib
        with tempfile.TemporaryDirectory() as td:
            sc = self._sidecar(td)
            sha = hashlib.sha256(sc.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(sc, sha, require_certified=True)

    def test_certified_verified_lookup(self):
        import tools.verified_turnover as vt  # noqa
        import hashlib
        with tempfile.TemporaryDirectory() as td:
            sc = self._sidecar(td)
            led = self._ledger(td)
            vt_ = vt.VerifiedTurnover(
                sc, hashlib.sha256(sc.read_bytes()).hexdigest(),
                vt.eligible_keys_from_ledger(led),
                require_certified=True)
            self.assertEqual(str(vt_.get("AAA", "1", "2026-01-05")),
                             "100.50")

    def test_noneligible_excluded_not_zeroed(self):
        import tools.verified_turnover as vt  # noqa
        import hashlib
        with tempfile.TemporaryDirectory() as td:
            sc = self._sidecar(td)
            led = self._ledger(td, eligible=False)
            vt_ = vt.VerifiedTurnover(
                sc, hashlib.sha256(sc.read_bytes()).hexdigest(),
                vt.eligible_keys_from_ledger(led))
            self.assertIsNone(vt_.get("AAA", "1", "2026-01-05"))
            self.assertEqual(vt_.rows, 0)

    def test_invalid_session_date_rejected(self):
        import tools.verified_turnover as vt  # noqa
        with tempfile.TemporaryDirectory() as td:
            sc = self._sidecar(td, [
                "symbol,security_id,trade_date,turnover\n",
                "AAA,1,2026-02-30,100\n"])
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(sc)

    def test_ledger_sha_mismatch_rejected(self):
        import tools.verified_turnover as vt  # noqa
        with tempfile.TemporaryDirectory() as td:
            led = self._ledger(td)
            with self.assertRaises(ValueError):
                vt.eligible_keys_from_ledger(led, "0" * 64)

    def test_altered_sidecar_rejected_certified(self):
        import tools.verified_turnover as vt  # noqa
        import hashlib
        with tempfile.TemporaryDirectory() as td:
            sc = self._sidecar(td)
            led = self._ledger(td)
            good = hashlib.sha256(sc.read_bytes()).hexdigest()
            sc.write_text(sc.read_text() + "BBB,2,2026-01-05,5\n")
            with self.assertRaises(ValueError):
                vt.VerifiedTurnover(
                    sc, good, vt.eligible_keys_from_ledger(led),
                    require_certified=True)
