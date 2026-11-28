# Agent

Research & Study track. The trigger is a named request JSON file supplied to the CLI. A scheduled job can run the command without interactive input.

The agent validates the request, queries Crossref or reads a local response fixture, classifies titles, persists the chosen DOI records and writes a reading brief. Each run makes a maximum of two HTTP GET requests, including at most one retry. It prints a timestamped trace from input to saved brief.

Model: local Laplace-smoothed naive Bayes with a small labelled title training set in the source. It does not call a hosted LLM or download full articles. OpenAI Codex assisted with coding, tests and document preparation.
