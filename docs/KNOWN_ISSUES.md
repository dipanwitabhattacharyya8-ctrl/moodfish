# Known issues

Found in the 2026-12-11 reviews (docs/reviews/2026-12-11-duet*.md) and left on purpose.

- R5 uci.py `stop_search`: after the 0.4 s deadline the search thread is joined with no timeout, so GUI commands can wait up to about 10 s. Left: a time limit could let two searches use the same engines, and it changes timing, which is how Moodfish plays.
- R6 report/cli.py: the default of 12 report workers (32-thread PC) has not had its memory use measured and may approach 32 GB with blended presets. Left: it needs the Windows PC to measure.
- R38 corpus/pgn.py: `split_header` needs a blank line after the tags, `standard_game` drops any game with a FEN tag, `GAME_START` can split on a comment that starts `[Event "`, and `read_range` rescans the buffer each loop. Left: changing it would change which games the shipped corpus data holds, and the data stays as it is.
- R39 corpus/extract.py: `merge` fills wr/br on duplicate ids, `process_games(limit=)` counts games read rather than kept, a .zst is read whole into memory, and `load_index` unpickles its own local cache. Left: changing it would change the shipped corpus data, and the cache is a local file.
- R50 review/judge.py:237: a position where a draw can be claimed (fifty moves, threefold) is judged 0 cp without a search, even when play went on. Left: the owner chose to keep this rule.
