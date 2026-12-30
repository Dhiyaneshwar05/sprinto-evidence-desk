# Key decisions

Most of these choices are also shown on **Start here** in the [working prototype](https://evidence-desk-production-a4277af6.up.railway.app/). That page connects the three user problems to a live example.

## Put the reviewer’s work on one screen

Northfield tracks renewals in a spreadsheet and receives the files by email. A row can say **Received** even when the attachment covers the wrong month. Priya gets the check requirements, file, status, previous feedback, and actions together. For Willow Labs, she also sees the expected December dates, the November dates in the upload, and the exact source line.

## Define the check once and reuse it

Dana defines the evidence requirements, who submits, who reviews first, and when a second reviewer is needed. Each issued request has its own vendor, due date, and impact. It keeps the settings it was issued with, so a later check edit applies to new work.

With **If high impact or flagged**, Priya can close a standard request in one step. The high-impact or flagged request goes to Sam. An open exception still needs Sam’s sign-off after a correction.

## Give Alex one identity with two queues

Alex uploads Willow Labs evidence under **My submissions** and reviews the Data Platform roster under **My reviews**. The server checks Alex’s assignment and the active review step before allowing an action. Dana is the only demo identity that can manage checks.

## Approve the actual evidence version

A correction adds a new upload and starts a fresh primary review. Decisions include the active step and evidence version, so an old approval cannot advance the new upload. The earlier file stays available in the history.

```mermaid
flowchart LR
    A["Alex uploads"] --> B["Priya reviews the current version"]
    B -->|"Routine approval"| D["Approved"]
    B -->|"Flag or second review required"| C["Sam reviews"]
    B -->|"Requests changes"| E["Alex uploads a correction"]
    C -->|"Requests changes"| E
    E --> B
    C -->|"Final approval"| D
```

The [README](../README.md#system-design) shows the system architecture. The [walkthrough](walkthrough-and-checks.md) has the exact steps for each case.
