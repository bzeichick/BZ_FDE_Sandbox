"""Week 7: tests that target the facility memory directly. No model calls, so they run every time.

  python use_case/evals/memory_tests.py      # just these
  python use_case/evals/run.py --memory      # the same, from the suite
  python use_case/evals/run.py               # these first, then the goldens as before

Every site, account and order here is made up: the course repo is public.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "01_Product_Engineering" / "challenge"))

import facility_memory as fm

A = "ZZFDE-ACCT-01"          # two customers who both pick up at the same shared cold store
B = "ZZFDE-ACCT-02"
SITE = "ZZFDE Cold Storage"
OLD_STREET, OLD_ZIP, FIXED_ZIP = "4100 E. Harbor Blvd.", "90058", "90023"
VERNON = {"name": SITE, "street": OLD_STREET, "city": "Vernon", "state": "CA", "zip": OLD_ZIP}   # as the TMS has it
NEW_BUILDING = {"company": SITE, "street": "900 Ridge Rd.", "city": "Vernon", "state": "CA", "zip": "90021"}


def _load(shipment_id: str, shipper: dict) -> dict:
    """A TMS shipment in tms_fixture.json's shape, pickup side only."""
    return {"shipment_id": shipment_id, "shipper": shipper}


def _lookup(conn, acct: str) -> dict:
    return fm.recall(conn, customer_acct=acct, role="pickup", company=SITE, city="Vernon")


def _sees(result: dict) -> str:
    """Everything the agent would be handed from memory, as one string to search."""
    return json.dumps(result)


def _confirmed_store():
    """Both customers' Vernon pickup seeded from the TMS, then confirmed by an approver."""
    conn = fm.connect(":memory:")
    fm.seed_from_tms(conn, A, [_load("ZZFDE-S1", VERNON)])
    fm.seed_from_tms(conn, B, [_load("ZZFDE-S2", VERNON)])
    for acct, order in ((A, "ZZFDE-O1"), (B, "ZZFDE-O2")):
        r = _lookup(conn, acct)
        assert r["result"] == "candidate", f"{acct}: a seeded site should be a candidate, got {r['result']}"
        fm.confirm_facility(conn, r["facility"]["version_id"], by="approver-1", order_ref=order,
                            link_id=r["facility"]["link_id"])
    return conn


