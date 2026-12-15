# Technical Challenge 7 — Memory, and evals that test it

> **Read first:** [`use_case/CHARTER.md`](../../use_case/CHARTER.md).

Add memory to your application, plus evals that test the memory **directly**.
Testing the whole app and hoping the memory works doesn't count.

<table>
  <tr><td width="110"><strong>Outcome</strong></td>
  <td>Memory that demonstrably works, and three tests that would catch it when it stops.</td></tr>
  <tr><td><strong>Due</strong></td>
  <td>End of Week 7.</td></tr>
</table>

---

## Part 1 — Pick one kind, and say why

You do not need all three. Most applications need one, and choosing is part of
the work:

- **Semantic**, if your users have stable facts your app keeps asking for.
- **Procedural**, if your app solves the same kind of problem again and again
  and works it out from scratch each time.
- **Episodic**, if anyone will ever ask "why did it do that?" In a regulated
  firm, they will.

Write down your choice, and the kinds you rejected, in `use_case/decisions.md`.
**If your app does not need memory, that is a valid answer.** Say so, with the
reason, and build the smallest version anyway so you have measured the thing
you are declining.

## Part 2 — Build it

SQLite is the recommended default. It is transactional, does full-text search,
is one file, and has no server. Reach for a vector store only if you can say
what search by meaning buys you that full-text search (FTS) does not.

**Handle the staleness problem explicitly.** Facts change. Supersede-on-write
keeps one live entry per subject, and it is the default we recommend.
Session 13 shows what happens without it.

## Part 3 — Three tests, in the Week 4 harness

"The app seems to remember" is not a test. These tests target the memory:

1. **Staleness.** Store a fact, change it, and assert the current value comes
   back and the old one does not.
2. **Cost saving.** Run a task twice, measure steps or tokens, and assert
   attempt two is cheaper. This is the metric a business understands.
3. **Truthfulness.** Have the agent do something, ask it to explain, and assert
   the explanation matches **your** log of what happened. The model's account
   of itself is not the log.

**If your app has any notion of users, add the leakage test.** Two users ask
the same question. Assert neither sees the other's facts.

---

## Submission

- [ ] One kind of memory, implemented, with the choice and rejects in `decisions.md`.
- [ ] Staleness handled explicitly. Say which of recency / supersede / validity
      windows you used.
- [ ] Three memory tests in `use_case/evals/`, running with everything else.
- [ ] The leakage test, if you have users.
- [ ] A before/after on your Week 4 numbers. **Memory can make things worse.**
      A wrong fact retrieved confidently is worse than no fact, and you should
      find out whether that happened in your app.

**Strongly recommended**

- [ ] Measure recall quality at 10, 100, and 1,000 entries. The curve tells you
      when FTS stops being enough.
- [ ] One spec file, from Session 14, for a real piece of your work.

---

## If you get stuck

**"My app has no memory need."** Good, say so with a reason. Then build
semantic memory for one user preference anyway. It takes ten minutes, and it
means your "we don't need it" is measured.

**"The memory makes answers worse."** That is a real and common result. A
retrieved wrong fact pushes out correct reasoning. Work out whether it is
retrieval (the wrong entry) or staleness (the right entry, out of date). The
fixes are completely different.

**"I can't measure the procedural saving."** Count anything: tool calls, model
calls, turns, seconds. An imperfect proxy you actually measure beats a perfect
metric you don't.

**"My episodic explanations are plausible but I can't verify them."** Then you
have found the important failure. Write episodic entries from **observed
events**. Log the tool call that happened, not the model's description of it.

## Submission (TC7)

