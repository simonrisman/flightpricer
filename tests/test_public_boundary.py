from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_env_example_lists_names_without_values():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    keys = []
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        assert separator == "="
        assert value.strip() == ""
        keys.append(key)
    for name in ("DATABASE_URL", "SESSION_SECRET", "RESEND_API_KEY", "EMAIL_FROM", "APP_BASE_URL", "SCRAPER_TOKEN", "ADMIN_PASSWORD"):
        assert name in keys
    blob = "\n".join(lines)
    assert "://" not in blob
    assert "postgres" not in blob.lower()


def test_published_docs_do_not_contain_secret_values():
    for relative in ("README.md", "vercel.json", "app.py", ".env.example"):
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert "postgresql://" not in text
        assert "postgres://" not in text
        assert "local-dev-secret" not in text
        assert "fly.toml" not in text


def test_personal_workflow_does_not_publish_user_data():
    text = (ROOT / ".github" / "workflows" / "scrape-personal.yml").read_text(encoding="utf-8")
    assert "upload-artifact" not in text
    assert "secrets.APP_BASE_URL" in text
    assert "secrets.SCRAPER_TOKEN" in text
    run = text.split("name: Scrape personal windows", 1)[1].split("run: |", 1)[1]
    assert "echo" not in run
    assert "python -m scraper.personal_job" in run
    assert "--origin" not in run
    pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "rm -f site/data/queue.json" in pages
    assert "find site -name '*.db' -delete" in pages
    assert not (ROOT / "fly.toml").exists()
    assert not (ROOT / "Dockerfile").exists()
