# Personal Web Portal

A minimal Flask launchpad for personal tools. It is intentionally small: one
landing page, static styling, no database, no authentication, and a structure
ready for future Flask blueprints.

## Structure

```text
.
+-- app.py
+-- requirements.txt
+-- render.yaml
+-- static/
|   +-- style.css
+-- templates/
    +-- index.html
```

## Local Setup

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it on Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the app:

```bash
python app.py
```

Open:

```text
http://127.0.0.1:5001
```

## Adding Future Tools

Register new blueprints in `app.py` where marked:

```python
# Register future tool blueprints here.
```

Add new cards in `templates/index.html` where marked:

```html
<!-- Add new app cards here. Keep each card using the same structure. -->
```

The card layout and design tokens live in `static/style.css`. New cards should
not need new CSS unless they introduce a new status or behavior.

## Render Deployment

This repo includes `render.yaml` for a single Render web service.

1. Push the repo to GitHub.
2. In Render, create a new Blueprint from the repo.
3. Render will run `pip install -r requirements.txt`.
4. Render will start the app with `gunicorn app:app`.

The deployed service serves the portal at `/`. Future tools can be added under
routes such as `/gym` and `/bank` by registering their blueprints.
