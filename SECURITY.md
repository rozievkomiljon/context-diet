# Security Policy

## Local-First Privacy Guarantee

Context Diet runs **100% locally** on your machine:

- Zero telemetry, zero analytics, and zero network requests in the core engine.
- Source code and secrets are never transmitted over the network.
- By default, incremental caches are written to the OS temporary directory (`context_diet_cache/`) rather than inside target repositories.

## Built-In Safety Boundaries

- **Symlink & Path Traversal Containment**: Files and directories resolving outside the scanned repository root are skipped with a `security_symlink` warning.
- **Sensitive File Exclusion**: Non-code credential and secret files (`.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.crt`, `*.der`, `id_rsa*`, `id_ed25519*`, `id_dsa*`, `.npmrc`, `.pypirc`, `.netrc`, `credentials.json`, `secrets.json`, `secrets.yaml`, `secrets.yml`, `serviceAccountKey.json`) are skipped before reading, even when `--no-gitignore` is enabled.
- **Binary & Oversized File Guards**: Files containing NUL bytes or exceeding `1,048,576` bytes (1 MB) are skipped with explicit warnings.

## Reporting a Vulnerability

If you discover a security issue (such as a path-traversal bypass, unintended file disclosure, or parser denial-of-service), please open a private security advisory on GitHub or contact `kruziyev0@gmail.com` before public disclosure.