[Loom](https://www.loom.com/share/adaa79f7dd3b4f6e90b7eb55644ed07b)

### 1. One kind of memory, and the ones I rejected

**Semantic memory of confirmed pickup and delivery facilities** (`01_Product_Engineering/challenge/facility_memory.py`, SQLite). Location questions are what the app asks customers most: 7 of the 13 customer questions in the goldens, on 4 of 24 orders. Once someone at the broker has confirmed a site's address or consignee name, the next order from that customer shouldn't ask again.

- **Episodic, rejected as the kind:** it saves no questions. The "why did it do that?" it answers is covered by the event log this memory writes anyway (`memory_events`, below).
- **Procedural, rejected:** intake is one model call per email, so there's no method to learn.
- **A vector store, rejected:** lookups are exact names and addresses within one customer, where search by meaning adds wrong matches. The recall curve (section 5) agrees.

Full reasoning, with what would change my mind, is in the Week 7 row of `use_case/decisions.md`.

The design, in one breath: a shared address book (one stable ID per building, its address versioned) plus each customer's own links to it, keyed on the TMS customer account number (the customer's name for the site, its role, dock contact, the customer's own TMS shipment IDs). Candidates are seeded from TMS shipments. Only a broker staff member answering the confirm question on an order's approval page makes one confirmed. **Only a confirmed exact hit fills a field.** The filled value goes to the customer as a confirmation, and to the approver marked "from memory" with who confirmed it and when. A stop the order doesn't name is never looked up, and memory never changes `needs_human`.

### 2. Staleness: which method

**Supersede-on-write**, plus two rules of my own. No recency ordering and no validity windows.

- **Supersede-on-write:** one live row per facility and one per customer + name + role, enforced by partial unique indexes, so a second live row is a database error. Old rows are kept, marked superseded. An address correction supersedes the building's row (every customer sees the fix). A move supersedes one customer's link (other customers keep the old building).
- **Confirmed beats candidate:** a TMS reseed never overwrites a confirmed value. It logs a conflict.
- **Confirmed facts expire on disagreement:** once the TMS or an order disagrees with a confirmed fact, that site stops filling, for every customer, until a person re-confirms it. Added after the before/after (section 4).

### 3. The memory tests, in `use_case/evals/`

`memory_tests.py` runs first on every `run.py` (no model calls); `run.py --memory` runs only these. A failing or crashing memory test fails the run.

| Test | What it does | What it catches |
| --- | --- | --- |
| Staleness | A correction, a TMS reseed with the old ZIP, then a move | The old value anywhere in what the agent is handed; more than one live row; a reseed undoing a fix; a disagreement that doesn't stop the fill; a move applied to every customer |
| Cost saving | Golden lines 3 and 4, same customer and consignee | Line 4 must ask 3 → 2 questions, drop only the consignee question, still ask the pickup it doesn't name, and keep `needs_human` true |
| Truthfulness | Explains where line 4's consignee came from | The explanation is built by code from `memory_events`, never by the model. It must match the log on who confirmed it, on which order, where it was used and for which customer, and a plausible false explanation ("the customer, by email") must fail the check |
| Leakage | Two customers ask the same questions | A shared site with private details, the same name for two different sites, and a site only one customer uses. Neither customer may see the other's contacts, orders or TMS shipment IDs |
| Partial name | "Polar Foods" asked, "Polar Foods Express" on file | Must not fill until a person confirms the name. Added after the recall curve (section 5) |

Each test was also run against a deliberately broken memory, and each failed.

**What the tests found:** the leakage test failed on its first run. A shared address row carried another customer's TMS shipment IDs, so customer B's lookup showed customer A's shipment numbers. I fixed it by keeping everything about a customer on its own link.

### 4. Before/after on my Week 4 numbers

*As first submitted. Superseded by section 8, after review: the snapshot below was made up, and the customer for broker-sent emails was labelled by hand.*

One pipeline run on 24 goldens (Opus 5.5, 11/29), scored three ways from the same model outputs (`memory_before_after.py week7-before`). Memory runs in code after the model call, so the comparison is exactly paired, with no extra model calls. The memory snapshot is made up: past approvals for sites the goldens name, plus two traps, a **stale ZIP** and the **same name for two sites**. The third column adds one later TMS shipment that already has the stale site's current ZIP.

| | memory off | memory on | memory on + TMS check |
| --- | --- | --- | --- |
| temperature | 0.88 | 0.88 | 0.88 |
| silent_gaps | 0.96 | 1.00 | 0.96 |
| needs_human | 0.92 | 0.92 | 0.92 |
| missed escalations | 1 of 13 | 1 of 13 | 1 of 13 |
| false escalations | 1 of 11 | 1 of 11 | 1 of 11 |
| questions to customers | 42 | 39 | 39 |
| location questions | 16 | 13 | 13 |
| wrong fills | — | 1 of 5 | 0 of 4 |

**Memory made things worse, and a Week 4 score went up because of it.** On line 16 the model never asked for a ZIP, its only `silent_gaps` miss. Memory filled that gap with an out-of-date ZIP, and `silent_gaps` went to a perfect 1.00. The Week 4 scorers can't tell a right fill from a wrong one; only the fills list in this report can. This was staleness (the right entry, out of date), not retrieval (the wrong entry), so the fix was an expiry rule, not better matching. With the rule, the stale ZIP isn't filled, line 16's gap shows again as the model's own miss, and the savings stay. The same-name trap held in both columns: line 3's "ColdVault" in Commerce got the Commerce site, not the Vernon one.

### 5. Recall quality at 10, 100 and 1,000 entries

`recall_curve.py`: N made-up sites for one customer (every lookup is limited to one customer, so sites per customer is the size that matters), 10 stores × 200 labelled lookups per size. The lookups are exact name, address spelled differently, words run together, name only, and not on file.

| Sites | Wrong hits, first version | Wrong hits, exact match first | Right hits now (of 2,000) | Suggestions (asks) | ms per lookup |
| --- | --- | --- | --- | --- | --- |
| 10 | 0 | **0** | 987 | 0 | 0.1 |
| 100 | 8 (0.4%) | **0** | 869 | 8 | 0.6 |
| 1,000 | 35 (1.8%) | **0** | 701 | 35 | ~6 |

The curve found the risk: in my first version, an order's name words only had to be *contained in* a longer name on file. "Polar Foods" in Fresno, not on file, filled "Polar Foods Express" in Fresno. That grows with the number of sites. Now an exact name fills, and a partial one becomes a suggestion the customer is asked about. When a person confirms a suggestion, the customer's own name for the site is saved, so next time it's exact. Wrong hits are 0 at every size, and right hits went up, because "Polar Foods" no longer collides with "Polar Foods Express" when both are on file. The 300 misses at every size are run-together names ("PolarFoods"). They're the only place FTS or fuzzy matching would help, and they're safe, because the customer is asked.

**Reference size, from the broker's real TMS data** (counts only, 237 shipments, 7/28–11/11): the biggest customer has 45 sites, the next 34 and 29. 196 sites in all, 11 of them used by more than one customer, which is why there's a shared address book. Realistic sizes are 10 to 100, not 1,000, so plain SQLite with exact matching is enough. FTS isn't needed.

### 6. Spec file (Session 14)

`use_case/specs/facility_matching.md`, with its checker `use_case/specs/check_facility_matching.py` (exit 0 = every criterion holds): the goal, four acceptance criteria and four constraints for the name-matching rule. The Session 14 lesson showed up for real. "0 wrong hits" alone was passed by a cheat whose name lookup never fills anything: 0 wrong hits at every size. The checker also requires a minimum number of right hits (a value, not just the absence of errors), and the cheat fails it: 300 right hits against a required 940.

### 7. Still open

- **Not wired into the app.** The course `Request` has no customer account, and memory must never guess one, because a guessed customer is how sites leak. The before/after applies `apply_memory` to saved endpoint outputs, the same code path `solve()` would run. In production, ColdLade matches customers by their verified TMS account.
- **A site that changed and hasn't shipped since** still fills from memory. The expiry rule needs the TMS to have seen the new value. The customer's confirmation is the last check.
- **Suggestions and candidates aren't yet worded into the customer question** ("We have … on file, is that right?"). They're returned, and the approver can see them.

### 8. After review (12/15)

Both reviewers were right, and one "right" fill in section 4 was wrong: I invented "5600 Sheila St." for line 3, and line 8, from the same customer a day earlier, says 5500. What changed:

- **The customer key comes from the envelope, never the text.** `Request.customer_acct` is set by the caller; `customer_for_sender()` maps a verified sender to a TMS account; broker staff, unverified and unknown senders get none, and then memory makes no lookup and tells the approver why. A person who approves a broker-sent order and confirms its customer saves its sites for that customer. The model never sees the key or the memory fields.
- **Memory is built by replaying the goldens in date order**, and every fill is checked against every golden that states the same building. Result: 42 → 41 questions (line 3 gets 5500 from line 8, right), 0 wrong fills, escalations unchanged; the planted stale ZIP is still caught by the TMS check. 42 → 39 was a ceiling, not a rate.
- **The real rate, over the broker's TMS history** (389 shipments, 21 customers, counts only, `replay_tms_history.py`): a stop was already on file with the right ZIP 43–55% of the time, depending on what stands in for a person's confirmation (2+ matching shipments vs any one); on file with a different ZIP 1.8–3.7%, most of it another building with the same name, which the name-plus-city key would not fill, leaving about 0.5–1% truly stale.
- **Tests:** `test_cost_saving` goes through `apply_memory` itself, with a ZIP-clash case where nothing fills; new `test_whose_memory` covers broker-sent mail (no lookup), unverified senders, and customer B quoting A's thread (B or nobody, never A).

Full detail, with both tables, is in `use_case/decisions.md` under "Week 7 review fixes".

