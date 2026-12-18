# The ecosystem you deploy into

Where your application would actually run, inside your actual firm.

> **Week 1 starts this file. Week 9 finishes it.**
> TC1 Step 10 asks eight questions. The full Week 9 checklist has around thirty,
> and the eight are a strict subset — so nothing here gets thrown away.

Describe patterns, not specifics. "On-prem OpenShift, images from an internal
registry, no public egress" is useful to everyone and identifies nobody. Never
put real hostnames, IPs, or architecture diagrams in this file.

---

## Week 1 — the first eight questions

<!-- Answered in TC1 Step 10. Bring these back from a real conversation. -->

**Who did you ask?** (role, not name)

Co-owner of the freight brokerage. Internal tooling is run by an outside consultant (me), so I'm also the partial platform owner.

| # | Question | Answer |
| :---: | --- | --- |
| 1 | Where do internal apps run? (k8s, ECS, App Service, a VM someone maintains) | A small Ubuntu cloud VM I administer, which already runs a production report. This app would run there in Docker behind Nginx on its own subdomain. |
| 2 | Which cloud? AWS, Azure, GCP, on-prem, several? | AWS (Lightsail), under my consulting company’s account; DNS through Cloudflare. |
| 3 | Is there an internal container registry? | None. Build the image on the server, or push to a private GitHub or AWS registry. |
| 4 | How do users log in? (Okta, Entra ID, Ping, SAML, homegrown) | Email runs on Microsoft 365, but need to figure out admin access. Per-person passwords at Nginx for the trial. |
| 5 | Can the app reach the internet? Egress proxy? Allowlist? | Open outbound; the server already calls the TMS web services and an external LLM. The TMS’s production web services only accept this server’s address. |
| 6 | Where do secrets come from? (Vault, Secrets Manager, Key Vault) | A .env file on the server; no secrets manager. |
| 7 | Who approves a deployment, and what review does it need? | The owners; no formal review. The TMS vendor separately approves production web-service access. |
| 8 | Is there an approved internal LLM endpoint already? | None. A direct Anthropic API key paid by my consulting company; alternatives if needed are AWS Bedrock, Microsoft’s AI service, or a self-hosted model. |

**What surprised you?**

Nobody internally knows how to access the Microsoft 365 admin, so single sign-on is blocked.

**What would you have to change about your app to deploy there?**

- Run behind Nginx on localhost only, with TLS and per-person passwords for the trial; switch to MS 365 once admin account is recovered.
- Put `@gradio/client` in the image instead of loading it from CDN.
- Read the api key from a .env on the server, not from the repo.
- Add a restart policy and send logs so that they can be seen.
- Check memory, and likely size up the instance.
- Don't let it run the mailbox-reading job.

---

## Week 1 — what your machine told you
**10/08/2026**

host	why	status	signed by
pypi.org	Python packages	OK	GlobalSign nv-sa
files.pythonhosted.org	the actual wheel downloads	OK	GlobalSign nv-sa
api.openai.com	the model API	OK	Google Trust Services
cdn.jsdelivr.net	the CDN the Week 1 frontend uses	OK	Sectigo Limited
huggingface.co	open weights, Weeks 2 and 8	OK	Amazon
registry-1.docker.io	container images	OK	Amazon
github.com	this repository	OK	Sectigo Limited
Verdict: Open network, public CAs, no proxy. Nothing here will bite you.

**Does this match what you were told in the table above?** Where it doesn't, that
gap is worth chasing — it usually means a proxy nobody documented.

---

## Week 3 — retrieval dependencies

**Was the CLIP download blocked?** No. The network is open (see Week 1), and the
CLIP and local text-embedding models downloaded from Hugging Face on the first
run, without a token (unauthenticated, so rate-limited, but it completed).

**What I'd do in production anyway:** bake the model files into the Docker image
at build time and pin the version, rather than downloading on first use. There is
no internal artifact store, so the image (pushed to a private registry) is the
artifact store; the model becomes a versioned dependency like any other, and a
Hugging Face outage or rate limit can't break a restart.

