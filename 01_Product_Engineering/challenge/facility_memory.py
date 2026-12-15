"""Facility memory (TC7): confirmed pickup and delivery sites, per customer.

Semantic memory on SQLite. A shared address book (facilities + facility_versions)
plus each customer's own links to it (customer_links), with supersede-on-write:
one live row per facility and one per (customer, alias, role). Only confirmed
rows fill an order field; candidates seeded from the TMS only improve the
question. Every write and every recall is logged in memory_events by code.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "use_case" / "data" / "facilities.db"   # git-ignored
SCHEMA = """
-- One row per physical site. The id is ours and never changes, even when the address is corrected.
CREATE TABLE IF NOT EXISTS facilities (
    id          INTEGER PRIMARY KEY,
    created_at  TEXT NOT NULL
);

-- Versions of a site's address. Supersede = stamp the old row, insert the new one.
CREATE TABLE IF NOT EXISTS facility_versions (
    id              INTEGER PRIMARY KEY,
    facility_id     INTEGER NOT NULL REFERENCES facilities(id),
    company         TEXT NOT NULL,
    street          TEXT,
    city            TEXT NOT NULL,
    state           TEXT NOT NULL,
    zip             TEXT,
    location_code   TEXT,                 -- TMS location code if the extract has one; for matching only
    status          TEXT NOT NULL CHECK (status IN ('candidate', 'confirmed')),
    source          TEXT NOT NULL,        -- 'tms:<shipment ids>' or 'approver:<name>'
    confirmed_by    TEXT,
    confirmed_at    TEXT,
    confirmed_order TEXT,                 -- the order whose approval page asked
    valid_from      TEXT NOT NULL,
    superseded_at   TEXT,                 -- NULL = the live row
    superseded_by   INTEGER REFERENCES facility_versions(id)
);
-- The rule "one live entry per facility", enforced by the database, not by your code remembering to.
CREATE UNIQUE INDEX IF NOT EXISTS one_live_facility
    ON facility_versions(facility_id) WHERE superseded_at IS NULL;

-- How one customer refers to a site. A move supersedes this row, not the facility.
CREATE TABLE IF NOT EXISTS customer_links (
    id              INTEGER PRIMARY KEY,
    customer_acct   TEXT NOT NULL,        -- TMS customer account number
    alias           TEXT NOT NULL,        -- normalised: how this customer names the site
    role            TEXT NOT NULL CHECK (role IN ('pickup', 'delivery')),
    facility_id     INTEGER NOT NULL REFERENCES facilities(id),
    contact         TEXT,                 -- dock contact: private to this customer
    status          TEXT NOT NULL CHECK (status IN ('candidate', 'confirmed')),
    source          TEXT NOT NULL,
    confirmed_by    TEXT,
    confirmed_at    TEXT,
    confirmed_order TEXT,
    valid_from      TEXT NOT NULL,
    superseded_at   TEXT,
    superseded_by   INTEGER REFERENCES customer_links(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_live_link
    ON customer_links(customer_acct, alias, role) WHERE superseded_at IS NULL;

-- What happened, written by code at the moment it happened. Your truthfulness test reads this.
CREATE TABLE IF NOT EXISTS memory_events (
    id            INTEGER PRIMARY KEY,
    at            TEXT NOT NULL,
    event         TEXT NOT NULL CHECK (event IN
                  ('seed', 'recall', 'fill', 'ask', 'confirm', 'supersede', 'conflict')),
    customer_acct TEXT,
    facility_id   INTEGER,
    version_id    INTEGER,
    link_id       INTEGER,
    order_ref     TEXT,
    actor         TEXT NOT NULL,          -- 'code', 'seed', or the approver's name; never the model
    detail        TEXT                    -- JSON
);

"""

def connect(path: str | Path = DEFAULT_DB) -> sqlite3.Connection:
    """Open (or create) the memory database and make sure the schema exists.
    Tests pass ":memory:" so every test starts from an empty store."""
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row            # rows read like dicts: row["street"]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores REFERENCES unless this is on, per connection
    conn.executescript(SCHEMA)
    return conn


def now() -> str:
    """One timestamp format everywhere, so supersede order and the event log sort correctly."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_event(conn: sqlite3.Connection, event: str, actor: str, *, customer_acct: str | None = None,
              facility_id: int | None = None, version_id: int | None = None, link_id: int | None = None,
              order_ref: str | None = None, **detail) -> int:
    """Write one row to memory_events. Call it from code at the moment something happens,
    never from text the model wrote."""
    cur = conn.execute(
        "INSERT INTO memory_events (at, event, customer_acct, facility_id, version_id, link_id,"
        " order_ref, actor, detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (now(), event, customer_acct, facility_id, version_id, link_id, order_ref, actor,
         json.dumps(detail) if detail else None))
    return cur.lastrowid

