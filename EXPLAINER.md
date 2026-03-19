# Project Explainer — jenkins-pipeline-analyzer

> How to explain this project to anyone — from a non-technical recruiter to a Staff Engineer.
> Written by Shubham Wagdarkar

---

## The Elevator Pitch (30 seconds)

> "I built a Python tool that connects to any Jenkins instance via the REST API, fetches
> build history across all jobs, and generates a self-contained interactive HTML report.
> The report shows pass rates per job with colour-coded health indicators, ranks jobs by
> average build duration, scores each job for flakiness — how often it alternates between
> passing and failing — and classifies each pipeline as improving, stable, or degrading
> over the period. It runs in one command and produces a single HTML file you can open in
> any browser or email to a team. No dashboard server required."

---

## The Problem It Solves

- Jenkins has a built-in UI, but it only shows build history one job at a time — there's no aggregate view across all pipelines
- Engineering managers can't answer "are our pipelines healthy enough to ship?" without clicking through 10–20 jobs individually
- Flaky tests are one of the biggest productivity drains in CI/CD — a job that passes 60% of the time wastes engineer time on false failures, but Jenkins has no built-in flakiness detection
- Trend analysis is absent from Jenkins — you can see today's pass rate but not whether it's getting better or worse over the past two weeks
- Sharing pipeline health with non-technical stakeholders requires either giving them Jenkins access or copy-pasting screenshots — a shareable HTML report solves both problems

---

## How It Works — Plain English

1. **One command:** `python main.py analyze` — connects to Jenkins and generates the report
2. The tool fetches all job names from the Jenkins root API
3. For each job, it fetches the last N builds (configurable, default 50) within the specified time window (default 7 days)
4. Each build is parsed into a `BuildResult`: job name, build number, status, duration in seconds, timestamp
5. For each job, the analyzer computes: pass rate, average duration, flakiness score, trend direction
6. All job statistics are aggregated into an `AnalysisReport`
7. Plotly generates 4 interactive charts; Jinja2 renders them into a single HTML file
8. The rich terminal prints a colour-coded summary table; the HTML file is saved to disk

---

## The Three Core Algorithms

### 1. Pass Rate
Fraction of builds with `SUCCESS` status. `UNSTABLE` and `FAILURE` both count as non-passing.

```
pass_rate = successful_builds / total_builds
```

### 2. Flakiness Score — The Most Interesting Algorithm

Measures how often a job alternates between passing and failing. Works by counting adjacent build pairs where the outcome flips:

```
S F S F S F  → 5 flips / 5 pairs = 1.00  (maximally flaky)
S S S S S S  → 0 flips / 5 pairs = 0.00  (perfectly stable)
S S F F S S  → 2 flips / 5 pairs = 0.40  (at threshold)
S S F S F S  → 3 flips / 5 pairs = 0.60  (flagged as flaky)
```

`ABORTED` and `NOT_BUILT` builds are excluded from flakiness calculation — only terminal outcomes (`SUCCESS`, `FAILURE`, `UNSTABLE`) count.

Jobs with a flakiness score above **0.40** are flagged in the report.

```
flaky_score = alternations / (relevant_builds - 1)
```

### 3. Trend Detection

Splits the build list in half (oldest first) and compares pass rates:

```
First half builds:   pass rate = 60%
Second half builds:  pass rate = 85%
Delta = +25%  →  "improving"   (threshold: ±10%)

First half builds:   pass rate = 90%
Second half builds:  pass rate = 70%
Delta = -20%  →  "degrading"

Delta within ±10%   →  "stable"
Fewer than 4 builds →  "insufficient_data"
```

---

## The Jenkins API — How Data Is Fetched

Jenkins exposes a JSON REST API on every object. The key optimisation is the **tree parameter** which specifies exactly which fields to return:

```
GET /api/json?tree=jobs[name]
→ returns only job names (not full job objects)

GET /job/{name}/api/json?tree=builds[number,result,duration,timestamp]{0,50}
→ returns only the fields needed for analysis, for the last 50 builds
```

Without the tree parameter, each build object includes dozens of nested fields (test results, change sets, artifacts, build parameters) — the payload is 10–50x larger. The tree parameter reduces a 2MB response to under 100KB for 20 jobs.

**Duration in Jenkins API is in milliseconds** — divided by 1000 to get seconds.

**In-progress builds have `result: null`** — these are filtered out since they have no terminal status.

---

## Architecture — How All the Pieces Connect

