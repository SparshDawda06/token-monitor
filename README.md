# Token monitor

Small terminal tools that show what a local AI model is doing and how many tokens are used.

- `live.py` is the main tool. It is a live view of the one local model (`qwen4`).
- Four older scripts check other things. They are described further down.

A token is a small piece of text. The context is all the text the model holds for one chat.

## Live monitor (`live.py`)

    python3 live.py

It needs Linux, Python 3.10 and a terminal window. It uses only the standard library.
Changing the engine needs a separate program, `qwen-engine`, which is not part of this repository.
The places of `qwen-engine`, the chat logs, the `orch` database and the other local files are set as fixed
paths in `live.py`. Change them to suit your computer.

It uses bold, dim and reverse text only. It has no colours.

### Keys and pointer

| Input | What it does |
|---|---|
| `e` | Opens the engine and context box. |
| `q` | Quits. Ctrl+C also quits. |
| Pointer on a tile, bar, square or chat | Shows details while the pointer stays there. |

Inside the box:

| Input | What it does |
|---|---|
| Up and Down | Choose the engine. |
| Left and Right | Choose the context size. |
| Click | Selects a choice. |
| Pointer on a choice | Shows its measured figures, to compare. |
| Enter | Asks to switch, if the choice is not the one already running. |
| `y` | Switches. Any other key at the question cancels. If a switch is already running, the box says so and does not start another. |
| Esc or `e` | Closes the box. |

### Top line

The line shows the name of the tool, the model, the engine, the context size and the time.

- The model name is fixed text in `live.py`. It is not read from the engine.
- The engine and context size come from `engine.json`, which `qwen-engine` writes.
  If the file is missing, the screen says Basalt with `0k` context.

### Bottom line

- On the left are the keys.
- On the right, `Qwen is working for ...` names the programs that have an open request now.
- `Claude chats: N waiting for you` counts messages that wait for your approval in `orch`. It is read from the `orch`
  database every 5 seconds. The database is opened read only.
- While `qwen-engine` switches, its progress message replaces this line. The last message stays for 90 seconds.

The right side is left out when the window is too narrow.

### Speed

All engine figures come from the engine on port 11500 of this computer. They are read twice a second.

- The large number is tokens a second, averaged over the last 2 seconds.
- The word below the label is `writing`, `reading your text`, `idle` or `engine not answering`.
- `average` and `highest` cover the last 60 seconds, counting only moments with a speed above zero.
- The chart shows the last 60 seconds. The number beside it is the top of the chart.

While the model reads, the numbers and chart show reading speed. With extensa only writing speed is known,
so the number stays at zero while it reads.

### This answer

These figures are for the latest answer of any program that uses the model. They stay on screen after it ends.

| Line | Meaning | Source |
|---|---|---|
| Context | A bar, the tokens held now, the context size and the percent used, all in one unit (for example `0.5k / 512k`). | Engine |
| Reading | Tokens read so far, out of the tokens sent. Shown while reading. | Basalt, llama.cpp |
| Remembered | The share of the sent text the engine already had. | Basalt |
| Sent | Tokens sent. Shown when the two lines above do not apply. | Basalt, llama.cpp |
| First word | Seconds until the first word of the answer. | Basalt |
| Written | Tokens written in this answer. | All engines |
| In the queue | Requests waiting behind the current one. | All engines |
| Graphics | Graphics memory used, temperature and power. | `nvidia-smi`, every 3 seconds |
| Memory | Computer memory used. | `/proc/meminfo`, every 3 seconds |
| Since start | Tokens read and written since the engine started. Only the figures the engine reports are shown, and a reported zero shows as `0 read` or `0 written`. extensa reports only written tokens. | Engine counters |

- `may be repeating itself` appears when an answer passes 6,000 written tokens and more than 96% of guessed
  words are kept.
- Guessed words are words the engine predicts ahead to go faster. Point at `Written` to see the share kept.
- Point at `Since start` to see how much of the read text was remembered.
- For extensa the queue comes from the model router on port 11436. The router holds requests for the engine.
- Without `nvidia-smi`, `Graphics` shows `-`. `Memory` is read on its own and still shows.

### Qwen chats

This lists the newest chat of each folder, for My Qwen and for Pi. My Qwen is a chat program built on Pi.
Chats made with Pi itself are marked `(Pi)`. Folders under `/tmp` are left out.
The most recent chat is first. Only as many rows as fit are shown.

| Part | Meaning |
|---|---|
| Filled dot and `live` | The chat log changed in the last 3 minutes. |
| `full` | The size of this chat as a percent of the context size. `-` means not known yet. |
| `today` | All tokens used today in that folder by that program, not only by this chat. |
| `last` | Time since the chat log last changed. |

#### How the chat size is counted

`pi_context.py` counts the size the same way the chat does.

- It starts with the total of the last answer that finished. Stopped and failed answers do not count.
- It adds one token for every four characters that came after that answer. A picture counts as 4,800 characters.
- After a chat is shortened (compaction), the size is unknown until the next answer.
- If you went back to an earlier point, only the branch you are on counts.

