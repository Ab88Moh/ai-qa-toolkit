# Public demo on Streamlit Community Cloud

A portfolio link where anyone can try the toolkit in the browser, without installing anything:
choose a sample PDF, decide at Gate 1 and Gate 2, view and download the completion report.

## What the demo mode does

Switched on with the setting `AIQA_DEMO = "1"`; off by default, so your own use is not affected.

| | Demo mode |
|---|---|
| AI model | rule-based mock (no model, no download, no API key); a banner says so |
| Search | offline embedder (keyword-like; no cross-language search) |
| Data | every browser session gets its own temporary workspace and in-memory index; visitors never see each other's uploads; everything disappears when the session ends |
| Samples | the six banking sample documents (development and unseen, PDF and Excel) can be loaded with one click; a short guided tour is shown in the sidebar |
| Restrictions | uploads up to 10 MB and 40 stories; the knowledge base is read-only; no GitHub token field; benchmarks only with tools installed on the demo server (others are listed as skipped) |

Try it locally first:

```powershell
$env:AIQA_DEMO = "1"
streamlit run gui/app.py
```

## Deploy (about 10 minutes, free, GitHub account)

Requirements: the repository is **public** on GitHub and CI is green.

1. Open https://share.streamlit.io and sign in with **GitHub**. Allow access to your repositories when asked.
2. Click **Create app** → **Deploy a public app from GitHub**.
3. Fill in:
   * Repository: `<your-account>/ai-qa-toolkit`
   * Branch: `main`
   * Main file path: `gui/app.py`
   * App URL: choose a name, e.g. `ai-qa-toolkit-demo`
4. Open **Advanced settings**:
   * Python version: **3.12**
   * Secrets: paste
     ```toml
     AIQA_DEMO = "1"
     AIQA_REPO_URL = "https://github.com/<your-account>/ai-qa-toolkit"
     ```
     (Streamlit makes these top-level secrets available as environment variables. They are not secret here;
     there are no keys in the demo.)
5. Click **Deploy**. The first build installs `requirements.txt` and takes a few minutes.
6. Open the app and follow the demo guide in the sidebar once. Then add the link to your README, LinkedIn and CV.

## Good to know

* **Sleeping:** apps without visitors are put to sleep after a while; the next visitor wakes it up with one click
  (it takes about a minute).
* **Updates:** every push to `main` redeploys the app automatically.
* **Resources:** the free tier has limited memory. The demo is designed for it (mock model, offline embedder,
  small in-memory index per session). Do not switch the demo to a real model there.
* **Privacy:** the banner asks visitors not to upload confidential documents. Uploads are processed on
  Streamlit's servers and are deleted with the session's temporary folder.
* **Showing the real AI:** use GitHub Codespaces (`docker compose up` with Ollama) for a live demo, or show the
  Evaluate workflow results.