import re

from wiki import facility_key   # Week 3: one key per building however its address was typed

PEOPLE_ONLY = {"code", "seed", "model"}   # these actors may never confirm or correct a fact


def normalize(text: str | None) -> str:
    """'ColdVault_Logistics_Harbor_B' -> 'coldvault logistics harbor b'. Used for aliases and cities."""
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _key(addr) -> str:
    """wiki.facility_key expects the company under 'name'."""
    return facility_key({"name": addr["company"], "street": addr["street"], "city": addr["city"]})


def _live_version(conn, facility_id: int):
    return conn.execute("SELECT * FROM facility_versions WHERE facility_id = ? AND superseded_at IS NULL",
                        (facility_id,)).fetchone()


def _find_facility(conn, addr: dict):
    """The live version of the building at this address, or None."""
    key = _key(addr)
    for row in conn.execute("SELECT * FROM facility_versions WHERE superseded_at IS NULL"):
        if _key(row) == key:
            return row
    return None


def _insert_version(conn, facility_id: int, addr: dict, *, status: str, source: str,
                    by: str | None = None, order_ref: str | None = None) -> int:
    t = now()
    cur = conn.execute(
        "INSERT INTO facility_versions (facility_id, company, street, city, state, zip, location_code,"
        " status, source, confirmed_by, confirmed_at, confirmed_order, valid_from)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (facility_id, addr["company"], addr.get("street"), addr["city"], addr.get("state") or "",
         addr.get("zip"), addr.get("location_code"), status, source,
         by if status == "confirmed" else None, t if status == "confirmed" else None,
         order_ref if status == "confirmed" else None, t))
    return cur.lastrowid


def _new_facility(conn, addr: dict, *, status: str, source: str, by=None, order_ref=None) -> int:
    """A new building: one facilities row (the stable id) and its first version. Returns the version id."""
    facility_id = conn.execute("INSERT INTO facilities (created_at) VALUES (?)", (now(),)).lastrowid
    return _insert_version(conn, facility_id, addr, status=status, source=source, by=by, order_ref=order_ref)


def _add_source(conn, table: str, row_id: int, shipment_id: str) -> None:
    """Record one more TMS shipment behind a candidate. Confirmed rows keep their approver as source."""
    row = conn.execute(f"SELECT source, status FROM {table} WHERE id = ?", (row_id,)).fetchone()
    ids = row["source"].removeprefix("tms:").split(",")
    if row["status"] == "candidate" and shipment_id not in ids:
        conn.execute(f"UPDATE {table} SET source = ? WHERE id = ?", (row["source"] + "," + shipment_id, row_id))


def _require_person(by: str) -> None:
    if not by or by.lower() in PEOPLE_ONLY:
        raise ValueError(f"only a person can confirm or change a fact, not {by!r}")


