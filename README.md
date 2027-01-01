<!-- SPDX-License-Identifier: CC-BY-4.0 -->
![Hedge Fund Tracker](app/frontend/public/readme-logo.png)

# 📊 Hedge Fund Tracker

[![repo views](https://komarev.com/ghpvc/?username=dokson&repo=hedge-fund-tracker&label=views&color=orange&style=for-the-badge)](https://github.com/dokson/hedge-fund-tracker)
[![repo size](https://img.shields.io/github/repo-size/dokson/hedge-fund-tracker?style=for-the-badge&color=4E5D94)](https://github.com/dokson/hedge-fund-tracker/tree/master)
[![last commit](https://img.shields.io/github/last-commit/dokson/hedge-fund-tracker?style=for-the-badge&color=3C873A)](https://github.com/dokson/hedge-fund-tracker/commits/master/)
[![GitHub Actions](https://img.shields.io/github/actions/workflow/status/dokson/hedge-fund-tracker/run-tests.yml?style=for-the-badge&label=tests&color=brightgreen)](https://github.com/dokson/hedge-fund-tracker/actions/workflows/run-tests.yml)
[![latest release](https://img.shields.io/github/v/release/dokson/hedge-fund-tracker?label=version&color=blue&style=for-the-badge)](https://github.com/dokson/hedge-fund-tracker/releases)

[![GitHub stars](https://img.shields.io/github/stars/dokson/hedge-fund-tracker?style=for-the-badge&color=FFAC33&logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik04IC4yNWEuNzUuNzUgMCAwIDEgLjY3My40MThsMS44ODIgMy44MTUgNC4yMS42MTJhLjc1Ljc1IDAgMCAxIC40MTYgMS4yNzlsLTMuMDQ2IDIuOTcuNzE5IDQuMTkyYS43NS43NSAwIDAgMS0xLjA4OC43OTFMOCAxMi4zNDdsLTMuNzY2IDEuOThhLjc1Ljc1IDAgMCAxLTEuMDg4LS43OWwuNzItNC4xOTRMLjgxOCA2LjM3NGEuNzUuNzUgMCAwIDEgLjQxNi0xLjI4bDQuMjEtLjYxMUw3LjMyNy42NjhBLjc1Ljc1IDAgMCAxIDggLjI1eiIvPjwvc3ZnPg==)](https://github.com/dokson/hedge-fund-tracker/stargazers)
[![GitHub forks](https://img.shields.io/github/forks/dokson/hedge-fund-tracker?style=for-the-badge&color=1B9AAA&logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik01IDUuMzcydi44NzhjMCAuNDE0LjMzNi43NS43NS43NWg0LjVhLjc1Ljc1IDAgMCAwIC43NS0uNzV2LS44NzhhMi4yNSAyLjI1IDAgMSAxIDEuNSAwdi44NzhhMi4yNSAyLjI1IDAgMCAxLTIuMjUgMi4yNWgtMS41djIuMTI4YTIuMjUxIDIuMjUxIDAgMSAxLTEuNSAwVjguNWgtMS41QTIuMjUgMi4yNSAwIDAgMSAzLjUgNi4yNXYtLjg3OGEyLjI1IDIuMjUgMCAxIDEgMS41IDBaTTUgMy4yNWEuNzUuNzUgMCAxIDAtMS41IDAgLjc1Ljc1IDAgMCAwIDEuNSAwWm02Ljc1Ljc1YS43NS43NSAwIDEgMCAwLTEuNS43NS43NSAwIDAgMCAwIDEuNVptLTMgOC43NWEuNzUuNzUgMCAxIDAtMS41IDAgLjc1Ljc1IDAgMCAwIDEuNSAwWiIvPjwvc3ZnPg==)](https://github.com/dokson/hedge-fund-tracker/network/members)
[![GitHub watchers](https://img.shields.io/github/watchers/dokson/hedge-fund-tracker?style=for-the-badge&color=9C27B0&logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik04IDJjMS45ODEgMCAzLjY3MS45OTIgNC45MzMgMi4wNzggMS4yNyAxLjA5MSAyLjE4NyAyLjM0NSAyLjYzNyAzLjAyM2ExLjYyIDEuNjIgMCAwIDEgMCAxLjc5OGMtLjQ1LjY3OC0xLjM2NyAxLjkzMi0yLjYzNyAzLjAyM0MxMS42NyAxMy4wMDggOS45ODEgMTQgOCAxNGMtMS45ODEgMC0zLjY3MS0uOTkyLTQuOTMzLTIuMDc4QzEuNzk3IDEwLjgzLjg4IDkuNTc2LjQzIDguODk4YTEuNjIgMS42MiAwIDAgMSAwLTEuNzk4Yy40NS0uNjc3IDEuMzY3LTEuOTMxIDIuNjM3LTMuMDIyQzQuMzMgMi45OTIgNi4wMTkgMiA4IDJaTTEuNjc5IDcuOTMyYS4xMi4xMiAwIDAgMCAwIC4xMzZjLjQxMS42MjIgMS4yNDEgMS43NSAyLjM2NiAyLjcxN0M1LjE3NiAxMS43NTggNi41MjcgMTIuNSA4IDEyLjVjMS40NzMgMCAyLjgyNS0uNzQyIDMuOTU1LTEuNzE1IDEuMTI0LS45NjcgMS45NTQtMi4wOTYgMi4zNjYtMi43MTdhLjEyLjEyIDAgMCAwIDAtLjEzNmMtLjQxMi0uNjIxLTEuMjQyLTEuNzUtMi4zNjYtMi43MTdDMTAuODI0IDQuMjQyIDkuNDczIDMuNSA4IDMuNWMtMS40NzMgMC0yLjgyNS43NDItMy45NTUgMS43MTUtMS4xMjQuOTY3LTEuOTU0IDIuMDk2LTIuMzY2IDIuNzE3Wk04IDEwYTIgMiAwIDEgMS0uMDAxLTMuOTk5QTIgMiAwIDAgMSA4IDEwWiIvPjwvc3ZnPg==)](https://github.com/dokson/hedge-fund-tracker/watchers)
[![License](https://img.shields.io/badge/license-Source_Available-blue?style=for-the-badge&logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0id2hpdGUiPjxwYXRoIGQ9Ik04Ljc1Ljc1VjJoLjk4NWMuMzA0IDAgLjYwMy4wOC44NjcuMjMxbDEuMjkuNzM2Yy4wMzguMDIyLjA4LjAzMy4xMjQuMDMzaDIuMjM0YS43NS43NSAwIDAgMSAwIDEuNWgtLjQyN2wyLjExMSA0LjY5MmEuNzUuNzUgMCAwIDEtLjE1NC44MzhsLS41My0uNTMuNTI5LjUzMS0uMDAxLjAwMi0uMDAyLjAwMi0uMDA2LjAwNi0uMDA2LjAwNS0uMDEuMDEtLjA0NS4wNGMtLjIxLjE3Ni0uNDQxLjMyNy0uNjg2LjQ1QzE0LjU1NiAxMC43OCAxMy44OCAxMSAxMyAxMWE0LjQ5OCA0LjQ5OCAwIDAgMS0yLjAyMy0uNDU0IDMuNTQ0IDMuNTQ0IDAgMCAxLS42ODYtLjQ1bC0uMDQ1LS4wNC0uMDE2LS4wMTUtLjAwNi0uMDA2LS4wMDQtLjAwNHYtLjAwMWEuNzUuNzUgMCAwIDEtLjE1NC0uODM4TDEyLjE3OCA0LjVoLS4xNjJjLS4zMDUgMC0uNjA0LS4wNzktLjg2OC0uMjMxbC0xLjI5LS43MzZhLjI0NS4yNDUgMCAwIDAtLjEyNC0uMDMzSDguNzVWMTNoMi41YS43NS43NSAwIDAgMSAwIDEuNWgtNi41YS43NS43NSAwIDAgMSAwLTEuNWgyLjVWMy41aC0uOTg0YS4yNDUuMjQ1IDAgMCAwLS4xMjQuMDMzbC0xLjI4OS43MzdjLS4yNjUuMTUtLjU2NC4yMy0uODY5LjIzaC0uMTYybDIuMTEyIDQuNjkyYS43NS43NSAwIDAgMS0uMTU0LjgzOGwtLjUzLS41My41MjkuNTMxLS4wMDEuMDAyLS4wMDIuMDAyLS4wMDYuMDA2LS4wMTYuMDE1LS4wNDUuMDRjLS4yMS4xNzYtLjQ0MS4zMjctLjY4Ni40NUM0LjU1NiAxMC43OCAzLjg4IDExIDMgMTFhNC40OTggNC40OTggMCAwIDEtMi4wMjMtLjQ1NCAzLjU0NCAzLjU0NCAwIDAgMS0uNjg2LS40NWwtLjA0NS0uMDQtLjAxNi0uMDE1LS4wMDYtLjAwNi0uMDA0LS4wMDR2LS4wMDFhLjc1Ljc1IDAgMCAxLS4xNTQtLjgzOEwyLjE3OCA0LjVIMS43NWEuNzUuNzUgMCAwIDEgMC0xLjVoMi4yMzRhLjI0OS4yNDkgMCAwIDAgLjEyNS0uMDMzbDEuMjg4LS43MzdjLjI2NS0uMTUuNTY0LS4yMy44NjktLjIzaC45ODRWLjc1YS43NS43NSAwIDAgMSAxLjUgMFptMi45NDUgOC40NzdjLjI4NS4xMzUuNzE4LjI3MyAxLjMwNS4yNzNzMS4wMi0uMTM4IDEuMzA1LS4yNzNMMTMgNi4zMjdabS0xMCAwYy4yODUuMTM1LjcxOC4yNzMgMS4zMDUuMjczczEuMDItLjEzOCAxLjMwNS0uMjczTDMgNi4zMjdaIi8+PC9zdmc+&logoColor=white)](LICENSE)

[![Python](https://img.shields.io/badge/Python-3.14+-3776AB?logo=python&logoColor=white&style=for-the-badge)](https://www.python.org/downloads/release/python-3140/)
[![Node.js](https://img.shields.io/badge/Node.js-26+-339933?logo=node.js&logoColor=white&style=for-the-badge)](https://nodejs.org/)
[![FastAPI](https://img.shields.io/github/pipenv/locked/dependency-version/dokson/hedge-fund-tracker/fastapi?style=for-the-badge&logo=fastapi&logoColor=white&color=009688)](https://fastapi.tiangolo.com/)
[![Pandas](https://img.shields.io/pypi/v/pandas?style=for-the-badge&logo=pandas&logoColor=white&label=Pandas&color=150458)](https://pandas.pydata.org/)
[![Google AI](https://img.shields.io/github/pipenv/locked/dependency-version/dokson/hedge-fund-tracker/google-genai?style=for-the-badge&logo=google&logoColor=white&color=4285F4)](https://github.com/googleapis/python-genai)
[![OpenAI](https://img.shields.io/github/pipenv/locked/dependency-version/dokson/hedge-fund-tracker/openai?style=for-the-badge&logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAxNTguNzEyOCAxNTcuMjk2IiBmaWxsPSJ3aGl0ZSI+PHBhdGggZD0iTTYwLjg3MzQsNTcuMjU1NnYtMTQuOTQzMmMwLTEuMjU4Ni40NzIyLTIuMjAyOSwxLjU3MjgtMi44MzE0bDMwLjA0NDMtMTcuMzAyM2M0LjA4OTktMi4zNTkzLDguOTY2Mi0zLjQ1OTksMTMuOTk4OC0zLjQ1OTksMTguODc1OSwwLDMwLjgzMDcsMTQuNjI4OSwzMC44MzA3LDMwLjIwMDYsMCwxLjEwMDcsMCwyLjM1OTMtLjE1OCwzLjYxNzhsLTMxLjE0NDYtMTguMjQ2N2MtMS44ODcyLTEuMTAwNi0zLjc3NTQtMS4xMDA2LTUuNjYyOSwwbC0zOS40ODEyLDIyLjk2NTFaTTEzMS4wMjc2LDExNS40NTYxdi0zNS43MDc0YzAtMi4yMDI4LS45NDQ2LTMuNzc1Ni0yLjgzMTgtNC44NzYzbC0zOS40ODEtMjIuOTY1MSwxMi44OTgyLTcuMzkzNGMxLjEwMDctLjYyODUsMi4wNDUzLS42Mjg1LDMuMTQ1OCwwbDMwLjA0NDEsMTcuMzAyNGM4LjY1MjMsNS4wMzQxLDE0LjQ3MDgsMTUuNzI5NiwxNC40NzA4LDI2LjExMDcsMCwxMS45NTM5LTcuMDc2OSwyMi45NjUtMTguMjQ2MSwyNy41Mjd2LjAwMjFaTTUxLjU5Myw4My45OTY0bC0xMi44OTgyLTcuNTQ5N2MtMS4xMDA3LS42Mjg1LTEuNTcyOC0xLjU3MjgtMS41NzI4LTIuODMxNHYtMzQuNjA0OGMwLTE2LjgzMDMsMTIuODk4Mi0yOS41NzIyLDMwLjM1ODUtMjkuNTcyMiw2LjYwNywwLDEyLjc0MDMsMi4yMDI5LDE3LjkzMjQsNi4xMzQ5bC0zMC45ODcsMTcuOTMyNGMtMS44ODcxLDEuMTAwNy0yLjgzMTQsMi42NzM1LTIuODMxNCw0Ljg3NjR2NDUuNjE1OWwtLjAwMTQtLjAwMTVaTTc5LjM1NjIsMTAwLjA0MDNsLTE4LjQ4MjktMTAuMzgxMXYtMjIuMDIwOWwxOC40ODI5LTEwLjM4MTEsMTguNDgxMiwxMC4zODExdjIyLjAyMDlsLTE4LjQ4MTIsMTAuMzgxMVpNOTEuMjMxOSwxNDcuODU5MWMtNi42MDcsMC0xMi43NDAzLTIuMjAzMS0xNy45MzI0LTYuMTM0NGwzMC45ODY2LTE3LjkzMzNjMS44ODcyLTEuMTAwNSwyLjgzMTgtMi42NzI4LDIuODMxOC00Ljg3NTl2LTQ1LjYxNmwxMy4wNTY0LDcuNTQ5OGMxLjEwMDUuNjI4NSwxLjU3MjMsMS41NzI4LDEuNTcyMywyLjgzMTR2MzQuNjA1MWMwLDE2LjgyOTctMTMuMDU2NCwyOS41NzIzLTMwLjUxNDcsMjkuNTcyM3YuMDAxWk01My45NTIyLDExMi43ODIybC0zMC4wNDQzLTE3LjMwMjRjLTguNjUyLTUuMDM0My0xNC40NzEtMTUuNzI5Ni0xNC40NzEtMjYuMTEwNywwLTEyLjExMTksNy4yMzU2LTIyLjk2NTIsMTguNDAzLTI3LjUyNzJ2MzUuODYzNGMwLDIuMjAyOC45NDQzLDMuNzc1NiwyLjgzMTQsNC44NzYzbDM5LjMyNDgsMjIuODA2OC0xMi44OTgyLDcuMzkzOGMtMS4xMDA3LjYyODctMi4wNDUuNjI4Ny0zLjE0NTYsMFpNNTIuMjIyOSwxMzguNTc5MWMtMTcuNzc0NSwwLTMwLjgzMDYtMTMuMzcxMy0zMC44MzA2LTI5Ljg4NzEsMC0xLjI1ODUuMTU3OC0yLjUxNjkuMzE0My0zLjc3NTRsMzAuOTg3LDE3LjkzMjNjMS44ODcxLDEuMTAwNSwzLjc3NTcsMS4xMDA1LDUuNjYyOCwwbDM5LjQ4MTEtMjIuODA3djE0Ljk0MzVjMCwxLjI1ODUtLjQ3MjEsMi4yMDIxLTEuNTcyOCwyLjgzMDhsLTMwLjA0NDMsMTcuMzAyNWMtNC4wODk4LDIuMzU5LTguOTY2MiwzLjQ2MDUtMTMuOTk4OSwzLjQ2MDVoLjAwMTRaTTkxLjIzMTksMTU3LjI5NmMxOS4wMzI3LDAsMzQuOTE4OC0xMy41MjcyLDM4LjUzODMtMzEuNDU5NCwxNy42MTY0LTQuNTYyLDI4Ljk0MjUtMjEuMDc3OSwyOC45NDI1LTM3LjkwOCwwLTExLjAxMTItNC43MTktMjEuNzA2Ni0xMy4yMTMzLTI5LjQxNDMuNzg2Ny0zLjMwMzUsMS4yNTk1LTYuNjA3LDEuMjU5NS05LjkwOSwwLTIyLjQ5MjktMTguMjQ3MS0zOS4zMjQ3LTM5LjMyNTEtMzkuMzI0Ny00LjI0NjEsMC04LjMzNjMuNjI4NS0xMi40MjYyLDIuMDQ1LTcuMDc5Mi02LjkyMTMtMTYuODMxOC0xMS4zMjU0LTI3LjUyNzEtMTEuMzI1NC0xOS4wMzMxLDAtMzQuOTE5MSwxMy41MjY4LTM4LjUzODQsMzEuNDU5MUMxMS4zMjU1LDM2LjAyMTIsMCw1Mi41MzczLDAsNjkuMzY3NWMwLDExLjAxMTIsNC43MTg0LDIxLjcwNjUsMTMuMjEyNSwyOS40MTQyLS43ODY1LDMuMzAzNS0xLjI1ODYsNi42MDY3LTEuMjU4Niw5LjkwOTIsMCwyMi40OTIzLDE4LjI0NjYsMzkuMzI0MSwzOS4zMjQ4LDM5LjMyNDEsNC4yNDYyLDAsOC4zMzYyLS42Mjc3LDEyLjQyNi0yLjA0NDEsNy4wNzc2LDYuOTIxLDE2LjgzMDIsMTEuMzI1MSwyNy41MjcxLDExLjMyNTFaIi8+PC9zdmc+&color=white)](https://github.com/openai/openai-python)

[![TypeScript](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/dev/typescript?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=typescript&logoColor=white&label=TypeScript&color=3178C6)](https://www.typescriptlang.org/)
[![React](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/react?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=react&logoColor=white&color=61DAFB)](https://react.dev/)
[![Vite](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/dev/vite?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=vite&label=Vite&logoColor=white&color=646CFF)](https://vitejs.dev/)
[![Tailwind CSS](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/tailwindcss?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=tailwind-css&label=Tailwind-CSS&logoColor=white&color=06B6D4)](https://tailwindcss.com/)
[![Radix UI](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/%40radix-ui%2Freact-select?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=radix-ui&label=Radix&logoColor=white&color=161618)](https://www.radix-ui.com/)
[![Lucide](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/lucide-react?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=lucide&label=Lucide&logoColor=white&color=F56565)](https://lucide.dev/)
[![TanStack Query](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/%40tanstack%2Freact-query?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=reactquery&logoColor=white&label=TanStack%20Query&color=FF4154)](https://tanstack.com/query/latest)
[![React Router](https://img.shields.io/github/package-json/dependency-version/dokson/hedge-fund-tracker/react-router?filename=app%2Ffrontend%2Fpackage.json&style=for-the-badge&logo=reactrouter&logoColor=white&label=React%20Router&color=CA4245)](https://reactrouter.com/)

**If this tool is helping you, please ⭐ the repo!** It really helps discoverability.

> **SEC 13F Filing Tracker | Institutional Portfolio Analysis | AI-Powered Stock Research**

**🌐 [Try the live demo](https://dokson.github.io/hedge-fund-tracker/)**: every analysis page, with bundled data and nothing to install.

A comprehensive **Python tool** for tracking **hedge fund portfolios** through **SEC filings** (13F, 13D/G, Form 4). Transform raw [SEC EDGAR](https://www.sec.gov/edgar) data into actionable **investment insights**. Built for **financial analysts**, **quantitative traders**, and **retail investors** seeking to analyze **institutional investor strategies**, **portfolio changes**, and discover **stock opportunities** by following elite fund managers.

## ⫶☰ Table of Contents

- [📊 Hedge Fund Tracker](#-hedge-fund-tracker)
  - [⫶☰ Table of Contents](#-table-of-contents)
  - [🚀 Quick Start](#-quick-start)
    - [🐳 Or use Docker (no local build required)](#-or-use-docker-no-local-build-required)
  - [✨ Key Features](#-key-features)
  - [📦 Installation](#-installation)
    - [Prerequisites](#prerequisites)
    - [Data Management](#data-management)
    - [Database Updater](#database-updater)
    - [Maintenance Commands](#maintenance-commands)
    - [API Configuration](#api-configuration)
  - [📁 Project Structure](#-project-structure)
  - [👨🏻‍💻 How This Tool Tracks Hedge Funds](#-how-this-tool-tracks-hedge-funds)
    - [How Filed Figures Are Made Comparable](#how-filed-figures-are-made-comparable)
  - [🏢 Hedge Funds Selection](#-hedge-funds-selection)
    - [Selection Methodology](#selection-methodology)
    - [List Management](#list-management)
      - [Notable Exclusions](#notable-exclusions)
      - [Adding Custom Funds](#adding-custom-funds)
        - [**Columns for Custom Funds:**](#columns-for-custom-funds)
  - [🧠 AI Models Selection](#-ai-models-selection)
    - [Adding Custom AI Models](#adding-custom-ai-models)
  - [⚠️ Limitations \& Considerations](#️-limitations--considerations)
    - [A Truly Up-to-Date View](#a-truly-up-to-date-view)
  - [🐳 Docker Deployment](#-docker-deployment)
    - [What Docker Provides](#what-docker-provides)
    - [Planned: Public Cloud Deployment](#planned-public-cloud-deployment)
  - [🌐 GitHub Pages Deployment](#-github-pages-deployment)
    - [What's Available in GitHub Pages Mode](#whats-available-in-github-pages-mode)
    - [How to Deploy](#how-to-deploy)
    - [Local Development](#local-development)
  - [⚙️ Automation with GitHub Actions](#️-automation-with-github-actions)
    - [How It Works](#how-it-works)
    - [How to Enable It](#how-to-enable-it)
  - [🗃️ Technical Stack](#️-technical-stack)
  - [🤝🏼 Contributing \& Support](#-contributing--support)
    - [💬 Loved it? Help it grow](#-loved-it-help-it-grow)
    - [✍🏻 Feedback](#-feedback)
  - [📚 References](#-references)
  - [🙏🏼 Acknowledgments](#-acknowledgments)
  - [📄 License](#-license)
  - [⭐ Star History](#-star-history)

## 🚀 Quick Start

```bash
# Clone the repository
git clone https://github.com/dokson/hedge-fund-tracker.git
cd hedge-fund-tracker

# Install Python dependencies
pipenv install

# Install and build the React frontend
pipenv run build-frontend

# Run the application (opens web UI in your browser)
pipenv run app
```

### 🐳 Or use Docker (no local build required)

```bash
python scripts/generate_secrets.py --write   # creates .env with freshly generated secrets
docker compose up --build
```

`docker compose` starts the app **and** a Postgres container. The required secrets
(`POSTGRES_PASSWORD`, `MASTER_KEY`, `RESET_PASSWORD_TOKEN_SECRET`, `VERIFICATION_TOKEN_SECRET`) have
no defaults: if any of them is missing, `docker compose up` aborts instead of starting. Optional API
keys can be copied into the same `.env` from [`.env.example`](.env.example).

The app will be available at `http://localhost:8000`.

## ✨ Key Features

| Feature | Description |
| :--- | :--- |
| **🌐 Web UI** | Research-first React interface with an editorial landing page, compact filing register, familiar tables and charts, light/dark themes, and SSE streaming for long-running AI tasks. |
| **📊 Visual Analytics** | Interactive charts (Recharts) to track institutional holdings, sectoral trends, and quarterly portfolio evolutions. |
| **🆚 Comparative Analysis** | Combines quarterly (13F) and non-quarterly (13D/G, Form 4) filings for an up-to-date view. |
| **🏆 Fund Ranking & Backtests** | Every tracked fund ranked by estimated return, risk and portfolio, and seven stock screens backtested against the S&P 500 and the Nasdaq-100. Both describe the past; neither is a forecast. |
| **📋 Fund & Stock Pages** | Per-fund portfolio pages (holdings, weights, quarter-over-quarter deltas, composition by stock and by sector) and per-ticker analysis pages (which tracked funds own it and how their conviction is shifting). |
| **🔍 Smart Ticker Resolution** | Multi-fallback system (yfinance → OpenFIGI → TradingView) resolves CUSIPs into actionable stock symbols, with company-rename handling via TradingView's name-search fallback. Form 4 reverse lookups (ticker → CUSIP) go through Financial Modeling Prep. |
| **🤖 AI Financial Analyst** | An LLM ranks stocks by "Promise Score" from the institutional filing data (how many tracked funds hold a stock, how large the positions are, how they changed) and writes a due-diligence report on a single ticker. |
| **⚙️ Automated Data Pipeline** | Scheduled GitHub Actions to fetch, process, and commit the latest SEC filings directly to your repository. |
| **🌐 GitHub Pages Demo** | Static deployment with bundled data — all analysis features work without a backend. |
| **⭐ Personalized Watchlist** | Star your favorite funds or stocks for quick access and personalized tracking across the platform. |
| **🏷️ Sector & Industry** | Every stock is auto-tagged with Yahoo Finance industry; sector is derived via `sector_hierarchy.csv`. ETFs share a single "ETF" bucket. New tickers run through a `same issuer already on file → yfinance → LLM (Gemini, then Groq)` chain. |
| **🔎 Global Search** | Top-bar search across tickers, companies, fund names and managers, with grouped results, keyboard navigation (`⌘K`) and company logos inline. |
| **🖼️ Company Logos** | Logos served via Cloudinary's edge CDN, sourced lazily from Financial Modeling Prep, shown in a dedicated 32px slot on a white or dark plate chosen from the artwork so light marks stay visible. |

The navigation's **13F baseline** labels the newest usable quarterly snapshot, not the freshness of every price or disclosure. **Latest Filings** filters and orders the latest saved position disclosures by publication date, shows their separate position dates, and labels each **reference price** as a historical market-price estimate rather than a fund's cost basis. **Smart Score** is a relative institutional screen, not a return forecast; its Momentum component measures net fund buying, not price momentum. Strategy and fund-return pages show sample and coverage limits before their results; fund returns estimate reported 13F holdings, not certified manager performance. Research context is kept for the session: filters, sorting and list position survive opening a stock or fund and coming back, while explicit URL parameters still win.

## 📦 Installation

### Prerequisites

- [Python 3.14](https://www.python.org/downloads/release/python-3140/)+
- [Node.js](https://nodejs.org/) 26+ (for the React frontend)
- [pipenv](https://pipenv.pypa.io/) (install with `pip install pipenv`)

1. **📥 Clone and navigate:**

   ```bash
   git clone https://github.com/dokson/hedge-fund-tracker.git
   cd hedge-fund-tracker
   ```

2. **📲 Install dependencies:** Navigate to the project root and run the following command. This will create a virtual environment and install all required packages.

   ```bash
   pipenv install
   ```

   > **💡 Tip:** If `pipenv` is not found, you might need to use `python -m pipenv install`. This can happen if the user scripts directory is not in your system's PATH.

3. **🔨 Build the frontend:** Build the React interface (required once before first run):

   ```bash
   pipenv run build-frontend
   ```

4. **▶️ Run the application:** Execute within the project's virtual environment:

   ```bash
   pipenv run app
   ```

   This starts a FastAPI server (default `http://localhost:8000`, auto-increments if port is busy) and opens the **web UI** in your browser automatically.

   > **⚠️ Note on CLI mode (Legacy):** The terminal CLI is a **deprecated version** of the tool, built before the development of the Web UI. While still functional, it reads its API keys from a `.env` file, which the Web UI writes for you the first time you save a key on the **AI Settings** page (or you can create it yourself from `.env.example`). So, if you still wish to use the "old school" CLI, just run:
   >
   > ```bash
   > pipenv run app-cli
   > ```

### Data Management

The data update operations (downloading and processing filings) are inside a dedicated script. This keeps the main application focused on analysis, while the updater handles populating and refreshing the database.

To run the data update operations, start the updater from the project root:

```bash
pipenv run update
```

### Database Updater

The command opens a separate menu for data management:

```txt
┌───────────────────────────────────────────────────────────────────────────────┐
│                     Hedge Fund Tracker - Database Updater                     │
├───────────────────────────────────────────────────────────────────────────────┤
│  0. Exit                                                                      │
│  1. Generate latest 13F reports for all known hedge funds                     │
│  2. Fetch latest non-quarterly filings for all known hedge funds              │
│  3. Generate 13F report for a known hedge fund                                │
│  4. Manually enter a hedge fund CIK to generate a 13F report                  │
│  5. Update a stock ticker across the entire database                          │
│  6. Update a stock ticker for a single CUSIP                                  │
│  7. Auto-detect and apply ticker changes (NASDAQ)                             │
│  8. Delete a hedge fund from the database                                     │
│  9. Restore an excluded hedge fund to the database                            │
│ 10. Show funds with missing quarters                                          │
│ 11. Rebuild strategy performance (all strategies and benchmarks)              │
└───────────────────────────────────────────────────────────────────────────────┘
```

Option `7` reads NASDAQ's recent symbol changes, then offers a full check of every CUSIP against OpenFIGI to find older renames. With an `OPENFIGI_API_KEY` the full check takes about a minute; without one, about an hour.

The updater also takes care of two chores:

- **Sorting**: Upon exit (option `0`), the script automatically sorts the `database/stocks.csv` file by ticker to maintain performance and prevent Git diff noise.
- **Auto-Documentation**: This README's excluded funds section is synchronized whenever the database is refreshed manually.

### Maintenance Commands

Files derived from the filings can be rebuilt one at a time:

| Command | What it rebuilds |
| :--- | :--- |
| `pipenv run gen-splits` | Stock splits of the newest quarter (`splits.csv`). Run it before `regenerate`. |
| `pipenv run regenerate [fund ...]` | Quarterly comparisons, downloaded again from EDGAR, for all funds or only the named ones. |
| `pipenv run check-filings` | The register of filed rows whose CUSIP, value or share count looks wrong (`filing_anomalies.csv`). |
| `pipenv run gen-fund-performance` | Estimated quarterly return of each fund (`fund_performance.csv`). |
| `pipenv run gen-strategy` | Backtest of the seven stock screens (`performance.csv`). |

### API Configuration

The tool can utilize API keys for enhanced functionality, but all are optional:

| Service | Purpose | Get Free API Key |
| :--- | :--- | :--- |
| **[![OpenFIGI](https://github.com/user-attachments/assets/4103d2d0-9317-4c99-a69f-51126e189c96)](https://www.openfigi.com/) [OpenFIGI](https://www.openfigi.com/)** | [CUSIP](https://en.wikipedia.org/wiki/CUSIP) → [stock ticker](https://en.wikipedia.org/wiki/Ticker_symbol) (Bloomberg's free identifier mapping). Works **without a key** at 25 req/min; a key raises the limit to 250 req/min. | [OpenFIGI Keys](https://www.openfigi.com/api/overview) |
| **[![FMP](https://github.com/user-attachments/assets/603b12b2-c5cf-4669-8e9e-89f4e1d47d2a)](https://site.financialmodelingprep.com/) [Financial Modeling Prep](https://site.financialmodelingprep.com/)** | Reverse ticker → CUSIP lookup for Form 4 filings (free tier 250 req/day). **Key required** — without it the reverse lookup is skipped and unresolved tickers open a GitHub issue. | [FMP Keys](https://site.financialmodelingprep.com/developer/docs) |
| **[![OpenRouter](https://github.com/user-attachments/assets/0aae7c70-d6ab-4166-8052-d4b9e06b9bb3)](https://openrouter.ai/) [OpenRouter](https://openrouter.ai/)** | Access to almost any LLMs | [OpenRouter Keys](https://openrouter.ai/settings/keys) |
| **[![Google AI Studio](https://github.com/user-attachments/assets/3b351d8e-d7f6-4337-9c2f-d2af77f30711)](https://aistudio.google.com/) [Google AI Studio](https://aistudio.google.com/)** | Access to [Google Gemini](https://gemini.google.com/) models | [AI Studio Keys](https://aistudio.google.com/app/apikey) |
| **[![Groq AI](https://github.com/user-attachments/assets/c56394b5-79f8-4c25-a24a-2e2a8bde829c)](https://console.groq.com/) [Groq AI](https://console.groq.com/)** | Access to various LLMs (e.g., OpenAI [gpt-oss](https://github.com/openai/gpt-oss), Meta [Llama](https://www.llama.com/), etc...) | [Groq Keys](https://console.groq.com/keys) |
| **[NVIDIA](https://build.nvidia.com/)** | Open-weight models hosted by NVIDIA (e.g., [Nemotron 3 Ultra](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b)), free up to about 40 req/min. NVIDIA allows the free tier for prototyping, not production, and records prompts to improve its products. | [NVIDIA Keys](https://build.nvidia.com/settings/api-keys) |
| **[![Z.AI](https://github.com/user-attachments/assets/c7ea5d72-7cf1-4424-9f26-41642f6f5dfe)](https://z.ai/) [Z.AI](https://z.ai/)** | GLM models. `GLM-4.7-Flash` and `GLM-4.5-Flash` are free. | [Z.AI Keys](https://z.ai/manage-apikey/apikey-list) |

> **💡 Note — Ticker resolution:**
>
> **Forward path (CUSIP → ticker)** runs the chain in this order, **no API key required** for any step:
>
> 1. **[yfinance](https://github.com/ranaroussi/yfinance)** — free, no key, covers the majority of US-listed equities.
> 2. **[OpenFIGI](https://www.openfigi.com/)** — Bloomberg's free identifier-mapping endpoint. Works without `OPENFIGI_API_KEY` at 25 req/min; with a key the limit is raised to 250 req/min.
> 3. **[TradingView](https://www.tradingview.com/)** — public symbol-search endpoint, queried by ISIN (US-listings only). When ISIN returns only non-US listings (typical for recently-renamed issuers), it retries by company name using the description TradingView itself reports — which carries the **current** name even if the SEC filing still lists the old one (e.g. _Ekso Bionics → ChronoScale_).
>
> **Reverse path (ticker → CUSIP)** for Form 4 filings goes through [Financial Modeling Prep](https://site.financialmodelingprep.com/). The free `FMP_API_KEY` is **required** (250 req/day); without it, unresolved tickers open a GitHub issue and the CUSIP stays null until the next 13F cycle exposes it.
>
> **💡 Note:** You don't need to use all the APIs. For the generative AI models ([OpenRouter](https://openrouter.ai/), [Google AI Studio](https://aistudio.google.com/), [Groq AI](https://console.groq.com/), [NVIDIA](https://build.nvidia.com/), and [Z.AI](https://z.ai/)), you only need the API keys for the services you plan to use.
> The default provider is [Google AI Studio](https://aistudio.google.com/), so a single free [AI Studio key](https://aistudio.google.com/app/apikey) is enough to get started. Experimenting with different models is encouraged, as the quality of AI-generated analysis, both for identifying promising stocks and for conducting due diligence, can vary, and so can the ranking itself. **Every model in the bundled `database/models.csv` runs within its provider's free tier.**
>
> **Using other providers' models:** OpenRouter can call a provider with _your_ key (BYOK, configured in your [OpenRouter integrations](https://openrouter.ai/integrations)); add the model to `database/models.csv` with `Client` set to `OpenRouter` and no code change is needed. OpenRouter bills 5% of the model's list price on top, from your OpenRouter credits.

## 📁 Project Structure

```plaintext
hedge-fund-tracker/
├── 📁 .github/
│   ├── 📁 ISSUE_TEMPLATE/           # Bug report + feature request forms
│   ├── 📁 scripts/
│   │   └── 🐍 fetcher.py           # Script for data fetching (scheduled by workflows/filings-fetch.yml)
│   └── 📁 workflows/                # GitHub Actions for automation
│       ├── ⚙️ dependabot-automerge.yml # GitHub Actions: Dependabot PR auto-merge
│       ├── ⚙️ deploy-pages.yml     # GitHub Actions: Deploy to GitHub Pages
│       ├── ⚙️ docker.yml           # GitHub Actions: Docker image build + smoke test
│       ├── ⚙️ filings-fetch.yml    # GitHub Actions: Filings fetching job
│       ├── ⚙️ lint.yml             # GitHub Actions: Lint + type-check
│       ├── ⚙️ popularity-refresh.yml # GitHub Actions: Excluded-funds popularity ranking
│       ├── ⚙️ refresh-badges.yml   # GitHub Actions: README badge refresh
│       └── ⚙️ run-tests.yml        # GitHub Actions: Python + frontend tests
├── 📁 app/                          # Main application logic
│   ├── 📁 ai/                       # LLM clients (OpenRouter, Google, Groq, NVIDIA, Z.AI) + analyst agent
│   ├── 📁 analysis/                 # Portfolio, stock and performance analysis
│   ├── 📁 api/                      # FastAPI routers (data, ai, sse, settings, admin, …)
│   ├── 📁 auth/                     # Accounts, sessions and BYOK API-key storage
│   ├── 📁 backtest/                 # Strategy Performance backtest engine
│   ├── 📁 db/                       # SQLAlchemy models and session wiring
│   ├── 📁 frontend/                 # React + Vite web UI
│   │   ├── 📁 public/               # Static assets (404.html, logo + favicons)
│   │   ├── 📁 scripts/              # copy-database.mjs (bundles CSVs for GH Pages)
│   │   ├── 📁 src/
│   │   │   ├── 📁 components/       # Shared UI components (AppSidebar, GlobalSearch, ModelSelector, TerminalOutput, …)
│   │   │   ├── 📁 lib/              # config.ts (IS_GH_PAGES_MODE), dataService.ts (CSV I/O), aiClient.ts (SSE), routes.ts, menuDoors.ts
│   │   │   └── 📁 pages/            # Landing, Dashboard, QuarterlyTrends, StrategyPerformance, FundRanking, FundPortfolio, StockBrowser, StockAnalysis, Learn, About, AIRanking, AIDueDiligence, FundsConfig, AISettings, DatabasePage
│   │   ├── 📦 package.json
│   │   └── ⚙️ vite.config.ts
│   ├── 📁 scraper/                  # SEC EDGAR fetching and filing parsers
│   ├── 📁 security/                 # Envelope encryption for stored secrets
│   ├── 📁 stocks/                   # Ticker resolution + price fetching
│   ├── 📁 utils/                    # Logging, console, GitHub issue alerts
│   ├── 🐍 server.py                 # FastAPI server (serves frontend + all API endpoints)
│   └── ▶️ main.py                  # Entry point: web server (default) or CLI (--cli)
├── 📁 database/                     # Data storage
│   ├── 📁 2025Q1/                  # Quarterly reports
│   │   ├── 📊 fund_1.csv           # Individual fund quarterly report
│   │   ├── 📊 fund_2.csv
│   │   └── 📊 fund_n.csv
│   ├── 📁 YYYYQN/
│   ├── 📝 delisted_prices.csv      # Last trades of acquired stocks that price providers dropped
│   ├── 📝 excluded_hedge_funds.csv # Funds deliberately not tracked (see Notable Exclusions)
│   ├── 📊 filing_anomalies.csv     # Corrections applied on top of wrongly filed rows
│   ├── 📊 fund_performance.csv     # Estimated quarterly return of each fund vs the benchmarks
│   ├── 📝 hedge_funds.csv          # Curated hedge funds list -> EDIT THIS to add or remove funds to track
│   ├── 📝 models.csv               # LLMs list to use for AI Financial Analyst -> EDIT THIS to add or remove AI models
│   ├── 📊 non_quarterly.csv        # Stores latest 13D/G and Form 4 filings
│   ├── 📊 performance.csv          # Backtested strategy equity curves
│   ├── 📊 sector_hierarchy.csv     # Yahoo Finance sector → industry taxonomy
│   ├── 📊 splits.csv               # Stock splits, to compare quarters on the same share basis
│   ├── 📊 stocks.csv               # Master data for stocks (CUSIP-Ticker-Company-Industry)
│   └── ▶️ updater.py               # Main entry point for updating the database
├── 📁 scripts/                      # Maintenance scripts (generate_secrets.py, regenerate_reports.py, …)
├── 📁 tests/                        # Python test suite
├── 📝 .env.example                 # Template for your API keys and secrets
├── ⛔ .gitignore                   # Git ignore rules
├── ⚙️ alembic.ini                  # Database migration configuration
├── 🐳 compose.yaml                 # App + Postgres services
├── 🐳 Dockerfile                   # Multi-stage image (Node build → Python runtime)
├── ▶️ entrypoint.sh                # Container start-up: seed data, write .env, run migrations
├── 📝 AGENTS.md                    # Architecture, conventions and known pitfalls
├── 🧾 LICENSE                      # Proprietary, All Rights Reserved (code)
├── 🧾 LICENSE-DOCS                 # CC BY 4.0 (Markdown documentation)
├── 🧾 LICENSE-DATA                 # CC BY-NC 4.0 (database/ data files)
├── 🛠️ Pipfile                      # Project dependencies
├── 🔏 Pipfile.lock                 # Locked dependency versions
└── 📖 README.md                    # Project documentation (this file)
```

> **📝 Hedge Funds Configuration File:** `database/hedge_funds.csv` contains the list of hedge funds to monitor (CIK, name, manager) and can also be edited at runtime.
>
> **📝 LLMs Configuration File:** `database/models.csv` contains the list of available LLMs for AI analysis and can also be edited at runtime.

## 👨🏻‍💻 How This Tool Tracks Hedge Funds

This tracker leverages the following types of SEC filings to provide a comprehensive view of institutional activity.

- **📅 Quarterly 13F Filings**
  - Required for funds managing $100M+
  - Filed **_within 45 days_** of quarter-end
  - Shows **_portfolio snapshot_** on last day of quarter

- **📝 Non-Quarterly 13D/G Filings**
  - Required when beneficially owning **_more than 5%_** of a class of registered voting shares
  - Schedule 13D is filed **_within 5 business days_** of the acquisition (amendments within 2 business days)
  - Schedule 13G varies: a passive investor files **_within 5 business days_**, but a Qualified Institutional Investor files **_45 days after quarter end_** — the same lag as a 13F
  - Provides a **_timely view_** of significant investments, 13D most reliably so

- **✍🏻 Non-Quarterly SEC Form 4 Insider Filings**
  - Filed by insiders (executives, directors) or large shareholders (>10%) when they trade company stocks
  - Must be filed **_within 2 business days_** of the transaction
  - Offers **_near real-time insight_** into the actions of key individuals and institutions

### How Filed Figures Are Made Comparable

The saved filings stay as the funds filed them, with few exceptions; corrections are applied when they are compared or shown:

- **Stock splits**: both quarters are put on the same share basis, so a 10:1 split does not read as a +900% purchase.
- **Filing errors**: a wrong CUSIP, value or share count is flagged against the median price the other funds report for the same security, then restated.
- **Depositary receipts**: a 13D/G on a foreign company usually counts ordinary shares, while a 13F counts the US-listed receipts. The count is converted with the ratio the filing states (e.g. one ADS = four ordinary shares), or with an estimated one when a foreign filing states none.
- **Late filings**: a 13D/G or Form 4 dated on or before a fund's latest 13F quarter end never replaces that newer 13F.

## 🏢 Hedge Funds Selection

This tool tracks a curated list of **what I found to be the top-performing institutional investors that file with the U.S. SEC**, _identified_ based on their performance over the last 3-5 years. This **curation** is the result of my own **methodology** designed to identify the **top percentile of global investment funds**. My _selection methodology_ is detailed below.

### Selection Methodology

[Modern portfolio theory (MPT)](https://en.wikipedia.org/wiki/Modern_portfolio_theory) offers many methods for quantifying the [risk-return trade-off](https://en.wikipedia.org/wiki/Risk%E2%80%93return_spectrum), but they are often ill-suited for analyzing the limited data available in public filings. Consequently, the `hedge_funds.csv` was therefore generated using my own custom _selection algorithm_ designed to identify top-performing funds while managing for [volatility](<https://en.wikipedia.org/wiki/Volatility_(finance)>).

> **Note**: The selection algorithm is external to this project and was used only to produce the curated `hedge_funds.csv` list.

My approach prioritizes high [cumulative returns](https://en.wikipedia.org/wiki/Rate_of_return) but also analyzes the path taken to achieve them: it penalizes [volatility](<https://en.wikipedia.org/wiki/Volatility_(finance)>), similar to the [Sharpe Ratio](https://en.wikipedia.org/wiki/Sharpe_ratio), but this penalty is dynamically adjusted based on performance consistency; likewise, [drawdowns](<https://en.wikipedia.org/wiki/Drawdown_(economics)>) are penalized, echoing the principle of the [Sterling Ratio](https://en.wikipedia.org/wiki/Sterling_ratio), but the penalty is intentionally dampened to avoid overly punishing funds that recover effectively from temporary downturns.

### List Management

The list of hedge funds is actively managed to maintain its quality; funds that underperform may be replaced, while new top performers are periodically added.

However, despite their strong performance, several funds with portfolios predominantly focused on **Healthcare** and **Biotech**, such as **[Nextech Invest](https://www.nextechinvest.com/)**, **[Enavate Sciences](https://enavatesciences.com/)**, **[Caligan Partners](https://www.caliganpartners.com/)**, and **[Boxer Capital Management](https://www.boxercap.com/)**, have been intentionally excluded. These funds invest in highly specialized sectors where I lack the necessary expertise. Consequently, I consider them too risky for my personal investment profile, given the complexity and volatility inherent in biotech and healthcare ventures.

#### Notable Exclusions

The quality of the output analysis is directly tied to the quality of the input data. To enhance the accuracy of the insights and opportunities identified, many popular high-profile funds have been intentionally excluded by design (the list below is automatically managed and capped to 60 funds, but you can see the full list in `excluded_hedge_funds.csv`):

<!-- EXCLUDED_FUNDS_LIST_START -->
- _Warren Buffett_'s [Berkshire Hathaway](https://www.berkshirehathaway.com/)
- _Peter Thiel_'s [Thiel Macro](https://www.linkedin.com/company/thiel-macro)
- _George Soros_'s [Soros Fund Management](https://sorosfundmgmt.com/)
- _Larry Fink_'s [BlackRock](https://www.blackrock.com/)
- _Bill Ackman_'s [Pershing Square](https://pershingsquareholdings.com/)
- _Michael Burry_'s [Scion Asset Management](https://www.scionasset.com/)
- _Ray Dalio_'s [Bridgewater Associates](https://www.bridgewater.com/)
- _Carl Icahn_'s [Icahn Enterprises](https://www.ielp.com/)
- _Steven Cohen_'s [Point72](https://point72.com/)
- _Paul Marshall & Ian Wace_'s [Marshall Wace](https://www.mwam.com/)
- _Abigail Johnson_'s [FMR](https://www.fidelity.com/)
- _Cathie Wood_'s [ARK Invest](https://www.ark-invest.com/)
- _Ben Horowitz_'s [a16z](https://a16z.com/)
- _Bill Gates_'s [Gates Foundation Trust](https://www.gatesfoundation.org/about/financials/foundation-trust)
- _Jan Koum_'s [Newlands](https://www.thenewlands.com/)
- _Brad Gerstner_'s [Altimeter Capital Management](https://www.altimeter.com/)
- _Paul Tudor Jones_'s [Tudor Investment Corporation](https://www.tudorfunds.com/)
- _Robert Pitts_'s [Steadfast Capital Management](https://www.steadfast.com/)
- _Jeremy Grantham_'s [GMO](https://www.gmo.com/)
- _Robert Granieri_'s [Jane Street](https://www.janestreet.com/)
- _Chris Hohn_'s [The Children's Investment](https://ciff.org/)
- _Tim Campbell_'s [Baillie Gifford](https://www.bailliegifford.com/)
- _David Lane_'s [Geode Capital Management](https://www.geodecapital.com/)
- _John Overdeck_'s [Two Sigma](https://www.twosigma.com/)
- _Israel Englander_'s [Millennium Management](https://www.mlp.com/)
- _Yosef & Eli Levy_'s [YD More](https://www.moreinvest.co.il/)
- _Mohnish Pabrai_'s [Dalal Street](https://www.dalalstreetinvestments.com/)
- _Ashish Sharma_'s [DGS Capital Management](https://www.dgs.capital/)
- _Li Lu_'s [Himalaya Capital Management](https://www.himcap.com/)
- _David Shaw_'s [DE Shaw](https://www.deshaw.com/)
- _Cliff Asness_'s [AQR Capital Management](https://www.aqr.com/)
- _Daniel Loeb_'s [Third Point](https://www.thirdpoint.com/)
- _Pierre-Yves Morlat_'s [Qube Research & Technologies](https://www.qube-rt.com/)
- _Dmitry Balyasny_'s [Balyasny Asset Management](https://www.bamfunds.com/)
- _William Huffman_'s [Nuveen](https://www.nuveen.com/)
- _Seth Klarman_'s [Baupost Group](https://www.baupost.com/)
- _Paul Singer_'s [Elliott Investment](https://www.elliottmgmt.com/)
- _Ken Fisher_'s [Fisher Asset Management](https://www.fisherinvestments.com/)
- _David Booth_'s [Dimensional Fund Advisors](https://www.dimensional.com/)
- _Joel Greenblatt_'s [Gotham Funds](https://www.gothamfunds.com/)
- _Chase Coleman_'s [Tiger Global](https://www.tigerglobal.com/)
- _Richard Walker_'s [Crake Asset Management](https://crakeam.com/)
- _Boaz Weinstein_'s [Saba Capital](https://www.sabacapital.com/)
- _Steve Mandel_'s [Lone Pine Capital](https://www.lonepinecapital.com/)
- _Robert Citrone_'s [Discovery Capital Management](https://discoverycapitalmanagement.com/)
- _Sander Gerber_'s [Hudson Bay Capital Management](https://www.hudsonbaycapital.com/)
- _Lee Ainslie_'s [Maverick Capital](https://www.maverickcap.com/)
- _Paul Thwaite_'s [NatWest Group](https://www.natwestgroup.com/)
- _Mark Moore_'s [ThornTree Capital](https://www.thorntreecap.com/)
- _Edward Mule_'s [Silver Point Capital](https://www.silverpointcapital.com/)
- _Tianqiao Chen_'s [Shanda](https://www.shanda.com/)
- _Robert Atchison & Phillip Gross_'s [Adage Capital Partners](https://www.adagecapital.com/)
- _Matt Hulsizer_'s [PEAK6](https://www.peak6.com/)
- _Bill Nygren_'s [Harris Associates](https://harrisassoc.com/)
- _Jeffrey Ubben_'s [ValueAct Capital](https://valueact.com/)
- _David Goel_'s [Matrix Capital Management](https://www.linkedin.com/company/matrix-capital-management-llc)
- _Joseph Edelman_'s [Perceptive Advisors](https://www.perceptivelife.com/)
- _Lewis Sanders_'s [Sanders Capital](https://www.sanderscapital.com/)
- _John Brennan_'s [Sirios Capital Management](https://www.sirioslp.com/)
- _Hyeon Joo Park_'s [Mirae Asset Global Investments](https://investments.miraeasset.eu/)
- and many more... (see [`database/excluded_hedge_funds.csv`](/database/excluded_hedge_funds.csv) for the full list)
<!-- EXCLUDED_FUNDS_LIST_END -->

> **💡 Note**: For convenience, key information for these funds, including their CIKs, is maintained in the `database/excluded_hedge_funds.csv` file.

#### Adding Custom Funds

Want to track additional funds? Simply edit `database/hedge_funds.csv` and add your preferred institutional investors. For example, to add [Berkshire Hathaway](https://www.berkshirehathaway.com/), [Pershing Square](https://pershingsquareholdings.com/) and [ARK-Invest](https://www.ark-invest.com/), you would add the following lines:

```csv
"CIK","Fund","Manager","Denomination","CIKs","URL"
"0001067983","Berkshire Hathaway","Warren Buffett","Berkshire Hathaway Inc","","https://www.berkshirehathaway.com/"
"0001336528","Pershing Square","Bill Ackman","Pershing Square Capital Management, L.P.","","https://pershingsquareholdings.com/"
"0001697748","ARK Invest","Cathie Wood","ARK Investment Management LLC","","https://www.ark-invest.com/"
```

> **💡 Note**: `hedge_funds.csv` currently includes **not only _traditional hedge funds_** but also **other institutional investors** _(private equity funds, large banks, VCs, pension funds, etc., that file 13F to the [SEC](http://sec.gov/))_ selected from what I consider the **top 5%** of performers.
>
> If you wish to track any of the **Notable Exclusions** hedge funds, you can copy the relevant rows from `excluded_hedge_funds.csv` into `hedge_funds.csv`.

##### **Columns for Custom Funds:**

- **`Denomination`**: This is the exact legal name used by the fund in its filings. It is **essential** for accurately processing non-quarterly filings (13D/G, Form 4) as the scraper uses it to identify the fund's specific transactions within complex filing documents.
- **`CIKs`** _(optional)_: A comma-separated list of additional CIKs. This field is used to track filings from related entities or subsidiaries. Some investment firms have complex structures where different legal entities file separately (e.g., a management company and a holding company).

  _Example:_ [Jeffrey Ubben](https://en.wikipedia.org/wiki/Jeffrey_W._Ubben)'s [ValueAct Holdings _(CIK = `0001418814`)_](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001418814) also has filings under [ValueAct Capital Management _(CIK = `0001418812`)_](https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001418812). By adding `0001418812` to the `CIKs` column, the tool aggregates **non-quarterly filings** from both entities for a complete view.

  ```csv
  "CIK","Fund","Manager","Denomination","CIKs","URL"
  "0001418814","ValueAct","Jeffrey Ubben","ValueAct Holdings, L.P.","0001418812","https://valueact.com/"
  ```

- **`URL`** _(optional)_: Official fund website.

## 🧠 AI Models Selection

The **AI Financial Analyst** ranks stocks by **"Promise Score"**, a 0-100 score built from the institutional filing data on this site: how many tracked funds hold a stock, how large those positions are, and how they changed. It runs in two steps: the language model proposes how much weight each of those inputs gets for the selected quarter, then the code computes every stock's score with those weights. For the top stocks the model also adds a risk score. It is a ranking of filing activity, not a forecast of returns.

The models in `database/models.csv` were chosen among the free ones by running this app's own prompts on each candidate: only models that returned valid answers to all of them were kept, preferring the fastest of each provider. Free models come and go, and their speed depends on the load: if one stops answering, pick another in the app or edit the file.

### Adding Custom AI Models

You can easily add or change the AI models used for analysis by editing the `database/models.csv` file. This allows you to experiment with different Large Language Models (LLMs) from supported providers.

To add a new model, open `database/models.csv` and add a new row with the following columns:

- **ID**: The specific model identifier as required by the provider's API.
- **Description**: A brief, user-friendly description that will be displayed in the selection menu.
- **Client**: The provider of the model. Must be one of `Google`, `Groq`, `NVIDIA`, `OpenRouter`, or `ZAI`.

Here are the official model lists for each provider:

- [OpenRouter Free Models](https://openrouter.ai/models?order=newest&output_modalities=text)
- [Google Gemini Models](https://ai.google.dev/gemini-api/docs/models)
- [Groq Models](https://console.groq.com/docs/models)
- [NVIDIA Models](https://build.nvidia.com/models) (pick one marked "Free Endpoint")
- [Z.AI Models](https://docs.z.ai/guides/overview/pricing)

## ⚠️ Limitations & Considerations

It's crucial to understand the inherent limitations of tracking investment strategies solely through SEC filings:

| Limitation | Impact | Mitigation |
| :--- | :--- | :--- |
| **🕒 Filing Delay** | Data can be 45+ days old | Focus on long-term strategies |
| **🧩 Incomplete Picture** | Only US long positions shown | Use as part of broader analysis |
| **📉 No Short Positions** | Missing hedge information | Consider reported positions carefully |
| **🌎 Limited Scope** | No non-US stocks or other assets | Supplement with additional data |

### A Truly Up-to-Date View

Many tracking websites rely solely on quarterly 13F filings, which means their data can be over 45 days old and miss many significant trades. Non-quarterly filings like 13D/G and Form 4 are often ignored because they are more complex to process and merge.

This tracker helps overcome that limitation by **integrating multiple filing types**. When analyzing the most recent quarter, the tool automatically incorporates the latest data from 13D/G and Form 4 filings. As a result, the holdings, deltas, and portfolio percentages reflect not just the static 13F snapshot, but also any significant trades that have occurred since. This provides a more dynamic and complete picture of institutional activity.

## 🐳 Docker Deployment

You can run the full application in Docker — no Python or Node.js installation required.

### What Docker Provides

- **Multi-stage build**: frontend compiled in Node, served by Python — single optimized image
- **Postgres service**: a `postgres:18-alpine` container on a `pgdata` volume, published on loopback only; Alembic migrations run at start-up from `entrypoint.sh`
- **Persistent data**: `database/`, `__llmcache__/`, and `__reports__/` are mounted as volumes
- **Health check**: `/health` endpoint monitored by Docker
- **Non-root user**: runs as `hedgefund` user inside the container
- **API keys**: read from mounted `.env` file or passed as environment variables

### Planned: Public Cloud Deployment

This is a roadmap item, not a supported configuration. The current release is meant for local or private-network use only; see [SECURITY.md](SECURITY.md) for the supported security posture.

The experimental authentication and Postgres stack in this repository is groundwork for a future hosted mode.

The container itself already carries the pieces a hosted deployment would build on: setting `DOCKER_ENV=1` selects the containerized configuration, API keys are passed as environment variables, and `entrypoint.sh` seeds the database and generates `.env` from those environment variables on first start.

Before public deployment can be supported, the next step will need:

- **Postgres reachable over `DATABASE_URL`** instead of the bundled loopback-only container
- **The four secrets produced by `scripts/generate_secrets.py`** (`MASTER_KEY`, `MASTER_KEY_VERSION`, `RESET_PASSWORD_TOKEN_SECRET`, `VERIFICATION_TOKEN_SECRET`) supplied by the platform's secret store
- **HTTPS terminated in front of the application**, since the app serves plain HTTP inside the container

## 🌐 GitHub Pages Deployment

The frontend can be deployed as a **static demo on GitHub Pages** — no Python backend required. AI features and data updates are disabled in this mode, but all core analysis pages work with bundled data.

**Live demo**: <https://dokson.github.io/hedge-fund-tracker/> (a fork is served at `https://{username}.github.io/hedge-fund-tracker/`)

### What's Available in GitHub Pages Mode

| Page | Status |
| :--- | :--- |
| Latest Filings (`/latest`) | Fully functional |
| Quarterly Trends (`/quarterly`) | Fully functional |
| Strategy Performance (`/performance`) | Fully functional |
| Fund Ranking (`/ranking`) | Fully functional |
| Fund Portfolios (`/funds`) | Fully functional |
| Stocks (`/stocks`, `/stock/:ticker`) | Fully functional |
| FAQ (`/learn`) | Fully functional (statically pre-rendered for SEO) |
| Most Promising Stocks (`/ai-ranking`) | Bundled sample only (new analyses need the local backend) |
| Stock Due Diligence (`/ai-diligence`) | Bundled sample only (new analyses need the local backend) |
| Funds Configuration (`/funds-config`) | Hidden (Admin section not rendered) |
| AI Settings (`/ai-settings`) | Hidden (Admin section not rendered) |
| Update Operations (`/database`) | Hidden (Admin section not rendered) |

### How to Deploy

1. **Fork the repository** on GitHub
2. **Enable GitHub Pages**: Go to Settings > Pages > Source: **"GitHub Actions"**
3. **Push to `master`** — the deploy workflow (`.github/workflows/deploy-pages.yml`) runs automatically

The build step (`npm run build:gh-pages`) bundles all CSV data into `dist/database/` so the static site is fully self-contained.

### Local Development

For full functionality (AI analysis, data updates, file editing), run locally:

```bash
pipenv install
pipenv run build-frontend
pipenv run app
```

## ⚙️ Automation with GitHub Actions

This repository includes a [GitHub Actions](https://github.com/features/actions) workflow (`.github/workflows/filings-fetch.yml`) designed to keep your data effortlessly up-to-date by automatically fetching the latest SEC filings.

### How It Works

- **Scheduled Runs**: The workflow runs automatically to check for **new 13F, 13D/G, and Form 4 filings** from the funds you are tracking (`hedge_funds.csv`). It runs from Tuesday to Saturday at 00:00 UTC (01:00 Italian time, 02:00 under summer time), the night after each US business day.
- **Ticker Changes**: Each run also applies the verified symbol changes (NASDAQ's feed, plus stocks that moved to the OTC market) across the database and lists them in the run summary.
- **Safe Branching Strategy**: Instead of committing directly to your main branch, the workflow pushes all new data to a dedicated branch named `automated/filings-fetch`.
- **GitHub Pages Deploy**: A separate workflow (`.github/workflows/deploy-pages.yml`) automatically rebuilds and deploys the static frontend to GitHub Pages whenever frontend or database files change on `master`.
- **User-Controlled Merging**: This approach gives you full control. You can review the changes committed by the bot and then merge them into your main branch whenever you're ready. This prevents unexpected changes and allows you to manage updates at your own pace.
- **Automated Alerts**: If the script encounters a non-quarterly filing where it cannot identify the fund owner based on your `hedge_funds.csv` configuration, it will automatically open a GitHub Issue in your repository, alerting you to a potential data mismatch that needs investigation.

### How to Enable It

1. **Fork the Repository**: Create your own [fork of this project](https://github.com/dokson/hedge-fund-tracker/fork) on GitHub.
2. **Enable Actions**: GitHub Actions are typically enabled by default on forked repositories. You can verify this under the _Actions_ tab of your fork.
3. **Configure Secrets (optional)**: Workflows run with the `GITHUB_TOKEN` that GitHub Actions provides automatically (it is not a personal key you create) and require no extra setup. If you want a higher OpenFIGI rate limit during ticker resolution (250 req/min vs 25), add `OPENFIGI_API_KEY` as a repository secret under `Settings` > `Secrets and variables` > `Actions`; add `FMP_API_KEY` too if you want the CUSIPs of new Form 4 tickers resolved.

## 🗃️ Technical Stack

| 🗂️ Category | 🦾 Technology |
| :--- | :--- |
| **Core** | [Python 3.14](https://www.python.org/downloads/release/python-3140/)+, [pipenv](https://pipenv.pypa.io/), [Docker](https://www.docker.com/) (optional) |
| **Backend** | [FastAPI](https://fastapi.tiangolo.com/), [uvicorn](https://www.uvicorn.org/) |
| **Persistence & Accounts** | [PostgreSQL](https://www.postgresql.org/), [SQLAlchemy](https://www.sqlalchemy.org/), [Alembic](https://alembic.sqlalchemy.org/), [FastAPI Users](https://fastapi-users.github.io/fastapi-users/), [cryptography](https://cryptography.io/) (envelope encryption for stored keys) |
| **Frontend** | [React 19](https://react.dev/), [Vite](https://vitejs.dev/), [TypeScript](https://www.typescriptlang.org/), [Tailwind CSS](https://tailwindcss.com/) |
| **UI Components** | [shadcn/ui](https://ui.shadcn.com/), [Radix UI](https://www.radix-ui.com/), [Lucide](https://lucide.dev/) |
| **Data Viz & State** | [Recharts](https://recharts.github.io/), [TanStack Query v5](https://tanstack.com/query/latest) |
| **Web Scraping** | [curl_cffi](https://github.com/lexiforest/curl_cffi), [Beautiful Soup 4](https://pypi.org/project/beautifulsoup4/), [lxml](https://lxml.de/) |
| **Reliability** | [Tenacity](https://github.com/jd/tenacity), [Python-Dotenv](https://github.com/theskumar/python-dotenv) |
| **Stocks Data** | [yfinance](https://github.com/ranaroussi/yfinance), [OpenFIGI](https://www.openfigi.com/), [TradingView](https://www.tradingview.com/), [Financial Modeling Prep](https://site.financialmodelingprep.com/), [Nasdaq API](https://www.nasdaq.com/), [StockAnalysis](https://stockanalysis.com/) |
| **Gen AI** | [toon-format](https://github.com/toon-format/toon-python), [Google AI SDK](https://googleapis.github.io/python-genai/), [OpenAI SDK](https://github.com/openai/openai-python) |
| **Code Quality (Python)** | [Ruff](https://docs.astral.sh/ruff/) (lint + format), [Pyright](https://github.com/microsoft/pyright) (type-check), [pre-commit](https://pre-commit.com/) |
| **Code Quality (Frontend)** | [oxlint](https://oxc.rs/docs/guide/usage/linter) (React, JSX-a11y, TypeScript rules), [oxfmt](https://oxc.rs/docs/guide/usage/formatter), [TypeScript strict](https://www.typescriptlang.org/) |
| **CI/CD** | [GitHub Actions](https://docs.github.com/actions) (lint, tests, deploy), [Vitest](https://vitest.dev/) (frontend tests), `unittest` (Python tests) |

## 🤝🏼 Contributing & Support

Read **[CONTRIBUTING.md](./CONTRIBUTING.md)** before opening a PR — it covers the test policy, lint policy, branch hygiene, and what makes a good PR. For deep architectural context (modules, footguns, data flow) see **[AGENTS.md](./AGENTS.md)**.

### 💬 Loved it? Help it grow

- **🐛 [Report a bug](https://github.com/dokson/hedge-fund-tracker/issues/new?template=bug_report.yml)** — guided form so reproduction info isn't missed
- **🆕 [Request a feature](https://github.com/dokson/hedge-fund-tracker/issues/new?template=feature_request.yml)** — for open-ended ideas, prefer [Discussions](https://github.com/dokson/hedge-fund-tracker/discussions)
- **🔒 [Report a vulnerability privately](https://github.com/dokson/hedge-fund-tracker/security/advisories/new)** — never open a public issue for security
- **🔀 [Fork & open a PR](https://github.com/dokson/hedge-fund-tracker/fork)** — small, focused PRs land faster
- **🔁 [Share on X](https://x.com/intent/post?text=Have%20a%20look%20at%20https%3A%2F%2Fgithub.com%2Fdokson%2Fhedge-fund-tracker%2F%20by%20%40alecolace) or [LinkedIn](https://www.linkedin.com/sharing/share-offsite/?url=https://github.com/dokson/hedge-fund-tracker/)**

### ✍🏻 Feedback

This tool is in active development, and your input is valuable. For questions or design discussion, open a [Discussion](https://github.com/dokson/hedge-fund-tracker/discussions) — keeping conversations public benefits future contributors.

## 📚 References

- [SEC Developer Resources](https://www.sec.gov/about/developer-resources)
- [SEC: Frequently Asked Questions About Form 13F](https://www.sec.gov/rules-regulations/staff-guidance/division-investment-management-frequently-asked-questions/frequently-asked-questions-about-form-13f)
- [SEC: Guidance on Beneficial Ownership Reporting (Sections 13D/G)](https://www.sec.gov/rules-regulations/staff-guidance/compliance-disclosure-interpretations/exchange-act-sections-13d-13g-regulation-13d-g-beneficial-ownership-reporting)
- [CUSIP (Committee on Uniform Security Identification Procedures)](https://en.wikipedia.org/wiki/CUSIP)
- [Modern Portfolio Theory (MPT)](https://en.wikipedia.org/wiki/Modern_portfolio_theory)

## 🙏🏼 Acknowledgments

This project began as a fork of [sec-web-scraper-13f](https://github.com/CodeWritingCow/sec-web-scraper-13f) by [Gary Pang](https://github.com/CodeWritingCow), a script that pointed the way to scraping 13F filings from the [SEC](http://sec.gov/)'s [EDGAR](https://www.sec.gov/edgar/searchedgar/companysearch.html) database. None of its code remains: the tracker has since been rewritten into a full analysis platform, with multiple filing types, AI-driven insights and automated data management. The original script stays in this repository's git history under its own MIT License.

## 📄 License

This repository is licensed in three parts:

- **Source code**: Copyright © 2025-2026 Alessandro Colace — All Rights Reserved. Personal and educational use is permitted; redistribution and commercial use require written permission.
- **Markdown documentation** (`*.md` files): [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/) — reuse with attribution to Alessandro Colace ([github.com/dokson/hedge-fund-tracker](https://github.com/dokson/hedge-fund-tracker)). Each `.md` file carries an `SPDX-License-Identifier: CC-BY-4.0` header.
- **Data** (the files under `database/`, also served by the site under `/database/`): [Creative Commons Attribution-NonCommercial 4.0 International (CC BY-NC 4.0)](https://creativecommons.org/licenses/by-nc/4.0/) — non-commercial reuse with attribution to Hedge Fund Tracker; commercial use requires written permission. The underlying SEC filings remain public records.

See [LICENSE](LICENSE) for the code terms, [LICENSE-DOCS](LICENSE-DOCS) for the documentation terms and [LICENSE-DATA](LICENSE-DATA) for the data terms.

## ⭐ Star History

[![Star History Chart](https://api.star-history.com/chart?repos=dokson/hedge-fund-tracker&type=date&legend=top-left&sealed_token=dqTXN4B3LWovd2SJfo30GipOWQUoD7w3lGvoLP6zNglSBenlZ2wDIYf_rP64xY9FLp9MTL5WAUv2v78wm4bk1gW6RJwEEGil0t4CmC1GHCN-Qm1Mdlm4Dw)](https://www.star-history.com/?repos=dokson%2Fhedge-fund-tracker&type=date&legend=top-left)
