# How I used AI

I used **Dot** to talk through the workflow and the reasoning behind it. I used **Codex** to compare approaches, build against a shared API contract, and check the result.

## What I asked for

- I started with the brief and the three user problems. Before coding, I asked what would count as acceptance, what questions I’d ask the customer, and what choices I’d need to explain.
- I worked through the handoff from Dana to Alex, Priya, and Sam. A reusable check, a request, and an evidence version each needed a separate role in that flow.
- I asked Codex to turn the flow into a working prototype. It helped build the browser, backend workflow, and API checks.

## What I changed after seeing the output

- The first review screen looked like a set of views and buttons. I asked to show what actually saves time. The Willow Labs example now puts the expected dates and dates found next to the exact source line.
- I asked for a simpler path through the demo. I reviewed the pages in the browser and gave feedback on the spreadsheet example, the reviewer handoff, the decision tree, and the wording. Those iterations became one **Start here** page.
- I asked that **Checks** be available only to Dana. Codex added enforcement on the backend as well as in the sidebar. I also kept Slack alerts and an AI pass over long files as future ideas for the pilot.

## How I checked it

Codex ran API checks and replayed the browser workflows. I used the browser walkthrough to check that the demo told the story I intended. The concrete checks were that Willow Labs changed from November to December after resubmission, the same reusable check took two different approval paths, and Alex could do both jobs from one account. The [verification notes](walkthrough-and-checks.md) list the scenarios and test commands.
