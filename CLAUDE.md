# Moodfish: notes for Claude Code

- The full spec is `BUILD_BRIEF.md`. Don't read all of it first: read section 2 and the addenda the task names, and search the brief for anything a change touches. The "Decisions (locked)" table in section 2 is settled; ask the user before changing any of them.
- Work milestone by milestone (section 7 of the brief). After each milestone, run the automated test report (milestone 1.5) and summarise its results in plain English (what passed, what didn't, what you'd fix), then wait for feedback. The user isn't a chess player, so don't ask them to judge chess quality.
- Targets: Windows 11, Python 3.11+, python-chess. Keep Maia in its own sidecar process (section 3 of the brief).
- Ask before downloading anything large, such as game databases, model weights or engine binaries. Say what it is, where it comes from and how big it is.
- Never commit downloaded game data, engines or model weights (see `.gitignore`). Commit only scripts and small generated files.
- Keep the tests passing (quiet run: `.venv\Scripts\python -m pytest -q`). Update `BUILD_BRIEF.md` whenever a decision changes.
- `BUILD_BRIEF.md` ends with Addenda A, C, D, E, F, G, H, I, J, K, L, M, N, O, P, Q, R, S, T, U, V, W, X, Y, Z, AA and AB (MOODFISH-RT). Where an addendum conflicts with earlier sections, the addendum wins, and a later addendum wins over an earlier one. Their notes list what to confirm with the user.
- MOODFISH-RT is for fun (Addendum J). It's played locally, can generate simulated games, and may be played on the user's private site by invited friends who know what they're playing (Addendum N1); its cheat-detector parts are parked. Never use it on other sites or against people who don't know it's an engine.
- `HANDOFF.md` keeps the latest job's report and the three before it; older reports live in `docs/HANDOFF-archive.md` (Addendum U4).

## Compact instructions

When compacting, keep the job prompt, the decisions made, the files changed and the results. Drop raw command output.