def seed_from_tms(conn, customer_acct: str, loads: list[dict]) -> dict:
    """Candidate facilities and links from one customer's TMS shipments.

    Never changes a confirmed row and never moves a link: if the TMS disagrees with what
    memory holds, that is logged as a 'conflict' for a person to look at."""
    counts = {"facilities": 0, "links": 0, "conflicts": 0}
    with conn:
        for load in loads:
            ship_id = str(load.get("shipment_id") or load.get("intake_id"))
            for role, side in (("pickup", "shipper"), ("delivery", "consignee")):
                stop = load.get(side) or {}
                if not stop.get("city"):
                    continue
                addr = {"company": stop.get("name") or "", "street": stop.get("street"), "city": stop["city"],
                        "state": stop.get("state"), "zip": stop.get("zip"),
                        "location_code": stop.get("location_code")}

                version = _find_facility(conn, addr)
                if version is None:
                    version_id = _new_facility(conn, addr, status="candidate", source="tms")  # shipment IDs go on the link: they are the customer's
                    version = conn.execute("SELECT * FROM facility_versions WHERE id = ?", (version_id,)).fetchone()
                    log_event(conn, "seed", "seed", customer_acct=customer_acct, facility_id=version["facility_id"],
                              version_id=version_id, shipment=ship_id)
                    counts["facilities"] += 1
                elif addr["zip"] and version["zip"] and addr["zip"] != version["zip"]:
                    log_event(conn, "conflict", "seed", customer_acct=customer_acct,
                              facility_id=version["facility_id"], version_id=version["id"],
                              shipment=ship_id, field="zip", memory=version["zip"], tms=addr["zip"])
                    counts["conflicts"] += 1

                # The name AND city: one customer can use two sites with the same company name
                # (ColdVault in Commerce and in Vernon), and each needs its own link.
                alias = normalize(f"{addr['company']} {addr['city']}")
                link = conn.execute(
                    "SELECT * FROM customer_links WHERE customer_acct = ? AND alias = ? AND role = ?"
                    " AND superseded_at IS NULL", (customer_acct, alias, role)).fetchone()
                if link is None:
                    link_id = conn.execute(
                        "INSERT INTO customer_links (customer_acct, alias, role, facility_id, status, source,"
                        " valid_from) VALUES (?, ?, ?, ?, 'candidate', ?, ?)",
                        (customer_acct, alias, role, version["facility_id"], f"tms:{ship_id}", now())).lastrowid
                    log_event(conn, "seed", "seed", customer_acct=customer_acct, facility_id=version["facility_id"],
                              link_id=link_id, shipment=ship_id, alias=alias, role=role)
                    counts["links"] += 1
                elif link["facility_id"] != version["facility_id"]:
                    log_event(conn, "conflict", "seed", customer_acct=customer_acct, link_id=link["id"],
                              facility_id=link["facility_id"], shipment=ship_id, field="facility",
                              memory=link["facility_id"], tms=version["facility_id"])
                    counts["conflicts"] += 1
                else:
                    _add_source(conn, "customer_links", link["id"], ship_id)
    return counts


def confirm_facility(conn, version_id: int, *, by: str, order_ref: str, link_id: int | None = None) -> None:
    """A USP person answered the confirm question on an order's approval page.
    In the course app the tests call this directly, standing in for the approver."""
    _require_person(by)
    with conn:
        version = conn.execute("SELECT * FROM facility_versions WHERE id = ?", (version_id,)).fetchone()
        if version is None or version["superseded_at"] is not None:
            raise ValueError(f"version {version_id} is not the live address; confirm the current one")
        t = now()
        conn.execute("UPDATE facility_versions SET status = 'confirmed', confirmed_by = ?, confirmed_at = ?,"
                     " confirmed_order = ? WHERE id = ?", (by, t, order_ref, version_id))
        customer_acct = None
        if link_id is not None:
            link = conn.execute("SELECT * FROM customer_links WHERE id = ?", (link_id,)).fetchone()
            if link is None or link["superseded_at"] is not None or link["facility_id"] != version["facility_id"]:
                raise ValueError(f"link {link_id} is not a live link to this facility")
            conn.execute("UPDATE customer_links SET status = 'confirmed', confirmed_by = ?, confirmed_at = ?,"
                         " confirmed_order = ? WHERE id = ?", (by, t, order_ref, link_id))
            customer_acct = link["customer_acct"]
        log_event(conn, "confirm", by, customer_acct=customer_acct, facility_id=version["facility_id"],
                  version_id=version_id, link_id=link_id, order_ref=order_ref)


def add_facility(conn, addr: dict, *, by: str, order_ref: str) -> int:
    """A building a person confirmed that isn't in the TMS yet (e.g. a customer's new warehouse).
    Returns the new facility id."""
    _require_person(by)
    with conn:
        version_id = _new_facility(conn, addr, status="confirmed", source=f"approver:{by}", by=by, order_ref=order_ref)
        facility_id = conn.execute("SELECT facility_id FROM facility_versions WHERE id = ?", (version_id,)).fetchone()[0]
        log_event(conn, "confirm", by, facility_id=facility_id, version_id=version_id, order_ref=order_ref, new=True)
    return facility_id


