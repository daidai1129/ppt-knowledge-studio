# Security Policy

## Sensitive configuration

Never commit any of the following:

- Alibaba Bailian or DashScope API keys
- OpenAI or OpenAI-compatible provider API keys
- `knowledge.env` or `.env`
- Signed knowledge-source URLs
- Raw private knowledge fragments or retrieval caches

Use the external runtime directory documented in `README.md`. The included example files contain variable names only.

## Accidental exposure

If a secret is committed:

1. Revoke or rotate it immediately.
2. Remove it from the complete Git history, not only the latest commit.
3. Review CI logs, release archives and forks for copies.
4. Run `validate.ps1` before pushing again.

Do not report real credentials in a public GitHub issue.
