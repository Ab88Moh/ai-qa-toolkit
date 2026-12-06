# SonarQube Community Build (static analysis, multi-language) - summary notes
Server with web dashboard and quality gates; needs a database and about 2 GB RAM or more. Runs in Docker.
Analysis is started with the sonar-scanner CLI. Strong for tracking quality over time across projects.
Setup steps: start server container; create project and token in the web UI; run scanner.
