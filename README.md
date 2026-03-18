# jenkins-pipeline-analyzer

Connects to any Jenkins instance via the REST API, fetches recent build history across all jobs, and produces a self-contained interactive HTML report — no server required.

## Features

- **Pass rate per job** — color-coded green/amber/red health indicators
- **Average build duration** — ranked by slowest jobs
- **Flakiness detection** — scores jobs by how often they alternate pass/fail; flags anything above the configurable threshold
- **Trend analysis** — compares first-half vs second-half pass rates to classify each job as improving, stable, or degrading
- **Rich terminal summary** — color-coded table printed after every run
- **Single-file HTML output** — embeds interactive Plotly charts; open in any browser

## Quick Start

```bash
pip install -r requirements.txt

cp .env.example .env
# Edit .env with your Jenkins URL and API token

# Analyze last 7 days, all jobs
python main.py analyze

# Custom options
python main.py analyze --days 14 --output reports/weekly.html --jobs "backend-tests,deploy-prod"

# Help
python main.py analyze --help
```

## Configuration

| Variable | Description |
|---|---|
| `JENKINS_URL` | Jenkins base URL, e.g. `http://jenkins.company.com:8080` |
| `JENKINS_USER` | Jenkins username |
| `JENKINS_TOKEN` | Jenkins API token — generate at **User → Configure → API Token** |

Optional defaults in `config/settings.yaml`:

```yaml
jenkins:
  request_timeout_seconds: 30
  default_build_count: 50
  default_period_days: 7
report:
  default_output_path: "output/report.html"
  flaky_threshold: 0.4
```

## Output

A single self-contained HTML file with four interactive charts:

1. Pass rate by job (horizontal bar)
2. Average build duration (bar, sorted slowest-first)
3. Flakiness scores (bar with threshold marker)
4. Trend distribution (donut)

Plus a full job-details table and a flaky-jobs alert if any are detected.

## Running Tests

```bash
pytest tests/ -v
```

## Architecture

```
jenkins-pipeline-analyzer/
├── main.py                    # CLI entry point (typer + rich)
├── src/
│   ├── models.py              # Pydantic data models
│   ├── jenkins_client.py      # Jenkins REST API wrapper
│   ├── analyzer.py            # Pass rate, flakiness, trend computation
│   └── report_generator.py   # Plotly charts + Jinja2 HTML rendering
├── templates/
│   └── report.html.j2         # Report template
├── tests/                     # pytest test suite
└── config/settings.yaml       # Configurable defaults
```

## What I Learned

The Jenkins JSON API `tree` parameter is the most impactful optimization available — specifying `builds[number,result,duration,timestamp]{0,50}` reduces payload size by 90%+ compared to fetching full build objects. Flakiness scoring via adjacent-alternation ratio is a simple but effective heuristic: a job that fails every other build scores 1.0, a stable job scores 0.0, and anything above 0.4 warrants investigation. Combining Jinja2 with `plotly.io.to_html(full_html=False)` produces clean, portable reports without needing a dashboard server — a practical pattern for async stakeholder sharing.
