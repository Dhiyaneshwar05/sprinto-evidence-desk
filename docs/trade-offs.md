# Trade-offs

| Choice | What it buys | What it costs |
| --- | --- | --- |
| One Python service and SQLite | Compared with a separate frontend and API backed by PostgreSQL and object storage, this setup runs with one command. The upload, version, next step, and history can commit together. | Files grow the database and SQLite serializes writes. More concurrent uploads or longer retention would make separate file storage and a managed relational database worth revisiting. |
| One optional approval after the primary review | The same check handles routine and exception cases with a short list of rules. | Parallel approvals, delegation, and approval chains longer than two steps need a wider model. |
| Copy the check settings when a request is issued | A submitter and reviewer work from the same requirements and assignments throughout the request. | Changing the rule on work already in progress would need an explicit reassignment with a history entry. |
| Start a new review for each corrected upload | The approval applies to the bytes the reviewer saw. A correction can’t silently inherit an earlier approval. | Even a small fix can require a second pass through review. |
| Use a deterministic date comparison for Willow Labs | Priya can inspect exactly why the browser showed a match or mismatch. | It handles the labeled coverage line for this sample. Other file layouts or unclear dates need manual review. |
| Let reviewers switch among a few demo identities | The evaluator can try each side of the handoff in one session. The server still checks assignments for each action. | A shared rollout needs company sign-in and real organizational permissions. |

## After a pilot

**Start here** covers the next ideas. I’d add a Slack alert if Sam misses handoffs, an AI first pass with cited evidence if long files still slow Priya down, and a workflow builder if Dana needs more approval rules. I’d check which of those problems actually shows up in the pilot first. [Open the prototype](https://evidence-desk-production-a4277af6.up.railway.app/).
