# When a literature query can't reach its source

The first live run of Reading Queue stopped with a network error before it received any Crossref records. If an unattended reader turned that error into an empty brief, I would have seen the same result as on a day when the query found no new papers.

I used Codex to build the agent for Agentware's Research & Study track. A failed request leaves a `stopped` event. An empty brief requires a readable response that has passed validation. The SQLite transaction records the selected DOIs together with the brief. If writing the Markdown file is interrupted after the commit, the same request restores its brief without consuming the DOIs again.

That distinction also matters to the demo. I saved a 30-record response from Crossref and replayed it in a clean workspace. The trace labels the source as a sample and records its SHA-256. The run accepted 21 records, rejected nine and selected four papers. The repository includes nine passing tests, including a bad source response, duplicates and untrusted title text.

For my own literature searches, the useful check is whether the assistant actually read its source before I rely on the number of papers it found.

[Crossref replay trace](traces/crossref-replay.jsonl) · [Generated brief](traces/example-brief.md) · [Demo video](reading-queue-demo.webm)

Prepared for The Near Miss, [Hackathon Raptors' Agentware challenge](https://www.agentwarehack.com/brief/#the-near-miss). The event's official Trap Pack is separate from these local tests.

The [FileClerk](https://fileclerk.co.uk/) team sponsors additional awards for The Near Miss.