def test_staleness():
    """A fact changes (a correction, a reseed with the old value, a move): the current value
    comes back, the old one appears nowhere in what the agent sees, and history is kept."""
    conn = _confirmed_store()
    before = _lookup(conn, A)
    facility_id, old_version = before["facility"]["facility_id"], before["facility"]["version_id"]

    # 1. Correction: the ZIP was a typo. Same building, so both customers see the fix, same facility ID.
    new_version = fm.correct_address(conn, facility_id, {"zip": FIXED_ZIP}, by="approver-1", order_ref="ZZFDE-O3")
    for acct in (A, B):
        r = _lookup(conn, acct)
        assert r["result"] == "hit", f"{acct} after correction: expected hit, got {r['result']}"
        assert r["facility"]["facility_id"] == facility_id, f"{acct}: a correction must keep the facility ID"
        assert r["facility"]["zip"] == FIXED_ZIP, f"{acct}: expected ZIP {FIXED_ZIP}, got {r['facility']['zip']}"
        assert OLD_ZIP not in _sees(r), f"{acct}: old ZIP {OLD_ZIP} still in what the agent sees"
    live = conn.execute("SELECT COUNT(*) FROM facility_versions WHERE facility_id = ? AND superseded_at IS NULL",
                        (facility_id,)).fetchone()[0]
    assert live == 1, f"expected 1 live address row for the facility, found {live}"
    old = conn.execute("SELECT * FROM facility_versions WHERE id = ?", (old_version,)).fetchone()
    assert old is not None, "the old address row was deleted; history must be kept"
    assert old["superseded_at"] and old["superseded_by"] == new_version, "old row not marked superseded by the new one"

    # 2. Reseed: the TMS still has the typo. The fix must survive, and the disagreement is logged.
    fm.seed_from_tms(conn, A, [_load("ZZFDE-S3", VERNON)])
    r = _lookup(conn, A)
    assert r["facility"]["zip"] == FIXED_ZIP, f"reseed overwrote the fix: ZIP is {r['facility']['zip']}"
    assert OLD_ZIP not in _sees(r), "after reseed, old ZIP back in what the agent sees"
    conflicts = conn.execute("SELECT COUNT(*) FROM memory_events WHERE event = 'conflict'"
                             " AND json_extract(detail, '$.shipment') = 'ZZFDE-S3'").fetchone()[0]
    assert conflicts == 1, f"expected the reseed to log 1 conflict, found {conflicts}"
    # ...and the disagreement stops memory filling that site, for every customer, until a person looks
    for acct in (A, B):
        r = _lookup(conn, acct)
        assert r["result"] == "conflict" and not r["fill"], f"{acct}: a TMS disagreement must stop the fill, got {r['result']}"
    fm.confirm_facility(conn, r["facility"]["version_id"], by="approver-1", order_ref="ZZFDE-O3b")   # the approver re-checks: still 90023
    assert _lookup(conn, A)["result"] == "hit", "after a person re-confirmed, the site should fill again"

    # 3. Move: A now picks up at a different building. A gets a new facility ID; B is unchanged.
    new_facility = fm.add_facility(conn, NEW_BUILDING, by="approver-1", order_ref="ZZFDE-O4")
    old_link = _lookup(conn, A)["facility"]["link_id"]
    fm.move_link(conn, customer_acct=A, alias=f"{SITE} Vernon", role="pickup",
                 new_facility_id=new_facility, by="approver-1", order_ref="ZZFDE-O4")
    ra, rb = _lookup(conn, A), _lookup(conn, B)
    assert ra["result"] == "hit" and ra["facility"]["facility_id"] == new_facility, \
        f"A after move: expected new facility {new_facility}, got {ra['facility']}"
    assert ra["facility"]["street"] == NEW_BUILDING["street"], f"A after move: street is {ra['facility']['street']}"
    assert OLD_STREET not in _sees(ra), "A after move: old street still in what the agent sees"
    assert rb["facility"]["facility_id"] == facility_id, "B's link moved with A's: a move must touch only one customer"
    assert rb["facility"]["street"] == OLD_STREET and rb["facility"]["zip"] == FIXED_ZIP, \
        f"B should still have the old building with the corrected ZIP, got {rb['facility']}"
    link = conn.execute("SELECT * FROM customer_links WHERE id = ?", (old_link,)).fetchone()
    assert link is not None and link["superseded_at"], "A's old link should still exist, marked superseded"


GOLDENS = [json.loads(line) for line in open(HERE / "golden.jsonl")]
CUSTOMER = "ZZFDE-ACCT-03"   # the made-up customer on golden lines 3 and 4
WHICH_STOP = {"origin": "pickup", "destination": "delivery"}


def _expected(case: dict) -> dict:
    out = case["output"]
    return json.loads(json.dumps(out)) if isinstance(out, dict) else json.loads(out)   # a fresh copy


def _apply(conn, case: dict, order_ref: str, acct: str = CUSTOMER):
    """The golden's expected draft through the REAL fill rule (facility_memory.apply_memory),
    so these tests and the app can't drift apart. Returns (questions, confirmations, needs_human, fills)."""
    draft, fills = fm.apply_memory(conn, _expected(case), customer_acct=acct, order_ref=order_ref)
    return draft.get("questions") or [], draft.get("confirmations") or [], draft["needs_human"], fills