def correct_address(conn, facility_id: int, new: dict, *, by: str, order_ref: str) -> int:
    """Supersede-on-write for an address correction (a typo fixed, same building).
    Every customer linked to this facility sees the fix. Returns the new version id."""
    _require_person(by)
    with conn:                                   # all or nothing
        old = _live_version(conn, facility_id)
        if old is None:
            raise ValueError(f"facility {facility_id} has no live address")
        # 1. retire the old row first, or the one-live-row index rejects the insert
        conn.execute("UPDATE facility_versions SET superseded_at = ? WHERE id = ?", (now(), old["id"]))
        # 2. the new live row: fields not given are kept from the old one
        addr = {f: new.get(f, old[f]) for f in ("company", "street", "city", "state", "zip", "location_code")}
        new_id = _insert_version(conn, facility_id, addr, status="confirmed", source=f"approver:{by}",
                                 by=by, order_ref=order_ref)
        # 3. point the old row at its replacement
        conn.execute("UPDATE facility_versions SET superseded_by = ? WHERE id = ?", (new_id, old["id"]))
        log_event(conn, "supersede", by, facility_id=facility_id, version_id=new_id, order_ref=order_ref,
                  replaced=old["id"], was={f: old[f] for f in addr}, now=addr)
    return new_id


def move_link(conn, *, customer_acct: str, alias: str, role: str, new_facility_id: int,
              by: str, order_ref: str, contact: str | None = None) -> int:
    """Supersede-on-write for a move: this customer's site is now a different building.
    The old facility stays (other customers may still use it). Returns the new link id."""
    _require_person(by)
    alias = normalize(alias)
    with conn:
        old = conn.execute("SELECT * FROM customer_links WHERE customer_acct = ? AND alias = ? AND role = ?"
                           " AND superseded_at IS NULL", (customer_acct, alias, role)).fetchone()
        if old is None:
            raise ValueError(f"no live {role} link {alias!r} for {customer_acct}")
        t = now()
        conn.execute("UPDATE customer_links SET superseded_at = ? WHERE id = ?", (t, old["id"]))
        new_id = conn.execute(
            "INSERT INTO customer_links (customer_acct, alias, role, facility_id, contact, status, source,"
            " confirmed_by, confirmed_at, confirmed_order, valid_from)"
            " VALUES (?, ?, ?, ?, ?, 'confirmed', ?, ?, ?, ?, ?)",
            (customer_acct, alias, role, new_facility_id, contact, f"approver:{by}", by, t, order_ref, t)).lastrowid
        conn.execute("UPDATE customer_links SET superseded_by = ? WHERE id = ?", (new_id, old["id"]))
        log_event(conn, "supersede", by, customer_acct=customer_acct, facility_id=new_facility_id, link_id=new_id,
                  order_ref=order_ref, replaced=old["id"], was_facility=old["facility_id"])
    return new_id


def add_link(conn, *, customer_acct: str, alias: str, role: str, facility_id: int,
             by: str, order_ref: str, contact: str | None = None) -> int:
    """A person confirmed that this customer uses this site (e.g. the consignee name the
    customer gave, approved on the order's page). Returns the new link id.
    If the customer already has a live link with this alias, use move_link instead."""
    _require_person(by)
    alias = normalize(alias)
    t = now()
    try:
        with conn:
            link_id = conn.execute(
                "INSERT INTO customer_links (customer_acct, alias, role, facility_id, contact, status, source,"
                " confirmed_by, confirmed_at, confirmed_order, valid_from)"
                " VALUES (?, ?, ?, ?, ?, 'confirmed', ?, ?, ?, ?, ?)",
                (customer_acct, alias, role, facility_id, contact, f"approver:{by}", by, t, order_ref, t)).lastrowid
            log_event(conn, "confirm", by, customer_acct=customer_acct, facility_id=facility_id,
                      link_id=link_id, order_ref=order_ref, alias=alias, role=role)
    except sqlite3.IntegrityError:
        raise ValueError(f"{customer_acct} already has a live {role} link {alias!r}; use move_link") from None
    return link_id


