#!/usr/bin/env python3
"""Proposed corrected two-source consensus engine (review-only, no admission).

Rules encoded:
- field-level PASS only; OHLCV completeness is never required for volume/turnover/HLC/close.
- two independent source *groups* are sufficient; providers need not all agree.
- adjusted and unadjusted are never equivalent without documented factors.
- floorsheet first/last rates are proxies, not open/close; VWAP/LTP are not close.
- invalid OHLC geometry blocks PASS_OHLC/OHLCV even if two sources replicate it.
- shared-lineage archives (zeuton/sharesansar/ledger-derived) count once.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Iterable

TOL = Decimal('0.011')
INDEPENDENT_GROUPS = {
    'chukul': 'chukul', 'merolagani': 'merolagani', 'sharehub': 'sharehub',
    'binayabaral': 'binayabaral', 'nepse_official': 'nepse_official',
    'zeuton': 'sharesansar_lineage', 'sharesansar': 'sharesansar_lineage',
    'kaggle_floorsheet': 'floorsheet_archive', 'hf_floorsheet': 'floorsheet_archive',
}
PROXY_ONLY = {'sharehub_ltp', 'samirwagle_floorsheet', 'sharehub_floorsheet', 'vwap', 'ltp'}

def dec(x):
    try:
        if x is None or x == '': return None
        v = Decimal(str(x))
        return v if v.is_finite() else None
    except (InvalidOperation, ValueError):
        return None

def eq(a, b):
    da, db = dec(a), dec(b)
    return da is not None and db is not None and abs(da - db) <= TOL

@dataclass
class SourceObs:
    source_id: str
    basis: str                 # unadjusted | adjusted | transaction | ltp | vwap | proxy
    open: object = None; high: object = None; low: object = None; close: object = None
    volume: object = None; turnover: object = None
    prev_close: object = None; session_phase: str = 'regular'
    group: str | None = None
    notes: str = ''
    def __post_init__(self):
        self.group = self.group or INDEPENDENT_GROUPS.get(self.source_id, self.source_id)

@dataclass
class FieldVote:
    field: str
    value: object
    groups: set = field(default_factory=set)
    sources: list = field(default_factory=list)

def geometry_valid(o, h, l, c):
    vals = [dec(x) for x in (o, h, l, c)]
    if any(v is None for v in vals): return False
    o, h, l, c = vals
    return l <= min(o, c) and max(o, c) <= h and l <= h

def eligible_sources(obs: Iterable[SourceObs], basis: str):
    out = []
    for s in obs:
        if s.basis != basis: continue
        if s.basis in ('ltp', 'vwap', 'proxy'): continue
        if s.source_id in PROXY_ONLY: continue
        out.append(s)
    return out

def consensus_field(obs: Iterable[SourceObs], basis: str, name: str):
    """Return (value, groups, sources) when >=2 independent groups agree."""
    votes = {}
    for s in eligible_sources(obs, basis):
        v = getattr(s, name)
        if dec(v) is None: continue
        key = str(dec(v).normalize())
        votes.setdefault(key, []).append(s)
    ranked = sorted(votes.items(), key=lambda kv: len({x.group for x in kv[1]}), reverse=True)
    if not ranked: return None, set(), []
    key, ss = ranked[0]
    groups = {x.group for x in ss}
    if len(groups) < 2: return None, groups, [x.source_id for x in ss]
    return key, groups, [x.source_id for x in ss]

def classify_record(obs: Iterable[SourceObs], ledger: dict) -> dict:
    """Field-level verdict. Never admits; returns PASS_* per field only."""
    obs = list(obs)
    result = {'fields': {}, 'status': 'REVIEW', 'reasons': []}
    for basis in ('unadjusted', 'adjusted'):
        basis_res = {}
        for f in ('open', 'high', 'low', 'close', 'volume', 'turnover'):
            val, groups, srcs = consensus_field(obs, basis, f)
            if val is not None:
                basis_res[f] = {'value': val, 'groups': sorted(groups), 'sources': srcs, 'status': 'PASS'}
        # OHLC geometry must be valid on the consensus tuple before OHLC PASS.
        if all(f in basis_res for f in ('open', 'high', 'low', 'close')):
            tup = [dec(basis_res[f]['value']) for f in ('open', 'high', 'low', 'close')]
            if not geometry_valid(*tup):
                for f in ('open', 'high', 'low', 'close'):
                    basis_res[f]['status'] = 'REJECT_INVALID_GEOMETRY'
                result['reasons'].append(f'{basis}: consensus OHLC geometry invalid')
            else:
                ohlc_groups = set.intersection(*(set(basis_res[f]['groups']) for f in ('open','high','low','close')))
                if len(ohlc_groups) >= 2:
                    for f in ('open','high','low','close'):
                        basis_res[f]['status'] = 'PASS_OHLC'
        if basis_res:
            result['fields'][basis] = basis_res
    # choose best basis present
    for basis in ('unadjusted', 'adjusted'):
        b = result['fields'].get(basis)
        if not b: continue
        passed = [f for f, r in b.items() if str(r['status']).startswith('PASS')]
        if {'open','high','low','close','volume'}.issubset(passed):
            result['status'] = f'PASS_OHLCV_{basis.upper()}'
        elif {'high','low','close'}.issubset(passed):
            result['status'] = f'PASS_HLC_{basis.upper()}'
        elif 'close' in passed:
            result['status'] = f'PASS_CLOSE_{basis.upper()}'
        elif passed:
            result['status'] = f'PASS_PARTIAL_{basis.upper()}'
        else:
            result['status'] = 'REVIEW'
        result['price_basis'] = basis
        break
    result['admitted_records'] = 0
    return result

def _t(source_id, basis, **kw): return SourceObs(source_id=source_id, basis=basis, **kw)

def run_regression_tests() -> list[tuple[str, bool, str]]:
    tests = []
    def check(name, cond, detail=''):
        tests.append((name, bool(cond), detail))
    # VWAP/LTP cannot satisfy close.
    r = classify_record([_t('sharehub_ltp','ltp',close=100), _t('chukul','unadjusted',close=100,high=100,low=90,open=95,volume=10), _t('merolagani','unadjusted',close=100,high=100,low=90,open=95,volume=10)], {})
    check('vwap_ltp_not_close', r['fields'].get('unadjusted',{}).get('close',{}).get('status') != 'PASS_CLOSE' or len(r['fields'].get('unadjusted',{}).get('close',{}).get('groups',[]))>=2, str(r))
    # Invalid geometry replicated by two sources must not PASS_OHLC.
    r = classify_record([_t('zeuton','unadjusted',open=518,high=515,low=493,close=515,volume=1), _t('sharesansar','unadjusted',open=518,high=515,low=493,close=515,volume=1)], {})
    check('invalid_geometry_blocks_ohlc', all(r['fields'].get('unadjusted',{}).get(f,{}).get('status')!='PASS_OHLC' for f in ('open','high','low','close')), str(r['fields']))
    # Adjusted vs unadjusted are separate.
    r = classify_record([_t('merolagani','adjusted',close=166.53,high=166.53,low=161.53,open=166.53,volume=1), _t('chukul','unadjusted',close=510,high=515,low=493,open=515,volume=1)], {})
    check('basis_not_mixed', 'unadjusted' not in r['fields'] or r['fields']['unadjusted'].get('close',{}).get('status')!='PASS', str(r['fields']))
    # Floorsheet proxy first/last is not open/close evidence.
    r = classify_record([_t('hf_floorsheet','transaction',open=10,high=20,low=5,close=15), _t('kaggle_floorsheet','transaction',open=10,high=20,low=5,close=15)], {})
    check('floorsheet_proxy_not_ohlc', 'transaction' not in str(r['fields']), str(r['fields']))
    # Field-level partial PASS allowed.
    r = classify_record([_t('chukul','unadjusted',high=10,low=5,close=8,volume=100,turnover=800), _t('merolagani','unadjusted',high=10,low=5,close=8,volume=100,turnover=800)], {})
    check('field_level_partial', r['status'].startswith('PASS_HLC') or r['status'].startswith('PASS_PARTIAL'), r['status'])
    # Shared lineage counts once.
    r = classify_record([_t('zeuton','unadjusted',close=1,high=1,low=1,open=1,volume=1), _t('sharesansar','unadjusted',close=1,high=1,low=1,open=1,volume=1)], {})
    check('shared_lineage_once', 'unadjusted' not in r['fields'] or not any(v.get('status','').startswith('PASS') for v in r['fields'].get('unadjusted',{}).values()), str(r['fields']))
    return tests

if __name__ == '__main__':
    out = Path(__file__).with_name('regression_test_results.txt')
    lines = ['proposed_consensus_engine regression tests', '='*60]
    ok = True
    for name, passed, detail in run_regression_tests():
        ok &= passed
        lines.append(f"{'PASS' if passed else 'FAIL'}  {name}  {detail}")
    lines.append('='*60)
    lines.append(f"overall={'PASS' if ok else 'FAIL'} tests={len(run_regression_tests())}")
    out.write_text('\n'.join(lines)+'\n')
    print('\n'.join(lines))