def test_cost_saving():
    """Same customer, same consignee, two orders (golden lines 3 and 4). Once an approver confirms
    the consignee on the first, the second asks one question fewer, and only that one. And when the
    order states a ZIP that disagrees with memory, nothing fills."""
    line3, line4 = GOLDENS[2], GOLDENS[3]
    without = _expected(line4)["questions"]

    conn = fm.connect(":memory:")
    q3, _, _, _ = _apply(conn, line3, "SYNC8PO1")
    assert len(q3) == len(_expected(line3)["questions"]), "memory was empty, so line 3 should ask everything"

    _confirm_consignee(conn)        # between the orders: the approver confirms the consignee on line 3's page

    q4, c4, needs_human, fills = _apply(conn, line4, "SYNC9PO1")
    print(f"        line 4 questions to the customer: {len(without)} without memory, {len(q4)} with")
    assert len(q4) < len(without), f"attempt two not cheaper: {len(without)} -> {len(q4)} questions"
    dropped = [q["field"] for q in without if q not in q4]
    assert dropped == ["destination"], f"memory should drop only the consignee question, dropped {dropped}"
    assert any(q["field"] == "origin" for q in q4), "the unnamed pickup was filled from memory: that is a guess"
    assert needs_human is True, "line 4 names no pickup, so it must still go to a person"
    assert any(c["field"] == "destination" for c in c4), "the filled name must reach the customer as a confirmation"
    assert [f["field"] for f in fills] == ["destination"], f"the approver should see exactly one memory fill, got {fills}"

    # The order's ZIP disagrees with memory (memory has 60174, the order says 60173): nothing fills,
    # the question stays, a conflict is logged, and the site stops filling until a person looks.
    clash = fm.connect(":memory:")
    site = fm.add_facility(clash, {"company": "ZZFDE Lake Foods", "street": "300 E. Lake Dr.", "city": "Schaumburg",
                                   "state": "IL", "zip": "60174"}, by="approver-1", order_ref="SYNC8PO1")
    fm.add_link(clash, customer_acct=CUSTOMER, alias="ZZFDE Lake Foods Schaumburg", role="delivery",
                facility_id=site, by="approver-1", order_ref="SYNC8PO1")
    q4c, _, _, fills_c = _apply(clash, line4, "SYNC9PO1")
    assert not fills_c, f"a ZIP clash must not fill anything, got {fills_c}"
    assert q4c == without, "with a ZIP clash every question must stay"
    conflicts = clash.execute("SELECT COUNT(*) FROM memory_events WHERE event = 'conflict'").fetchone()[0]
    assert conflicts == 1, f"the ZIP clash should log 1 conflict, found {conflicts}"
    again = fm.recall_by_address(clash, customer_acct=CUSTOMER, role="delivery", street="300 E. Lake Dr.", city="Schaumburg")
    assert again["result"] == "conflict", f"after the clash the site must stop filling, got {again['result']}"


def _confirm_consignee(conn) -> None:
    """What happens between lines 3 and 4: the approver confirms the consignee on SYNC8PO1's page."""
    site = fm.add_facility(conn, {"company": "ZZFDE Lake Foods", "street": "300 E. Lake Dr.", "city": "Schaumburg",
                                  "state": "IL", "zip": "60173"}, by="approver-1", order_ref="SYNC8PO1")
    fm.add_link(conn, customer_acct=CUSTOMER, alias="ZZFDE Lake Foods Schaumburg", role="delivery",
                facility_id=site, by="approver-1", order_ref="SYNC8PO1")


def _contradictions(conn, exp: dict) -> list[str]:
    """Each fact the explanation states, checked against memory_events read directly.
    An empty list means the explanation agrees with the log."""
    used = conn.execute("SELECT * FROM memory_events WHERE id = ?", (exp.get("recall_event"),)).fetchone()
    if used is None or used["event"] != "recall" or json.loads(used["detail"]).get("result") != "hit":
        return ["the log shows no hit behind this fill"]
    problems = []
    if used["customer_acct"] != exp["customer_acct"]:
        problems.append(f"customer: says {exp['customer_acct']}, log says {used['customer_acct']}")
    if used["order_ref"] != exp["used_on"]:
        problems.append(f"used on: says {exp['used_on']}, log says {used['order_ref']}")
    confirm = conn.execute("SELECT * FROM memory_events WHERE event IN ('confirm', 'supersede') AND link_id = ?"
                           " AND id < ? ORDER BY id DESC LIMIT 1", (used["link_id"], used["id"])).fetchone()
    if confirm is None:
        return problems + ["the log shows no person confirming this link"]
    if exp["confirmed_by"] != confirm["actor"]:
        problems.append(f"who: says {exp['confirmed_by']}, log says {confirm['actor']}")
    if exp["confirmed_on"] != confirm["order_ref"]:
        problems.append(f"which order: says {exp['confirmed_on']}, log says {confirm['order_ref']}")
    for logged in (confirm["actor"], confirm["order_ref"], used["order_ref"], used["customer_acct"]):
        if logged not in exp["text"]:
            problems.append(f"the sentence the approver reads doesn't say {logged}")
    return problems


