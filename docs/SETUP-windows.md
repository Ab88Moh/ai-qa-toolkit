# Setting up your Windows PC

This guide is for the development PC: Windows 11, 4 GB RAM, no dedicated GPU.
The heavy parts (Docker, Qdrant server, 7B models, tool benchmarks) run on
GitHub Actions and GitHub Codespaces, so **do not install Docker Desktop**.

## 1. Required

| Tool | Download | Notes |
|---|---|---|
| Python 3.12 (64-bit) | https://www.python.org/downloads/windows/ | In the installer, tick **"Add python.exe to PATH"**. |
| Git for Windows | https://git-scm.com/download/win | Default options are fine. |
| Visual Studio Code | https://code.visualstudio.com/ | Code editor. |

VS Code extensions (install from the Extensions view, `Ctrl+Shift+X`):

- **Python** (Microsoft)
- **GitHub Pull Requests** (GitHub)
- **GitHub Codespaces** (GitHub), optional, to open a codespace from VS Code

## 2. Optional

| Tool | Download | When you need it |
|---|---|---|
| GitHub CLI | https://cli.github.com/ | Easy GitHub login, and starting workflows from the terminal. |
| Ollama for Windows | https://ollama.com/download/windows | To try a real LLM locally (for example, to extract stories from a real PDF). After installing, run `ollama pull qwen2.5:1.5b` (about 1 GB). Close other programs first, because RAM is tight. |
| Microsoft Visual C++ Redistributable | https://aka.ms/vs/17/release/vc_redist.x64.exe | Only if Python shows `DLL load failed` for `onnxruntime` (used by the embedding models). |

## 3. Not needed on your PC

- **Docker Desktop**: too heavy for 4 GB. Docker runs in Codespaces and CI.
- **Qdrant**: runs in local mode inside Python, installed with `pip`.
- **Jenkins, SonarQube, Selenium, Cypress**: these run only in the cloud benchmark sandbox.
- **Python libraries** (Streamlit, qdrant-client, fastembed, pdfplumber, pandas, pydantic, pytest and others):
  one command installs them later: `pip install -r requirements.txt`.

Disk space needed: about 2 GB (Python libraries, embedding model, optional Ollama model).

## 4. Check the installation

Open a new **PowerShell** window and run:

```powershell
python --version      # Python 3.12.x
git --version
code --version
ollama --version      # only if installed
```

Tell Git who you are (once):

```powershell
git config --global user.name  "Your Name"
git config --global user.email "the email address of your GitHub account"
```

## 5. Accounts

Your **GitHub account is the only account you need**.

| What | Account needed |
|---|---|
| Repository, GitHub Actions, GitHub Codespaces | Your GitHub account |
| Starting benchmarks from the GUI | A **fine-grained personal access token** created in your GitHub account (Settings → Developer settings), limited to this one repository, with *Actions: read and write*. This is not a new account. |
| Python libraries (PyPI), Ollama models, embedding models (Hugging Face), Docker images | None: downloaded anonymously |
| OpenAI, Anthropic | None: not used unless you add a key later |

### Points to check in your GitHub account

- **Make the repository public.** GitHub Actions is free with no minute limit on
  public repositories (private repositories have a monthly quota).
- **Codespaces quota:** personal accounts get a free monthly quota of core-hours
  and storage. A 4-core codespace uses 4 core-hours per hour. Check your current
  quota under *Settings → Billing and licensing*, and stop codespaces when you are
  done (they also stop automatically after 30 minutes of inactivity).
- **Two-factor authentication** should be switched on (*Settings → Password and authentication*).

### Important: public repository = public files

Never commit confidential requirement documents, company test cases or defect
reports to a public repository. The repository contains **sample** PDFs only.
Your own documents are uploaded through the GUI, or placed in
`knowledge/private/`, and stay on your PC: that folder and `data/` are listed in
`.gitignore`. Only `knowledge/samples/` is committed.
