---
title: MAVISE
emoji: 🎧
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

# MAVISE — Multimodal Audio-Visual Speech Enhancement

FastAPI backend + SPA frontend for MAVISE. The app is served at the Space root.

- Accounts are stored in a local SQLite file (the Space has no PostgreSQL); data resets when the Space restarts or rebuilds.
- To use a persistent database instead, add `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` as Space secrets pointing at a hosted PostgreSQL (e.g. Neon/Supabase).
- Inference runs on CPU — enhancement of longer videos can take several minutes.
