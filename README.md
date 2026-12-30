# Evidence Desk

An internal operations prototype for Sprinto’s Forward Deployed Engineer take-home. A team can define recurring checks, collect evidence, route reviews, and follow up on open risks.

## Try the demo

- [Working prototype on Railway](https://evidence-desk-production-a4277af6.up.railway.app/). Password-protected. Sign in as `reviewer` with the passcode provided separately.
- [Source repository on GitHub](https://github.com/Dhiyaneshwar05/sprinto-evidence-desk). Private repository.

> **Open Start here first.** Meet Northfield’s demo team, see what went wrong with Willow Labs’ renewal, then pick a branch of the decision tree to try the workflow yourself. The page covers the main product decisions and the full review walkthrough.

## Run locally

With Python 3.10 or later, run these commands to clone the repository and start the server.

```sh
git clone https://github.com/Dhiyaneshwar05/sprinto-evidence-desk.git
cd sprinto-evidence-desk
python3 server.py
```

Open [Evidence Desk on localhost](http://127.0.0.1:8000/). The first run seeds synthetic data in `.data`. The server uses Python’s standard library. Stop it with `Ctrl+C`.

For a fresh demo on macOS or Linux, use a temporary data directory and open [port 8010](http://127.0.0.1:8010/).

```sh
python3 server.py --port 8010 --data-dir "$(mktemp -d)"
```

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

## Further reading

- [Key decisions](docs/key-decisions.md)
- [Trade-offs and what I’d build next](docs/trade-offs.md)
- [Assumptions](docs/assumptions.md)
- [AI workflow](docs/ai-workflow.md)
- [Demo walkthrough and verification checks](docs/walkthrough-and-checks.md)