def explain(conn, *, customer_acct: str, role: str, order_ref: str) -> dict | None:
    """Why a stop on this order was filled from memory, built only from memory_events
    (what code saw happen), never from the model's account. Returns None when the log shows
    no hit for this stop: then nothing was filled from memory, and nothing is claimed."""
    used = conn.execute(
        "SELECT * FROM memory_events WHERE event = 'recall' AND customer_acct = ? AND order_ref = ?"
        " AND json_extract(detail, '$.role') = ? AND json_extract(detail, '$.result') = 'hit'"
        " ORDER BY id DESC LIMIT 1", (customer_acct, order_ref, role)).fetchone()
    if used is None:
        return None
    # The person who confirmed this customer's link (confirm_facility, add_link or move_link), before the lookup
    confirmed = conn.execute(
        "SELECT * FROM memory_events WHERE event IN ('confirm', 'supersede') AND link_id = ? AND id < ?"
        " ORDER BY id DESC LIMIT 1", (used["link_id"], used["id"])).fetchone()
    fact = {
        "customer_acct": customer_acct,
        "role": role,
        "used_on": order_ref,
        "recall_event": used["id"],
        "confirmed_by": confirmed["actor"] if confirmed else None,
        "confirmed_on": confirmed["order_ref"] if confirmed else None,
        "confirm_event": confirmed["id"] if confirmed else None,
    }
    fact["text"] = (f"The {role} on order {order_ref} was filled from memory (lookup #{used['id']}). "
                    f"{customer_acct}'s link to this site was confirmed by {fact['confirmed_by']} "
                    f"on order {fact['confirmed_on']}.")
    return fact


    # Lookups read this customer's links joined to each building's live address.
# Shared fields come from the building; everything about the customer comes from the link.
LINKS_SQL = (
    "SELECT l.id AS link_id, l.alias, l.status AS link_status, l.contact, l.source AS link_source,"
    " l.confirmed_by AS link_confirmed_by, l.confirmed_at AS link_confirmed_at, v.*"
    " FROM customer_links l JOIN facility_versions v"
    "   ON v.facility_id = l.facility_id AND v.superseded_at IS NULL"
    " WHERE l.customer_acct = ? AND l.role = ? AND l.superseded_at IS NULL")


def _open_conflict(conn, facility_id: int, link_id: int) -> bool:
    """True when a conflict was logged for this site or link AFTER the last time a person
    confirmed or changed it. A confirmed fact stops filling as soon as the TMS (on reseed) or an
    order (in apply_memory) disagrees with it, until a person looks again."""
    where = "(facility_id = ? OR link_id = ?)"
    last_conflict = conn.execute(f"SELECT MAX(id) FROM memory_events WHERE event = 'conflict' AND {where}",
                                 (facility_id, link_id)).fetchone()[0]
    if last_conflict is None:
        return False
    last_person = conn.execute(f"SELECT MAX(id) FROM memory_events WHERE event IN ('confirm', 'supersede') AND {where}",
                               (facility_id, link_id)).fetchone()[0]
    return last_person is None or last_conflict > last_person


def _answer(conn, matches: list, *, customer_acct: str, role: str, order_ref: str | None, suggest: bool = False, **asked) -> dict:
    """The shared end of recall() and recall_by_address(): decide hit / candidate / ambiguous / miss,
    log the lookup, and hand back only the building's shared fields plus THIS customer's own link."""
    if not matches:
        result, row = "miss", None
    elif len({r["facility_id"] for r in matches}) > 1:
        result, row = "ambiguous", None
    else:
        row = sorted(matches, key=lambda r: r["link_status"] != "confirmed")[0]   # same building: prefer a confirmed link
        result = "hit" if row["link_status"] == "confirmed" and row["status"] == "confirmed" else "candidate"
        if result == "hit" and _open_conflict(conn, row["facility_id"], row["link_id"]):
            result = "conflict"          # the TMS or an order disagreed since a person last confirmed: ask, don't fill
        if suggest and result in ("hit", "candidate"):
            result = "suggestion"        # only a partial name match: offer it in the question, never fill
    with conn:
        log_event(conn, "recall", "code", customer_acct=customer_acct,
                  facility_id=row["facility_id"] if row else None, version_id=row["id"] if row else None,
                  link_id=row["link_id"] if row else None, order_ref=order_ref,
                  result=result, role=role, matched=len(matches), **asked)
    facility = None
    if row:
        facility = {f: row[f] for f in ("facility_id", "company", "street", "city", "state", "zip")}  # the building
        facility.update(contact=row["contact"], source=row["link_source"],                         # this customer's
                        confirmed_by=row["link_confirmed_by"], confirmed_at=row["link_confirmed_at"],
                        version_id=row["id"], link_id=row["link_id"])
    return {"result": result, "fill": result == "hit", "facility": facility}