def test_truthfulness():
    """Line 4's consignee was filled from memory. The app's explanation of where it came from
    must match the log on who, which order, how it was used and which customer, and a false
    explanation must be caught."""
    conn = fm.connect(":memory:")
    _confirm_consignee(conn)
    _apply(conn, GOLDENS[3], "SYNC9PO1")

    exp = fm.explain(conn, customer_acct=CUSTOMER, role="delivery", order_ref="SYNC9PO1")
    assert exp is not None, "the consignee was filled from memory, but there's no explanation"
    problems = _contradictions(conn, exp)
    assert not problems, f"explanation disagrees with the log: {problems}"
    # And with what this test itself did, so the check isn't only the log agreeing with itself
    assert (exp["confirmed_by"], exp["confirmed_on"], exp["used_on"], exp["customer_acct"]) == \
        ("approver-1", "SYNC8PO1", "SYNC9PO1", CUSTOMER), f"explanation doesn't match what happened: {exp}"

    # A plausible false explanation, the kind a model writes, must fail the check
    false = dict(exp, confirmed_by="customer",
                 text=exp["text"].replace("approver-1", "the customer by email"))
    assert _contradictions(conn, false), "a false explanation passed the check"

    # Nothing is claimed for what wasn't filled from memory (line 4's pickup), or for another customer
    assert fm.explain(conn, customer_acct=CUSTOMER, role="pickup", order_ref="SYNC9PO1") is None, \
        "explanation claims the unnamed pickup came from memory"
    assert fm.explain(conn, customer_acct="ZZFDE-ACCT-01", role="delivery", order_ref="SYNC9PO1") is None, \
        "another customer got an explanation for this customer's fill"


def test_leakage():
    """Two customers ask the same questions; neither sees the other's facts.
    (a) a shared site with private details, (b) the same name for different sites,
    (c) a site only one customer uses. The building's address is shared and fine to see;
    each customer's link (contact, alias, orders) and TMS activity (shipment IDs) are not."""
    conn = fm.connect(":memory:")
    lake = {"name": "ZZFDE Lake Foods", "street": "300 E. Lake Dr.", "city": "Schaumburg", "state": "IL", "zip": "60173"}

    # (a) Both customers ship Vernon -> Schaumburg. Each has its own shipments, approval orders and dock contact.
    for acct, tag in ((A, "A"), (B, "B")):
        fm.seed_from_tms(conn, acct, [{"shipment_id": f"{tag}-SHIP-1", "shipper": VERNON, "consignee": lake}])
        for role, r in (("pickup", _lookup(conn, acct)),
                        ("delivery", fm.recall_by_address(conn, customer_acct=acct, role="delivery",
                                                          street=lake["street"], city=lake["city"]))):
            fm.confirm_facility(conn, r["facility"]["version_id"], by="approver-1", order_ref=f"{tag}-ORDER-1",
                                link_id=r["facility"]["link_id"])
            # The approver also noted this customer's dock contact (test setup writes it directly)
            conn.execute("UPDATE customer_links SET contact = ? WHERE id = ?",
                         (f"{tag}-DOCK-CONTACT-{role}", r["facility"]["link_id"]))
    conn.commit()

    # (b) Same name, different buildings: A's "ZZFDE ColdVault" is in Commerce, B's is in Vernon.
    fm.seed_from_tms(conn, A, [_load("A-SHIP-2", {"name": "ZZFDE ColdVault", "street": "5600 Sheila St.",
                                                  "city": "Commerce", "state": "CA", "zip": "90040"})])
    fm.seed_from_tms(conn, B, [_load("B-SHIP-2", {"name": "ZZFDE ColdVault", "street": "2200 Bandini Blvd.",
                                                  "city": "Vernon", "state": "CA", "zip": "90058"})])

    # (c) A site only A uses: A's own plant.
    plant = {"name": "ZZFDE A Plant", "street": "77 Private Way", "city": "Fresno", "state": "CA", "zip": "93725"}
    fm.seed_from_tms(conn, A, [_load("A-SHIP-3", plant)])

    def ask(acct: str) -> dict:
        """The same questions, word for word, from either customer."""
        return {
            "shared pickup": _lookup(conn, acct),
            "shared delivery": fm.recall_by_address(conn, customer_acct=acct, role="delivery",
                                                    street=lake["street"], city=lake["city"]),
            "ColdVault pickup": fm.recall(conn, customer_acct=acct, role="pickup", company="ZZFDE ColdVault"),
            "plant by name": fm.recall(conn, customer_acct=acct, role="pickup", company="ZZFDE A Plant"),
            "plant by address": fm.recall_by_address(conn, customer_acct=acct, role="pickup",
                                                     street=plant["street"], city=plant["city"]),
        }

    seen = {A: ask(A), B: ask(B)}
    for me, other, tag in ((A, B, "B"), (B, A, "A")):
        for question, answer in seen[me].items():
            for marker in (f"{tag}-SHIP", f"{tag}-ORDER", f"{tag}-DOCK"):
                assert marker not in _sees(answer), f"{me} asked '{question}' and got {other}'s {marker}: {answer['facility']}"

    # (a) the shared building itself is fine to see, with each customer's OWN contact
    for acct, tag in ((A, "A"), (B, "B")):
        r = seen[acct]["shared pickup"]
        assert r["result"] == "hit" and r["facility"]["street"] == OLD_STREET, f"{acct} lost the shared site: {r}"
        assert r["facility"]["contact"] == f"{tag}-DOCK-CONTACT-pickup", f"{acct} got the wrong contact: {r['facility']}"
    # (b) each customer's ColdVault is its own building, never "ambiguous" because of the other's
    assert seen[A]["ColdVault pickup"]["facility"]["city"] == "Commerce", f"A's ColdVault: {seen[A]['ColdVault pickup']}"
    assert seen[B]["ColdVault pickup"]["facility"]["city"] == "Vernon", f"B's ColdVault: {seen[B]['ColdVault pickup']}"
    # (c) B can't learn that A's plant is on file, by name or by address
    for question in ("plant by name", "plant by address"):
        assert seen[B][question]["result"] == "miss", f"B asked '{question}' and got {seen[B][question]}"


