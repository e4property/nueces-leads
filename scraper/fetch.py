"""
Nueces County Motivated Seller Lead Scraper v1.2
County: Nueces (Corpus Christi, TX)
Source 1: nueces.tx.publicsearch.us — FC dept (NOF/TAX foreclosures)
Source 2: nueces.tx.publicsearch.us — RP dept (Appointment of Substitute Trustee / Pre-Fore)
Source 3: Corpus Christi Code Compliance cases (open violations)
Enrichment: Nueces CAD appraisal roll lookup CSV (legal desc → address/owner/value)
GHL tags: nueces_lead, nueces_prefore, nueces_ce
Scrape schedule: Mon/Thu 9am + 3pm CST (14:00 + 20:00 UTC)

v2.7 changes (quickSearch needs an authenticated session, same as bexar-leads):
  - v2.5's quickSearch fix tested 10/10 in isolated manual sessions but has
    been a clean 0/60 on every single real CI run since (confirmed live
    2026-10-01: the exact doc number a same-run CI log called "no results
    for this doc number" returns a real 1-of-1 result for the identical
    URL/date-range hit from a fresh anonymous browser tab seconds later --
    not a timeout, not a date-math bug, a well-formed decoy "No Results
    Found" page served specifically to the automated session). This is the
    exact symptom bexar-leads hit and fixed back on 8/20 (v28.39 in that
    file): quickSearch silently requires an authenticated session for
    automated/headless traffic even though the main chunked /results browse
    works anonymously. login_publicsearch() ported verbatim from
    bexar-leads/scraper/fetch.py and called once before the address-
    fallback loop, same placement as that file's doc-detail fetch step.
  - CLERK_EMAIL/CLERK_PASSWORD now required as GitHub Secrets here too.

v2.5 changes (fixed the REAL reason OCR never ran -- address fallback was dead):
  - The v2.4 OCR fallback shipped correctly but never actually fired in
    production: audited real CI logs and found fetch_address_by_docnumber()
    has recovered ZERO addresses (0/60, every single run) for at least the
    last several days going back to 9/22 -- a silent, pre-existing failure
    unrelated to the OCR work, but one that also blocks OCR since it only
    runs after this function successfully lands on a doc page.
  - Root cause: confirmed live against the real site that the v1.4
    searchType=advancedSearch&documentNumberRange=[...] mechanism this
    function has depended on since 8/20 is dead -- tested against doc
    2024012324, a real, confirmed-existing Deed of Trust findable through
    the site's own plain Quick Search box, and advancedSearch returns ZERO
    results for it even with today's exact "Certified through" date (the
    v1.7 "runs 1-2 days behind" assumption no longer holds either -- it's
    same-day now). REPLACED with searchType=quickSearch&searchValue=
    <doc_number> -- the exact mechanism the v1.4 note rejected back on
    8/20 as "keyword search only, not exact match" turns out to work fine
    for an exact document number today (10/10 vs 0/10 on the same 10
    real CI-failing doc numbers, tested with fresh driver sessions).
  - Also found, but NOT fully solved: the site appears to throttle
    repeated searches within one browser session -- a clean 10/10 success
    rate on isolated single-search sessions degraded noticeably once
    requests started stacking up in the same testing window, even across
    fresh Selenium driver instances later in that window. Bumped the
    fallback loop's per-doc pacing from 1s to 4s as a hedge, but this
    wasn't conclusively verified fixed -- watch real run logs (the
    "Selenium fallback: N/M addresses recovered" line) rather than
    assuming this number is now reliable.

v2.4 changes (OCR fallback for leads with NO Parties/Address DOM data at all):
  - The v1.7 note below ("no OCR needed here since this site's doc pages
    expose real DOM text") was only true for ADDRESS -- confirmed live
    2026-09-24 that a real chunk of the backlog (35 NOF leads as of this
    writing, flagged INDEX_INCOMPLETE) has the county's own "Parties"
    field say "No parties found" and "Property Address" say "No property
    address found", with NEITHER ever recoverable from DOM no matter how
    many times re-fetched -- the data genuinely isn't indexed, only
    scanned into the document image. Hand-verified two real docs end to
    end (download the doc-page's svg image, OCR with pytesseract, regex
    the grantor name out) and got a clean owner name on both:
      - doc 2026000512: prose "Notice of [Substitute] Trustee's Sale"
        template -- "executed by ISMAEL DELGADO JR. AN UNMARRIED MAN,
        securing..." matches the SAME grantor regex family already
        proven on dallas-leads/scraper/fetch.py's ocr_doc(), verbatim,
        zero changes.
      - doc 2026000499: a second, more-structured "Deed of Trust
        Information" labeled-table template -- "Grantor(s): Sergio
        Humberto Esquivel and Mary Christie Esquivel..." AND a full
        "Property Address: 7305 Westerly Court / Corpus Christi, TX
        78414" -- richer than Dallas's format, but the default OCR page-
        segmentation mode reads this table's label column and value
        column as two separate blocks (all labels, then all values, in
        matching order but nowhere near each other in the raw text) --
        needed --psm 4 (assume a single column of variable-sized text)
        to read it in real left-to-right row order. --psm 4 was re-
        confirmed to still parse template #1 correctly too, so it's used
        for both rather than keeping two OCR passes.
  - New ocr_owner_from_doc() (below fetch_address_by_docnumber) — called
    ONLY as the last resort inside main()'s Selenium fallback loop, only
    when that loop already tried the roll lookup AND the doc-page DOM
    address AND both came back empty, and only for type NOF/TAX (APPT's
    hop-to-Deed-of-Trust path isn't covered by this yet — untested).
    Capped at MAX_OCR_FETCH per run, independent of and additional to
    MAX_DOC_FETCH, since it's a strictly-slower operation (image download
    + OCR, not just a DOM read) than the address fallback it piggybacks on.
  - fetch_address_by_docnumber() now returns a 4th value, `landed` — True
    once the click-through to the doc's own page succeeded (independent
    of whether an address was actually found on it) — so the OCR fallback
    knows it's safe to look for a document image on the current page
    instead of guessing from the (None, None, None) address result alone,
    which was never able to distinguish "landed but blank" from "never
    landed at all" (page load error / no-results / click failure).

v1.7 changes (Deed of Trust hop for APPT address gap, closes the v1.4 TODO):
  - Live-verified 2026-08-23: an APPT doc's "Marginal References" section
    lists the Deed of Trust it's tied to (e.g. "Instrument Number: 2024012324
    DEED OF TRUST 4/15/2024"), filed in the SAME department (RP) as the
    APPT itself. Hopping to that doc number via the same
    advancedSearch/documentNumberRange mechanism and re-parsing the page
    for a Property Address closes the gap -- same pattern as Bexar's
    Notice -> Deed of Trust OCR chain, but no OCR needed here since this
    site's doc pages expose real DOM text.
  - Also found live 2026-08-23, separate from the above: recordedDateRange's
    end date must not exceed the site's own "Certified through" date (runs
    ~2 days behind real today) or the search returns "No Results Found"
    even for a document that unambiguously exists and falls well inside the
    range -- confirmed by bisecting a known-good doc (2024012324) between
    end=today (fails) and end=today-2d (succeeds), identical query
    otherwise. fetch_address_by_docnumber's single-doc lookups now use a
    3-day safety buffer on the end date instead of TODAY exactly.

v1.4 changes (fixed the actual search mechanism, not just its scope):
  - v1.3's fetch_address_by_docnumber() still had a 100% failure rate even
    after covering the full backlog -- confirmed live 2026-08-20 via the
    site's own Advanced Search UI that searchType=quickSearch is a
    keyword/party-name search, not an exact document-number lookup. It
    returns "No Results" for every doc number regardless of validity.
    doc_number itself was never wrong (unlike the analogous Bexar bug) --
    only the URL was. Real mechanism: searchType=advancedSearch with
    documentNumberRange as a JSON array (found in the "Single Document
    Numbers" Advanced Search field). Verified end-to-end against a real
    doc (2026026641) -- exact match. Also fixed row.click() on the <tr>
    not triggering navigation -- needs a click on td.col-3 specifically.
  - Real, structural limit found in the same investigation: APPT
    (Appointment of Substitute Trustee) documents genuinely have no
    Property Address field on the source page itself ("No property
    address found") -- this isn't a bug, TX law doesn't require this
    document type to state the property location. A Marginal Reference
    on the doc links to the actual Deed of Trust, which likely does have
    it -- a same-pattern second hop (like Bexar's Notice -> Deed of Trust
    OCR chain) would close this, not yet built.

v1.3 changes (address fallback now covers the backlog, not just new leads):
  - Confirmed via data audit 2026-08-20: 100/278 records missing address,
    100% of them type=APPT. Root cause: the v1.2 fallback only ever ran
    against all_new (this run's brand-new leads) and only for type
    NOF/TAX -- APPT was never included, and source_url (which the old
    fallback depends on) is stripped from every record before saving, so
    it can't be used on anything from a previous run either. Existing
    backlog leads were structurally unreachable no matter how many runs
    passed. Same bug shape as the Bexar scraper's loan_amount/_source_url
    issue fixed the same day.
  - REPLACED fetch_address_by_click() (source_url + same-run only) with
    fetch_address_by_docnumber() -- looks up any doc number directly via
    quickSearch (scoped to its filing department, NOF/TAX=FC, APPT=RP),
    so it works on ANY record regardless of type or age. The Selenium
    fallback loop now runs against the full backlog (existing + new),
    not just this run's new leads.

v1.2 changes (address fallback rewrite):
  - Confirmed via DOM inspection (Aug 3 session): PublicSearch's FC results
    table has NO href, NO data-id, NO static identifier anywhere in the row
    HTML. It's a pure React SPA — the internal doc ID only exists in JS
    state and appears in the URL after a client-side route change from a
    row click. The old /doc/(\\d+) href-scraping fallback (v1.1) could
    never have worked; it silently found nothing on every run.
  - REPLACED fetch_doc_address() (broken href-based) with
    fetch_address_by_click() — reloads the exact results page a row came
    from (stored per-record as _source_url during scraping), locates that
    row by its visible doc number, clicks it, waits for the /doc/ route
    change, then pulls the address out of the doc page header. Works
    regardless of how the site stores its internal IDs.
  - ps_doc_id field kept for backward JSON compatibility but no longer
    populated (the href it looked for doesn't exist) — _source_url is
    the new mechanism, stripped from records before saving to keep
    records.json clean.

v1.1 changes (address fix):
  - FC/NOF/TAX leads were getting 0/N addresses because PROPERTY ADDRESS
    column contains a legal description ("LAMAR PARK SECTION 1 LOT 2"),
    not a street address. Direct-address regex correctly skipped these
    (working as intended) — but roll enrichment was ALSO failing because
    it required an exact string match against nueces_lookup.csv.gz, and
    county rolls abbreviate differently than PublicSearch (SEC vs SECTION,
    BLK vs BLOCK, etc).
  - NEW: parse_legal_components() extracts (subdivision name signature,
    lot, block, section) independent of abbreviation/word order, and
    load_lookup()/enrich_from_lookup() match on that signature.
  - FIXED: NameError in scrape_code_enforcement (undefined `case_id` var).

v1.0 changes:
  - Fresh build, no dependency on Bexar scraper
  - Legal description matching against appraisal roll lookup CSV
  - Auto-purge past auction leads on every run
  - Code enforcement from CC open data
  - Score: base + auction urgency + absentee + LLC flag + coastal zip bonus
"""

import csv
import gzip
import html
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ── Selenium ──────────────────────────────────────────────────────────────────
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
COUNTY            = "nueces"
PUBLICSEARCH_BASE = "https://nueces.tx.publicsearch.us"
RECORDS_PATH      = Path("dashboard/records.json")
LOOKUP_PATH       = Path("scraper/nueces_lookup.csv.gz")
SCRAPE_DAYS       = 365   # extended for initial Nueces catchup        # rolling window
AGED_DAYS         = 60        # leads older than this = aged
ON_MARKET_STATUSES      = {"FOR_SALE", "PENDING"}
# 2026-08-21: bexar-leads hit a hard Realtor.com AuthenticationError wall
# after ~27 consecutive homeharvest requests in one run that never
# recovered. Keeping the combined per-run total (fetch + refresh) well
# under that.
ON_MARKET_FETCH_LIMIT   = 20   # max never-checked leads to look up per run
ON_MARKET_REFRESH_DAYS  = 7    # re-check a lead's market status at most this often
ON_MARKET_REFRESH_LIMIT = 10   # max already-checked leads to re-check per run
TODAY             = datetime.now(timezone.utc)
TODAY_NAIVE       = datetime.now()

# Cap on Selenium doc-page fetches per run (address fallback) — keeps runtime bounded
MAX_DOC_FETCH     = 60

# Cap on OCR fallback attempts per run (image download + OCR is much slower
# than a plain DOM read, and repeated rapid doc-image fetches in the same
# session tripped a temporary block during manual testing 2026-09-24 — keep
# this conservative until a real run's behavior is observed).
MAX_OCR_FETCH     = 10

# Coastal Corpus Christi ZIP codes — premium distress signal
COASTAL_ZIPS = {
    "78401","78402","78403","78404","78405","78406","78407","78408",
    "78409","78410","78411","78412","78413","78414","78415","78416",
    "78417","78418","78419"
}

# Entity keywords — LLC/Corp flag
ENTITY_KW = [
    "LLC","L.L.C","INC","CORP","LTD","TRUST","HOLDINGS","PARTNERS",
    "GROUP","COMPANY"," CO ","BANK","ASSOC","INVESTMENTS","PROPERTIES"
]