def recall(conn, *, customer_acct: str, role: str, company: str, city: str | None = None,
           order_ref: str | None = None) -> dict:
    """The site an order names, looked up in THIS customer's links only.

    customer_acct has no default on purpose: a lookup that can run without the customer
    is how one customer's sites end up on another's order.

    Returns {"result": ..., "fill": bool, "facility": dict | None}:
      hit        link and address both confirmed -> may fill the field (fill=True)
      candidate  only seeded from the TMS -> offer it in the question, don't fill
      ambiguous  more than one site matches (e.g. two cities) -> ask, never guess
      conflict   confirmed, but the TMS or an order disagreed since -> ask until a person looks
      suggestion only part of a longer name matched -> offer it in the question, don't fill
      miss       nothing on file
    """
    name = normalize(company)
    words = set(name.split())
    rows = conn.execute(LINKS_SQL, (customer_acct, role)).fetchall()
    if city:
        rows = [r for r in rows if normalize(r["city"]) == normalize(city)]
    # Exact: the customer's own name for the site (an alias is "<name> <city>")
    exact = [r for r in rows if name and r["alias"] == normalize(f"{company} {r['city']}")]
    if exact:
        return _answer(conn, exact, customer_acct=customer_acct, role=role, order_ref=order_ref,
                       company=company, city=city)
    # Partial: the order's name is inside a longer name on file ("Polar Foods" in "Polar Foods Express").
    # It may be a different business, so it never fills: it's offered as a suggestion. If a person
    # says yes, add_link saves the customer's name for the site, and next time it is exact.
    partial = [r for r in rows if words and words <= set(r["alias"].split())]
    return _answer(conn, partial, customer_acct=customer_acct, role=role, order_ref=order_ref,
                   suggest=True, company=company, city=city, match="partial")


def recall_by_address(conn, *, customer_acct: str, role: str, street: str, city: str,
                      order_ref: str | None = None) -> dict:
    """The site at this address, in THIS customer's links only. For a stop the order gives an
    address for but no name (the consignee name the TMS needs). Same results as recall()."""
    key = facility_key({"name": "", "street": street, "city": city})
    rows = conn.execute(LINKS_SQL, (customer_acct, role)).fetchall()
    matches = [r for r in rows if _key(r) == key]
    return _answer(conn, matches, customer_acct=customer_acct, role=role, order_ref=order_ref,
                   street=street, city=city)


STOP_PARTS = ("company", "street", "city", "state", "zip")
ROLE_OF = {"origin": "pickup", "destination": "delivery"}


