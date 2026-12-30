# 📄 CodeDocs: Clean Up and Document Code

![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-black?logo=nextdotjs&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-06B6D4?logo=tailwindcss&logoColor=white)
![Together AI](https://img.shields.io/badge/Together%20AI-0F6FFF)
![Groq](https://img.shields.io/badge/Groq-f55036)
[![Live](https://img.shields.io/badge/Live-Vercel-black?logo=vercel&logoColor=white)](https://codedocs-seven.vercel.app/)

**CodeDocs** cleans up messy code, lets you review every change, and turns the result into documentation.

👉 **[Try the Live App](https://codedocs-seven.vercel.app/)**

---

## ✨ What it does

**Clean up** (Python, JavaScript, TypeScript, Java, PHP)
- Paste code and get a cleaner version side by side, with the reasons for each change.
- Upload a ZIP, files or a folder for a full report: duplicate code, complex or deeply nested functions,
  unused imports and variables, naming, error handling.
- See what the project does: modules and how they depend on each other, packages, entry points, HTTP routes,
  circular imports. AI adds the purpose, architecture, workflows and business rules, each rule backed by a line
  that was found in the code. AI refactoring reads this first, so it knows what the code is for.
- Rule-based fixes plus AI refactoring of the worst functions. Every proposal is syntax-checked and risk-rated.
- Compare before and after: issues, complexity, nesting and duplication are measured again with your changes
  applied. Numbers and texts that a refactoring dropped are flagged, because they are often business rules.
- See technical insights (weak points in architecture, tests, dependencies and process, each with evidence), plus
  tools and learning resources with the reason they fit this project. AI adds design observations, libraries and
  features to build next, with steps. Its suggestions must name real files, and packages are looked up in npm, PyPI
  or Packagist.
- Read one report on everything above, from what the project does to what could be built next. Print it, save it as
  PDF or download it as Markdown.
- Accept or reject each change, then download the cleaned project or a patch.
  The original is never modified.

**Document** (any language)
- Five styles: technical doc, README, API reference, docstrings, architecture overview.
- Streams as it writes, and saves to a searchable Library in your browser.

**Together**
- *Document it* sends cleaned code to the doc writer. *Document project* does the same for a project,
  with your accepted changes applied.
- *Clean up* in the document workspace sends code the other way.

---

## 🧠 How it fits together

```text
browser ──> web app (Next.js, Vercel) ──> Together (or Groq)  documentation
   │             └── /api/cleanup/* ──> engine (Python)  ──>  Together (or Groq)
   └── project upload, with a signed ticket ──────^
```

The engine keeps uploaded projects on disk and runs background jobs, so it is a container, not a serverless
function. Normal calls go through the web app, which adds a shared secret. Project uploads go straight to
the engine, because Vercel caps request bodies at about 4 MB; they carry a ticket that expires after 10 minutes.

People log in with a one-time code that Brevo sends to their email address; the first login creates the account.
Accounts are kept in Postgres, and a signed cookie keeps people logged in for 30 days.

| Path | What |
| --- | --- |
| `src/app`, `src/components` | Pages and UI (`components/cleanup` for the cleanup screens) |
| `src/app/api/generate` | Documentation endpoint |
| `src/lib/auth`, `src/app/api/auth`, `src/app/login` | Accounts, login codes, sessions |
| `src/lib/llm.ts`, `src/lib/models.ts` | AI providers and models for documentation |
| `src/proxy.ts`, `src/lib/engine.ts` | Login check, and the link to the engine: forwarding, secret, upload tickets |
| `engine/cleanup_agent` | Analysis, refactoring, validation, review sessions, API |
| `engine/samples/messy_shop` | A deliberately messy project to try |

---

## 🚀 Run locally

Needs Node.js 20.9+ and Python 3.12+.

```bash
npm install
pip install -r engine/requirements.txt
cp .env.example .env        # add your Together key
npm run dev                 # web app on :3000, engine on :8000
```

Without Brevo settings, the login code is printed in the terminal and accounts are kept in `.data/`.
`npm run dev:web` starts only the web app.

Tests: `npm test` (Node 22.18+) and `cd engine && python -m pytest`.

---

## ☁️ Deploy

1. **Engine, on Render:** New > Blueprint > this repository. Enter `TOGETHER_API_KEY`, `GROQ_API_KEY` (backup) and a
   long random `CLEANUP_ENGINE_TOKEN` (for example from `openssl rand -hex 32`). If your site is not
   `codedocs-seven.vercel.app`, change `CLEANUP_ALLOWED_ORIGINS` in `render.yaml`. Variables added to `render.yaml`
   later have to be entered by hand on the service's Environment page.
2. **Database, on Vercel:** Storage > Neon (Postgres), connected to the project. This sets `DATABASE_URL`.
   The tables are created on first use.
3. **Email, on Brevo:** verify a sender address and create an API key. Leave the blocking of unknown IP addresses off,
   because Vercel's addresses change.
4. **Web app, on Vercel:** set `TOGETHER_API_KEY`, `GROQ_API_KEY`, `AUTH_SECRET` (another long random string),
   `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `ENGINE_URL` (the Render address) and the same `CLEANUP_ENGINE_TOKEN`,
   then redeploy.

Without the login settings nobody can get into the app.
Until `ENGINE_URL` is set, documentation works and the cleanup page says it is not configured.

Any host that runs the `engine/Dockerfile` works. Run **one** instance: projects, jobs and rate limits live
in that process and on its disk.

---

## ⚙️ Configuration

See [.env.example](.env.example) for the common settings. Further engine settings:

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENGINE_PUBLIC_URL` | `ENGINE_URL` | Web app: engine address for browsers, if it differs |
| `CLEANUP_AI_REQUESTS_PER_MIN` / `CLEANUP_UPLOADS_PER_MIN` | `12` / `6` | Limits per user |
| `CLEANUP_ANALYSIS_CONCURRENCY` | `2` | Uploads analyzed at the same time |
| `CLEANUP_MAX_UPLOAD_MB` / `CLEANUP_MAX_UNCOMPRESSED_MB` | `100` / `500` | Size limits |
| `CLEANUP_SESSION_TTL_HOURS` | `24` | Uploaded projects are deleted after this |
| `CLEANUP_DATA_DIR` | `engine/data` | Where projects are stored |
| `CLEANUP_TOGETHER_MODEL` / `CLEANUP_GROQ_MODEL` / `CLEANUP_AI_MODEL` | `zai-org/GLM-5.3` / `openai/gpt-oss-120b` / `claude-opus-5-5` | Refactoring models |
| `CLEANUP_AI_PROVIDER` | `auto` | `auto` uses Together with Groq as the backup. `together`, `groq` or `anthropic` picks one |
| `CLEANUP_AI_MAX_FUNCTIONS` | `12` | Functions refactored per run |

All settings, including analysis thresholds, are in `engine/cleanup_agent/config.py`. Documentation models are
in `src/lib/models.ts`; providers retire models regularly, so update both if one disappears.

---

## 🔒 Security and privacy

- API keys stay on the servers. With a token set, the engine refuses calls that don't come from the web app.
- Uploaded archives are treated as hostile: path traversal, symlinks and zip bombs are rejected.
- Uploaded code is never executed unless `CLEANUP_ALLOW_TEST_EXECUTION=1`. Keep it off on public servers.
- Uploaded projects can be opened by any logged-in user who has the project link. They are deleted after a day, or at once
  with the delete button. Documents stay in the browser.
- Code you submit is sent to the AI provider. Don't submit secrets.

---

## 🔧 Tech Stack

### 🧩 Languages
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)

### 🎨 Frontend
![Next.js](https://img.shields.io/badge/Next.js-black?logo=nextdotjs&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-06B6D4?logo=tailwindcss&logoColor=white)
![CodeMirror](https://img.shields.io/badge/CodeMirror-D30707?logo=codemirror&logoColor=white)

### 🧠 AI & LLMs
![Groq](https://img.shields.io/badge/Groq-f55036)

### 🧰 Tools & Deployment
![Vercel](https://img.shields.io/badge/Vercel-black?logo=vercel&logoColor=white)

| Layer | Tools |
| --- | --- |
| Framework | Next.js 16 (app router), React 19, TypeScript |
| Styling | Tailwind CSS, CSS variables for theming |
| Editor and rendering | CodeMirror, react-markdown, remark-gfm, rehype-highlight |
| LLM | Together (GLM-5.3), Groq (GPT-OSS) as the backup; Claude optional for refactoring |
| Accounts | Postgres (Neon), login codes by email (Brevo) |
| Cleanup engine | Python, FastAPI |
| Hosting | Vercel (web app), Render (engine) |

---

## ⚠️ Limitations

- Anyone with an email address can sign up and use your AI credit, limited only per minute. Set a spending limit at
  Together.
- Documents and recent cleanups are saved in the browser, not in the account, so they don't follow you to another device.
- Render's free plan sleeps when idle, so the first cleanup can take about a minute. Its disk is temporary:
  projects disappear when the service restarts.
- If the Groq backup is used, its free tier allows few tokens per minute, so AI work takes longer.
- A document covers up to 100,000 characters. Larger projects are documented in part, and the app says so.
- AI output can be wrong. Review it.

---

## 🗺️ Roadmap

- Redis-backed rate limiting
- Export documents to `.docx` and PDF
- Import a whole repo by URL
- A Library synced to the account
