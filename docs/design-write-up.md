# Evidence Desk design write-up

Most of this write-up is also covered on **Start here** in the prototype. That page explains the scenario, connects each user problem to a design choice, and links to a live example. [Open the prototype](https://evidence-desk-production-a4277af6.up.railway.app/).

## The problem

Northfield Lab Services tracks vendor renewals in a spreadsheet and receives the supporting files by email. In the Willow Labs example, the tracker says a file arrived. The attachment covers November and the request needs December. Priya has to find the file, check the coverage dates, and track who needs to act when she finds a mismatch.

| User problem | Design choice | Example |
| --- | --- | --- |
| Priya spends too long reviewing evidence | Put the request, requirements, uploaded file, status, and decision on one screen. | Willow Labs shows December expected, November found, and the exact source line. |
| Dana needs different approval paths | Let Dana define a reusable check with a primary reviewer and a rule for adding a second reviewer. | With the high-impact rule, Priya closes the standard request and sends the high-impact request to Sam. |
| Alex submits on some checks and reviews others | Keep one identity and separate **My submissions** from **My reviews**. The assignment determines which actions are available. | Alex provides vendor evidence and can approve the Data Platform roster. |

## Key decisions and trade-offs

| Decision | Why I chose it | Trade-off |
| --- | --- | --- |
| One Python service with SQLite | I considered a separate frontend and API with PostgreSQL and object storage. One service runs with one command. A single SQLite transaction saves the bounded upload, its version, and its review state together. | Keeping evidence in the database is simple for the demo. Higher upload concurrency or longer retention would make separate storage worth revisiting. |
| A reusable check with one conditional second step | A check holds the requirements and assignments. Each request carries its own deadline and impact. Dana can specify whether a flag, high impact, or every submission requires a second reviewer. | The workflow stays easy to explain and test. Parallel approvals, delegation, and arbitrary rules need a wider model. |
| Copy check configuration when issuing a request | Someone reviewing an existing request can see the same requirements and approval rule the submitter received. Template edits apply to new requests. | Changing an active request’s routing would need an explicit reassignment action and a history entry. |
| Keep assignments and permissions close to the work | The backend checks who owns a check, who can upload, who can read evidence, and who can act on the current review step. One person can hold different roles on different requests. | Each action needs a permission check. A real rollout would use company sign-in in place of the demo identity switcher. |
| Decide on a specific evidence version | A correction adds a version and starts a fresh review. A decision carries both the active step and version. An open exception stays open until the corrected evidence receives sign-off. | Small corrections can still require another round of review. |
| Compare the coverage line directly | For the Willow Labs text example, one labeled line gives Priya a result she can verify. Ambiguous dates and other formats go to manual review. | The check is deliberately narrow. Evidence with other layouts still needs human inspection. |

## How an exception closes

The browser presents the evidence and available actions. The HTTP API handles the request. The workflow module checks permissions and updates the review step, evidence version, and history in SQLite. The [README](../README.md#system-design) shows how those parts fit together.

```mermaid
flowchart TD
    A["Alex uploads evidence"] --> B["Priya reviews the current version"]
    B -->|"Routine approval"| F["Request approved"]
    B -->|"Flag or second approval required"| C["Sam reviews the exception"]
    B -->|"Requests changes"| E["Alex submits a new version"]
    C -->|"Requests changes"| E
    E --> B
    C -->|"Final approval"| F
```

## Assumptions to validate

- One internal operations team works with named submitters and reviewers. Vendors provide files to an employee. Dana issues requests manually.
- The demo uses synthetic records. The 100 monthly renewals and the 10-minute baseline are illustrative. At a one-minute routine review target, 100 such reviews would save 15 hours. A reviewer study would establish whether that target holds.
- I’d time the same cases in the spreadsheet and in Evidence Desk. I’d also count missed issues, check that the right people sign off, and measure time from correction request to closure.

## What I’d build next

- **Slack handoff alerts** if Sam misses assigned reviews. Send the alert after the assignment is saved so the work still appears in the app if delivery fails.
- **An AI first pass for longer files** if finding the evidence remains the slow step. Show the cited lines and mark unclear results for Priya to review.
- **A workflow builder** if Dana needs more approval rules. Preview who would act on a sample request before saving the rule.

## AI-assisted development

I used Codex to compare designs, turn the three user problems into acceptance checks, and build the prototype. Separate Codex agents worked on the workflow, browser UI, and API checks against a shared contract.

| What I changed during development | How I checked it |
| --- | --- |
| The review screen initially put the file beside the requirements. I added an expected-vs-found coverage comparison so the reviewer could find the relevant fact without searching the document. | I tested matching, mismatched, partial, and ambiguous periods, then replayed the Willow Labs correction in the browser to verify the comparison used version two. |
| The first storage design kept uploaded files separately. I moved bounded uploads into SQLite so the file and workflow state could be committed together. | I read both versions back byte-for-byte and checked that stale decisions were rejected. |
| The Checks page was visible to every demo identity. I made it owner-only in the sidebar and the backend. | I tested access for all four identities and confirmed that submitters and reviewers could still do their assigned work. |

See [demo walkthrough and verification checks](walkthrough-and-checks.md) for the scenarios and commands.