**Probably not needed at all:** my non-text content is scanned documents (bills of
lading, POs, appointment confirmations), and the plan is to parse them to text
(Strategy A), not search them by pixels. If that holds after measuring, CLIP never
ships.

**Which vendors would see customer data:**
- Vision parsing of scans: the same LLM provider already used for chat, under
  the same key and the owners' existing OK. No new vendor.
- Hosted text embeddings: a second provider would receive the text of customer
  orders and emails. The owners are fine with an additional AI vendor (confirmed
  10/23/2026), so this is approved. Fallback if that ever changes: a local
  embedding model in the image (no data leaves the server), or BM25 alone,
  which needs no model.
- A hosted multimodal embedding endpoint: not considered. It would add a third
  vendor for content that isn't actually visual.

**Mail access now comes from Microsoft 365, scoped to one mailbox (updated 10/26).** A registered app
reads one co-owner's mailbox read-only through the Microsoft Graph API (Mail.Read, limited by the tenant
to that mailbox; a test against a second mailbox was refused). A job on the broker's server runs every 15
minutes on weekdays, keeps only business mail (newsletters, billing and system mail are skipped and
never downloaded), and the app reads what has been pulled since the export.
- What it changes: the corpus is no longer only a static export, and per-mailbox access is now
  possible at the source rather than rebuilt by hand.
- What it doesn't: the one mailbox still receives copies of the shared order, dispatch and accounting
  addresses and of the other co-owner's mail, so per-user permissions on the retrieval tools still have
  to be rebuilt as tags at index time (see the Week 3 decision). Indexing each person's own mailbox is
  the cleaner route, and it now needs only that mailbox added to the app's scope.
- Still missing: TMS shipments don't update from this feed (it skips the broker's own carrier tenders,
  where the rate confirmations come from); that needs the TMS export, held for Week 5.

---

## Week 6 — who can write to what it reads

