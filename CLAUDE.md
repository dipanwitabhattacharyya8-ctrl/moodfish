# Moodfish: notes for Claude Code

- The full spec is `BUILD_BRIEF.md`. Read it first. The "Decisions (locked)" table in section 2 is settled; ask the user before changing any of them.
- Work milestone by milestone (section 7 of the brief). After each milestone, stop, summarise what the user should try, and wait for feedback.
- Targets: Windows 11, Python 3.11+, python-chess. Keep Maia in its own sidecar process (section 3 of the brief).
- Ask before downloading anything large, such as game databases, model weights or engine binaries. Say what it is, where it comes from and how big it is.
- Never commit downloaded game data, engines or model weights (see `.gitignore`). Commit only scripts and small generated files.
- Keep the tests passing. Update `BUILD_BRIEF.md` whenever a decision changes.
- `BUILD_BRIEF.md` ends with Addendum A (MOODFISH-RT). Where the addendum conflicts with earlier sections, the addendum wins. Its "Implementation notes and open points" list what to confirm with the user.
- MOODFISH-RT is offline only. It generates labelled games for detector work and can be played locally. Never connect it to online games against people.