# CC Code Compliance open data endpoint
CC_CODE_URL = (
    "https://opendata.arcgis.com/datasets/"
    "b8a8b8f8b8f8b8f8b8f8b8f8b8f8b8f8_0.geojson"
)

# ── Helpers ───────────────────────────────────────────────────────────────────
def is_entity(name):
    if not name:
        return False
    u = name.upper()
    return any(k in u for k in ENTITY_KW)

def is_coastal(zip_code):
    return (zip_code or "")[:5] in COASTAL_ZIPS

def normalize_legal(s):
    if not s:
        return ""
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s.upper().strip())

# ── Legal description signature matching (v1.1) ───────────────────────────────
# v2.2: raw PublicSearch legal-description text carries unescaped HTML
# entities (e.g. "&AMP;" instead of "&") and at least one real abbreviation
# variant missing its trailing letter ("BLOC" instead of "BLOCK" -- confirmed
# live 2026-09-24 on a real KING'S CROSSING filing). Both silently corrupted
# the subdivision-name signature (the stray "AMP"/"BLOC" tokens became part
# of name_sig instead of being recognized/stripped), which broke otherwise-
# exact matches against the appraisal roll -- confirmed live: "BELAIRE PARK-
# LOTS 15 &AMP; 16, BLOCK 4" and "FLOUR BLUFF POINT-LOTS 5 &AMP; 6, BLOCK 4"
# both went from a dead MISS to a clean roll match (real owner+address) once
# the entity was unescaped before parsing.
#
# v2.3: bigger find, same investigation -- the appraisal roll's OWN
# legal_desc field uses "BK" (no L) as a block abbreviation on 24,152 of
# 156,240 rows (~15%), which BLOCK_NUM_RE never matched at all. This meant
# _resolve_sig_candidates() silently rejected the one genuinely-correct
# candidate as "no block match" on any lookup that landed on one of these
# rows, even with a perfect subdivision+lot hit -- confirmed live on
# "FLOUR BLUFF POINT LT 5 BK 4" (the real HAYNES ROGER M ET UX record),
# which sat unmatched among 9 same-lot candidates in other blocks purely
# because its own block never registered as a value to compare against.
LOT_RE       = re.compile(r"\bL(?:OT[S]?|T)\.?\s*([0-9A-Z\-]+)")
BLOCK_NUM_RE = re.compile(r"\b(?:BL(?:OCK|OC|K)|BK)\.?\s*([0-9A-Z\-]+)")
SECTION_RE   = re.compile(r"\bSEC(?:TION)?\.?\s*([0-9A-Z\-]+)")

# Strips a trailing "<city> TX <zip>" tail off a PublicSearch address cell
# that has no LOT/BLOCK subdivision suffix to truncate at instead. Anchored
# on a known street-type suffix word (not a generic greedy word-match) so a
# multi-word city like "CORPUS CHRISTI" doesn't get partially eaten into the
# street part -- see 2026-10-01 note where that happened.
_STREET_SUFFIX = (r"(?:ST|STREET|AVE|AVENUE|DR|DRIVE|LN|LANE|RD|ROAD|BLVD|BOULEVARD|"
                   r"CT|COURT|CIR|CIRCLE|WAY|PL|PLACE|TRL|TRAIL|LOOP|PKWY|PARKWAY|"
                   r"HWY|HIGHWAY|XING|CROSSING|BND|BEND|PASS|RUN|CV|COVE|PT|POINT|"
                   r"TER|TERRACE|SQ|SQUARE|ROW|WALK|PATH|VW|VIEW|RDG|RIDGE|GLN|GLEN|"
                   r"MDWS|MEADOWS|HOLW|HOLLOW|VLG|VILLAGE|CRK|CREEK|PARK)")
CITY_ZIP_TAIL_RE = re.compile(
    r"^(\d+\s+[A-Z0-9]+(?:\s+[A-Z0-9]+)*?\s+" + _STREET_SUFFIX + r")\b"
    r"(?:\s+[A-Z0-9 ]+)?\s+TX\s+\d{5}(?:-\d{4})?\s*$"
)

LEGAL_NOISE_WORDS = {
    "SUBDIVISION","SUBD","ADDITION","ADDN","ADD","UNIT","PHASE","PH",
    "REPLAT","AMENDED","AMD","CORRECTING","CORRECTION","CORR","PLAT",
    "OF","THE","AN","A","AND","INST",
    "NO","NUMBER","RECORDED","VOL","VOLUME","PG","PAGE",
    # 2026-12-02: the roll labels shared-ownership rows "UNDIV INT IN BLK 1
    # LOT 2"; those extra tokens broke the name signature vs the notice's
    # plain "GEORGE ESTATES LOT 2 BLOCK 1" (live miss on 12/2).
    "UNDIV","UNDIVIDED","INT","INTEREST","UND"
}

def _alt_lot_block(v):
    """Notices sometimes write 'L22' / 'B1' where the roll writes '22' / '1'
    (DELLWOOD- LOT L22, BLOCK B1 vs roll 'DELLWOOD BLK 1 LOT 22'). Return the
    value plus its letter-prefix-stripped form so both are tried."""
    if not v:
        return [None]
    out = [v]
    m = re.fullmatch(r"[A-Z](\d+[A-Z]?)", v)
    if m:
        out.append(m.group(1))
    return out