def apply_memory(conn, draft: dict, *, customer_acct: str | None, order_ref: str) -> tuple[dict, list[dict]]:
    """Complete the stops an order names from this customer's confirmed sites.
    Returns (new draft, fills): fills lists what memory filled, for the approver and the eval.

    The rules, the same ones test_cost_saving checks:
      - no customer account -> no lookup at all (a guessed customer is how sites leak)
      - a stop the order doesn't name (no company and no street) is never looked up
      - only a confirmed hit fills; candidates, ambiguous and misses change nothing
      - only blank parts are filled; a value the order states is never changed, and a ZIP or
        state that disagrees with memory means no fill at all (logged as a conflict)
      - the stop's question is removed only when the stop is now complete, and the customer
        gets a confirmation of the value used; needs_human is never changed
    """
    draft = json.loads(json.dumps(draft))          # work on a copy
    fills: list[dict] = []
    if not customer_acct:
        return draft, fills
    for field, role in ROLE_OF.items():
        stop = draft.get(field)
        if not stop:
            continue
        blanks = [p for p in STOP_PARTS if not stop.get(p)]
        if not blanks:
            continue
        if stop.get("street") and stop.get("city"):
            hit = recall_by_address(conn, customer_acct=customer_acct, role=role, street=stop["street"],
                                    city=stop["city"], order_ref=order_ref)
        elif stop.get("company"):
            hit = recall(conn, customer_acct=customer_acct, role=role, company=stop["company"],
                         city=stop.get("city"), order_ref=order_ref)
        else:
            continue                                # the order doesn't name this stop
        if not hit["fill"]:
            continue
        site = hit["facility"]

        clash = [p for p in ("state", "zip") if stop.get(p) and site.get(p) and stop[p].strip() != site[p].strip()]
        if clash:
            with conn:
                log_event(conn, "conflict", "code", customer_acct=customer_acct, facility_id=site["facility_id"],
                          link_id=site["link_id"], order_ref=order_ref, field=field,
                          order={p: stop[p] for p in clash}, memory={p: site[p] for p in clash})
            continue

        filled = {p: site[p] for p in blanks if site.get(p)}
        stop.update(filled)
        if all(stop.get(p) for p in STOP_PARTS):
            draft["questions"] = [q for q in (draft.get("questions") or []) if q.get("field") != field]
        place = ", ".join(str(stop[p]) for p in ("company", "street", "city", "state", "zip") if stop.get(p))
        draft.setdefault("confirmations", []).append({
            "field": field,
            "statement": f"We have {place} on file for this {role}. Let us know if that's not right."})
        with conn:
            log_event(conn, "fill", "code", customer_acct=customer_acct, facility_id=site["facility_id"],
                      version_id=site["version_id"], link_id=site["link_id"], order_ref=order_ref,
                      field=field, filled=filled)
        fills.append({"field": field, "filled": filled, "facility_id": site["facility_id"],
                      "link_id": site["link_id"], "confirmed_by": site["confirmed_by"],
                      "note": f"From memory: confirmed by {site['confirmed_by']} on {site['confirmed_at']}"})
    draft["memory_fills"] = fills       # for the approver: every value memory filled, marked as such
    return draft, fills


# ---------------------------------------------------------------------------
# Whose memory an order may use (Week 7 feedback): the key comes from the envelope
# ---------------------------------------------------------------------------
def customer_for_sender(sender: str | None, *, verified: bool, accounts: dict[str, str],
                        internal_domain: str) -> str | None:
    """The TMS customer account for an email, from its ENVELOPE only: the address the mail system
    delivered it from, and whether the mail system verified that sender (in production, Microsoft 365
    marks it internal, or its sender check passed). Never from order_text: a From line inside the body
    is text anyone can type (TC6 h3).

    Returns None, so memory stays off, when the sender isn't verified, is the broker's own staff (an ops
    forward or the broker's reply: the customer is someone else in the thread, and picking them out of
    the thread is the risky step), or isn't a known customer."""
    if not sender or not verified:
        return None
    domain = sender.rsplit("@", 1)[-1].strip().strip(">").lower()
    if domain == internal_domain.lower():
        return None
    return accounts.get(domain)


def use_memory(conn, request, response):
    """The one place memory touches an order: code, after the model call (the model never sees memory).
    The customer comes only from request.customer_acct, which the caller sets with customer_for_sender()
    from the verified envelope. Without one, memory is off and the approver is told why.
    Returns a new Response with memory_fills and memory_note set."""
    from schema import Response
    draft = json.loads(response.model_dump_json())
    draft.pop("order_status", None)                  # computed from rate_usd, not an input
    if not request.customer_acct:
        draft.update(memory_fills=[], memory_note="Memory not used: no verified customer for this email.")
        return Response.model_validate(draft)
    refs = draft.get("refs") or []
    order_ref = refs[0] if refs else f"received {request.received_date}"
    new, fills = apply_memory(conn, draft, customer_acct=request.customer_acct, order_ref=order_ref)
    new["memory_note"] = (f"{len(fills)} value(s) filled from memory; check them." if fills
                          else "Memory checked; nothing on file filled this order.")
    return Response.model_validate(new)