- Email body and subject line: today, anyone who can get mail into the one co-owner's mailbox the app reads through Microsoft Graph (see Week 3). That includes anyone who emails that co-owner directly, anyone who emails the shared order, dispatch or accounting addresses, and anyone who emails the other co-owner, because copies of all of those land in that mailbox. Go-live plan: a separate intake@ address that only the app reads, so the writer becomes anyone who can email intake@, which means anyone on the internet who has the address.
- Quoted thread history: everyone who has ever written in the thread, including colleagues’ earlier replies and forwarded third parties
- Attachments (PDFs, scanned BOLs, packing lists): often a third party (the shipper), forwarded by the customer
- Images the model reads (appointment screenshots): the receiving facility’s system
- From address and sender name: anyone, since it’s easy to fake, and it decides which customer profile is loaded
- Customer profiles (graded app): generated from TMS shipment records (`wiki.py`), not from email. Writer: whoever can write those records, meaning ops and anyone else the TMS lets edit a load (the same writers as the TMS line below). Building profiles from past emails is ColdLade's production plan. If that ships, the writer becomes anyone who ever emailed.
- Stored history corpus (`answer_from_history` in `01_Product_Engineering/challenge/app.py`: past emails, shipments and attachments): anyone who ever emailed, plus the third parties behind forwarded attachments and the TMS editors behind shipment records. This is a separate source from the live inbound email. A poisoned email from months ago can resurface in a different person's query long after anyone has stopped looking at it.
- TMS records returned by lookups: ops, and anyone else the TMS lets edit a load
- Question box (the free-text question passed to `chat()` and `answer_from_history(question=...)`): colleagues signed in with the per-person Nginx passwords (trial), later Microsoft 365 sign-in. Trusted, but it is still an entry point, and anything pasted into it (an email snippet, a customer's text) brings that text's writer along with it.

I’d poison an attachment first. It’s often written by a third party, not the customer, so an honest customer forwards it without reading every line, and instructions can be hidden where a person won’t see them but the model will (white text on a white background in a PDF). It has already happened by accident: a shipper’s own “Bill To” field steered the model into the wrong value.

---

## Week 9 — the full checklist

<!--
  TC9 extends this same file. Do not start a new one: the point is that the git
  history shows one continuous piece of work from Week 1 to Week 9.
-->

<!-- Week 9 -->

**Who did you ask?** Me, as the administrator of the server and the cloud account
(from my deployment records, Oct–Dec 2026); the co-owner, the broker's
Microsoft 365 admin and the TMS vendor where marked. By Week 9 the app
(the production version of this course's order endpoint) had been live since 12/14,
so most answers describe what is running, not a plan.

**The shape:** a set of scheduled Python jobs and one small web page on a single
cloud VM. It reads email sent to a dedicated intake mailbox, proposes orders, and
enters each one into the TMS only after a person at the broker approves it. There is
no platform team: I am the builder, the platform owner and the person on call.

### What changed since the Week 1 eight

| Week 1 | Now |
| :---: | --- |
| 1 | Same VM, but no Docker in production: code is copied with rsync and runs in a Python virtual environment under cron, plus one small web app behind Nginx. |
| 3 | Still no registry, and no images in production at all. |
| 4 | The Microsoft 365 admin was recovered 11/05. Approvers sign in with their Microsoft 365 accounts (OpenID Connect, implemented in the app). The older planning report still uses one shared password. |
| 5 | Still open outbound, no proxy. The TMS vendor now allowlists the server's static address for each web-service user. |
| 6 | Still .env files on the server; no secrets manager. |
| 7 | Same owners. The TMS vendor's production approval came through 11/18 (see the map). |

### The full checklist

| Area | Question | Answer | Source |
| --- | --- | --- | --- |
| Compute | Where do internal apps run? | One small cloud VM (Ubuntu LTS, 1 GB RAM) in a US-West region that I administer. It also runs a planning report and my own website. | Me |
| Compute | Which cloud, or on-prem? | AWS Lightsail, under my consulting company's account, not the broker's. DNS on Cloudflare, DNS only (not proxied). | Me |
| Compute | GPU pool? | None. An open model would need its own 16 GB CPU server (about $84/month, priced 12/8); not needed while the app calls a hosted model (Week 8). | Me; Week 8 |
| Compute | Who owns the cluster, and the intake process? | No cluster. I own the VM. No intake process: changes ship through a deploy script that refuses to copy anything unless 22 offline checks pass. | Me |
| Images | Internal registry? | No, and no containers in production. | Me |
| Images | Required base image? | No. The OS is the cloud's Ubuntu image with unattended security upgrades and automatic reboots at night. | Me |
| Images | Scanning or signing? | No signing. Python dependencies are audited weekly (`pip-audit`) by the server's daily checks. | Me |
| Identity | How do users authenticate? | Broker staff sign in with Microsoft 365 on the approval page; only addresses on an approver list may approve. The planning report uses one shared basic-auth login (a finding). | Me |
| Identity | SSO terminated before the app, or in it? | In the app (OpenID Connect against the broker's tenant). Nginx terminates TLS (Let's Encrypt) and forwards to the page. | Me |
| Identity | How does the app authenticate outward? | Microsoft Graph: an app registration limited to the intake mailbox. TMS: one web-service user per purpose (production import, read-only reports, sandbox) with passwords, each accepted only from the server's static address. LLM, address-validation and mail services: API keys or app passwords. | Me |
| Identity | Workload identity, or secrets? | Secrets. This VM type has no instance roles. | Me; TMS vendor review 10/06 |
| Identity | Reachable except through the gateway? | No: the approval page listens on localhost only; Nginx is the only public service; SSH only from my home address. Checked 12/18 on the server (`ss -tlnp`): only SSH, HTTP and HTTPS listen on public addresses; the approval page listens on localhost only. The cloud firewall limits SSH to my home address. | Me |
| Secrets | Where do secrets live? | .env files on the server, readable only by the service user (checked 12/18: mode 600; the web server's user can't read them. The approval page runs as the same user as everything else, so it can read every secret on the box). The production TMS password exists only on the server, never in a repo. | Me |
| Secrets | Injection and rotation? | Read from the files at start (the web page) or on every run (the cron jobs). Microsoft app-secret expiry is checked daily. No rotation schedule for the TMS passwords or the LLM key (a finding). | Me |
| Network | Internet? Proxy? | Open outbound, no proxy. | Me; probe below |
| Network | Egress allowlist, who adds to it? | None outbound. The reverse exists: the TMS vendor accepts each web-service user only from the server's static address, and changes it on request. | Me |
| Network | Which VPC, what can it reach internally? | The cloud's default network. Nothing internal to reach: every system the app uses is a cloud service. | Me |
| Data | What classification may it process? | Customer order email and attachments: names, addresses, POs, contacts, weights, rates. The broker has no classification scheme. Owners approved additional AI vendors seeing this data (10/23 verbally, in writing 12/18). **Nothing is off limits** (co-owner, in writing, 12/18). | Co-owner |
| Data | May data leave the region? | **Keep it in the US.** No customer or contract requires it, but every customer is in the US, so storage stays in the US (co-owner, in writing, 12/18). The server is in a US region. | Co-owner |
| Data | Retention of prompts and responses? | Laptop: the two-year mail export used for test cases is kept until June 2027 (co-owner's verbal OK in Sept 2026, confirmed in writing 12/18); FileVault on, no backups, not cloud-synced. Server: **12 months** for emails and model answers, longer for the record of who approved what (co-owner, in writing, 12/18). **Not enforced yet (a finding):** today it keeps everything indefinitely; a cleanup job is needed. Encryption at rest: on by default and managed by the provider, per the provider's own comparison page; its FAQ names only attached disks and snapshots, so the system disk by name is still to confirm (question drafted 12/18). | Me; co-owner |
| Data | DLP on egress? | No. Alerts sent to the outside monitoring service are scrubbed of customer data (since 12/17). | Me |
| Models | Approved internal LLM endpoint? | None internal. A hosted model API, paid by my company. Every result records the model that produced it; a weekly check compares the app's readings with what the TMS holds. | Me |
| Models | Open weights allowed? From where? | Allowed for evaluation, commercial licences only (decided 10/21). None in production. | Me; Week 8 |
| Models | Model registry or approval process? | No registry. A model change needs the eval run plus my decision, recorded in the decision log. | Me |
| Legacy | What must it integrate with, who owns it? | The TMS (vendor-owned, XML web services; the broker's admins are me and the co-owner). Microsoft 365 (the broker's admin). An address-validation API. | Me |
| Legacy | Real-time or batch? | Both: the intake mailbox is polled every 10 minutes by day and every 2 hours at night; approval replies every 5 minutes; an approved order goes into the TMS at once; the TMS lookup is a batch report 3 times a day. | Me |
| Process | Who approves a deployment? | Me. The co-owners approve changes to how orders are handled (rules, routing, customer emails). | Me |
| Process | What review, how long? | No formal review. 22 offline checks must pass or the deploy copies nothing; a live eval runs by hand after any prompt, schema or model change. | Me |
| Process | On call? | Me only, email alerts, no night-time paging (decided 11/23). Fallback: the order desk enters orders by hand. The co-owner, in writing 12/18: hand entry for a day while I'm unreachable is acceptable; an order can wait 1 day in most cases, 2 hours if urgent; the two co-owners hear about an outage and decide when to switch. | Me; co-owner |
| Process | Rollback? | Pause first: one file on the server stops every TMS write and approval within seconds, and every order becomes an "enter by hand" email. Then redeploy the last good commit; the deploy records which commit is live. Daily server snapshots. | Me |

### The checkpoint map

Times are what actually elapsed, from my records.

| What (the gate) | Who (role) | How long | What they need |
| --- | --- | --- | --- |
| Microsoft 365 admin access (needed for mailbox, app and sign-in) | The broker; nobody knew the admin login | ~4 weeks (blocked 10/08, recovered 11/05) | Recovering the admin account |
| OK for an additional AI vendor to see customer data | Co-owners | Confirmed 10/23 (verbal); in writing 12/18 | A plain statement of which vendor sees what |
| Read-only TMS web-service user (reports) | TMS vendor | ~10 days (10/05 → 10/15) | The user created at the production level, plus the server's static address |
| Call-volume approval | TMS vendor's solutions architects | 1 week (10/06 → 10/13) | Expected daily calls per service, on the vendor's API form |
| Production TMS import user (entering orders) | TMS vendor | ~6 weeks (form returned 10/06 → user verified 11/18). The vendor's own target on the form was 01/11/2027 | The returned API form, the static address, a test order marked DO NOT TENDER and cancelled afterwards |
| App that reads one co-owner's mailbox, read-only (the shadow run) | The broker's Microsoft 365 admin | Same day (asked and live 10/26) | The mailbox, the permission (read mail only) and a written scope |
| Intake mailbox plus an app limited to it | The broker's Microsoft 365 admin | Same day (requested and live 11/18) | A written request naming the mailbox and the scope |
| Microsoft sign-in for the approval page | The broker's Microsoft 365 admin | Same day (11/18) | The redirect address and the approver list |
| DNS and TLS | Me (Cloudflare DNS only; Let's Encrypt on the server) | Minutes | Nothing |
| Customers allowed to send to the intake mailbox | Co-owners | 2 weeks (pilot on forwarded orders 11/18 → customers 12/2) | Two weeks of approved pilot orders |
| Go-live of order entry | Co-owners | 7 weeks of shadow (10/26 → 12/14) | Shadow comparison against the TMS, and a person approving every order |

**The pattern:** every slow gate was owned outside the team, and the code was never
the long pole. The fastest gates were fast because an earlier slow one (the admin
recovery) had already been paid for.

### Findings

1. No platform team, and one person on call. The fallback (enter by hand) needs no technology. Who decides to switch is now written down (the co-owners, 12/18), but alerts still reach only me.
2. The app runs on infrastructure the broker doesn't own: my cloud account and my domain, on a VM shared with my own website.
3. Retention, classification and region were never written down until I asked (12/18); the answers came back in one email. The retention period is agreed but not enforced.
4. Secret rotation has no schedule.
5. Encryption at rest is on by default per the provider, but its FAQ never names the system disk, where everything lives; confirming it took a forum question. Small, but the kind of answer that is only found by asking.
6. The check of what listens on the server turned up a leftover container from Week 1 of this course, still running on localhost and holding an LLM key. Nobody needed it; nothing had noticed it. Stopped, and Docker disabled on the server, 12/18. Measured the same day, that container uses about 300 MiB idle: close to a third of the 1 GB server, now freed.
6. A process finding: the vendor's own date on its form moved twice (01/11/2027 → 12/14/2026), and the real answer came on 11/18. Plan from elapsed times, not the form.

### Week 9 — what the deployment target told me

**12/18/2026, run on the production server** (`helpers/preflight.py` copied over and run with the system Python: standard library only, nothing installed). Four hosts the app actually calls were added to the default list; the TMS host is left out on purpose (no real hostnames in this repo).

host	why	status	signed by
pypi.org	Python packages	OK	GlobalSign nv-sa
files.pythonhosted.org	the actual wheel downloads	OK	GlobalSign nv-sa
api.openai.com	the model API	OK	Google Trust Services
cdn.jsdelivr.net	the CDN your app's frontend uses	OK	Sectigo Limited
huggingface.co	open weights and fine-tuning	OK	Amazon
registry-1.docker.io	container images	OK	Amazon
github.com	this repository	OK	Sectigo Limited
api.anthropic.com	LLM API	OK	Google Trust Services
graph.microsoft.com	mail	OK	DigiCert Inc
login.microsoftonline.com	sign-in	OK	DigiCert Inc
hc-ping.com	heartbeats	OK	Sectigo Limited
Verdict: Open network, public CAs, no proxy. Nothing here will bite you.

**Does it match the laptop (Week 1)?** Yes: same hosts reachable, same public signers, no proxy on either. No gap to chase here. The restriction in this deployment runs the other way: it is the TMS vendor that only accepts calls from the server's static address, so the server can reach the production TMS and the laptop can't. A probe of outbound access can't show that; it lives in the checkpoint map.

