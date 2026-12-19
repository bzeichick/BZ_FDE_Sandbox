# Deployment: the seven answers

For whoever runs the platform. The production version of this app runs on one
cloud VM (no containers, no cluster); `deploy/` holds the course container's
manifests adapted for it, plus the real VM described as Terraform.

1. **What does it need to run?** No GPU. Production: one 1 GB VM, shared with a
   planning report. The course container measured 12/18 with `docker stats` while
   `deploy/load_probe.py` sent four golden orders (353 to 16,532 characters) and a
   history question: about 300 MiB idle, 315 MiB peak. It asks for 384 Mi and may
   take 512 Mi (about 1.5x the peak). Memory barely moves with order size: the
   work happens at the model provider, not in the container.
2. **Is it stateless?** The order endpoint is. Production is not: it keeps a
   mailbox-polling state file, an approvals database and a 21-day thread history,
   so **exactly one copy may poll the mailbox**, or two copies steal each other's
   mail and create duplicate approvals. The web page can scale; the poller cannot.
3. **Health endpoint?** `/health` on the order endpoint. Production: the approval
   page answers a health path without sign-in; an outside monitor checks it every
   5 minutes, and every cron job checks in with a heartbeat service.
4. **Where do secrets come from?** Environment variables from a .env file
   (chmod 600) read at start or on each run. Never baked into an image or committed.
   No secret store: the VM type has no instance roles, so a store would still need
   a key on disk.
5. **How do you roll back?** First pause: one file stops every TMS write and
   approval in seconds, and orders go back to the desk as "enter by hand". Then
   redeploy the previous commit (the deploy records which commit is live). In the
   container version: the previous image tag.
6. **Traffic shape?** About 145 orders a month (~7 per weekday), arriving in
   business hours; the mailbox is polled every 10 minutes by day. One model call
   per email: median 8.9 s, p95 15.6 s per order (Opus, 24 goldens, Week 8;
   production runs a smaller model, not timed separately). The container on my
   Mac, 12/18: 4.4 to 16.8 s per order (longest for the 16,532-character order),
   21 s for a history question. Latency barely
   matters here: an order may wait a day, 2 hours if urgent (co-owner, 12/18). Cost about $0.05 per order in the course app (Week 8); $0.39 in production (12/14–12/18, 19 orders).
   Load test 12/18 (`deploy/load_test.py`, 32 orders, 0 failed): the container
   handles one order at a time, 12–13 a minute. Median wait 4.8 s alone, 36.9 s
   with eight at once. The cap is Gradio's default of one request per endpoint.
7. **What does it call, and on which hosts?** The hosted LLM API; Microsoft Graph
   and Microsoft sign-in; the TMS vendor's XML web services (which accept only
   this server's static address); an address-validation API; a mail provider
   (IMAP/SMTP) for the planning report; two monitoring services. Nothing inside
   a private network.
