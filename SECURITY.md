# Security Policy

## Supported Versions

Only the latest tagged release (`0.1.x`) and `main` branch of `PromptStudio` receive security updates.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities involving credential exposure, SSRF, SQL sandbox escapes, or XSS.

Instead:
1. Open a **GitHub Security Advisory** (**Security -> Advisories -> Report a vulnerability**) on `https://github.com/vipin-dev3/Prompt-Engineering`, or
2. Email **vipinbb1999@gmail.com** with reproduction steps, impact assessment, and affected files.

We aim to acknowledge reports within 48 hours and provide a remediation timeline once reproduced.

## Security Design Expectations

- **Local-only binding:** Uvicorn defaults to `127.0.0.1:8110` with CORS restricted to localhost origins.
- **Server-side keys:** `GEMINI_API_KEY` is never exposed to browser scripts or returned by `/api/health`.
- **Safe rendering:** Frontend modules avoid `innerHTML` on untrusted model outputs, prompts, or datasets.
- **SQLite sandbox:** Evaluation queries run in read-only mode on isolated synthetic databases.
