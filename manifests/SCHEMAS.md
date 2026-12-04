# Master data schemas (P2.3–P2.6)

Canonical identifiers (duplicate prevention):

- OHLCV: `security_id + trading_date + price_basis`
- Floorsheet: `exchange + trading_date + contract_number`
- Broker summary: `security_id + broker_number + period`
- Calendar: `exchange + trading_date`

## ohlcv_daily (normalized/verified/partially_verified/unverified)

`security_id, symbol, company_name, sector, instrument_type, trading_date,
open, high, low, close, ltp, volume, turnover, trade_count, previous_close,
price_basis, verification_status, verification_level, verification_reason,
source_count, source_names, provenance_ref`

Rules: `open>0, high>0, low>0, close>0`; `high>=open,close,low`;
`low<=open,close`; `volume>=0`; `turnover>=0`. Official close / LTP /
VWAP / adjusted close are separate fields — never conflated. No
forward-fill in canonical output.

## floorsheet (normalized/verified)

`exchange, trading_date, trade_time, contract_number, security_id, symbol,
buyer_broker, seller_broker, quantity, rate, amount, trade_type,
session_type, source_name, verification_status, verification_reason`

Retain pre-open, regular, odd-lot and special transactions; classify
`session_type` (`PRE_OPEN`, `REGULAR`, `ODD_LOT`, `SPECIAL`) — odd-lot
detection: quantity below board lot for the symbol.

## broker summary (verified/broker)

`security_id, symbol, broker_number, period (D/W/M), buy_quantity,
sell_quantity, net_quantity, buy_amount, sell_amount, net_amount,
average_buy_price, average_sell_price, buy_trade_count, sell_trade_count,
accumulation_score, distribution_score, broker_concentration,
verification_status`

Net flow = transaction-based flow only; never "confirmed beneficial
ownership" without supporting evidence.

## trading_calendar (calendar/)

`date, status, source_id, evidence_uri, raw_evidence_sha256, scope, notes`

Status enum: `VERIFIED_OPEN, VERIFIED_CLOSED, WEEKEND, HOLIDAY,
SPECIAL_SESSION, UNRESOLVED`. NPT = UTC+05:45. Sunday–Thursday schedule
applies only to confirmed effective periods; Monday–Friday transition
date is evidence-verified (April 2026).

## security_master (security_master/)

`security_id, symbol, isin, company_name, instrument_type,
permitted_to_trade, active_status, listing_date, first_executed_trade_date,
trading_start_date, delisting_date, lifecycle_valid_from, lifecycle_valid_to,
lifecycle_evidence_status, lifecycle_evidence_uri, lifecycle_event_count,
renamed_from, merged_into`

Scope: equities primary; mutual funds + HIDCLP secondary; debentures,
bonds, promoter shares excluded unless approved.