def _strip_glued_sale_date(legal, sale_date):
    """The county listing cell sometimes runs the sale date straight onto the
    legal text ('...BLOCK 20' + '1/05/2027' -> 'BLOCK 201052027'). Remove the
    date digits (with or without leading zeros) from the end of the legal."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", (sale_date or "").strip())
    if not m or not legal:
        return legal
    mo, da, yr = m.groups()
    # 2026-12-03: zero-padded month FIRST. With "01/05/2027" the unpadded tail
    # "1052027" also matched and ate one digit too many ("BLOCK 2"+"01052027"
    # became "BLOCK 20"), sending CARVER lot 22 to the wrong block.
    for tail in (f"{mo}{da}{yr}", f"{int(mo)}{da}{yr}", f"{int(mo)}{int(da)}{yr}"):
        if legal.endswith(tail) and len(legal) > len(tail):
            return legal[: -len(tail)].rstrip()
    return legal

def parse_legal_components(s):
    """
    Extract (subdivision_name_signature, lot, block, section) from a legal
    description, independent of abbreviation style (SEC vs SECTION, BLK vs
    BLOCK), punctuation, or word order. Used to match PublicSearch's legal
    description text against the county roll's legal_desc field, which are
    almost never formatted identically even for the same parcel.
    """
    s = html.unescape(s or "").upper()
    # 2026-10-01: strip apostrophes WITHOUT leaving a gap, before the
    # generic punctuation strip below turns them into a space. The roll
    # spells possessive subdivision names without an apostrophe at all
    # ("KINGS CROSSING"), but a notice spelling it "KING'S CROSSING"
    # used to have the trailing "S" orphaned into its own 1-character
    # token and dropped (len<3 filter) -- sig ended up {KING, CROSSING}
    # vs the roll's {KINGS, CROSSING}, a dead mismatch despite being the
    # same subdivision. Confirmed live against the real roll data.
    s = s.replace("'", "").replace("’", "")
    s = re.sub(r"(?<=\d)-(?=[A-Z](?:\W|$))", "", s)   # "6-A" -> "6A" (2026-12-03)
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # 2026-12-02: the roll abbreviates PARK as PK ("WINDSOR PK 4 LT 19 BK 26"),
    # which left the name signature {WINDSOR} vs the notice's {WINDSOR, PARK}.
    s = re.sub(r"\bPK\b", "PARK", s)

    lot = None
    m = LOT_RE.search(s)
    if m:
        lot = m.group(1).strip("-").replace("-", "")
        # 2026-12-03: a truncated "LOT, BLOCK 25" cell captured the word BLOCK
        # as the lot number; and the roll writes "LT 6-A" where notices say
        # "LOT 6A" -- compare lots with hyphens removed.
        if lot in ("BLOCK", "BLK", "BK", "UNIT", "SEC", "SECTION", "AND"):
            lot = None

    block = None
    m = BLOCK_NUM_RE.search(s)
    if m:
        block = m.group(1).strip("-")

    section = None
    m = SECTION_RE.search(s)
    if m:
        section = m.group(1).strip("-")

    # Strip the LOT/BLOCK/SECTION phrases out, whatever's left is the
    # subdivision name — turn it into an order-independent token set.
    name_part = s
    name_part = LOT_RE.sub(" ", name_part)
    name_part = BLOCK_NUM_RE.sub(" ", name_part)
    name_part = SECTION_RE.sub(" ", name_part)
    tokens = [t for t in name_part.split() if len(t) >= 3 and t not in LEGAL_NOISE_WORDS]
    name_sig = frozenset(tokens)

    return name_sig, lot, block, section

def parse_sale_date(raw):
    if not raw:
        return None, None
    raw = raw.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%Y"):
        try:
            dt = datetime.strptime(raw, fmt)
            days = (dt - TODAY_NAIVE).days
            return raw, days
        except ValueError:
            continue
    return raw, None

def days_until_sale(sale_date_str):
    if not sale_date_str:
        return None
    _, days = parse_sale_date(sale_date_str)
    return days

def score_record(rec):
    s = 0
    if rec.get("address"):    s += 3
    if rec.get("owner"):      s += 3
    if rec.get("type") == "TAX": s += 2
    if rec.get("absentee"):   s += 2
    if rec.get("sale_date"):  s = min(s + 1, 10)
    if rec.get("is_coastal"): s = min(s + 1, 10)
    if rec.get("is_entity"):  s = min(s + 1, 10)
    if rec.get("source") == "code_enforcement":
        s += 1
        if rec.get("ce_status", "").upper() == "OPEN":
            s += 1
    s += rec.get("tenure_score_bonus", 0)
    return min(s, 10)

def years_owned_from_sale_date(raw):
    """
    Parse a roll sale_date (sl_dt) into years-owned. CAD exports vary in
    format (YYYYMMDD, MM/DD/YYYY, YYYY-MM-DD) so try the common ones.
    Returns None if unparseable/blank.
    """
    if not raw:
        return None
    raw = raw.strip()
    for fmt in ("%Y%m%d", "%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y"):
        try:
            dt = datetime.strptime(raw, fmt)
            years = (TODAY_NAIVE - dt).days / 365.25
            return round(years, 1) if years >= 0 else None
        except ValueError:
            continue
    return None

def tenure_bonus(yrs):
    if yrs is None: return 0
    if yrs >= 15:   return 15
    if yrs >= 10:   return 10
    if yrs >= 5:    return 5
    return 0

def filed_within_window(date_str, days=SCRAPE_DAYS):
    if not date_str:
        return True
    try:
        parts = date_str.strip().split("/")
        if len(parts) == 3:
            dt = datetime(int(parts[2]), int(parts[0]), int(parts[1]))
        elif len(parts) == 2:
            dt = datetime(int(parts[1]), int(parts[0]), 1)
        else:
            return True
        return (TODAY_NAIVE - dt).days <= days
    except Exception:
        return True

def auction_passed(sale_date_str):
    # 2026-09-01: was comparing against TODAY_NAIVE (UTC, the GitHub
    # Actions runner's clock) and a date vs a full datetime -- confirmed
    # live in bexar-leads this purged 418 leads (158 already in Jarvis)
    # the instant UTC crossed midnight into a sale date, hours before
    # that date even started in Central time, let alone before the
    # actual auction (which runs mid-morning to afternoon). Compare
    # Central-time calendar dates only, so a lead isn't purged until the
    # day AFTER its auction.
    if not sale_date_str:
        return False
    try:
        from zoneinfo import ZoneInfo
        parts = sale_date_str.strip().split("/")
        if len(parts) == 3:
            dt = datetime(int(parts[2]), int(parts[0]), int(parts[1]))
            today_central = datetime.now(ZoneInfo("America/Chicago")).date()
            return dt.date() < today_central
    except Exception:
        pass
    return False

# v2.2 added a TOO_SOON_TO_WORK_DAYS auto-purge here ("if we haven't worked
# them by now, it's too late" -- user's own words, 2026-08-26). REMOVED
# 2026-09-30 per explicit updated instruction: leads should not be purged
# until the day after their own auction date (auction_passed() above
# already does exactly that), not some days-before-auction cutoff. A
# calendar-date bug in this function's threshold check had also just
# deleted an entire county's near-term auction wave a day early, which is
# what prompted revisiting the policy itself rather than just the bug.
# Dashboard cleanup of unworked near-auction leads is now a manual task,
# not an automatic one -- see [[feedback_no_auto_purge_before_auction]].

def get_driver():
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1280,900")
    # 2026-08-20: the old UA string was truncated -- "...AppleWebKit/537.36"
    # with nothing after it, which no real browser ever sends. Confirmed
    # live: fetch_address_by_docnumber()'s exact URL+click flow works
    # perfectly in an interactive browser but fails 100% of the time in
    # this headless session (same doc, same URL, same click target) --
    # strong sign the site is treating this session differently, and a
    # UA that's an obvious automation tell is the most likely reason.
    # Using a complete, current, realistic Chrome UA plus the standard
    # navigator.webdriver-hiding flags instead.
    opts.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    )
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    svc = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=svc, options=opts)
    driver.execute_cdp_cmd(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
    )
    return driver

# ── Doc-page address fallback (v1.2 — click-through) ──────────────────────────
# Matches a header line like "2522 WIDGEON DR CORPUS CHRISTI TX 78410"
DOC_ADDR_LABEL_RE = re.compile(r"Property\s*Address[:\s]*([0-9][^<\n]{5,90})", re.IGNORECASE)
DOC_ADDR_GENERIC_RE = re.compile(
    r"(\d{1,6}\s+[A-Z0-9.\-\/ ]{3,40}?)\s+([A-Z][A-Z .]{2,25}?)\s+TX\s+(\d{5})"
)
# Matches a Marginal References entry like "Instrument Number: 2024012324
# DEED OF TRUST 4/15/2024" (whitespace-normalized page text) -- used to hop
# from an APPT doc (no address field) to the Deed of Trust it references,
# which does have one.
DEED_OF_TRUST_REF_RE = re.compile(
    r"Instrument\s+Number:\s*(\d+)\s+DEED\s+OF\s+TRUST", re.IGNORECASE
)

def _parse_address_from_current_page(driver, doc_number):
    """
    Shared by both address-fallback paths below -- assumes the driver has
    already landed on a /doc/<id> page and just pulls the address out of it.
    Returns (street, city, zip) or (None, None, None).
    """
    landed_url = driver.current_url
    text_plain = re.sub(r"<[^>]+>", " ", driver.page_source)
    text_plain = re.sub(r"\s+", " ", text_plain)

    # Prefer a labeled "Property Address" block if the page has one
    m = DOC_ADDR_LABEL_RE.search(text_plain)
    if m:
        m2 = DOC_ADDR_GENERIC_RE.search(m.group(1) + " TX 00000")
        if m2:
            return m2.group(1).strip(), m2.group(2).strip(), m2.group(3).strip()

    # Otherwise scan the whole page for a street/city/TX/zip pattern
    for m in DOC_ADDR_GENERIC_RE.finditer(text_plain):
        street, city, zipc = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
        if zipc.startswith("78"):  # sanity check — South Texas zip
            return street, city, zipc

    # Nothing matched — log exactly what we landed on so this is
    # debuggable from the Action log instead of a silent 0/N.
    snippet = text_plain[:400]
    log.warning(
        f"  address-fallback: doc {doc_number} landed on {landed_url} "
        f"but no address pattern matched. Page text starts: {snippet!r}"
    )
    return None, None, None


# department a doc number was originally filed under -- quickSearch results
# seem to be scoped by department, so an APPT (RP) doc number won't show up
# in an FC-scoped search and vice versa.
DEPT_BY_TYPE = {"NOF": "FC", "TAX": "FC", "APPT": "RP"}


# v2.7: ported verbatim from bexar-leads/scraper/fetch.py's login_publicsearch()
# (v28.39 there) -- same platform, same fix for the same quickSearch-needs-auth
# symptom. Called once before the address-fallback loop below.
def login_publicsearch(driver):
    from selenium.webdriver.common.by import By

    email    = os.environ.get("CLERK_EMAIL", "")
    password = os.environ.get("CLERK_PASSWORD", "")
    if not email or not password:
        log.warning("No CLERK_EMAIL/CLERK_PASSWORD — skipping login")
        return False
    try:
        driver.set_page_load_timeout(20)
        driver.get(f"{PUBLICSEARCH_BASE}/signin")
        time.sleep(4)
        log.info(f"Login page title: {driver.title} | url: {driver.current_url}")

        email_el = None
        for sel in ["input[type='email']", "input[name='email']",
                    "input[name='username']", "input[placeholder*='mail']",
                    "input[placeholder*='ser']"]:
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                if els:
                    email_el = els[0]
                    break
            except Exception:
                pass

        if not email_el:
            return False

        email_el.clear()
        email_el.send_keys(email)

        pass_el = None
        for sel in ["input[type='password']", "input[name='password']"]:
            try:
                els = driver.find_elements(By.CSS_SELECTOR, sel)
                if els:
                    pass_el = els[0]
                    break
            except Exception:
                pass

        if not pass_el:
            return False

        pass_el.clear()
        pass_el.send_keys(password)

        submitted = False
        for sel in ["button[type='submit']", "input[type='submit']", "button"]:
            try:
                btns = driver.find_elements(By.CSS_SELECTOR, sel)
                for btn in btns:
                    txt = (btn.text or "").lower()
                    if any(x in txt for x in ["sign in", "login", "log in", "submit", ""]):
                        btn.click()
                        submitted = True
                        break
            except Exception:
                pass
            if submitted:
                break

        if not submitted:
            pass_el.submit()

        time.sleep(4)
        if "login" not in driver.current_url.lower():
            log.info("PublicSearch login OK")
            return True
        return False
    except Exception as e:
        log.warning(f"PublicSearch login error: {e}")
        return False


# v2.9: the real root cause of the 0/60 docnumber-fallback and the main
# FC/RP pagination stalling at page 1 despite large total-result counts --
# found by reading a competitor's working Bexar scraper on GitHub
# (Sellmyhousefast247/Bexar-leads, same PublicSearch platform). PublicSearch
# is a React SPA: navigating from one results URL to another can show a
# BRIEF transient state (zero rows, sometimes even a flash of "No Results")
# before the real async data finishes loading, especially under back-to-
# back automated navigations with no human-speed pauses between them. This
# file's wait logic (like login_publicsearch did independently) trusted the
# FIRST signal it saw -- that transient flash reads identically to a
# genuine empty result, so it was concluding "no results" for docs/pages
# that actually had data. Login was a red herring: re-tested live
# 2026-10-01 and login succeeded but the very next lookup still failed the
# same way, which only makes sense if the real bug is this race, not auth.
# Fix, ported from that competitor's code: (1) hard-reset to about:blank
# before each navigation so the SPA's client-side router can't carry state
# across the "navigation" the way it might with a same-origin soft route
# change, (2) don't trust a result until the table's row count has been
# stable (unchanged) for >=600ms, (3) only trust an empty result once BOTH
# "No Results Found" AND "Suggestions:" are present -- live-verified
# 2026-10-01 that a genuine empty page always shows both together here.
_RESULTS_STABLE_WINDOW = 0.6


def _wait_for_stable_results(driver, timeout=40):
    """Returns "rows", "empty", or "timeout" -- see v2.9 note above."""
    deadline = time.time() + timeout
    last_count = -1
    stable_since = None
    while time.time() < deadline:
        try:
            count = len(driver.find_elements(By.XPATH, "//table//tbody//tr"))
        except Exception:
            count = 0
        if count > 0:
            if count == last_count:
                if stable_since is not None and time.time() - stable_since >= _RESULTS_STABLE_WINDOW:
                    return "rows"
            else:
                last_count = count
                stable_since = time.time()
        else:
            last_count = -1
            stable_since = None
            try:
                body_text = driver.find_element(By.TAG_NAME, "body").text
            except Exception:
                body_text = ""
            if "No Results Found" in body_text and "Suggestions:" in body_text:
                return "empty"
        time.sleep(0.3)
    return "timeout"


def fetch_address_by_docnumber(driver, doc_number, department, timeout=40, _hop=False):
    """
    v1.3: address fallback for the BACKLOG, not just this run's new leads.
    fetch_address_by_click() only works when source_url is still in memory
    (same-run leads only) -- confirmed via the address-fill audit 2026-08-20:
    100/278 Nueces records missing address, ALL type=APPT, because the old
    fallback loop only ever considered NOF/TAX and only ever ran against
    all_new, never the existing backlog. This looks the doc number up
    directly via quickSearch instead of replaying a stored results-page URL,
    so it works for ANY doc number regardless of type or when it was first
    scraped -- same fix pattern already proven on the Bexar scraper's
    goto_doc_by_docnumber() for the analogous loan_amount backlog problem.

    v1.7: _hop=True marks this call as the recursive Deed-of-Trust follow-up
    (see below) so it can't chain a second time even if that doc also has a
    Marginal Reference of its own -- one hop only.

    v2.4: now returns a 4th value, `landed` -- True once the click-through
    to the doc's own page succeeded, regardless of whether an address was
    found on it. Needed so callers (specifically the OCR fallback in
    main()) can tell "landed on the doc page but it's genuinely blank"
    apart from "never landed at all" -- the 3-tuple alone collapsed both
    into the same (None, None, None).
    Returns (street, city, zip, landed).
    """
    if not doc_number:
        return None, None, None, False
    # v2.5: REPLACED the v1.4 advancedSearch+documentNumberRange mechanism --
    # confirmed dead 2026-09-24. Audited every "no results" doc from the
    # last several CI runs (0/60 addresses recovered, every run, going back
    # to at least 9/22) against the live site directly: doc 2024012324
    # (a real, confirmed-existing Deed of Trust -- SHAPIRO CASIMIERA ->
    # DFLC INC, findable through the site's own normal Quick Search box)
    # returns ZERO results through advancedSearch+documentNumberRange even
    # with today's exact "Certified through" date (no lag at all right
    # now -- the v1.7 "runs 1-2 days behind" assumption is also stale).
    # The mechanism that DOES work is the one the v1.4 note above rejected
    # -- searchType=quickSearch&searchValue=<doc_number> -- re-tested
    # 2026-09-24 with FRESH driver sessions (no shared cookies/state) on
    # 10 of the exact doc numbers a real CI run had just failed on: 10/10
    # landed successfully, vs 0/10 for advancedSearch on the same docs in
    # the same conditions. Whatever the v1.4 finding was measuring back on
    # 8/20, quickSearch is unambiguously an exact document-number match
    # today, not a fuzzy keyword search. keywordSearch=false and
    # searchOcrText=false mirror exactly what the site's own Quick Search
    # UI sends (confirmed by reading window.location.href after a real UI
    # search), rather than guessed-at params.
    #
    # v2.6: the v2.5 same-day end date was itself a bug, not a fix -- a run
    # that starts right after UTC midnight has TODAY (datetime.now(utc))
    # already on the next calendar day while Nueces's own "Certified
    # through" date (Central Time) is still on the previous one. Confirmed
    # live: the 2026-09-25T00:20 UTC run (still 2026-09-24 evening in
    # Central) searched with end date 20260925 and got 0/60 -- one day
    # past what the site had certified, reproducing the exact "end date
    # exceeds Certified through -> No Results for everything" failure the
    # original v1.7 note described. quickSearch itself is still the right
    # mechanism (see above) -- this was purely the date math regressing
    # when the v1.7 buffer got dropped. Back to a buffer, sized past the
    # UTC/Central gap (up to ~6 hours) plus the certification lag observed
    # varying between same-day and ~2 days behind across this file's
    # history -- 2 days covers both with room to spare.
    today_str = (TODAY - timedelta(days=2)).strftime("%Y%m%d")
    url = (
        f"{PUBLICSEARCH_BASE}/results"
        f"?department={department}"
        f"&keywordSearch=false"
        f"&recordedDateRange=18000101%2C{today_str}"
        f"&searchOcrText=false"
        f"&searchType=quickSearch"
        f"&searchValue={doc_number}"
    )
    # v1.5 diagnostics: the v1.4 fix was verified end-to-end in an
    # interactive browser but still failed 100% of the time in the actual
    # headless GitHub Actions run -- same URL, same doc, same click target.
    # Splitting this into separately-caught stages so the next real run's
    # log says exactly which step failed (page load? table never appeared?
    # click didn't navigate?) instead of one blank "Message: " for the
    # whole function, which told us nothing about where it was actually
    # breaking.
    try:
        driver.get("about:blank")
    except Exception:
        pass
    try:
        driver.get(url)
    except Exception as e:
        log.warning(f"  docnumber-fallback [{doc_number}]: page load failed: {e}")
        return None, None, None, False

    state = _wait_for_stable_results(driver, timeout)
    if state == "empty":
        log.info(f"  docnumber-fallback [{doc_number}]: no results for this doc number")
        return None, None, None, False
    elif state == "timeout":
        log.warning(f"  docnumber-fallback [{doc_number}]: results table never appeared "
                    f"(url={driver.current_url!r}, title={driver.title!r})")
        try:
            src = driver.page_source
            log.warning(f"  docnumber-fallback [{doc_number}]: page_source len={len(src)} "
                        f"snippet={src[:800]!r}")
        except Exception as e2:
            log.warning(f"  docnumber-fallback [{doc_number}]: could not read page_source: {e2}")
        return None, None, None, False
    time.sleep(1)

    try:
        # v1.4: row.click() on the <tr> itself doesn't trigger the site's
        # row-navigation handler -- confirmed the row only navigates when a
        # data cell (td.col-3, first real column after the checkbox/icon
        # columns) is clicked directly, same pattern already used elsewhere
        # in this file for the main chunk-scrape table.
        cell = driver.find_element(By.CSS_SELECTOR, "td.col-3")
        cell.click()
        WebDriverWait(driver, timeout).until(EC.url_contains("/doc/"))
    except Exception as e:
        log.warning(f"  docnumber-fallback [{doc_number}]: click-through to /doc/ failed "
                    f"(url={driver.current_url!r}): {e}")
        return None, None, None, False
    time.sleep(1.5)

    # Landed on the real doc page from here on, whatever the address
    # parse below finds (or doesn't) -- see v2.4 docstring note.
    result = _parse_address_from_current_page(driver, doc_number)
    if result != (None, None, None) or _hop:
        return result + (True,)

    # v1.7: APPT docs genuinely have no Property Address field of their own
    # (TX law doesn't require it for this doc type) -- fall back to the
    # Deed of Trust it references via Marginal References, which does.
    # Confirmed live 2026-08-23 the referenced doc sits in the same
    # department as the APPT itself.
    text_plain = re.sub(r"<[^>]+>", " ", driver.page_source)
    text_plain = re.sub(r"\s+", " ", text_plain)
    m = DEED_OF_TRUST_REF_RE.search(text_plain)
    if not m:
        return None, None, None, True
    dot_doc_number = m.group(1)
    log.info(f"  docnumber-fallback [{doc_number}]: no address on APPT page — "
             f"hopping to referenced Deed of Trust {dot_doc_number}")
    return fetch_address_by_docnumber(driver, dot_doc_number, department, timeout, _hop=True)


# ── OCR fallback (v2.4) — last resort when Parties AND Property Address are ────
# BOTH empty on the doc page's own DOM (confirmed real and not uncommon — see
# the v2.4 changelog note at the top of this file). Ported from
# dallas-leads/scraper/fetch.py's ocr_doc(), whose grantor regex family
# matched a real Nueces "Notice of [Substitute] Trustee's Sale" doc verbatim
# with zero changes. A second, more-structured "Deed of Trust Information"
# labeled-table template needed --psm 4 (reads it in real row order instead
# of all-labels-then-all-values) plus a paragraph-split extraction, and
# happened to also leak a full Property Address that Dallas's format never
# has — pulled here as a bonus when present.
OCR_GRANTOR_EXECUTED_RE = re.compile(
    r"executed\s+by\s+([A-Z][A-Za-z0-9 .,&'\-]{3,80}?),?\s+securing",
    re.IGNORECASE,
)
OCR_GRANTOR_WITH_RE = re.compile(
    r"with\s+([A-Z][A-Za-z0-9 .,&'\-]{3,80}?),?\s+grantor\(?s?\)?",
    re.IGNORECASE,
)
OCR_GRANTOR_EXECUTED_PERIOD_RE = re.compile(
    r"executed\s+by\s+([A-Z][A-Za-z0-9 .,&'\-]{3,80}?)\.\s"
)
OCR_ADDR_RE = re.compile(
    r"Property\s*Address:\s*([0-9][A-Za-z0-9 .,#\-]{3,80}?)\s*\n\s*"
    r"([A-Za-z .]+?),?\s*TX\.?\s*(\d{5})",
    re.IGNORECASE,
)
OCR_KEYWORD_RE = re.compile(
    r"grantor|mortgagor|trustor|executed by|whereas", re.IGNORECASE
)


def ocr_owner_from_doc(driver, doc_number):
    """
    Assumes the driver is ALREADY sitting on a doc page that just came back
    with no address (i.e. call this only when fetch_address_by_docnumber's
    `landed` was True but its address was empty). Finds the page's scanned
    document image (an SVG <image> element, same as Dallas's site — NOT a
    plain <img>), downloads it using the driver's own session cookies
    (anonymous browsing was sufficient in manual testing 2026-09-24 — no
    login step needed here, unlike Dallas), OCRs it, and tries to pull an
    owner name (and, opportunistically, a property address) out of the
    result.

    Returns (owner, street, city, zip) — any/all of these may be "".
    """
    owner, street, city, zipc = "", "", "", ""
    try:
        img = None
        for _ in range(4):
            imgs = driver.find_elements(By.CSS_SELECTOR, "svg image")
            if imgs:
                img = imgs[0]
                break
            time.sleep(2)
        if not img:
            log.info(f"  ocr-fallback [{doc_number}]: no document image found on page")
            return owner, street, city, zipc
        img_url = img.get_attribute("href") or img.get_attribute("xlink:href")
        if not img_url:
            log.info(f"  ocr-fallback [{doc_number}]: image element had no href")
            return owner, street, city, zipc

        cookie_header = "; ".join(f"{c['name']}={c['value']}" for c in driver.get_cookies())
        req = urllib.request.Request(
            img_url, headers={"User-Agent": "Mozilla/5.0", "Cookie": cookie_header}
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            image_bytes = r.read()

        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp.write(image_bytes)
            tmp_path = tmp.name
        try:
            import pytesseract
            from PIL import Image
            text = pytesseract.image_to_string(Image.open(tmp_path), config="--psm 4")
        finally:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

        m = (OCR_GRANTOR_EXECUTED_RE.search(text) or OCR_GRANTOR_WITH_RE.search(text)
             or OCR_GRANTOR_EXECUTED_PERIOD_RE.search(text))
        if m:
            owner = m.group(1).strip().rstrip(".")
        else:
            # Labeled-table template: "Grantor(s):" is its own blank-line-
            # separated paragraph once OCR'd with --psm 4 — confirmed live
            # on doc 2026000499.
            for para in re.split(r"\n\s*\n", text):
                if re.match(r"\s*Grantor\(?s?\)?:", para, re.IGNORECASE):
                    val = re.sub(r"^\s*Grantor\(?s?\)?:\s*", "", para, flags=re.IGNORECASE)
                    owner = " ".join(val.split())
                    break

        addr_m = OCR_ADDR_RE.search(text)
        if addr_m:
            street = addr_m.group(1).strip()
            city = addr_m.group(2).strip()
            zipc = addr_m.group(3).strip()

        if owner:
            log.info(f"  ocr-fallback [{doc_number}]: owner recovered: {owner!r}")
        if street:
            log.info(f"  ocr-fallback [{doc_number}]: address recovered: {street!r}, {city!r} {zipc!r}")
        if not owner and not street:
            hit_lines = [ln.strip() for ln in text.splitlines() if OCR_KEYWORD_RE.search(ln)]
            diag = f"keyword lines: {hit_lines}" if hit_lines else f"(no keyword lines — first 300 chars: {text[:300]!r})"
            log.info(f"  ocr-fallback [{doc_number}]: OCR'd image but nothing matched. {diag}")
    except Exception as e:
        log.info(f"  ocr-fallback [{doc_number}]: failed (non-fatal): {type(e).__name__}: {e}")
    return owner, street, city, zipc


# ── Appraisal Roll Lookup ─────────────────────────────────────────────────────
def normalize_owner(s):
    """Normalize owner name for lookup — last name only (first word)."""
    if not s:
        return ""
    return s.upper().strip().split()[0] if s.strip() else ""

def load_lookup():
    """
    Load Nueces CAD appraisal roll lookup CSV into memory.
    Indexed by FOUR keys for maximum match rate:
      1. legal_desc — exact normalized string (fast path, rarely hits)
      2. legal_desc — (subdivision-name signature, lot) — the real fix
      3. legal_desc — subdivision-name signature alone (fallback)
      4. situs address / owner last name (unchanged from v1.0)
    """
    if not LOOKUP_PATH.exists():
        log.warning(f"Lookup CSV not found at {LOOKUP_PATH} — enrichment disabled")
        return {}, {}, {}, {}

    log.info(f"Loading lookup from {LOOKUP_PATH}...")
    lookup      = {}   # exact normalized legal_desc / situs → row
    by_sig_lot  = {}   # (name_sig, lot) → [rows]
    by_sig      = {}   # name_sig → [rows]
    by_owner    = {}   # last_name → [rows]
    count = 0
    try:
        with gzip.open(LOOKUP_PATH, "rt", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                raw_legal = row.get("legal_desc", "")

                # 1. exact normalized string
                legal = normalize_legal(raw_legal)
                if legal:
                    lookup[legal] = row
                    count += 1

                # 2 & 3. signature-based index
                name_sig, lot, block, section = parse_legal_components(raw_legal)
                if name_sig:
                    if lot:
                        by_sig_lot.setdefault((name_sig, lot), []).append(row)
                    by_sig.setdefault(name_sig, []).append(row)

                # 4. situs address
                situs = (row.get("situs_addr", "") or "").strip().upper()
                if situs and situs not in lookup:
                    lookup[situs] = row
                # 2026-10-01: the roll's situs_addr is multi-line --
                # "10521 BANDERA DR \nCORPUS CHRISTI, TX 78410" -- not
                # street-only as earlier comments here assumed. A notice's
                # own address (always a single line, no comma) can never
                # exact-match that raw string. Index the street-only
                # portion (everything before the newline/comma) too, so a
                # clean single-line street address still finds this row.
                street_only = re.split(r"[\n,]", situs)[0].strip()
                if street_only and street_only != situs and street_only not in lookup:
                    lookup[street_only] = row

                # 4. owner last name
                owner = (row.get("owner", "") or "").strip().upper()
                last = owner.split()[0] if owner.strip() else ""
                if last and len(last) >= 3:
                    by_owner.setdefault(last, []).append(row)
        log.info(
            f"Loaded {count} lookup records, {len(by_sig_lot)} sig+lot keys, "
            f"{len(by_sig)} sig-only keys, {len(by_owner)} owner name keys"
        )
    except Exception as e:
        log.warning(f"Lookup load error: {e}")
    return lookup, by_sig_lot, by_sig, by_owner

def _resolve_sig_candidates(candidates, block, lot=None):
    """
    Pick the best row out of multiple signature-match candidates.

    v1.2: candidates here come from the subdivision-name-only index (by_sig),
    used when the more specific (name, lot) index had no match for our lot.
    That means every candidate here is, by construction, for a DIFFERENT lot
    than the one we're looking for -- including when there's exactly one
    candidate. Blindly accepting a single leftover candidate silently
    cross-contaminated appraised_value/zip/owner from a sibling lot in the
    same subdivision (e.g. a multi-lot owner where lot 3A borrowed lot 1's
    $18.6M appraisal and a wrong owner name). If a candidate's own parsed
    lot is known and doesn't match ours, reject it rather than guess.
    """
    if not candidates:
        return None
    if block:
        for cand in candidates:
            _, cand_lot, cand_block, _ = parse_legal_components(cand.get("legal_desc", ""))
            if cand_block and cand_block == block and (not lot or not cand_lot or cand_lot == lot):
                return cand
    if len(candidates) == 1:
        cand = candidates[0]
        _, cand_lot, _, _ = parse_legal_components(cand.get("legal_desc", ""))
        if lot and cand_lot and cand_lot != lot:
            return None
        return cand
    # No confident tie-break and multiple candidates with no lot to
    # cross-check against -- don't guess.
    return None

# -- 2026-12-03: foreclosure-notice reader merge --------------------------------
# data/notices.json is written by county-enrich/notice_reader_local.py, which runs
# on the office PC (GitHub's runners get Cloudflare-blocked on /doc/ pages). It holds
# what was READ off each notice: street address, borrower, lender, loan amount/date,
# trustee. Fill only blanks -- never overwrite something the county data already gave.
NOTICES_PATH = Path("data/notices.json")


def apply_notice_data(records, style="nueces"):
    try:
        store = json.loads(NOTICES_PATH.read_text(encoding="utf-8")).get("notices", {})
    except Exception:
        return records
    n_addr = n_any = 0
    for r in records:
        nt = store.get(str(r.get("doc_number", "")))
        if not nt or nt.get("status") != "ok":
            continue
        touched = False
        if nt.get("address") and not (r.get("address") or "").strip():
            st = nt["address"].upper()
            city = (nt.get("city") or "").upper()
            z = nt.get("zip") or ""
            r["address"] = (f"{st} " + chr(10) + f"{city}, TX {z}" if style == "nueces" else f"{st}, {city}, TEXAS, {z}").strip()
            if city:
                r["city"] = nt["city"]
            if z:
                r["zip"] = z
            r["flags"] = list(dict.fromkeys((r.get("flags") or []) + ["ADDRESS FROM NOTICE"]))
            r["flags"] = [f for f in r["flags"] if f != "INDEX_INCOMPLETE"]
            n_addr += 1
            touched = True
        if nt.get("borrower") and not (r.get("owner") or "").strip():
            r["owner"] = nt["borrower"]
            touched = True
        for k_src, k_dst in (("lender", "lender"), ("loan_amount", "loan_amount"), ("loan_date", "loan_date"), ("trustee", "trustee")):
            if nt.get(k_src) and not r.get(k_dst):
                r[k_dst] = nt[k_src]
                touched = True
        if touched:
            r["notice_read"] = True
            n_any += 1
    if n_any:
        log.info(f"Notice data merged into {n_any} records ({n_addr} new addresses)")
    return records


def enrich_from_lookup(rec, lookup_tuple):
    """
    Enrich a record using the roll lookup. Tries, in order:
    1. Legal description — exact normalized string match
    2. Legal description — signature match (subdivision name + lot number)
    3. Legal description — signature match (subdivision name only)
    4. Situs address exact match
    5. Owner last name cross-match
    """
    if not lookup_tuple:
        return rec
    lookup, by_sig_lot, by_sig, by_owner = lookup_tuple

    result = None
    raw_legal = rec.get("legal_desc", "") or rec.get("remarks", "")

    # Strategy 1: exact legal description string match
    legal = normalize_legal(raw_legal)
    if legal and len(legal) > 5:
        result = lookup.get(legal)

    # Strategy 2/3: signature match (this is what actually fixes FC leads)
    if not result:
        name_sig, lot, block, section = parse_legal_components(raw_legal)
        if name_sig:
            candidates = by_sig_lot.get((name_sig, lot), []) if lot else []
            if candidates:
                # exact (name, lot) match -- these are all genuinely our lot
                result = _resolve_sig_candidates(candidates, block)
            elif lot:
                # fell back to name-only candidates: every one is for some
                # OTHER lot in the subdivision, so cross-check against ours.
                # 2026-12-03: only when the notice names a lot -- a lot-less
                # (truncated) legal used to "match" the first row in its block.
                candidates = by_sig.get(name_sig, [])
                result = _resolve_sig_candidates(candidates, block, lot=lot)

    # Strategy 2b (2026-12-02): retry after cleaning the notice's legal --
    # drop a sale date glued onto the end, and try lot/block with a stray
    # leading letter removed (L22 -> 22, B1 -> 1). Only runs when 2/3 missed.
    if not result and raw_legal:
        cleaned = _strip_glued_sale_date(normalize_legal(raw_legal), rec.get("sale_date", ""))
        name_sig, lot, block, section = parse_legal_components(cleaned)
        if name_sig and lot:
            for lot_try in _alt_lot_block(lot):
                cands = by_sig_lot.get((name_sig, lot_try), [])
                if not cands:
                    continue
                for block_try in _alt_lot_block(block):
                    result = _resolve_sig_candidates(cands, block_try)
                    if result:
                        break
                if result:
                    break

    # Strategy 2c (2026-12-02): name signatures differ only by EXTRA words on
    # one side (notice says "PADRE ISLAND CORPUS CHRISTI BARATARIA BAY", roll
    # says "BARATARIA BAY NO 2"; roll says "LINDALE PARK 3 W60 LT 3 ..." for a
    # part-lot row). Accept only when the smaller signature has 2+ words AND
    # lot AND block both match exactly AND exactly one distinct roll address
    # results -- otherwise leave it blank rather than guess.
    if not result and raw_legal:
        cleaned = _strip_glued_sale_date(normalize_legal(raw_legal), rec.get("sale_date", ""))
        name_sig, lot, block, section = parse_legal_components(cleaned)
        if name_sig and lot and block:
            lots, blks = set(_alt_lot_block(lot)), set(_alt_lot_block(block))
            found = {}
            for (sig, roll_lot), rows_ in by_sig_lot.items():
                if roll_lot not in lots:
                    continue
                if sig == name_sig or not (sig < name_sig or name_sig < sig):
                    continue
                if min(len(sig), len(name_sig)) < 2:
                    continue
                for cand in rows_:
                    _, _, cand_block, _ = parse_legal_components(cand.get("legal_desc", ""))
                    if cand_block in blks:
                        found[(cand.get("situs_addr", "") or "").strip().upper()] = cand
            if len(found) == 1:
                result = next(iter(found.values()))

    # Strategy 2d (2026-12-03): the roll often re-plats two notice lots into one
    # lettered lot (notice "LOT 19 & 20 BLOCK 2", roll "BLK 2 LOT 19A"). Accept
    # only when the same subdivision+block has exactly one lot that is our lot
    # number plus a single letter.
    if not result and raw_legal:
        cleaned = _strip_glued_sale_date(normalize_legal(raw_legal), rec.get("sale_date", ""))
        name_sig, lot, block, section = parse_legal_components(cleaned)
        if name_sig and lot and block and re.fullmatch(r"\d+", lot):
            found = {}
            for cand in by_sig.get(name_sig, []):
                _, cand_lot, cand_block, _ = parse_legal_components(cand.get("legal_desc", ""))
                if cand_block == block and cand_lot and re.fullmatch(lot + r"[A-Z]", cand_lot):
                    found[(cand.get("situs_addr", "") or "").strip().upper()] = cand
            if len(found) == 1:
                result = next(iter(found.values()))

    # Strategy 4: situs address exact match
    if not result:
        addr = (rec.get("address", "") or "").strip().upper()
        if addr and len(addr) > 5:
            result = lookup.get(addr)
            # 2026-10-01: backlog records saved before the scraper-side
            # extraction fix can still carry a "<street> <city> TX <zip>"
            # address (the roll only indexes the street part) -- strip a
            # trailing city/TX/zip tail and retry so already-stored bad
            # addresses get a second chance without needing a re-scrape.
            if not result:
                m = CITY_ZIP_TAIL_RE.match(addr)
                if m:
                    stripped = m.group(1).strip()
                    if stripped != addr:
                        result = lookup.get(stripped)

    # Strategy 5: owner last name cross-match with address number
    if not result:
        owner = (rec.get("owner", "") or "").strip().upper()
        last = owner.split()[0] if owner.strip() else ""
        if last and len(last) >= 3 and last in by_owner:
            candidates = by_owner[last]
            if len(candidates) == 1:
                result = candidates[0]
            elif len(candidates) <= 10:
                owner_parts = owner.split()
                for cand in candidates:
                    cand_owner = (cand.get("owner", "") or "").upper()
                    cand_parts = cand_owner.split()
                    matches = sum(1 for p in owner_parts[:2] if p in cand_parts)
                    if matches >= 2:
                        result = cand
                        break

    if not result:
        return rec

    # Apply enrichment — only fill blanks
    if not rec.get("owner") and result.get("owner"):
        rec["owner"] = result["owner"].title()

    if not rec.get("address") and result.get("situs_addr"):
        rec["address"] = result["situs_addr"].upper()

    if not rec.get("zip") and result.get("situs_zip"):
        rec["zip"] = result["situs_zip"]

    if not rec.get("city") and result.get("situs_city"):
        rec["city"] = result["situs_city"].title()

    if not rec.get("appraised_value") and result.get("appraised_value"):
        try:
            val = float(result["appraised_value"])
            if val > 0:
                rec["appraised_value"] = val
        except Exception:
            pass

    if not rec.get("absentee"):
        rec["absentee"] = result.get("absentee", "0") == "1"

    if not rec.get("is_entity"):
        rec["is_entity"] = result.get("is_entity", "0") == "1"

    # Tenure — years owned from the roll's last-sale date (free, no live API)
    if rec.get("tenure_years") is None:
        yrs = years_owned_from_sale_date(result.get("sale_date", ""))
        if yrs is not None:
            rec["tenure_years"] = yrs
            rec["tenure_score_bonus"] = tenure_bonus(yrs)
            rec["deed_date"] = result.get("sale_date", "")

    # Equity estimate — current appraised value minus what they paid.
    # Rough signal only (doesn't account for improvements/market swings since
    # purchase), but a fast way to flag high-equity motivated-seller leads.
    if not rec.get("equity_est"):
        try:
            sale_price = float(result.get("sale_price", "") or 0)
            appraised = float(rec.get("appraised_value", "") or result.get("appraised_value", "") or 0)
            if sale_price > 0 and appraised > 0:
                rec["last_sale_price"] = sale_price
                rec["equity_est"] = round(appraised - sale_price, 0)
        except Exception:
            pass

    # Coastal flag
    rec["is_coastal"] = is_coastal(rec.get("zip", ""))

    # v2.2: INDEX_INCOMPLETE only ever gets ADDED (see the Selenium fallback
    # loop below) when neither the roll lookup nor the live doc-number lookup
    # found anything at the time it was set -- nothing previously cleared it
    # on a later run where enrichment (here) succeeds after all, e.g. once
    # the HTML-entity/BLOC parsing fix above lets a signature match land.
    # Confirmed live 2026-09-24: doc 2026000520 has had a complete real
    # owner+address+$293k equity estimate since 2026-08-29 but still showed
    # the "NO INDEX DATA" warning on the dashboard because of this gap.
    if rec.get("owner") or rec.get("address"):
        flags = rec.get("flags") or []
        if "INDEX_INCOMPLETE" in flags:
            rec["flags"] = [f for f in flags if f != "INDEX_INCOMPLETE"]

    return rec

# ── PublicSearch Scraper ───────────────────────────────────────────────────────
ENTITY_FILTER_KW = [
    "LLC","L.L.C","INC","CORP","BANK","N.A.","TRUST","TRUSTEE",
    "MORTGAGE","LOAN SERVICING","SERVICER","FEDERAL","SAVINGS",
    "ASSOCIATION","DEPARTMENT","AGENCY","COMMISSIONER","JPMORGAN",
    "CHASE","WELLS FARGO","NATIONSTAR","MR COOPER","PENNYMAC",
    "NEWREZ","CALIBER","SELENE","PHH","OCWEN","SPS","BSI",
    "BARRETT DAFFIN","SUBSTITUTE TRUSTEE","AUCTION.COM",
]

def is_entity_name(name):
    if not name:
        return True
    upper = name.upper()
    return any(kw in upper for kw in ENTITY_FILTER_KW)


# ── Address sanity check ────────────────────────────────────────────────────
# 2026-08-07: same bug found and fixed in bexar-leads applies here -- the old
# addr_candidates regex only checked "starts with digits then a letter", so
# page footer/copyright text ("2026 Nueces County... All Rights Reserved.")
# can slip through as a real address since the year reads as a street number.
# Require an actual street-suffix word and reject known boilerplate phrases.
STREET_SUFFIXES = {
    "ST","AVE","DR","RD","LN","CT","CIR","BLVD","WAY","PL","TRL","PKWY",
    "HWY","LOOP","PASS","CV","PT","HLS","TRAIL","GROVE","RIDGE","CREEK",
    "LAKE","PARK","GLEN","RUN","XING","STREET","AVENUE","DRIVE","ROAD",
    "LANE","COURT","CIRCLE","BOULEVARD","PLACE","TERRACE","TER","WALK",
    "ROW","BND","BEND","VW","VIEW","COVE","MNR","MANOR","SQ","SQUARE",
}
GARBAGE_ADDRESS_KEYWORDS = [
    "RIGHTS RESERVE", "COPYRIGHT", "ALL RIGHTS", "NUECES COUNTY,",
    "CLERK OF", "GOVOS", "ACCESSIBILITY",
]

def _looks_like_address(s):
    if not s:
        return False
    upper = s.upper()
    if any(kw in upper for kw in GARBAGE_ADDRESS_KEYWORDS):
        return False
    words = re.split(r"[\s,]+", upper)
    return any(w.rstrip(".") in STREET_SUFFIXES for w in words)

def new_record(doc_number, lead_type, source="publicsearch", run_ts=None):
    return {
        "doc_number":       doc_number,
        "county":           COUNTY,
        "type":             lead_type,
        "source":           source,
        "owner":            "",
        "address":          "",
        "city":             "Corpus Christi",
        "zip":              "",
        "date_filed":       "",
        "sale_date":        "",
        "days_until_sale":  None,
        "lender":           "",
        "loan_amount":      "",
        "loan_date":        "",
        "trustee":          "",
        "appraised_value":  "",
        "legal_desc":       "",
        "remarks":          "",
        "absentee":         False,
        "is_entity":        False,
        "is_coastal":       False,
        "duplicate":        False,
        "is_new":           True,
        "score":            0,
        "flags":            [],
        "run_ts":           run_ts or TODAY.isoformat(),
        "tenure_years":     None,
        "tenure_score_bonus": 0,
        "deed_date":        "",
        "last_sale_price":  "",
        "equity_est":       "",
        "prop_id":          "",
        "ps_doc_id":        "",
        # Code enforcement fields
        "ce_case_id":       "",
        "ce_reason":        "",
        "ce_status":        "",
        "ce_category":      "",
        "opened_date":      "",
        # Dashboard fields
        "dash_has_phone":   False,
        "dash_dispo":       "new",
        "dash_notes":       "",
        "ghl_pushed":       False,
        "ghl_id":           "",
    }

def scrape_publicsearch(department, lead_type, known_docs, driver, run_ts, days=None, doc_types=None):
    """
    Generic PublicSearch scraper for Nueces County.
    department: 'FC' (foreclosures) or 'RP' (real property)
    doc_types: docTypes code (e.g. 'APPNMT' for Appointment of Substitute
               Trustee) -- required for RP, ignored for FC.
    days: optional lookback window override (defaults to SCRAPE_DAYS).
          Used by backfill_30d.py to re-pull a shorter recent window.

    v2.0: replaced quickSearch+searchValue entirely. Live-verified
    2026-08-25 via the site's own Advanced Search UI that quickSearch's
    free-text searchValue never matches anything under a document-type-
    scoped department -- confirmed for "TAX", "APPOINTMENT", and even a
    generic keyword like "SMITH" under department=FC (quickSearch only
    works against the broad, unfiltered department listing, e.g. plain
    department=RP with no other filters). This is the actual reason
    NOF/TAX/APPT all showed "0 new records" every run since at least
    2026-08-21 even after the v1.7 date-range fix and v1.9 wait-selector
    fix landed -- both were real bugs, but the query mechanism itself was
    also wrong underneath them.

    Real mechanism per department, confirmed via the Advanced Search UI:
      - FC (Foreclosures): plain listing, searchType=advancedSearch, NO
        searchValue, instrumentDateRange (not recordedDateRange -- this
        field has no "Certified through" lag; a working query used an end
        date a month past today). Table has no GRANTOR/GRANTEE at all
        (Doc Type / Recorded / Sale Date / Doc# / legal description
        mislabeled "Property Address" in the header) -- owner comes from
        enrich_from_lookup() by legal description below, not this listing.
      - RP (Land Records) needs docTypes=<code> as its own param (e.g.
        APPNMT for Appointment of Substitute Trustee) plus
        searchType=advancedSearch and recordedDateRange (3-day-buffered,
        same v1.7 fix). This table has the full GRANTOR/GRANTEE/LEGAL
        DESCRIPTION/LOT/BLOCK structure the parsing below already expects.
    """
    new_records = []
    window = days if days is not None else SCRAPE_DAYS
    cutoff = (TODAY - timedelta(days=window)).strftime("%Y%m%d")
    offset = 0
    consecutive_empty = 0
    page_num = 0
    # 2026-09-08: ported from bexar-leads after its scrape_chunk() hung
    # 1.5+ hours with no absolute page cap -- this loop has the identical
    # shape (same PublicSearch platform, same heuristic-only break
    # conditions) and the same gap. Cheap insurance even though this
    # specific county hasn't hung yet.
    MAX_PAGES = 30

    log.info(f"Scraping {department}/{doc_types or lead_type} ({lead_type})...")

    while True:
        page_num += 1
        if page_num > MAX_PAGES:
            log.warning(f"  Hit MAX_PAGES={MAX_PAGES} — stopping, rest deferred to next run")
            break
        # v2.11 (2026-10-01): the REAL fix for FC's page-2+ stall, found and
        # verified live on bexar-leads/tarrant-leads the same night. A direct
        # driver.get() to a non-zero-offset URL gets served a genuine (not
        # transient) "No Results Found" decoy page -- confirmed with the
        # strict both-markers check in _wait_for_stable_results, so v2.9's
        # "SPA-transition race" theory below was itself wrong, not just the
        # old first-signal check. Clicking the actual pagination button on
        # the already-loaded page works every time instead -- verified live
        # on THIS tenant specifically. Only wired up for FC (the mechanism
        # already proven correct for page 1); RP/APPNMT still uses the old,
        # separately-broken advancedSearch path untouched tonight -- not
        # guessing a fix for a mechanism that was never verified working.
        if department == "FC" and page_num > 1:
            try:
                next_btn = driver.find_element(By.CSS_SELECTOR, "button[aria-label='next page']")
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", next_btn)
                next_btn.click()
            except Exception as e:
                log.info(f"  Next-page button missing/unclickable: {e} — treating as end of results")
                break
        else:
            if department == "FC":
                # 2026-08-28: instrumentDateRange started returning
                # inconsistent/incomplete results for this department --
                # confirmed the identical bug live in bexar-leads (same
                # PublicSearch platform), where recordedDateRange correctly
                # returned all real records for a window that instrumentDateRange
                # returned zero for. Live-verified here too: the county site
                # shows 140 real FORECLOSURE NOTICE records recorded in the last
                # ~2 months via recordedDateRange, while this scraper had 0 NOF
                # records captured at all using instrumentDateRange (THIS WAS
                # UNDER advancedSearch -- see v2.10 below, that part of the
                # finding doesn't carry over to quickSearch).
                #
                # v2.10 (2026-10-01): the real, root-cause fix for FC's "0 new
                # records" every run this week. Xavi demonstrated his own manual
                # search live -- department=FC, searchType=quickSearch (NOT
                # advancedSearch), instrumentDateRange (NOT recordedDateRange),
                # no docTypes/searchValue -- and it returned 835 real results
                # including a lead recorded THAT DAY. The exact same URL shape
                # this file has been building (advancedSearch+recordedDateRange)
                # independently confirmed dead live in a browser the same night
                # (genuine "No Results Found" for a full-year window, zero
                # tables in the DOM) -- this was never a race condition or a
                # session/bot issue, the mechanism itself was simply wrong.
                # instrumentDateRange's end bound needs to extend into the
                # future (same requirement already documented on bexar-leads'
                # analogous doc-number lookup) -- 60 days is a safe margin.
                end_str = (TODAY + timedelta(days=60)).strftime("%Y%m%d")
                url = (
                    f"{PUBLICSEARCH_BASE}/results"
                    f"?department=FC"
                    f"&instrumentDateRange={cutoff}%2C{end_str}"
                    f"&keywordSearch=false"
                    f"&limit=50"
                    f"&offset={offset}"
                    f"&sort=desc"
                    f"&sortBy=recordedDate"
                    f"&searchType=quickSearch"
                )
            else:
                end_str = (TODAY - timedelta(days=3)).strftime("%Y%m%d")
                url = (
                    f"{PUBLICSEARCH_BASE}/results"
                    f"?department={department}"
                    f"&docTypes={doc_types}"
                    f"&recordedDateRange={cutoff}%2C{end_str}"
                    f"&keywordSearch=false"
                    f"&limit=50"
                    f"&offset={offset}"
                    f"&sort=desc"
                    f"&sortBy=recordedDate"
                    f"&searchType=advancedSearch"
                )
            log.info(f"  offset={offset}")

            try:
                driver.get("about:blank")
            except Exception:
                pass
            try:
                driver.get(url)
            except Exception as e:
                log.warning(f"  Page load failed offset={offset}: {e}")
                consecutive_empty += 1
                if consecutive_empty >= 3:
                    break
                time.sleep(5)
                continue

        state = _wait_for_stable_results(driver, 30)
        if state == "empty":
            log.info(f"  No results — stopping")
            break
        elif state == "timeout":
            try:
                src = driver.page_source
                log.warning(f"  Timeout offset={offset} (url={driver.current_url!r}, "
                            f"title={driver.title!r}) | page_source len={len(src)} "
                            f"snippet={src[:600]!r}")
            except Exception as e2:
                log.warning(f"  Timeout offset={offset}: could not read page_source: {e2}")
            consecutive_empty += 1
            if consecutive_empty >= 3:
                break
            time.sleep(5)
            continue

        src = driver.page_source
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", src, re.DOTALL | re.IGNORECASE)

        m = re.search(r"(\d[\d,]*)\s*of\s*(\d[\d,]*)\s*results?", src, re.IGNORECASE)
        if m:
            log.info(f"  Results: {m.group(0)}")

        page_recs = []
        data_row_count = 0  # v2.1: counted independent of known_docs -- see break condition below

        for row in rows:
            if re.search(r"<th|thead|DOC.TYPE|RECORDED|GRANTOR|GRANTEE|PROPERTY", row, re.IGNORECASE):
                continue

            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)
            cells = [re.sub(r"<[^>]+>", "", c).strip() for c in cells if c.strip()]
            if len(cells) < 3:
                continue

            doc_num = next((c for c in cells if re.match(r"^\d{7,10}$", c.strip())), "")
            if not doc_num:
                continue
            data_row_count += 1
            if doc_num in known_docs:
                continue

            # Nueces FC results include PROPERTY ADDRESS column
            # Format: DOC TYPE | RECORDED | SALE DATE | DOC# | PROPERTY ADDRESS | GRANTOR | GRANTEE
            property_addr = ""
            addr_candidates = [
                c for c in cells
                if re.match(r"^\d+\s+[A-Z]", c.upper())
                and len(c) > 8
                and "N/A" not in c.upper()
                and not re.match(r"^\d{7,10}$", c)
                and _looks_like_address(c)
            ]
            if addr_candidates:
                raw_addr = addr_candidates[0]
                # May contain subdivision name like "LAMAR PARK SECTION 1 LOT 2"
                # Try to extract just the street address if it has a number prefix.
                addr_m = re.match(r"^(\d+\s+[A-Z0-9 ]+?)\s+(?:LOT|BLOCK|SECTION|UNIT|APT|#).*$", raw_addr.upper())
                if addr_m:
                    property_addr = addr_m.group(1).strip()
                else:
                    # 2026-10-01: cell had no subdivision suffix to truncate at --
                    # just "<street> <city> TX <zip>", e.g. "10521 BANDERA DR
                    # CORPUS CHRISTI TX 78410" -- used to fall through with the
                    # whole city/state/zip tail still attached, confirmed live to
                    # break strategy 4's exact situs-address match against the
                    # roll (which stores street-only). A naive greedy "strip
                    # everything before TX <zip>" over-consumes on multi-word
                    # cities (eats "CORPUS" into the street); anchoring on a
                    # known street-type suffix word first avoids that.
                    city_m = CITY_ZIP_TAIL_RE.match(raw_addr.upper())
                    if city_m:
                        property_addr = city_m.group(1).strip()
                    else:
                        property_addr = raw_addr.upper()[:80]

            dates = [c for c in cells if re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", c.strip())]
            recorded_date = dates[0] if dates else ""

            # Extract sale date from remarks column
            sale_date = ""
            remarks_raw = next(
                (c for c in cells if re.search(r"(10AM|1PM|2PM|10:00|AUCTION)", c, re.IGNORECASE)),
                ""
            )
            sale_m = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", remarks_raw)
            if sale_m:
                sale_date = sale_m.group(1)
            elif len(dates) >= 2:
                # No keyword-flagged remarks cell — Nueces FC table may just list
                # the trustee sale date as a plain second date column with no
                # time/AUCTION text. Recorded date is dates[0], so take the next
                # distinct date as the sale date fallback.
                sale_date = next((d for d in dates[1:] if d != recorded_date), "")

            # Month/year from recorded date
            month, year = "", ""
            if recorded_date:
                parts = recorded_date.split("/")
                if len(parts) == 3:
                    month, year = parts[0], parts[2]

            # Grantor = owner (first non-entity name candidate)
            # 2026-08-21: added the LOT/BLOCK/SECTION/etc exclusion -- legal
            # description cells ("Padre Island Corpus Christi Ports O Call-
            # Lot 4, Block 10") weren't excluded here, so one could slip
            # through and get assigned as "owner" since it doesn't match any
            # ENTITY_FILTER_KW keyword either. Same regex already used below
            # to capture the `legal` variable.
            name_candidates = [
                c for c in cells
                if len(c) > 4
                and c not in dates
                and not re.match(r"^\d{9,12}$", c)
                and not re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", c)
                and re.search(r"[A-Za-z]{2,}", c)
                and "N/A" not in c.upper()
                and "NOTICE" not in c.upper()
                and "APPOINTMENT" not in c.upper()
                and "FORECLOSURE" not in c.upper()
                and not re.search(r"\b(LOTS?|LTS?|BLOCKS?|BLK|SECTION|SUBDIVISION|SUBD|TRACT|ABSTRACT|BUILDING|BLDG|UNIT|ADDITION|CONDOMINIUM|PHASE|APT)\b", c, re.IGNORECASE)
            ]

            grantor = ""
            for cand in name_candidates:
                if not is_entity_name(cand):
                    grantor = cand
                    break
            # 2026-08-21: removed the "first candidate as last resort" fallback
            # that used to run here. On APPT docs (Appointment of Substitute
            # Trustee), grantor/grantee are the lender and the substitute
            # trustee company -- there's no borrower name on the document at
            # all -- so when every name candidate is an entity, that fallback
            # was silently assigning the lender's name (e.g. "Rocket Mortgage
            # Llc", "Lakeview Loan Servicing Llc") as the owner. Leaving owner
            # blank here lets enrich_from_lookup() below fill it in from the
            # county tax roll instead, which has the real owner.

            # Lender = first entity name
            lender = ""
            for cand in name_candidates:
                if is_entity_name(cand) and cand != grantor:
                    lender = cand
                    break

            # Legal description from remaining cells
            legal = next(
                (c for c in cells
                 if re.search(r"\b(LOTS?|LTS?|BLOCKS?|BLK|SECTION|SUBDIVISION|SUBD|TRACT|ABSTRACT|BUILDING|BLDG|UNIT|ADDITION|CONDOMINIUM|PHASE|APT)\b", c, re.IGNORECASE)
                 and len(c) > 10),
                ""
            )

            rec = new_record(doc_num, lead_type, run_ts=run_ts)
            # Stored so the click-fallback knows which results page to reload
            # to find this row again — stripped from records before saving.
            rec["_source_url"] = url
            rec["owner"]       = grantor.title() if grantor else ""
            rec["lender"]      = lender
            rec["date_filed"]  = f"{month}/{year}".strip("/")
            rec["sale_date"]   = sale_date
            rec["legal_desc"]  = legal.upper() if legal else ""
            rec["remarks"]     = remarks_raw[:200] if remarks_raw else ""
            # Direct address from PublicSearch results table
            if property_addr:
                rec["address"] = property_addr
                rec["city"]    = "Corpus Christi"

            page_recs.append(rec)

        log.info(f"  offset={offset} | {len(page_recs)} new on page ({data_row_count} total rows)")

        for rec in page_recs:
            known_docs.add(rec["doc_number"])
            new_records.append(rec)

        # v2.1: was gating on len(page_recs) (post known_docs filter), which
        # broke pagination the moment a single already-known doc appeared on
        # a page -- e.g. a 50-row page with 49 new + 1 known looked like "49
        # < 50, must be the last page" and stopped, even though 694 total
        # records existed for the query and offset=50+ was never fetched.
        # Confirmed live 2026-08-25 on the first real run after the v2.0
        # mechanism fix: NOF page 1 returned exactly this (49 new, 1 known)
        # and silently gave up instead of continuing into the backlog.
        # Gate on the raw row count instead -- a full 50-row page always
        # means more pages may exist, regardless of how many were new.
        if data_row_count == 0:
            consecutive_empty += 1
        else:
            consecutive_empty = 0

        if consecutive_empty >= 2 or 0 < data_row_count < 50:
            break

        offset += 50
        time.sleep(1.5)

    log.info(f"{department}/{doc_types or lead_type}: {len(new_records)} new records")
    return new_records

# ── Code Enforcement Scraper ──────────────────────────────────────────────────
def scrape_code_enforcement(known_docs, run_ts):
    """
    DISABLED 2026-08-10 — call site above now short-circuits to [] before this
    ever runs. Left in place in case a real endpoint shows up later.

    Confirmed dead end, checked 2026-08-10:
    - Layer 43 on this FeatureServer is named "NCad_Parcels" but its actual
      schema (fetched live) is only OBJECTID/AREA/PERIMETER/COUNTIES_/CODE/
      NAME/ZONE/Shape__Area/Shape__Length — a boundary/zone layer, not
      property-level parcel data. None of the outFields this function asks
      for (PROP_ID, situs_disp, file_as_na, addr_zip, addr_city, appraised_,
      state_cd) exist on it, hence the permanent 400.
    - CC_CODE_URL above (the geojson constant) is a dead placeholder — that
      hash isn't a real ArcGIS dataset id and nothing in this file uses it.
    - Searched ArcGIS Online's public item index directly for Corpus
      Christi code-enforcement/compliance/violation datasets — nothing
      exists under this org or any other.
    - The only real code-compliance data the city publishes is monthly PDF
      "Citation Activity" reports (corpuschristitx.gov) — aggregate stats
      only (e.g. citation counts), no individual case/address/owner data,
      so not usable for lead generation even as a slower fallback.
    - Conclusion: there is no public, case-level code-enforcement data
      source for Corpus Christi/Nueces right now. Not a quick fix — would
      need the city to actually publish one, or a different discovery pass
      if their data posture changes.
    """
    new_records = []
    log.info("Scraping Corpus Christi code enforcement...")

    endpoints = [
        "https://services.arcgis.com/0J4ZNc4NaTguvRy0/ArcGIS/rest/services/OpenData/FeatureServer/43/query",
    ]

    cutoff_date = (TODAY - timedelta(days=SCRAPE_DAYS)).strftime("%Y-%m-%d")

    # Try ArcGIS FeatureServer first
    # Query NCad_Parcels for properties with code-related state codes
    # state_cd A1=residential, filter for distressed indicators
    params = urllib.parse.urlencode({
        "where":             "state_cd IN ('A1','A2') AND (imprv_type = 'DILAPIDATED' OR land_type_ = 'VACANT')",
        "outFields":         "PROP_ID,situs_disp,file_as_na,addr_zip,addr_city,appraised_,state_cd",
        "returnGeometry":    "false",
        "resultRecordCount": 2000,
        "f":                 "json",
    })

    found = False
    for endpoint in endpoints:
        try:
            if "FeatureServer" in endpoint:
                url = f"{endpoint}?{params}"
            else:
                url = endpoint

            req = urllib.request.Request(
                url,
                headers={"User-Agent": "NuecesLeads/1.0", "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode("utf-8", errors="replace"))

            features = data.get("features", [])
            log.info(f"Code enforcement: {len(features)} cases from {endpoint}")

            for feat in features:
                attrs = feat.get("attributes", feat.get("properties", {}))
                prop_id = str(attrs.get("PROP_ID", "") or "")
                if not prop_id:
                    continue

                doc_key = f"CE-{prop_id}"
                if doc_key in known_docs:
                    continue

                address = (attrs.get("situs_disp", "") or "").strip().upper()
                owner   = (attrs.get("file_as_na", "") or "").strip()
                status  = "OPEN"
                vtype   = attrs.get("state_cd", "")
                open_dt = ""
                zip_c   = str(attrs.get("addr_zip", "") or "")[:5]

                # Parse open date
                date_filed = ""
                try:
                    if open_dt and open_dt.isdigit():
                        dt = datetime.fromtimestamp(int(open_dt)/1000)
                        date_filed = dt.strftime("%m/%Y")
                    elif re.match(r"\d{4}-\d{2}-\d{2}", open_dt):
                        date_filed = datetime.strptime(open_dt[:10], "%Y-%m-%d").strftime("%m/%Y")
                except Exception:
                    pass

                rec = new_record(doc_key, "CE", source="code_enforcement", run_ts=run_ts)
                rec["ce_case_id"]  = prop_id  # was: undefined `case_id` — fixed v1.1
                rec["address"]     = address
                rec["owner"]       = owner.title() if owner else ""
                rec["zip"]         = zip_c
                rec["city"]        = "Corpus Christi"
                rec["ce_status"]   = status
                rec["ce_reason"]   = vtype
                rec["ce_category"] = vtype
                rec["opened_date"] = date_filed
                rec["date_filed"]  = date_filed
                rec["is_coastal"]  = is_coastal(zip_c)

                known_docs.add(doc_key)
                new_records.append(rec)

            found = True
            break

        except Exception as e:
            log.warning(f"Code enforcement endpoint failed ({endpoint}): {e}")
            continue

    if not found:
        log.warning("Code enforcement: no data retrieved — both endpoints failed")

    log.info(f"Code enforcement: {len(new_records)} new cases")
    return new_records

# ── Purge Past Auctions ───────────────────────────────────────────────────────
def purge_past_auctions(records):
    """Remove leads where auction date has passed. Preserve GHL-worked leads."""
    before = len(records)
    kept = []
    for rec in records:
        lead_type = rec.get("type", "")
        # Never purge CE, APPT, or GHL-worked leads
        if lead_type in ("CE", "APPT") or rec.get("ghl_pushed") or rec.get("dash_has_phone") or rec.get("dash_phone"):
            kept.append(rec)
            continue
        # NOF/TAX: purge only once the auction date itself has passed --
        # NOT some days-before-auction cutoff (removed 2026-09-30, see the
        # note above the now-deleted too_soon_to_work()).
        if lead_type in ("NOF", "TAX"):
            sd = rec.get("sale_date", "")
            if sd and auction_passed(sd):
                continue
            # Also purge stale leads with no sale date > 180 days
            if not sd and not filed_within_window(rec.get("date_filed", ""), 180):
                continue
        kept.append(rec)
    removed = before - len(kept)
    if removed:
        log.info(f"Purged {removed} past-auction leads")
    return kept

# ── Dedup ─────────────────────────────────────────────────────────────────────
def dedup(existing, new_recs):
    """Merge new records into existing, dedup by doc_number."""
    seen = {r["doc_number"]: r for r in existing}
    added = 0
    for rec in new_recs:
        doc = rec["doc_number"]
        if doc not in seen:
            seen[doc] = rec
            added += 1
        else:
            # Preserve existing GHL data, update enrichment fields
            existing_rec = seen[doc]
            for field in ["owner", "address", "zip", "city", "appraised_value",
                          "legal_desc", "sale_date", "lender", "is_coastal",
                          "is_entity", "absentee"]:
                if rec.get(field) and not existing_rec.get(field):
                    existing_rec[field] = rec[field]
            existing_rec["is_new"] = False
    log.info(f"Dedup: {added} new, {len(seen)-added} existing")
    return list(seen.values())


# ── On-market status (HomeHarvest / Realtor.com) ──────────────────────────────
STREET_SUFFIX_WORDS = {
    "ST", "STREET", "DR", "DRIVE", "RD", "ROAD", "AVE", "AVENUE", "LN", "LANE",
    "CT", "COURT", "BLVD", "BOULEVARD", "WAY", "CIR", "CIRCLE", "TRL", "TRAIL",
    "PL", "PLACE", "PKWY", "PARKWAY", "LOOP", "RUN", "PASS", "XING", "CROSSING",
    "COVE", "BND", "BEND", "VW", "VIEW", "HOLW", "HOLLOW", "RDG", "RIDGE",
    "MDW", "MDWS", "MEADOW", "MEADOWS", "GLN", "GLEN", "HL", "HILL", "HLS",
    "HILLS", "PT", "POINT", "SQ", "SQUARE", "TER", "TERRACE", "WALK", "GRV",
    "GROVE", "VLY", "VALLEY", "N", "S", "E", "W", "NE", "NW", "SE", "SW",
}


def _street_core_tokens(street):
    """Uppercase, strip punctuation, drop directional/suffix words -- leaves
    just the house number + distinctive name word(s) so a county record's
    abbreviated form compares cleanly against Realtor.com's own formatting.
    `street` may be a pandas NA sentinel (from a DataFrame row), not just
    None -- `pd.NA or ""` raises 'boolean value of NA is ambiguous', so
    str() first."""
    street = str(street) if street is not None else ""
    if street in ("nan", "<NA>", "None"):
        street = ""
    s = re.sub(r"[^A-Z0-9 ]", " ", street.upper())
    return [t for t in s.split() if t not in STREET_SUFFIX_WORDS]


def address_matches(searched_addr, searched_zip, row_street, row_zip):
    """
    Verify a HomeHarvest/Realtor.com search result actually corresponds to
    the property we searched for, before trusting its on-market status.

    2026-09-22: confirmed live (bexar-leads) that scrape_property(location=
    ...) silently returns its best guess even when nothing real matches --
    "214 MUNIZ, SAN ANTONIO, TX 78223" returned an unrelated FOR_RENT
    listing miles away, and "22965 N ADDISON, SAN ANTONIO, TX" matched a
    property in Quinque, VIRGINIA (the parser read the house number as a
    zip code). Same fix ported here since this county's on-market check
    runs the identical df.iloc[0]-trusts-anything pattern. Require the
    house number to match exactly, at least one distinctive street-name
    word to overlap, and zip to match when both sides have one.
    """
    searched_tokens = _street_core_tokens(searched_addr)
    row_tokens = _street_core_tokens(row_street)
    if not searched_tokens or not row_tokens:
        return False
    searched_num = searched_tokens[0] if searched_tokens[0].isdigit() else None
    row_num = row_tokens[0] if row_tokens[0].isdigit() else None
    if not searched_num or searched_num != row_num:
        return False
    if not (set(searched_tokens[1:]) & set(row_tokens[1:])):
        return False
    sz = str(searched_zip) if searched_zip is not None else ""
    rz = str(row_zip) if row_zip is not None else ""
    sz = "" if sz in ("nan", "<NA>", "None") else sz.strip()[:5]
    rz = "" if rz in ("nan", "<NA>", "None") else rz.strip()[:5]
    if sz and rz and sz != rz:
        return False
    return True


def _first_matching_row(df, searched_addr, searched_zip):
    """Scan every row HomeHarvest returned (not just the first) for one that
    actually verifies against the searched address. Returns None if none do
    -- callers must treat that exactly like 'no results'."""
    for _, row in df.iterrows():
        if address_matches(searched_addr, searched_zip, row.get("street"), row.get("zip_code")):
            return row
    return None


def fetch_on_market_status(records):
    """
    Flags leads that are already listed for sale/rent elsewhere, using
    homeharvest (pip, MIT license) against Realtor.com's public page data —
    no API key, no cost. Same approach as bexar-leads' ARV lookup, but only
    pulls the `status` field here since Nueces doesn't have an ARV feature
    to piggyback on.

    Soft dependency: any failure (network, no match, library error) just
    leaves on_market unset for that lead rather than breaking the run.
    Two passes: never-checked leads first (ON_MARKET_FETCH_LIMIT), then a
    refresh of already-checked leads older than ON_MARKET_REFRESH_DAYS
    (ON_MARKET_REFRESH_LIMIT) — a lead can get listed by someone else weeks
    after we first looked, so a one-time check isn't enough.
    """
    import pandas as pd
    from homeharvest import scrape_property

    def clean(val):
        if val is None or pd.isna(val):
            return None
        s = str(val).strip()
        return None if s in ("", "nan", "<NA>", "None") else val

    cutoff = datetime.now() - timedelta(days=ON_MARKET_REFRESH_DAYS)

    def needs_check(r):
        if not r.get("address"):
            return False
        checked_at = r.get("on_market_checked_at")
        if not checked_at:
            return True
        try:
            return datetime.strptime(checked_at, "%Y-%m-%dT%H:%M:%SZ") < cutoff
        except Exception:
            return True

    never_checked = [r for r in records if r.get("address") and not r.get("on_market_checked_at")]
    stale_checked = [r for r in records if r.get("address") and r.get("on_market_checked_at") and needs_check(r)]

    candidates = never_checked[:ON_MARKET_FETCH_LIMIT] + stale_checked[:ON_MARKET_REFRESH_LIMIT]

    if not candidates:
        log.info("On-market: no eligible leads — skipping")
        return records

    log.info(f"On-market: {len(never_checked[:ON_MARKET_FETCH_LIMIT])} new + "
             f"{len(stale_checked[:ON_MARKET_REFRESH_LIMIT])} refresh "
             f"(caps={ON_MARKET_FETCH_LIMIT}/{ON_MARKET_REFRESH_LIMIT})")
    changed = 0
    errors  = 0

    for rec in candidates:
        full_addr = f"{rec['address']}, {rec.get('city', '')}, TX {rec.get('zip', '')}".strip(", ")
        try:
            df = scrape_property(location=full_addr, listing_type=["for_sale", "pending"])
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            was_on_market = bool(rec.get("on_market"))

            if df is None or len(df) == 0:
                rec["on_market_checked_at"] = now_iso
                continue

            row = _first_matching_row(df, rec["address"], rec.get("zip"))
            if row is None:
                log.info(f"  On-market [{rec.get('doc_number')}] {full_addr}: "
                         f"{len(df)} result(s) returned but none verified against this address -- treating as no match")
                rec["on_market_checked_at"] = now_iso
                continue

            status = clean(row.get("status")) or ""
            rec["on_market"]            = status in ON_MARKET_STATUSES
            rec["on_market_status"]     = status
            rec["on_market_checked_at"] = now_iso

            if rec["on_market"] != was_on_market:
                changed += 1
                log.info(f"  On-market [{rec.get('doc_number')}] {full_addr}: "
                         f"{was_on_market} -> {rec['on_market']} (status={status})")
        except Exception as e:
            log.warning(f"  On-market [{rec.get('doc_number')}] {full_addr}: error: {e}")
            errors += 1
        finally:
            time.sleep(1)

    log.info(f"On-market: {changed} status changes, {errors} errors out of {len(candidates)} candidates")
    return records


# ── Main ──────────────────────────────────────────────────────────────────────
def load_manual_clerk_imports(known_docs, run_ts):
    """Filings read by hand from the clerk site (data/clerk_import/*.json, rows of
    [doc_number, recorded, sale_date, address_or_legal]). The site blocks the robot.
    Already-known doc numbers are skipped, so old files can stay in place."""
    out = []
    folder = Path(__file__).resolve().parent.parent / "data" / "clerk_import"
    for path in sorted(folder.glob("*.json")):
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            log.warning(f"Manual clerk import {path.name}: {e}")
            continue
        added = 0
        for doc, recorded, sale, text in rows:
            if doc in known_docs:
                continue
            rec = new_record(doc, "NOF", run_ts=run_ts)
            month, _, year = recorded.split("/")
            rec["date_filed"] = f"{month}/{year}"
            rec["sale_date"] = sale
            # Nueces lists a legal description; the roll match fills owner and address.
            rec["legal_desc"] = text.upper()
            known_docs.add(doc)
            out.append(rec)
            added += 1
        log.info(f"Manual clerk import {path.name}: {added} new records")
    return out


def main():
    run_ts = TODAY.isoformat()
    log.info("=" * 60)
    log.info(f"Nueces County Lead Scraper v1.1")
    log.info(f"Run: {run_ts}")
    log.info("=" * 60)

    # Load existing records
    existing = []
    if RECORDS_PATH.exists():
        try:
            existing = json.loads(RECORDS_PATH.read_text(encoding="utf-8"))
            log.info(f"Loaded {len(existing)} existing records")
        except Exception as e:
            log.warning(f"Could not load records: {e}")
            existing = []

    # Mark all existing as not-new
    for rec in existing:
        rec["is_new"] = False

    known_docs = {r["doc_number"] for r in existing}

    # Load appraisal roll lookup
    lookup = load_lookup()  # returns (lookup, by_sig_lot, by_sig, by_owner)

    # ── Selenium driver ───────────────────────────────────────────────────────
    log.info("Starting WebDriver...")
    driver = get_driver()
    fallback_driver = None

    all_new = []

    try:
        # Source 1: FC department — all foreclosure notices. v2.0: dropped the
        # separate TAX-specific call -- it used quickSearch&searchValue=TAX,
        # which never matched anything under department=FC (see
        # scrape_publicsearch's v2.0 note) and every doc type seen here so
        # far is "FORECLOSURE NOTICE" anyway (no evidence Nueces files a
        # distinct TAX deed type through this department). If a doc's own
        # "Doc Type" text ever contains TAX, classify it from within this
        # single pass instead of a second full scrape for a type that may
        # not exist.
        nof_recs = scrape_publicsearch(
            department="FC",
            lead_type="NOF",
            known_docs=known_docs,
            driver=driver,
            run_ts=run_ts,
        )
        all_new.extend(nof_recs)
        all_new.extend(load_manual_clerk_imports(known_docs, run_ts))

        # Source 3: RP department — Appointment of Substitute Trustee (Pre-Fore).
        # DISABLED 2026-10-01: this search has returned 0 results on every
        # run for as long as it's been checked -- the mechanism itself is
        # broken (separate from the pagination bug fixed elsewhere tonight,
        # never root-caused). The 151 APPT records it had already produced
        # were pure dead weight (no address/appraised value/sale date ever
        # populated) and were purged from records.json the same day this
        # was disabled. Re-enable only after finding a working search
        # mechanism for this department -- don't just uncomment this as-is.
        # v2.0: docTypes=APPNMT is the real filter mechanism (live-verified via
        # the Advanced Search UI) -- searchType=quickSearch&searchValue=
        # APPOINTMENT never matched anything.
        # appt_recs = scrape_publicsearch(
        #     department="RP",
        #     doc_types="APPNMT",
        #     lead_type="APPT",
        #     known_docs=known_docs,
        #     driver=driver,
        #     run_ts=run_ts,
        # )
        # all_new.extend(appt_recs)

        # ── Enrich ALL records missing address — new + existing ──────────────
        # (runs here, while the driver is still open, so the Selenium fallback
        #  right after it can reuse the same session)
        apply_notice_data(existing + all_new, style="nueces")
        needs_enrich = [
            r for r in existing
            if not r.get("address") or not r.get("appraised_value") or r.get("tenure_years") is None
        ]
        enrich_targets = all_new + needs_enrich
        log.info(f"Enriching {len(all_new)} new + {len(needs_enrich)} existing records from appraisal roll...")
        enriched = 0
        for rec in enrich_targets:
            before_addr = rec.get("address", "")
            rec = enrich_from_lookup(rec, lookup)
            rec["score"] = score_record(rec)
            d = days_until_sale(rec.get("sale_date", ""))
            rec["days_until_sale"] = d
            if d is not None and d <= 14:
                rec["flags"] = list(set(rec.get("flags", []) + ["URGENT", "AUCTION SOON"]))
            elif d is not None and d <= 30:
                rec["flags"] = list(set(rec.get("flags", []) + ["AUCTION SOON"]))
            if rec.get("type") == "APPT":
                rec["ghl_tag"] = "nueces_prefore"
            elif rec.get("source") == "code_enforcement":
                rec["ghl_tag"] = "nueces_ce"
            else:
                rec["ghl_tag"] = "nueces_lead"
            if rec.get("address") and not before_addr:
                enriched += 1
        log.info(f"Roll enrichment: {enriched}/{len(all_new)} new-lead addresses filled")

        # v2.8: logging in on the SAME driver that just ran the full main
        # NOF/APPT chunked scrape (100+ prior requests) did NOT fix anything --
        # confirmed live 2026-10-01: "PublicSearch login OK" logged, then the
        # very first quickSearch lookup right after still came back "no
        # results" for a doc independently confirmed to have a real result.
        # Whatever the site is tracking (session/cookie/fingerprint), it isn't
        # reset by authenticating mid-session. bexar-leads' working version
        # never has this problem because it never shares a driver this way --
        # its doc-detail fetch gets its OWN fresh driver, logged in before
        # that session has made a single other request. Matching that here.
        fallback_driver = get_driver()
        if not login_publicsearch(fallback_driver):
            log.warning("Address fallback: PublicSearch login failed or was skipped — quickSearch lookups will likely keep failing")

        # ── Selenium fallback: any lead still missing address after roll match ──
        # v1.3: covers the full backlog (enrich_targets = all_new + existing),
        # not just this run's new NOF/TAX leads -- see fetch_address_by_docnumber
        # docstring for why the old all_new-only, NOF/TAX-only, source_url-gated
        # version left the entire APPT backlog permanently unaddressed.
        still_missing = [
            r for r in enrich_targets
            if r.get("type") in ("NOF", "TAX", "APPT") and not r.get("address") and r.get("doc_number")
        ]
        log.info(f"Selenium fallback: {len(still_missing)} leads still missing address (backlog + new)")
        fetched = 0
        ocr_fetched = 0
        ocr_attempts = 0
        for rec in still_missing[:MAX_DOC_FETCH]:
            department = DEPT_BY_TYPE.get(rec.get("type"), "RP")
            street, city, zipc, landed = fetch_address_by_docnumber(fallback_driver, rec["doc_number"], department)
            if street:
                rec["address"] = street.upper()
                if city:
                    rec["city"] = city
                if zipc:
                    rec["zip"] = zipc
                rec["is_coastal"] = is_coastal(rec.get("zip", ""))
                rec["score"] = score_record(rec)
                fetched += 1
                flags = rec.get("flags") or []
                if "INDEX_INCOMPLETE" in flags:
                    rec["flags"] = [f for f in flags if f != "INDEX_INCOMPLETE"]
            elif not rec.get("owner"):
                # 2026-09-05: this lead has now failed BOTH the tax-roll owner
                # lookup AND the live doc-number address lookup, with no owner
                # or address from either. Investigated live: some of these turn
                # out to be a genuinely wrong doc_number on our side (the
                # number resolves to an unrelated real document, e.g. a plain
                # deed transfer, when looked up directly) -- root cause not
                # nailed down (FC department rows have no grantor/grantee
                # column to mis-extract from, so it isn't the obvious "grabbed
                # the wrong cell" explanation), but rather than silently
                # leaving this indistinguishable from a normal unworked lead
                # forever, flag it so the operator knows not to expect more
                # data to ever show up here without a manual county-site
                # lookup. Confirmed live: 2026000454/2026000520 land on
                # unrelated real documents (a Transfer and a Deed) when
                # searched directly on the county portal.
                #
                # v2.4: before giving up, try OCR'ing the doc's own scanned
                # image -- only worth attempting if we actually landed on a
                # real doc page (not a dead search/click), only for NOF/TAX
                # (APPT's hop path isn't covered by this yet), and capped
                # separately from MAX_DOC_FETCH since it's much slower.
                ocr_owner = ocr_street = ""
                if landed and rec.get("type") in ("NOF", "TAX") and ocr_attempts < MAX_OCR_FETCH:
                    ocr_attempts += 1
                    ocr_owner, ocr_street, ocr_city, ocr_zip = ocr_owner_from_doc(driver, rec["doc_number"])
                    if ocr_owner:
                        rec["owner"] = ocr_owner.title()
                    if ocr_street and not rec.get("address"):
                        rec["address"] = ocr_street.upper()
                        if ocr_city:
                            rec["city"] = ocr_city
                        if ocr_zip:
                            rec["zip"] = ocr_zip
                        rec["is_coastal"] = is_coastal(rec.get("zip", ""))
                    if ocr_owner or ocr_street:
                        ocr_fetched += 1
                        rec["score"] = score_record(rec)
                    time.sleep(3)  # extra pacing around the image fetch — see MAX_OCR_FETCH note
                if not ocr_owner and not ocr_street:
                    rec["flags"] = list(set(rec.get("flags", []) + ["INDEX_INCOMPLETE"]))
            # v2.5: bumped from 1s -- live testing 2026-09-24 found the site
            # throttles repeated searches within the same browser session
            # (a clean 10/10 success rate on isolated single-search sessions
            # degraded within the same testing window once requests started
            # stacking up), though the exact threshold/window wasn't fully
            # pinned down. This is a hedge, not a proven fix -- the real
            # read on whether it's enough comes from watching real run logs,
            # not more manual probing (each probe adds to the same volume
            # that seems to trigger it).
            time.sleep(4)
        skipped = max(0, len(still_missing) - MAX_DOC_FETCH)
        log.info(
            f"Selenium fallback: {fetched}/{min(len(still_missing), MAX_DOC_FETCH)} "
            f"addresses recovered from doc pages, {ocr_fetched}/{ocr_attempts} OCR fallback attempts recovered something"
            + (f" ({skipped} deferred to next run — MAX_DOC_FETCH cap)" if skipped else "")
        )

    finally:
        try:
            if fallback_driver is not None:
                fallback_driver.quit()
        except Exception:
            pass
        try:
            driver.quit()
        except Exception:
            pass

    # Source 4: Code Enforcement — DISABLED 2026-08-10, see scrape_code_enforcement()
    # docstring for why. Re-enable once a real case-level endpoint is confirmed.
    ce_recs = []
    all_new.extend(ce_recs)

    # Score/tag the code-enforcement batch too (it wasn't in enrich_targets above)
    for rec in ce_recs:
        rec = enrich_from_lookup(rec, lookup)
        rec["score"] = score_record(rec)
        rec["ghl_tag"] = "nueces_ce"

    # ── Merge + dedup ─────────────────────────────────────────────────────────
    all_records = dedup(existing, all_new)

    # ── Purge past auctions ───────────────────────────────────────────────────
    all_records = purge_past_auctions(all_records)

    # 2026-10-01: removed the redundant "90-day rolling filter" that used
    # to sit here -- standing rule now: a lead already in the dashboard is
    # only ever removed by the dedicated purge_past_auctions() call right
    # above, never by a second filter duplicated into the main scrape.
    # This block was actually using SCRAPE_DAYS=365 despite its "90-day"
    # name (stale comment, not even accurate to what it did), and
    # duplicated protections purge_past_auctions() already owns more
    # carefully (CE/APPT/worked-lead exemptions, 180-day no-sale-date
    # threshold) -- same bug class found and fixed on bexar-leads today.

    # ── On-market status ──────────────────────────────────────────────────────
    try:
        all_records = fetch_on_market_status(all_records)
    except Exception as e:
        log.warning(f"On-market status error: {e}")

    # ── Rescore all ───────────────────────────────────────────────────────────
    for rec in all_records:
        rec["score"] = score_record(rec)
        d = days_until_sale(rec.get("sale_date", ""))
        rec["days_until_sale"] = d

    # ── Stats ─────────────────────────────────────────────────────────────────
    total    = len(all_records)
    new_ct   = sum(1 for r in all_records if r.get("is_new"))
    nof_ct   = sum(1 for r in all_records if r.get("type") == "NOF")
    tax_ct   = sum(1 for r in all_records if r.get("type") == "TAX")
    appt_ct  = sum(1 for r in all_records if r.get("type") == "APPT")
    ce_ct    = sum(1 for r in all_records if r.get("type") == "CE")
    urgent   = sum(1 for r in all_records if r.get("days_until_sale") is not None and r.get("days_until_sale", 999) <= 14)
    with_addr= sum(1 for r in all_records if r.get("address"))
    coastal  = sum(1 for r in all_records if r.get("is_coastal"))
    named    = sum(1 for r in all_records if r.get("owner"))

    log.info(f"Final: {total} total | {new_ct} new | {named} named")
    log.info(f"  NOF={nof_ct} | TAX={tax_ct} | APPT={appt_ct} | CE={ce_ct}")
    log.info(f"  URGENT≤14d={urgent} | with_addr={with_addr} | coastal={coastal}")

    # ── Save ──────────────────────────────────────────────────────────────────
    # _source_url is only needed during this run's click-fallback — strip it
    # so it doesn't bloat records.json or leak into the dashboard.
    for rec in all_records:
        rec.pop("_source_url", None)

    # 2026-11-12 privacy: phones, notes and lookup dates live ONLY in the private repo
    # (e4property/e4-leads-private). Never publish them; public records get dash_has_phone only.
    for _r in all_records:
        if _r.get("dash_phone"):
            _r["dash_has_phone"] = True
        for _k in ("dash_phone", "dash_notes", "dash_searched_at"):
            _r.pop(_k, None)

    RECORDS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECORDS_PATH.write_text(
        json.dumps(all_records, ensure_ascii=False),
        encoding="utf-8"
    )
    size_kb = RECORDS_PATH.stat().st_size / 1024
    log.info(f"Dashboard: {total} records, {size_kb:.0f} KB")
    log.info("Done.")

if __name__ == "__main__":
    main()
