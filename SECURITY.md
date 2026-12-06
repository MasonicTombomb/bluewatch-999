# Security policy

## Supported versions

Bluewatch 999 is in early development. Only the `main` branch receives
security fixes.

| Version | Supported |
| ------- | --------- |
| `main`  | Yes       |
| older   | No        |

## Reporting a vulnerability

Please **do not** open a public GitHub issue for a security vulnerability.

Report it privately through GitHub's
[private vulnerability reporting](https://github.com/MasonicTombomb/bluewatch-999/security/advisories/new)
feature for this repository. Include:

- A description of the issue and its impact.
- Steps to reproduce, or a minimal proof-of-concept.
- Any suggested mitigation if you have one.

You should expect an initial response within a few days. Please give me a
reasonable window to fix the issue before disclosing it publicly.

## Scope

Bluewatch 999 is a locally-run desktop application with no server component
and no user accounts. The most relevant classes of issue are:

- Remote code execution via loaded data files (YAML, map caches, etc.).
- Path traversal or arbitrary file writes from untrusted inputs.
- Dependency vulnerabilities that affect the built application.

Bugs that require the user to supply obviously malicious content from outside
the application (e.g. hand-editing their own config to break their own
install) are usually not treated as security issues — they're regular bugs.