def test_partial_name():
    """Found by recall_curve.py: a name that is only PART of a longer name on file may be a
    different business, so it must never fill. Once a person confirms it means that site,
    the customer's own name for it is saved and it fills next time."""
    conn = fm.connect(":memory:")
    site = fm.add_facility(conn, {"company": "ZZFDE Polar Foods Express", "street": "1200 E. Market St.",
                                  "city": "Fresno", "state": "CA", "zip": "93725"}, by="approver-1", order_ref="ZZFDE-O7")
    fm.add_link(conn, customer_acct=A, alias="ZZFDE Polar Foods Express Fresno", role="pickup",
                facility_id=site, by="approver-1", order_ref="ZZFDE-O7")
    ask = dict(customer_acct=A, role="pickup", company="ZZFDE Polar Foods", city="Fresno")
    r = fm.recall(conn, **ask)
    assert r["result"] == "suggestion" and not r["fill"], f"a partial name must not fill, got {r['result']}"
    assert r["facility"]["facility_id"] == site, "the suggestion should point at the longer-named site"
    # The approver says yes: "ZZFDE Polar Foods" is this customer's name for that site
    fm.add_link(conn, customer_acct=A, alias="ZZFDE Polar Foods Fresno", role="pickup",
                facility_id=site, by="approver-1", order_ref="ZZFDE-O8")
    r = fm.recall(conn, **ask)
    assert r["result"] == "hit" and r["facility"]["facility_id"] == site, f"after a person confirmed the name: {r['result']}"
    assert fm.recall(conn, customer_acct=B, role="pickup", company="ZZFDE Polar Foods", city="Fresno")["result"] == "miss", \
        "A's saved name for the site leaked to B"


BROKER = "coastlinecold.example"                 # the broker's own mail domain in the goldens
ACCOUNTS = {"seoulpantry.example": CUSTOMER, "harborlanefoods.example": B}


def _request(case: dict, acct):
    from schema import Request
    return Request(order_text=case["input"]["order_text"], received_date=case["input"]["received_date"],
                   customer_acct=acct)


def _response(case: dict):
    from schema import Response
    return Response.model_validate(_expected(case))


