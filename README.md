# SkillSwap

Peer-to-peer skill exchange for students. Add skills you can teach and skills you want to learn,
get matched with students whose lists complement yours, and send swap requests.

## Run

    cd backend
    pip install -r requirements.txt
    uvicorn main:app --reload

Open http://127.0.0.1:8000 (API docs at /docs). The SQLite file is created on first run.

## How matching works
For every other user we compare:
- their "teach" list with my "learn" list
- my "teach" list with their "learn" list

Anyone with an overlap shows up. If both directions overlap it is a mutual swap and is listed first.

## Structure
- backend/main.py   FastAPI routes + SQLite
- frontend/         index.html, style.css, app.js (served by FastAPI)

## Tables
users, skills (kind = teach/learn), requests (pending/accepted/declined)