```
Jenkins REST API (port 8080)
      │
      │  GET /api/json?tree=jobs[name]
      │  GET /job/{name}/api/json?tree=builds[...]{0,50}
      ▼
JenkinsClient (src/jenkins_client.py)
      │  parse raw JSON → BuildResult objects
      │  filter: result != null, timestamp >= cutoff
      ▼
Analyzer (src/analyzer.py)
      │  per job:
      │  ├── calculate_pass_rate()
      │  ├── calculate_avg_duration()
      │  ├── calculate_flaky_score()
      │  └── detect_trend()
      │  aggregate: build_report() → AnalysisReport
      ▼
ReportGenerator (src/report_generator.py)
      │  4 Plotly charts (pass rate, duration, flakiness, trend)
      │  Jinja2 HTML template render
      ▼
output/report.html  (single self-contained file, opens in any browser)
      +
Rich terminal summary table (colour-coded per job)
```

---

## Key Technical Concepts

### Jenkins JSON API Tree Parameter
The most impactful performance optimisation in the project. `tree=builds[number,result,duration,timestamp]{0,50}` tells Jenkins to return only four fields for the last 50 builds. Without this, Jenkins returns full build objects including artifacts, test results, and change sets — dramatically larger payloads for no analytical benefit.

### Pydantic v2 Data Models
All data flows through typed Pydantic models:
- `BuildResult` — one build: job name, number, status (enum), duration, timestamp
- `JobStats` — computed stats for one job: pass rate, avg duration, flaky score, trend
- `AnalysisReport` — full report: all jobs, overall pass rate, flaky job list, metadata

Field constraints (e.g. `pass_rate: float = Field(ge=0.0, le=1.0)`) catch calculation errors at the data boundary.

### Plotly + Jinja2 HTML Report
Four charts are generated using Plotly:
1. **Pass rate** — horizontal bar, colour-coded green/amber/red by threshold
2. **Average duration** — vertical bar, sorted slowest-first
3. **Flakiness scores** — vertical bar with red dashed threshold line at 0.40
4. **Trend distribution** — donut chart (improving / stable / degrading / insufficient data)

`plotly.io.to_html(full_html=False, include_plotlyjs=False)` generates each chart as an HTML div snippet (not a full HTML page). The Jinja2 template embeds the snippets with `{{ chart | safe }}` and includes a single Plotly.js CDN script tag — producing one self-contained file.

### Jinja2 Autoescape
`autoescape=select_autoescape(["html"])` is enabled — all template variables are HTML-escaped by default. Chart HTML is explicitly marked `| safe` because it is trusted Plotly output, not user input.

### HTTPBasicAuth + Session
`requests.Session` with `HTTPBasicAuth` set once — the session is reused for all API calls, avoiding repeated auth overhead. Jenkins API tokens are preferred over passwords (scoped, revocable).

### Error Handling Strategy
Three distinct error types from the Jenkins API, each raising `JenkinsClientError`:
- `ConnectionError` — Jenkins is unreachable
- `Timeout` — request exceeded configured timeout
- `HTTPError` — 4xx/5xx response (auth failure, job not found)

Per-job errors are caught and logged as warnings — one unreachable job doesn't stop analysis of the remaining jobs.

---

## Design Decisions You Can Defend

**"Why pure Python for the analyzer instead of pandas?"**
> Pass rate, average duration, and flakiness score are all simple aggregations over a list of objects. Using pandas for list comprehensions would add a dependency for no algorithmic benefit. Pandas is used in `report_generator.py` where it provides a genuine advantage — sorting and transforming data into chart-ready DataFrames.

**"Why flakiness scoring instead of just showing pass rate?"**
> A job with 70% pass rate could be consistently failing 30% of builds (a real quality problem) or perfectly alternating pass/fail (a flaky test that produces meaningless signal). These require different responses — fix the code vs. fix the test infrastructure. Flakiness scoring distinguishes them.

**"Why split the build list exactly in half for trend detection?"**
> Trend detection needs to compare two comparable time periods. Splitting at the midpoint gives equal sample sizes for both halves, which makes the pass rate comparison statistically fair. The 10% delta threshold prevents noise from being classified as a trend.

**"Why a self-contained HTML file instead of a running dashboard?"**
> Most stakeholders don't have Jenkins access and can't access an internal dashboard URL. A self-contained HTML file can be emailed, committed to a wiki, or attached to a Slack message. Plotly's CDN-linked approach keeps the file to a few hundred KB while maintaining full interactivity.

**"Why filter ABORTED builds from flakiness calculation?"**
> Aborted builds don't represent a pass/fail outcome — they were cancelled mid-run. Including them in flakiness scoring would generate false alternations: a job that runs, gets aborted (for a deployment), then passes would score as flaky when it isn't.