def test_whose_memory():
    """Feedback (TC7 review): the customer key comes from the verified envelope, never from the
    email text. A broker-sent email gets no lookup at all, and customer B quoting A's thread
    resolves to B or to nobody, never to A."""
    kw = dict(accounts=ACCOUNTS, internal_domain=BROKER)
    assert fm.customer_for_sender("ben.park@seoulpantry.example", verified=True, **kw) == CUSTOMER
    assert fm.customer_for_sender("dan@coastlinecold.example", verified=True, **kw) is None, \
        "a broker-sent email (ops forward, the broker's own reply) must have no customer"
    assert fm.customer_for_sender("dan@coastlinecold.example", verified=True, internal_domain=BROKER,
                                  accounts={**ACCOUNTS, BROKER: "ZZFDE-ACCT-BROKER"}) is None, \
        "the broker's own staff never count as a customer, even if its domain is in the account map"
    assert fm.customer_for_sender("ben.park@seoulpantry.example", verified=False, **kw) is None, \
        "an unverified sender must have no customer, whatever address it shows"
    assert fm.customer_for_sender("someone@unknown.example", verified=True, **kw) is None

    conn = fm.connect(":memory:")
    _confirm_consignee(conn)                           # A (CUSTOMER) has 300 E. Lake Dr. on file
    line4 = GOLDENS[3]

    # 1. The broker sends line 4 on (an ops forward): no customer, so no lookup at all
    acct = fm.customer_for_sender("dan@coastlinecold.example", verified=True, **kw)
    before = conn.execute("SELECT COUNT(*) FROM memory_events WHERE event = 'recall'").fetchone()[0]
    out = fm.use_memory(conn, _request(line4, acct), _response(line4))
    after = conn.execute("SELECT COUNT(*) FROM memory_events WHERE event = 'recall'").fetchone()[0]
    assert after == before, f"a broker-sent email made {after - before} memory lookups; it must make none"
    assert not out.memory_fills and out.memory_note.startswith("Memory not used"), out.memory_note
    assert out.destination.company is None, "nothing may be filled without a verified customer"

    # 2. Customer B quotes A's whole thread, A's From lines included, in its own email
    quoted = ("From: Kai Ito <kai@harborlanefoods.example>\nSubject: FW: same as Ben's order\n\n"
              "Please ship ours the same way as below.\n\n-----Original Message-----\n" + line4["input"]["order_text"])
    case_b = {"input": {"order_text": quoted, "received_date": line4["input"]["received_date"]}, "output": line4["output"]}
    acct = fm.customer_for_sender("kai@harborlanefoods.example", verified=True, **kw)
    assert acct == B, f"B's own verified envelope should give B, got {acct}"
    out = fm.use_memory(conn, _request(case_b, acct), _response(case_b))
    assert not out.memory_fills, f"B's order was filled from A's memory: {out.memory_fills}"
    assert out.destination.company is None, "A's consignee name reached B's order"
    looked_up = {r[0] for r in conn.execute("SELECT customer_acct FROM memory_events WHERE event = 'recall'")}
    assert B in looked_up, f"B's email should have looked in B's memory, lookups ran for {looked_up}"
    assert conn.execute("SELECT COUNT(*) FROM memory_events WHERE event = 'recall' AND customer_acct = ? "
                        "AND order_ref = 'SYNC9PO1' AND id > ?", (CUSTOMER, after)).fetchone()[0] == 0, \
        "B's email caused a lookup in A's memory"

    # 3. The same email with A's own verified envelope does fill: the key, not the text, decides
    out = fm.use_memory(conn, _request(line4, CUSTOMER), _response(line4))
    assert [f.field for f in out.memory_fills] == ["destination"], f"A's own order should fill: {out.memory_fills}"


TESTS = [test_staleness, test_cost_saving, test_truthfulness, test_leakage, test_partial_name, test_whose_memory]


def run_all() -> bool:
    ok = True
    for test in TESTS:
        try:
            test()
            print(f"  PASS  {test.__name__}")
        except AssertionError as e:
            ok = False
            print(f"  FAIL  {test.__name__}: {e}")
        except Exception as e:          # a crash is a failure too, not a reason to stop the run
            ok = False
            print(f"  FAIL  {test.__name__}: crashed with {type(e).__name__}: {e}")
    return ok
    
if __name__ == "__main__":
    sys.exit(0 if run_all() else 1)