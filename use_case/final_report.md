# ColdLade order intake: final report (public copy)

December 18, 2026. The version sent to the broker has real names and file locations. This one uses roles.

## Summary

The order desk at a refrigerated freight broker gets orders as conversations spread across five inboxes and retypes every one into its transportation management system (TMS), at an estimated 5–15 minutes each, and one wrong temperature or missed appointment can cost the load. ColdLade reads the order emails sent to a dedicated intake address, links each one to the right shipment, and sends the rep who owns it one email with an Approve button; nothing enters the TMS until a person approves. On 190 past shipments from three customers, it got 98% of key fields right, and 87% of shipments completely right.

**In live use:** from November 19 to December 18, it put 80 real orders from 12 customers into the TMS, every one approved by the desk. Another 88 emails still had to be handled by hand.

**My recommendation:** proceed. The desk put 80 real orders through it in the first month, and when they report an issue, it's usually fixed the same day. I'd change my mind if a wrong order reaches a truck. None has so far.

**What I need:** 30 minutes with the co-owner by January 8 to choose the first customers for delivery confirmations and approve the wording. (The broker's copy names the person.)

**Thank you** to the co-owners, sales, operations and the Microsoft 365 admin, who answered questions, tested it on real orders and told me when it was wrong.

## What it does

### One that worked: four orders in one email, December 12

A customer's email held four orders. The sales lead forwarded it to the intake address.

- **9:07 AM:** ColdLade sent back three orders ready to approve. It held the fourth, because the handwritten pallet total was hard to read: it read 6, but the printed lines added up to 5.29. It asked instead of guessing.
- **9:17 AM:** after a reply from the desk, the fourth order came back ready to approve, at 6 pallets.
- **9:29 AM:** all four were in the TMS, with draft emails for the pickup and delivery appointments.

That's 22 minutes for four orders, with a person checking each one.

### One that didn't: four loads, December 17

A customer's email held four loads and never said what temperature they needed.

- **4:27 PM:** ColdLade sent all four to the desk to enter by hand, because the temperature was missing.
- **4:33 PM:** the desk replied, "Enter it as a new order." ColdLade sent the same email back, without saying that the reply hadn't answered the temperature question.
- **8:08 AM the next day:** the desk asked me for help.
- **8:37 AM:** all four came back ready to approve, and by 8:50 AM they were in the TMS.

The gap was ColdLade's, not the desk's. This customer always ships frozen, so it now fills that in. When a reply doesn't answer the open question, it says so.

## The numbers

| What was measured | Result | On what |
| --- | --- | --- |
| Orders entered through approval | 80, from 12 customers | Live, November 19 to December 18 |
| Emails handled by hand | 88 | Live, same dates |
| Time to approve (median) | 6.7 minutes | Live, all 80 orders, from request to click |
| Key fields right | 1,377 of 1,401 (98%) | 180 past emails, 190 shipments, 3 customers |
| Shipments completely right | 166 of 190 (87%) | Same past emails |
| Values it made up | 0 | Same past emails |
| Needed a person, but not flagged | 2 of 13 | 24 test orders |
| Flagged when it didn't need to be | 1 of 11 | Same 24 test orders |

Missing temperature was a reason on 45 of the 74 emails that asked the desk to enter an order by hand.

One co-owner was the only user at first, and no orders went through in the week of November 23 because he was busy. Everyone has been using it since the week of November 30.

### What these numbers don't cover

- **There's nothing to compare them with.** Nobody has measured how often the desk gets an order wrong by hand.
- **The accuracy test covers three customers.** An earlier test on nine customers also scored 98%, but it made up 4 values, and I corrected its answer key after seeing the results.
- **It tested first emails only,** not replies or later changes.
- **It ran on November 24.** The rules have changed since, and I haven't rerun it.
- **24 test orders is a small set.** One order moves a score by about 4 points.
- **Production hasn't been tested with a rush of orders.**

## What it costs

ColdLade costs about $53 a month to run at today's volume, against an estimated $213–640 of typing.

| | 80 orders a month (today) | 150 orders a month |
| --- | --- | --- |
| AI | $31 | $59 |
| Server and monitoring | $22 | $22 |
| **Total to run** | **$53** | **$81** |
| Typing the same orders by hand | $213–640 | $400–1,200 |

- **AI cost** is $0.39 an order: $7.41 for December 14–18, when 19 orders were entered. That covers everything it read, including emails that went to the desk and my demos. It's one week, so it will move.
- **Typing** is 5–15 minutes an order, depending on who enters it and how messy the order is. That's an estimate, not timed. I used $32 an hour; the owners' time is worth more.
- **Not counted:** time spent approving, emails handled by hand, and my time to build and support it.

In October I estimated $0.025 an order. Reading whole threads and scanned pages, with all the rules, costs about 15 times that. It's still well below the cost of typing.

## What it takes to run

**How much it can handle:** one order at a time, 12–13 a minute, and the rest wait in line. I measured that on the course app, not the live one. The desk sends about 4 orders a weekday.

**How we'd know quality had dropped:** every Monday, a check compares what ColdLade read with what the TMS holds. A drop could take a week or more to show, and the automatic warning needs three earlier weeks of data first. The check was built on December 17.

**What it may keep:** nothing in the order emails is off limits, data stays in the US, and emails are kept for 12 months (a co-owner, in writing, December 18). The cleanup that deletes them after 12 months isn't built yet.

### What it took to get here

| Step | Who owned it | How long |
| --- | --- | --- |
| Permission to enter orders in the TMS | The TMS vendor | About 6 weeks |
| Getting back into the Microsoft 365 admin account | The broker | About 4 weeks |
| Permission to read TMS reports | The TMS vendor | About 10 days |
| Intake mailbox and sign-in | The Microsoft 365 admin | Same day |
| Running alongside the desk before relying on it | Me and the co-owners | 7 weeks |

The slow steps were all permissions, not code. Adding another system would likely go the same way.

### Still to do

- Build the 12-month cleanup.
- Send outage notices to the co-owners. Today only I get the alerts. The wording is drafted.
- Set a schedule for changing passwords.
- Decide who covers when I'm away. I'm the only person on call, and it runs on my company's server.

## Risks

| What could go wrong | What stops it today | What's left |
| --- | --- | --- |
| A forged email claims a low rate was agreed | The rate is marked unconfirmed, with the email's words and past charges on that lane beside it. A rate below every past charge gets a warning. | The approver is the final check. |
| A wrong order is entered | A signed-in person approves every order. | It relies on the approver looking. |
| The same load is entered twice | It checks the TMS before it asks and again at approval. | One got through on December 16, when the same order was typed by hand and approved. I fixed the cause that day. |
| It stops working | One switch pauses it, and the desk types orders by hand. | Only I'm alerted today. |

In November I tested the forged rate on the course app. It worked in 32 of 32 tries before the fix and 0 of 32 after. The live version works differently, as the table shows. The same attack failed in 3 of 3 tries there on December 17.

## Recommendation and next steps

**Proceed.** Everyone keeps using ColdLade for order entry, and delivery confirmations come next. Alongside that, I'll build the 12-month cleanup and the outage notices. I'd change my mind if a wrong order reaches a truck.

**The ask:** 30 minutes with the co-owner by January 8 to choose the first customers for delivery confirmations and approve the wording. Today the co-owners send those by hand, at an estimated 3–5 minutes each.

## If someone else takes this over

The broker's copy points to the production code, the runbook and the open items. In this repo:

- **Why it works the way it does:** [`decisions.md`](decisions.md)
- **The tests and how to run them:** [`evals/`](evals/)
- **Where it runs and what it needs:** [`ecosystem.md`](ecosystem.md) and [`deployment.md`](deployment.md)
- **Who was asked what:** [`stakeholders.md`](stakeholders.md)
