# Evidence Desk

Evidence Desk is a local prototype for Sprinto’s Forward Deployed Engineer take-home. It models recurring vendor and operational checks, collects evidence, and gives each person one place to see what they owe or need to review.

## Run locally

From this directory, with Python 3.10 or later:

```sh
python3 server.py
```

Open [Evidence Desk](http://127.0.0.1:8000). The first run seeds synthetic data in `.data`. The app runs locally with Python’s standard library and a modern browser. Use `Ctrl+C` to stop it.

The app opens on **Start here**, with Dune’s renewal process, the interactive decision tree, and the Willow Labs walkthrough on one page. The decision tree also links to the routine review and conditional approval scenarios.

For a fresh seeded walkthrough on macOS or Linux, use a temporary data directory and open [port 8010](http://127.0.0.1:8010).

```sh
python3 server.py --port 8010 --data-dir "$(mktemp -d)"
```

### Hosted review demo

Deploy the Dockerfile as a single web service behind the host's HTTPS endpoint. Set `EVIDENCE_DEMO_PASSWORD` as a service secret. Reviewers sign in as `reviewer` with that passcode and then use the demo persona switcher. Mount a persistent volume at `/data` to preserve the shared synthetic demo across restarts. Use `/healthz` as the health check. The container uses the platform's `PORT` and seeds its own data on first launch.

## A walkthrough in three parts

### 1. Review from one account

Start as **Duncan**. Open **My reviews** and select **Data Platform · Monthly roster**. The evidence, check instructions, and review actions are in the same view. Open the roster, then approve it. The request closes and Duncan’s review to-do count drops.

Still as Duncan, open **My submissions** and select **Orchid Health · December renewal**. Duncan can supply evidence for this request by choosing **Use the bundled December evidence** or selecting [the Orchid renewal fixture](fixtures/orchid-december-renewal.txt) in the file picker. **Northstar Systems · December renewal** shows a separate overdue obligation. Both queues belong to the same account. The active request determines which actions the server allows.

### 2. Follow a flagged submission to closure

1. Switch to **Chani**. Choose **Willow Labs · December renewal** in **My reviews**. **Coverage period check** shows December expected, November found, and the line from the uploaded file that explains the mismatch. Flag it with a reason such as “The document covers November and the request asks for December.”
2. Switch to **Paul**. Open the Willow Labs review. Its history shows why Chani routed it. Request changes, include what Duncan should send, and choose a correction due date in the future.
3. Switch to **Duncan**. Open Willow Labs in **My submissions** and upload corrected evidence. Choose **Use the bundled December evidence** or select [the Willow Labs December correction](fixtures/willow-december-renewal.txt) in the file picker. The original submission remains in the record.
4. Switch back to **Chani**. The same check now shows **Covers required period** based on version 2. Approve the corrected evidence. The existing exception still needs sign-off, so the request routes to Paul again.
5. Switch to **Paul** and approve. The open risk clears. The request history shows two evidence versions, the handoff, the correction, and the approvals for the corrected version. **Harbor Medical · December renewal** is available as a separate seeded exception.

The comparison saves Chani from finding the coverage line and comparing dates by hand. It reads one labeled line from Willow Labs’ current text evidence in the browser. Ambiguous text or other file formats show **Manual review needed**. Chani can expand the document to check the rest of it and choose the review action.

### 3. Change the routing as a check owner

Switch to **Leto** and open **Checks**. Use an existing check or create a new one. Choose its submitter, primary reviewer, and the condition for a second approver. A high-impact condition lets you issue a standard request and a high-impact request from the same check and compare how they route. Issue each request with its own subject and due date. Switch to the submitter to attach evidence, then to the assigned reviewers to see each queue.

Editing a check affects new requests. Existing requests keep the instructions, routing, and assignments from when they were issued.

## System design

```mermaid
flowchart LR
    A["Check owner, submitter, reviewer"] --> B["Browser interface"]
    B --> C["HTTP API and demo session"]
    C --> D["Check configuration, authorization, workflow"]
    C --> E["Evidence validation and access"]
    D --> F[("SQLite")]
    E --> F
```

A **check** defines a reusable obligation and the default participants. A **request** is one instance of that obligation with its own subject, impact, deadline, and saved configuration. An **evidence version** is one upload. A **review step** assigns a specific reviewer to that version. An **exception** stays visible across a request for changes and a new upload. The history records transitions and decisions.

I considered deploying the frontend and API separately with PostgreSQL and object storage. I chose one Python service with SQLite because reviewers can start it with one command, and a submission can save its evidence bytes, version, and workflow state in one transaction. Separate services and storage would make sense if concurrent uploads or retention needs grew.

| Decision | Why it fits this prototype | Trade-off |
| --- | --- | --- |
| One server with SQLite | Start locally with one command. Store bounded uploads and their workflow records in the same database so a submit can commit together. | A production service would revisit file storage, concurrent scale, and evidence retention. |
| Sequential approval with a configurable second stage | Covers routine work and context-driven exceptions in a flow reviewers can follow. Use a flag, request impact, or an always-required second review. | Parallel approvals, delegation, and arbitrary workflow graphs would need additional design. |
| Scope access to each request and active step | A single employee can submit one request and review another. Each evidence download and decision uses the server’s current actor and request. | Every action needs context-specific permission checks. The local demo identity switcher would be replaced by real sign-in for shared use. |
| Snapshot the check at issue time | Reviewers can see which instructions and routing apply after a check owner edits the template. | Changing an active assignment would require an explicit reassignment action with history. |
| Review the exact evidence version | A correction starts a fresh review. A previous open exception receives explicit sign-off before it clears. | Small corrections can require a second review cycle. |

A submission moves from awaiting evidence to primary review. The primary reviewer can approve, escalate, or request changes. An exception stage can approve or return the request for correction. A correction adds a version and opens a fresh primary stage. Decisions carry the active step and evidence version so a duplicate or stale action cannot advance a different review. An overdue label is derived from an outstanding submission or correction and its due date. It can coexist with open risk.

### Assumptions and next steps

The demo assumes one organization and named assignments. The owner issues each request manually. The coverage check applies to the Willow Labs text fixture and leaves the decision with the reviewer. In a shared pilot I would observe reviewers handling a routine case and an exception, then measure handling time and time spent chasing corrections. An optional Slack alert when an exception is assigned is a follow-on if reviewers need a prompt in their existing work channel.

## Verification

From this directory:

```sh
python3 -m unittest discover -s tests -v
```

Use the walkthrough to check the browser experience. The API checks use temporary data and cover the state transitions and authorization that sit behind those screens.

The browser walkthrough verified a routine approval, check creation and issuance, and the Willow Labs exception through final sign-off. The coverage comparison changed from a November mismatch to December coverage when Duncan uploaded version 2. The API suite also verifies impact-based routing, original and corrected attachment bytes, access rules, preserved request configuration, and duplicate or stale decisions.

If Node.js is installed, run `node --test tests/period_check.test.mjs` to verify the Willow Labs date comparison.

## AI workflow

Codex helped compare approaches, translate the three user problems into acceptance checks, and build and test the prototype. Separate Codex agents worked on the Python workflow, the browser interface, and black-box HTTP checks against a shared API contract.

| Initial design or agent output | What changed | How we checked it |
| --- | --- | --- |
| The reviewer saw the instructions and file together but still had to find and compare the coverage dates. | Added a deterministic comparison for Willow Labs. It shows the expected period, the period read from the uploaded text, and the source line. Unclear evidence stays in manual review. | Tested November, December, partial coverage, and missing or ambiguous dates. Replayed the handoff and resubmission in the browser and checked that the result came from the new evidence version. |
| The design initially stored uploads as separate files. | Chose SQLite for the bounded demo so the file and its version record commit together. | The HTTP tests read both evidence versions back and verify that access is scoped and stale decisions are rejected. |