While My Qwen writes an answer, it can also leave a small note with the live size in its `state` folder.
The monitor shows the larger of the two figures. A note from a program that has closed is ignored.
The note is written only when the engine reports the size in its metrics as JSON, which extensa does.
Without a note, the size changes only as messages are added to the log. Pi chats have no live note.

### Last 7 days, tokens a day and this year

These three panels come from the chat logs of Pi and My Qwen. The logs are checked every 3 seconds.
Each answer gives three counts: new text read, remembered text and written text.
Calls that are not recorded in these logs are not counted. Times are local time.

- `Last 7 days by hour` has one row for each day and one square for each hour. Darker squares mean more tokens.
  The top row is today.
- `Tokens a day` shows totals for today, 7, 30 and 60 days, and one bar for each day.
- `This year` shows up to 53 weeks, one square for each day. Weeks start on Monday.

Point at a square or bar to see the totals and the busiest folder.

### Window size

- At 96 columns or more the panels are in two columns. Panels that do not fit in the height are left out.
- From 40 to 95 columns the panels are stacked. The hourly panel needs at least 58 columns.
- Below 40 columns only the speed, the state and the context are shown.
- The engine box needs at least 52 columns and 16 rows.

### Who is using the model (`who.py`)

`who.py` looks once a second for open connections to the model gateway (port 8765) and the router (port 11436).
It names each program from its command line and folder. It never reads what the programs ask.

    python3 who.py

### Changing the engine

The box shows measured figures for each choice. They come from `ENGINES` in `qwen-engine`.
They include the first wait and writing speed in a new chat. For most choices they also include the figures
for a full chat and the wait when coming back from another chat.

The same switch works from a terminal. `qwen-engine` shows the choices.
`qwen-engine set extensa 512k` switches.

- It refuses if a Pi chat used in the last 3 hours is too big for the new context.
- It waits for the current answer, for up to 15 minutes.
- It starts the new engine and checks thinking, pictures and tools.
- It updates the context size in Pi and OpenCode.
- If the engine does not start or fails a check, it goes back to the old one.

### Pointer in macOS Terminal

macOS Terminal does not send pointer moves. When you run the monitor over SSH, an optional helper can send them.
The command for it is read from `~/.config/token-monitor/pointer-helper.json`. That file is private and is not
part of this repository. `mouse-agent.py` is the program that runs on the Mac. It reads the pointer position and
where the text is drawn, never what the text says. Set `TOKEN_MONITOR_NO_AGENT=1` to turn the helper off.

### Use from `orch`

`orch` is a separate menu program. It opens this monitor from its home page, with `orch monitor`, and with
`/monitor` inside My Qwen. When the home page opens it, `orch` sets `ORCH_HOME` to the path of a note file.
The keys line then changes, and these keys close the monitor and ask `orch` to open another part:

| Key | Opens |
|---|---|
| `o` | The `orch` screen |
| `p` | My Qwen |
| `m` | The Mac tools |
| `w` | The work map |
| `q` | Goes back |

The monitor also works without `orch`. The work map uses `pi_context.py` and `who.py`, so their figures agree.

## The four older scripts

| Script | What it shows |
|---|---|
| `monitor.py` | A full-screen view of model speed, a context estimate and 7 days of activity. `r` refreshes and measures speed again. `q` quits. |
| `dashboard.py [--watch]` | Transcription progress, whether the runner and the model gateway are up, and 7 days of activity. |
| `token_monitor.py [--watch]` | Instagram session, OpenRouter key, local model, GitHub login, transcription runner and disk space. |
| `token_monitor_v2.py [--watch or --track]` | OpenRouter usage and limit, local model, a context estimate and the transcription count. |

- `monitor.py` measures speed by making the local model write up to 100 tokens. It does this once at the start
  and when you press `r`.
- `token_monitor.py` contacts Instagram with your session cookie every time it checks.
- `token_monitor_v2.py --track` makes one real OpenRouter call.
- The context breakdowns in these scripts are fixed estimates, not measurements.
- The activity and transcription figures come from a separate video project. Without it they are empty.
- The transcription total (543) is fixed in the code.

### Install

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python monitor.py

### Settings

| Variable | Default |
|---|---|
| `LOCAL_LLM_URL` | The `/v1` address of the model gateway on port 8765 of this computer |
| `LOCAL_LLM_MODEL` | `qwen4` |
| `REELS_PROJECT_DIR` | The folder of the video project, with the default set in `common.py`. Its `.env` holds the keys. |

The list of finished transcriptions is read from a file under `~/.cache`, named in `common.py`.

## Tests

Run these from the repository folder.

| Command | What it checks | What it needs |
|---|---|---|
| `python3 test_context.py` | The chat size count and the live note. | Nothing else. |
| `.venv/bin/python -m unittest test_monitor` | The older scripts. | The packages above. No network or model. |
| `python3 test_live_render.py` | Screen sizes, hover areas, overlapping text, input and steadiness. | `qwen-engine` |
| `python3 test_live_terminal.py` | The real program in a pretend terminal. | `qwen-engine`. A running engine gives real figures. |

- `test_live_terminal.py` prints `True` or `False` for each check. It does not fail by itself, so read its output.
- Do not run `python3 -m unittest` with no file name. It would also run the other three test files,
  including the one that starts the live monitor.

## License

MIT.
