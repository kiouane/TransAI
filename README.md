# Darija Transcript Engine

Give it a YouTube channel. It returns a searchable, timestamped transcript dataset of every accessible
video, Short and archived livestream. The transcripts are in Moroccan Darija (Arabic script), with French
and English kept as spoken.

It runs fully offline after setup, on CPU. It uses **no paid APIs and no LLM calls**.

The idea came from the beef between Bilal Fraiha and Souhail.

```
channel URL ──yt-dlp──► video list (SQLite) ──yt-dlp + ffmpeg──► 16 kHz mono WAV
   ──Silero VAD──► speech segments (≤25 s, absolute timestamps) ──fihrIA-ASR-1.7B (llama.cpp)──► text
   ──► SQLite + FTS search ──► JSONL / CSV / SRT / TXT / report
```

## Model

The ASR model is [fihriaLab/fihrIA-ASR-1.7B](https://huggingface.co/fihriaLab/fihrIA-ASR-1.7B). It is based on
**Qwen3-ASR, not Whisper**, so Whisper tools do not work with it.

Your VM has no GPU. The model card says BF16 on CPU is impractical, so this project uses the official CPU
path: the [GGUF build](https://huggingface.co/fihriaLab/fihrIA-ASR-1.7B-GGUF) (Q4_K_M + BF16 `mmproj`) running in
llama.cpp's `llama-server`. These rules come from the card:

- **llama.cpp build ≥ b9199.** Older builds load the model but produce wrong words. The app checks the build at
  startup and refuses older ones. `install.sh` pins the tested build, b13628.
- **f16 KV cache, 8192 context per request, temperature 0.**
- **`language` is auto-detected.** The output starts with `language Darija`, which is parsed off and stored.

For maximum quality, set `QUANT=BF16` when running `install.sh`. It uses about 4.7 GB of RAM instead of 2.6 GB.

## Install (Ubuntu/Debian VM)

```bash
git clone <your repo> /opt/darija-transcript-engine && cd /opt/darija-transcript-engine
bash install.sh
```

`install.sh` does the following:

1. Prints the CPU, RAM, GPU and disk.
2. Installs ffmpeg, python3-venv and libgomp1 (asks for sudo).
3. Creates `.venv` and installs the Python requirements.
4. Installs deno, which yt-dlp needs to read YouTube.
5. Downloads the llama.cpp release binary and the models.
6. Writes `.env`.
7. Runs the tests and `--validate`.

## Usage

```bash
source .venv/bin/activate
python main.py --channel "https://www.youtube.com/@CHANNEL" --list   # 1. see what will be processed
python main.py --video "https://youtu.be/VIDEO_ID"                    # 2. try one video
python main.py --channel "https://www.youtube.com/@CHANNEL"          # 3. whole channel
```

| Command | What it does |
|---|---|
| `--channel URL` | Accepts a URL, `@handle` or `UC…` id. Lists Videos, Shorts and Live tabs, then transcribes everything pending |
| `--channel URL --list` | Lists videos without transcribing |
| `--video URL_OR_ID` | Processes one video |
| `--resume` | Continues all pending or interrupted work (all channels) |
| `--retry-failed` | Re-queues failed videos and processes them |
| `--update` | Re-scans every known channel for new uploads, then processes them |
| `--export` | Regenerates all output files |
| `--search "كلمة"` | Full-text search. Prints a YouTube link at the right second |
| `--correct SEGMENT_ID "text"` | Stores a human correction. The raw text is kept |
| `--validate` | Runs the model, timestamp and speed self-check |
| `--limit N` | Processes at most N videos this run |
| `--windows lexicons/football.txt [--tiers strong,insult]` | Cuts context windows around segments that contain a listed word (see Topic windows) |
| `--tally lexicons/football.txt` | Counts the speech time judged on topic in `windows/football_verdicts.csv` |
| `--context-s S` | With `--windows`: keep S seconds before and after each hit instead of one segment each side |
| `--only FILE` | With `--windows` / `--tally`: only the video ids listed in FILE (one per line) |
| `--prepare` | Downloads and runs VAD on every pending video, keeps its audio as FLAC in `data/local_audio` (before a GPU rental) |
| `--snapshot FILE` | Writes a consistent, integrity-checked copy of the database, safe while a run is writing |
| `--serve` | Starts the ASR server and keeps the model loaded; later runs reuse it |

The terminal shows progress, the measured speed (RTF = processing seconds per second of audio) and the ETA.

## Outputs (`data/`)

- `darija.sqlite` is the central database. It holds the tables `channels`, `videos`, `transcript_segments`,
  `segment_corrections` and `processing_logs`, plus the FTS5 index `transcript_fts`.
- `exports/dataset.jsonl` and `exports/dataset.csv` hold one row per segment, with the video URL, timestamps, raw
  text, language, model version, timestamp method, review status, flags and `corrected_text`. The CSV has a UTF-8
  BOM so Excel shows Arabic correctly.
  `text_norm` is a search form of the text (no diacritics, unified letter variants, no punctuation); `text` stays raw.
- `exports/raw/srt/<video_id>.srt` and `exports/raw/txt/<video_id>.txt` are written per video.
- `exports/report.md` and `report.json` hold the statistics: counts by status, hours, uncertain segments,
  languages and recent errors.

## Topic windows (finding a theme for analysis)

`python main.py --windows lexicons/football.txt` searches every done segment for the words in the list and keeps
each matching segment plus the one before and after (overlapping windows merge). It writes to `exports/windows/`:

- `football.txt`: readable windows. `*` marks the segments that matched, and each window has a YouTube link at
  its start. For more context, open `exports/raw/txt/<video_id>.txt` at the same time.
- `football.jsonl`: the same windows for a script or an AI (`window_id`, times, `segment_ids`, `matches`, `segments`).
- `football_terms.csv`: hits per word with an example. Read it first to spot false hits and fix the list.

The list file has three tiers: `strong` (clearly on topic), `insult` (insults linked to the topic, to review
separately) and `context` (words often on topic but with other common meanings). `lexicons/football.txt` is an
example: copy it and write your own list for your theme. `--tiers` chooses which tiers open a window. Matching
ignores spelling variants and glued Arabic prefixes and endings. Window times are whole segments, so the
total window duration is an upper bound, not a measure of time spent on the topic.

### Judging the windows and counting

`--windows` also creates `football_verdicts.csv` with one empty row per window. It never overwrites that file, so
choose your `--tiers` before judging: windows built with other tiers have other ids. Give the AI `football.jsonl`
(or `.txt`), the verdict file and these instructions:

> For each window, decide whether the speakers are talking about football. A passing mention of a listed word in
> another sense is `no`. If the window is not enough, read
> the same video in `raw/txt/<video_id>.txt` before and after the window's times. Fill `verdict` with `yes`, `no`
> or `unsure`. For `yes`, list in `segment_ids` the ids of the segments that are on topic (space-separated). If you
> leave it empty, only the segments with a listed word count. Put a short reason in `note`. Do not change
> `window_id`.

Then `python main.py --tally lexicons/football.txt` prints the result and writes `football_tally.csv` (one row per
video, for graphs over time):

- `share_min` = time of `yes` segments / all speech time; `share_max` also counts `unsure`.
- Wrong verdict values or segment ids that are not in the window stop the count with the line number.
- Limits: a counted segment adds its whole 15–20 s, and talk with no listed word is never seen. Check the
  verdicts on a random sample of windows yourself before quoting the number.

## How it works, and why

**Why there's no YouTube API key.** You chose not to use the YouTube Data API. yt-dlp lists the channel tabs
and downloads public audio. It sends no cookies and does no login, so private, members-only and age-restricted
videos are recorded as `unavailable` and never worked around. Publication dates are filled in when each video is
processed. To use your own audio files instead, put `<video_id>.<ext>` files in `data/local_audio/`.

**Why timestamps come from VAD.** The model only outputs text, with no timestamps. Silero VAD finds speech
regions, which are merged and split into chunks of 25 s or less, cut at the quietest moment. The model's encoder
works in 30 s windows. Each chunk keeps its absolute start and end in the video. These are **segment-level**
timestamps (`timestamp_method = silero_vad_segment`), not word-level alignment.

**How resume works (crash-safe).** VAD segments are saved with `text = NULL` before any transcription starts.
Each segment is then committed as soon as it is transcribed. After a crash or reboot, the next run resets
interrupted videos and transcribes only the `NULL` segments. Videos marked `done` are never processed again. A
lock file stops two runs (for example the timer and a manual run) from overlapping.

**How hallucination is handled.** Nothing is deleted or rewritten. Suspicious segments are kept and marked
`review_status = uncertain`, with the reason in `flags`:

| Flag | Meaning |
|---|---|
| `empty_output` | Speech was detected but no text came back |
| `repetition_loop` | A decoding loop: the same chunk repeated 5 or more times |
| `too_dense` | More text than humanly possible for the duration |
| `duplicate_of_previous` | Same text as the segment before |
| `truncated` | Hit the token cap. Such segments are first re-split in half, at most twice |

Exports print uncertain segments with `[غير واضح / unclear]`.

**Why raw transcripts are immutable.** A database trigger blocks any change to `transcript_segments.text`
once it is written. Corrections go into `segment_corrections`.

**Network errors.** Unavailable videos are not retried. Other failures go to `failed` and can be re-run with
`--retry-failed`. If YouTube rate-limits or bot-checks the VM (HTTP 429, "not a bot"), or 5 videos fail in a
row, the run **stops** and leaves the remaining videos pending. Without that, one IP block would mark the whole
channel as failed.

**Speed.**
- The model is loaded once, in llama-server.
- Segments are sent in parallel to `DTE_SLOTS` server slots. The automatic default is about one slot per 4 cores,
  capped by RAM.
- The next video downloads while the current one is transcribed.
- Audio is read in blocks, so 10-hour livestreams fit in memory.
- WAVs are deleted once a video is done.

**Known model behaviour (not post-processed).** French words are sometimes written in Arabic script, for example
`تلفون` for "téléphone". The card documents this. Output for MSA, other dialects or other languages is
untested by the model authors.

## Background service (systemd)

```bash
sudo useradd --system --home /opt/darija-transcript-engine dte
sudo chown -R dte /opt/darija-transcript-engine
sudo cp deploy/darija-transcript.service deploy/darija-transcript.timer /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now darija-transcript.timer
journalctl -u darija-transcript -f        # live progress
```

Only channels added with `--channel` are re-scanned. `--video` processes just that video. A run that stops because
of a YouTube block exits with code 2, and systemd waits for the next timer instead of retrying.

The timer runs `--update` 3 minutes after boot and every 6 hours after the previous run ends. It finds new
uploads and finishes anything interrupted.

The first run needs a channel. Start it once by hand with
`sudo -u dte .venv/bin/python main.py --channel URL`, or run it with `--list` first and let the timer do the
rest.

## GPU run on a rented RTX 4090 (RunPod)

On a machine with an NVIDIA GPU (10 GB or more) and `qwen-asr-serve` installed, `DTE_BACKEND=auto` switches to
the model card's GPU path: **fihrIA-ASR-1.7B BF16 served by vLLM**, which `qwen-asr` 0.0.6 pins at 0.14.0.
- Same request, prompt, greedy decoding and output parser as the CPU path, so the transcripts stay
  comparable. `model_version` records which model produced each segment, e.g.
  `fihrIA-ASR-1.7B-BF16@vllm-0.14.0` versus `…-Q4_K_M@llama.cpp-b13628`.
- Up to 128 requests are in flight, and vLLM batches them on the GPU (continuous batching).
- Six videos are processed at a time, so short videos and the slow tail of long ones don't leave the batch
  half empty.
- Each segment is still committed as soon as it is transcribed.

Everything slow that doesn't need the GPU happens **before** renting:

1. **Pick the machine that pushes, and give it the master database.** Push from the machine with the faster
   upload; the audio is about 60 MB per hour of video. Measure the upload with a speed test before renting.
   - Stop any run on every machine. One database is the master copy, and the pod works on a copy of it.
   - To push from the VM while the laptop holds the master (as now), run `python main.py --snapshot
     data/master.sqlite` on the laptop.
   - On the VM, keep its old database with `python main.py --snapshot data/vm-old.sqlite`, then delete
     `data/darija.sqlite` together with its `-wal` and `-shm` files.
   - Copy `master.sqlite` to the VM as `data/darija.sqlite`, along with this version of the code and any
     `data/local_audio/*.flac` already prepared on the laptop.
2. **Prepare** on that machine: `python main.py --prepare`. This downloads each pending video, runs VAD, stores
   the empty segments and keeps the audio as 16 kHz mono FLAC.
   - FLAC is lossless, so the pod decodes exactly the samples VAD saw and the timestamps are unchanged.
   - Rerun it until nothing is left.
   - The pod never contacts YouTube (`DTE_OFFLINE=1`).
3. **Rent** a pod with these settings:
   - Image: the RunPod PyTorch template.
   - Filter: CUDA 12.8 or newer. The pinned torch 2.9.1 needs NVIDIA driver 570+.
   - Disks: 30 GB container disk and a 40 GB volume. Use the pod's own volume, not a network volume: SQLite
     wants a local disk.
   - SSH: expose TCP port 22 and add your SSH public key.
4. **Push** from the machine with the data: `bash deploy/runpod/push.sh HOST PORT 215`. 215 is the number of
   transcription minutes. Leave about 15 minutes of the rental for the pull. The script does this:
   - Sends the code and a snapshot of the database (seconds).
   - Starts `setup.sh` on the pod. Setup installs the exact package set in
     `deploy/runpod/requirements-gpu.lock.txt` with `uv` while the model downloads in parallel. It then loads
     the model once (`--serve`), runs the tests and `--validate`, and starts `run.sh` only if validation
     passes.
   - Uploads the audio file by file at the same time. Each file gets its final name only once it is
     complete, and the pod starts transcribing as soon as the first files arrive.
   - If the connection drops, run the same command again: it sends only the missing files and leaves the
     pod's database and setup alone.
5. **Watch and pull**: `bash deploy/runpod/pull.sh HOST PORT --every 600` keeps a checked copy in
   `data/from-pod.sqlite`.
   - `run.sh` restarts after a crash, retries failed videos once more, and stops cleanly at the deadline.
   - When it prints `finished`, run `bash deploy/runpod/pull.sh HOST PORT --install`. This keeps the old
     database as `data/darija.before-pod-*.sqlite`, installs the pod's copy and regenerates the exports.
   - Then terminate the pod.

Anything not finished stays `pending` and continues on the CPU (or a later rental) with `--resume`.

To size the run, look at line `[4]` of `data/validate-gpu.txt`: the concurrent throughput in "x realtime".
Transcribing H hours of speech in M minutes needs about `H*60/M` x realtime. To try a different concurrency,
run `DTE_SLOTS=256 python main.py --validate` on the pod.

## Docker (alternative)

```bash
docker build -t dte .
docker run --rm -v $PWD/models:/app/models -v $PWD/data:/app/data dte --validate
docker run -d -v $PWD/models:/app/models -v $PWD/data:/app/data dte --channel "URL"
```

The models are not baked into the image. Fetch them with `install.sh`, or with the `curl` lines in it, into
`./models`.

## Tests

```bash
python -m pytest -q
```

The tests are offline and use a fake ASR. They cover output parsing, URL forms, error classification, VAD
segmentation, the FTS Arabic search, the raw-immutability trigger, the end-to-end pipeline statuses, the
blocked-run stop, crash and resume without duplicates, and the export formats.

## Validation results (developer laptop, not the VM)

These were measured on an i7-10510U (8 threads) with 7.8 GB RAM under Windows, using the Windows build of the
same llama.cpp release:

| Check | Result |
|---|---|
| Model card `sample.wav` | `تلفون ديالي طاح وتهرس ليه l'écran`, language Darija. The card's expected output is `التلفون ديالي طاح وتهرس ليه l'écran` (missing `ال`). The human reference is `الtéléphone ديالي طاح وتهرس l'écran.`, which differs in the script of "téléphone" and the added `ليه` |
| Synthetic file, speech inserted at known offsets | VAD boundaries within **0.052 s** of the true positions |
| Real Darija podcast, first 4 min (U4EShll_VlQ) | 12 segments, all tagged Darija, 0 flagged, Arabic script, "video" kept in Latin |
| Segment boundaries vs. original audio | 23/24 boundaries at about 1% of speech loudness. The 24th is the excerpt's cut-off point |
| Speed | RTF 0.87 with 1 slot, **0.60 with 2 slots** (laptop under memory pressure). The card gives about 2.6 GB RAM for Q4_K_M. `--validate` prints the real peak on Linux |

The same checks were also run on **Linux** (Ubuntu 24.04 in WSL2, 8 threads, 3.8 GB RAM, with the Linux build of
the same llama.cpp release):

| Check | Result |
|---|---|
| Unit tests | All pass |
| `--validate` | Passed, with the same transcript, CER 5.7% against the card's output, and 0.052 s boundary error |
| Speed and memory | RTF 2.28 with 1 slot (WSL was capped at 3.8 GB RAM). llama-server peak memory was **3.29 GB** |
| Real crash | `kill -9` after 1 of 3 segments was saved, then `--resume`. It reused the orphaned llama-server, transcribed only the 2 missing segments, and created no duplicates. Attempts 1 and 2 are logged |

Run `python main.py --validate` on the VM to get its own speed and peak memory figures. To estimate a whole
channel, multiply its total hours × 0.85 (speech share) × RTF.
