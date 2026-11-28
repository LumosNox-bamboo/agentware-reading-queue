"""Turn a research request into a prioritised local reading queue."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from hashlib import sha256
import html
import json
import math
from pathlib import Path
import re
import sqlite3
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

CROSSREF = "https://api.crossref.org/works"
DOI_PATTERN = re.compile(r"10\.\d{4,9}/[A-Za-z0-9._;()/+:\-]{1,160}", re.ASCII)
TERM_PATTERN = re.compile(r"[a-z][a-z0-9-]{1,29}", re.ASCII)
MAX_RESPONSE = 1_000_000
STOP_WORDS = {"the", "and", "for", "with", "from", "into", "using", "use", "of", "an", "in", "to", "on"}

TRAINING = {
    "method": [
        "Practical tutorial and worked example for simulation",
        "Benchmark comparing estimators and reproducible code",
        "Evaluating statistical accuracy bias and coverage",
        "Workflow guide for reproducibility and reporting",
        "Sensitivity analysis competing models and methods",
        "Software package reference implementation validation",
    ],
    "context": [
        "Editorial introduction to a special issue",
        "Perspectives on recent trends",
        "Position statement and future directions",
        "Commentary and historical overview",
        "Book review and society news",
        "Survey of opinions in an international cohort",
    ],
}


@dataclass(frozen=True)
class Paper:
    doi: str
    title: str
    kind: str
    year: int


def terms(text):
    return set(TERM_PATTERN.findall(text.casefold())) - STOP_WORDS


def method_score(title):
    """Laplace-smoothed multinomial naive Bayes on the visible training examples."""
    counts = {label: Counter(w for sample in examples for w in terms(sample))
              for label, examples in TRAINING.items()}
    vocabulary = counts["method"].keys() | counts["context"].keys()
    observed = terms(title) & vocabulary
    scores = {
        label: sum(math.log((counts[label][word] + 1) /
                            (sum(counts[label].values()) + len(vocabulary)))
                   for word in sorted(observed))
        for label in TRAINING
    }
    return 1 / (1 + math.exp(scores["context"] - scores["method"]))


def parse_request(path):
    with path.open("rb") as reader:
        payload = reader.read(8193)
    if len(payload) > 8192:
        raise ValueError("Request exceeds 8 KiB")
    job = json.loads(payload)
    if not isinstance(job, dict) or set(job) != {"topic", "since", "take"}:
        raise ValueError("Expected topic, since and take")
    topic = job["topic"]
    if (not isinstance(topic, str) or not re.fullmatch(r"[A-Za-z0-9 -]{3,120}", topic)
            or not 1 <= len(terms(topic)) <= 12):
        raise ValueError("Use 1–12 plain English topic terms")
    since = date.fromisoformat(job["since"])
    if since > date.today() or type(job["take"]) is not int or not 1 <= job["take"] <= 10:
        raise ValueError("Set a non-future date and a take count between 1 and 10")
    return topic, since.isoformat(), job["take"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def fetch(topic, since):
    arguments = urlencode({
        "query.bibliographic": topic, "filter": f"from-pub-date:{since}",
        "rows": 30, "select": "DOI,title,type,issued",
    })
    request = Request(CROSSREF + "?" + arguments, headers={
        "Accept": "application/json", "User-Agent": "ReadingQueue/1.0 (research metadata)",
    })
    with build_opener(NoRedirect()).open(request, timeout=8) as response:
        return response.read(MAX_RESPONSE + 1)


def parse_response(raw):
    if len(raw) > MAX_RESPONSE:
        raise ValueError("Source reply exceeds 1 MB")
    data = json.loads(raw)
    items = data["message"]["items"]
    if not isinstance(items, list) or len(items) > 30:
        raise ValueError("Expected a bounded Crossref works list")
    accepted = {}
    rejected = 0
    duplicates = 0
    for item in items:
        try:
            doi = item["DOI"].strip().lower()
            raw_title = item["title"][0]
            title = " ".join(html.unescape(raw_title).split())
            kind = item["type"]
            year = item["issued"]["date-parts"][0][0]
            if (not DOI_PATTERN.fullmatch(doi) or not 4 < len(title) <= 320
                    or kind not in {"journal-article", "proceedings-article", "posted-content"}
                    or type(year) is not int or not 1900 <= year <= date.today().year + 1):
                raise ValueError
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            rejected += 1
            continue
        if doi in accepted:
            duplicates += 1
        else:
            accepted[doi] = Paper(doi, title, kind, year)
    return list(accepted.values()), rejected, duplicates


def safe_text(text):
    return html.escape(text).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]").replace("!", "\\!")


def brief(topic, since, results, source_label):
    lines = [f"# Reading queue · {safe_text(topic)}", "", f"Window begins {since} · {source_label}", "",
             "Reading order uses topic words and a small title classifier. Assess findings from the full papers.", ""]
    if not results:
        lines.append("No new records matched this topic in this batch.")
    for index, (paper, matched, score) in enumerate(results, 1):
        lines.extend([
            f"## {index}. {safe_text(paper.title)}", "",
            f"{paper.year} · {paper.kind} · [DOI](https://doi.org/{quote(paper.doi, safe='/')})",
            f"Matched terms: {', '.join(sorted(matched))}. Methods-title score: {score:.2f}.", "",
        ])
    return "\n".join(lines) + "\n"


def emit(event, **detail):
    print(json.dumps({"time": datetime.now(timezone.utc).isoformat(), "event": event, **detail}), flush=True)


def publish(desk, name, content):
    report_dir = desk / "reports"
    report_dir.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=report_dir, delete=False, mode="w", encoding="utf-8") as staging:
        staging.write(content)
    Path(staging.name).replace(report_dir / (name + ".md"))


def run(job_path, desk, sample):
    topic, since, take = parse_request(job_path)
    mode = "sample" if sample else "live"
    desk.mkdir(parents=True, exist_ok=True)
    # Keep replay fixtures separate from the live bibliography.
    fingerprint = sha256(json.dumps([job_path.name, topic, since, take, mode]).encode()).hexdigest()[:20]
    emit("request_read", run=fingerprint, mode=mode, topic=topic, since=since, take=take)
    with sqlite3.connect(desk / f"{mode}.sqlite3", timeout=5) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS papers(doi TEXT PRIMARY KEY, title TEXT, run TEXT);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, report TEXT NOT NULL);
        """)
        existing = db.execute("SELECT report FROM runs WHERE id=?", (fingerprint,)).fetchone()
        if existing:
            publish(desk, fingerprint, existing[0])
            emit("replayed_existing", run=fingerprint)
            return

        if sample:
            with sample.open("rb") as source:
                raw = source.read(MAX_RESPONSE + 1)
        else:
            emit("crossref_get_started", endpoint=CROSSREF, max_records=30)
            try:
                raw = fetch(topic, since)
            except HTTPError as error:
                if error.code not in {429, 502, 503, 504}:
                    raise
                delay = error.headers.get("Retry-After", "")
                if delay and (not delay.isdigit() or int(delay) > 5):
                    raise
                emit("retry_read", reason=error.code)
                time.sleep(int(delay or "1"))
                raw = fetch(topic, since)
        papers, rejected, duplicates = parse_response(raw)
        words = terms(topic)
        candidates = [(paper, words & terms(paper.title), method_score(paper.title)) for paper in papers]
        candidates = [row for row in candidates if row[1]]
        candidates.sort(key=lambda row: (-len(row[1]), -row[2], -row[0].year, row[0].doi))
        emit("source_read", accepted=len(papers), rejected=rejected, duplicates=duplicates,
             matching=len(candidates), sha256=sha256(raw).hexdigest())

        # Serialize writes and check again after getting the lock. Two workers can safely
        # receive the same request. Only one transaction assigns papers to its report.
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT report FROM runs WHERE id=?", (fingerprint,)).fetchone()
        if existing:
            report = existing[0]
        else:
            chosen = []
            for paper, matched, score in candidates:
                out = db.execute("INSERT OR IGNORE INTO papers VALUES (?, ?, ?)",
                                 (paper.doi, paper.title, fingerprint))
                if out.rowcount:
                    chosen.append((paper, matched, score))
                if len(chosen) >= take:
                    break
            report = brief(topic, since, chosen, "Sample metadata" if sample else "Crossref")
            db.execute("INSERT INTO runs VALUES (?, ?)", (fingerprint, report))
            emit("queue_selected", run=fingerprint, dois=[paper.doi for paper, _, _ in chosen])
        db.commit()
    publish(desk, fingerprint, report)
    emit("report_written", run=fingerprint, report=f"reports/{fingerprint}.md")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--desk", type=Path, default=Path("desk"))
    parser.add_argument("--sample", type=Path, help="Read a saved response as an offline demonstration")
    args = parser.parse_args()
    try:
        run(args.request, args.desk, args.sample)
    except KeyboardInterrupt:
        emit("stopped", reason="operator interrupt")
        return 130
    except (ValueError, TypeError, KeyError, OSError, URLError, sqlite3.Error) as error:
        emit("stopped", reason=type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
