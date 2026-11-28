# Safety and failures

- The trigger has exactly three fields. Text is limited to plain English topic terms. External metadata is parsed into title, DOI, publication year and record type. It cannot choose a tool, command, URL, export path or credential.
- Live requests use a fixed Crossref endpoint with redirects disabled, a timeout, 30 records, a 1 MB response cap and one retry for temporary failures. Reports use escaped titles and DOI links.
- The workspace is selected on the command line by the operator. The program writes its own reports and SQLite database inside it. It has no send, delete, publish or purchase tool.
- Each run reports its current phase to stdout. Press Ctrl+C to abort a read, retry or write. On interruption, no additional work is scheduled. A committed run whose output was interrupted can restore its brief without repeating the source fetch.
- Tests cover duplicate DOIs, invalid fields, untrusted title text, a bad response, a transient failure and replay. These are local cases. They are separate from the event's official Trap Pack.
