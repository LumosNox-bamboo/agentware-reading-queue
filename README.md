# Reading Queue

Reading Queue prepares a local reading brief for a research question. Give it a topic, a publication window and a queue size. It reads Crossref metadata, ranks matching paper titles, remembers DOIs already added to the queue, and saves a Markdown brief with source links. Its JSON Lines trace records the decision and outcome of each stage.

## Run

Python 3.9 or later. The live mode uses the public Crossref REST API without a key. Keep the topic limited to words you are comfortable sending to Crossref.

```bash
python3 src/reading_queue.py examples/recent-reproducibility.json --desk desk
```

An offline run exercises the same parser, ranking, deduplication and report writer with a 30-record Crossref response captured on November 28, 2026. The smaller example contains three bibliographic records transcribed from publisher and DOI records.

```bash
python3 src/reading_queue.py examples/recent-reproducibility.json \
  --sample examples/crossref-response.json --desk sample-desk
python3 -m unittest discover -s tests -v
```

The trace prints the saved brief's path. A repeat of the same named request restores the existing brief. A new named request with the same desk can pick up new DOIs. Live and offline queues use separate databases.

## What the rank means

The first sort key is the number of distinct topic words in a title. A small, inspectable naive Bayes title classifier breaks ties, followed by publication year and DOI. The classifier score is a reading-order signal. The brief is limited to bibliographic data and links. It does not infer study conclusions or assess risk of bias. The 30-record cap makes this a triage tool for a bounded set of results.

Live source [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/).