**"Why per-job error handling instead of failing the entire run?"**
> In real Jenkins instances, some jobs may have been deleted, renamed, or be temporarily inaccessible. Stopping the entire analysis because one job is unreachable would be worse than producing a report with a warning. The tool logs skipped jobs and continues.

---

## File Map

| File | What It Does | Key Concept |
|---|---|---|
| `main.py` | CLI entry point — reads env vars, calls client → analyzer → report, prints Rich table | typer, python-dotenv, settings.yaml loading |
| `src/models.py` | Pydantic models: `BuildResult`, `BuildStatus`, `JobStats`, `AnalysisReport` | BaseModel, str Enum, Field constraints |
| `src/jenkins_client.py` | Jenkins REST API wrapper — job list, build history, error handling | requests.Session, HTTPBasicAuth, tree param |
| `src/analyzer.py` | Pure functions: pass rate, avg duration, flakiness score, trend, report assembly | No I/O — all testable without mocking |
| `src/report_generator.py` | 4 Plotly charts + Jinja2 HTML rendering + file writer | plotly.io.to_html, pandas DataFrame, autoescape |
| `templates/report.html.j2` | HTML report template with embedded charts and job details table | Jinja2 filters, `\| safe`, `\| sort` |
| `config/settings.yaml` | Default thresholds, build count, timeout, output path | YAML config, settings override pattern |
| `tests/test_analyzer.py` | 36 tests — pass rate, duration, flakiness, trend, report assembly | pytest, BuildResult fixtures, approx |
| `tests/test_jenkins_client.py` | 19 tests — API parsing, error types, sorting, field mapping | pytest, patch.object, MagicMock |
| `tests/test_report_generator.py` | 14 tests — duration label, charts, HTML rendering, file I/O | tmp_path, Jinja2 template path resolution |

---

## Metrics At a Glance

| Metric | Value |
|---|---|
| Data source | Jenkins REST API (any version with management plugin) |
| Builds fetched per job | Up to 50 (configurable) |
| Analysis period | 7 days default (configurable) |
| Charts generated | 4 (pass rate, duration, flakiness, trend) |
| Flakiness threshold | 0.40 (configurable in settings.yaml) |
| Trend delta threshold | ±10% pass rate change |
| Output format | Single self-contained HTML file |
| Unit tests | 64, all passing |
| Live Jenkins instance required for tests | No — HTTP client fully mocked |

---

## One-Line Answers to Common Questions

| Question | Answer |
|---|---|
| "What if Jenkins is behind a VPN?" | The tool runs wherever the Jenkins URL is reachable — on a developer machine inside the VPN or in a CI job |
| "What if a job has very few builds?" | Jobs with fewer than 4 builds return `insufficient_data` for trend; flakiness requires at least 2 terminal builds |
| "Can I run it for specific jobs only?" | Yes — `--jobs "api-tests,deploy-prod"` filters to only those jobs |
| "How do I change the flakiness threshold?" | Update `flaky_threshold` in `config/settings.yaml` |
| "What Jenkins auth is required?" | Read-only API token — the tool never writes to Jenkins |
| "Does it work with Jenkins folders (multibranch)?" | It fetches top-level jobs from the root API; folder jobs require pointing at the folder URL as `JENKINS_URL` |
| "How long does it take to run for 20 jobs?" | Under 5 seconds with the tree parameter optimisation — one HTTP call per job |
| "What's the output if all jobs are healthy?" | Green pass rates, zero flaky jobs, "stable" or "improving" trends, no alert box at the bottom |
| "Can I automate it on a schedule?" | Yes — run `python main.py analyze --output reports/$(date +%Y-%m-%d).html` in a cron job or CI pipeline |
| "What if a job name has special characters?" | URL-encoded by `requests` automatically when constructing the API path |

---

## Stack Summary

| Library | Why Used |
|---|---|
| `requests` | HTTP calls to Jenkins REST API with Basic auth and session reuse |
| `pandas` | DataFrame transformations for chart data preparation in report_generator |
| `plotly` | Interactive chart generation — bar charts, donut chart, threshold lines |
| `jinja2` | HTML report template rendering with autoescape and custom filters |
| `pydantic` | Typed data models with field validation for all API and analysis data |
| `typer` | CLI framework — type-annotated commands, auto `--help` |
| `rich` | Colour-coded terminal summary table after each run |
| `PyYAML` | Load `config/settings.yaml` for configurable defaults |
| `python-dotenv` | Load `JENKINS_URL`, `JENKINS_USER`, `JENKINS_TOKEN` from `.env` |
| `pytest` | Unit testing — 64 tests, no live Jenkins instance needed |
