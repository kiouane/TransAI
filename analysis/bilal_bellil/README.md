# بلال بالليل (Bilal Bellil): how much of the show is sex talk? Full results package

This package holds everything produced while measuring how much of the 99 episodes of the Moroccan live show
**"بلال بالليل"** is sex talk or sexualized "girls talk". It covers the method, every number, and every file.
It is meant for whoever continues the work, for example to build visualizations. No transcript text is included,
only labels, times and verdicts. (Short Darija notes inside the verdict files describe what each passage is about.)

**Start here:** read this file, then `data/summary.json` (headline numbers), then `data/sexual_talk_v3_by_episode.csv` (per episode)
and `data/segments_labels.csv` (per segment, for timelines).

---

## 1. Headline results

Share of **real talk**: speech minus intros, outros, songs, housekeeping and filler. That is about **10,844 min (≈181 h)**.

| Tier | What it counts | Minutes | Share of real talk | Without harassment/abuse |
|---|---|---|---|---|
| v2 strict | explicit sex talk, counted from the start of the story/joke | 394.5 | **3.6%** (3.6–3.8%) | 2.7% |
| **v3 confirmed** | v2 + broad "girls talk" category + deep pass, every counted second read by the reviewer | **468.2** | **4.3%** (4.2–4.5%) | **3.3%** |
| v3 estimated | v3 (without the deep pass) + an estimate of what the keywords missed, from a random sample | 559.5 | **5.2%** (95% CI 4.3–6.3%) | n/a |

- **Harassment/abuse stories** (mostly callers telling their own experience): 104.9 min, 22% of the confirmed total.
- **Per episode** (only hand-marked non-talk removed): 61 of 99 episodes have some confirmed topic talk. 13 are over 10%, 26 over 5%,
  38 have none. The median is 1.27%.
- **Same figure on other bases:**
  - confirmed / (speech − marked non-talk only) = 4.13%
  - confirmed / all speech (the old base) = 4.04%
  - v2 on the old base = 3.41%
- The ranges on the first two rows come only from uncertainty in the estimated leftover filler. The topic minutes themselves are counted, not sampled.
- The confirmed figure is a **minimum**. The estimate is a sample estimate. The 4.3% minimum sits at the bottom of the estimate's
  range, which is consistent: the estimate also covers talk nobody read.

### Top 10 episodes (v3 confirmed, share of talk after hand-marked removals)
| Ep | Topic min | Share of talk | Old share of speech | Non-talk removed (min) | Theme (from v2 notes) |
|---|---|---|---|---|---|
| 25 | 50.0 | 41.3% | 40.7% | 2.0 | puberty, masturbation, wet dreams |
| 27 | 42.1 | 35.7% | 34.0% | 6.0 | harassment in taxis and ride apps |
| 74 | 35.7 | 29.4% | 29.1% | 1.2 | confessions (BDSM page, teen pregnancy) |
| 50 | 18.3 | 22.4% | 21.8% | 2.0 | dating apps, kink app |
| 84 | 23.6 | 17.8% | 17.5% | 2.0 | love problems (desire, sex in a relationship) |
| 59 | 16.7 | 17.4% | 16.7% | 4.0 | false accusations (brothel raid, rape claims) |
| 53 | 14.7 | 16.2% | 15.4% | 4.7 | embarrassing moments (porn tab, leaked nude video) |
| 18 | 21.8 | 15.7% | 15.2% | 4.4 | betrayal (one caller's long abuse story) |
| 80 | 12.8 | 12.4% | 12.1% | 2.3 | women's hammam |
| 15 | 11.5 | 12.0% | 11.9% | 1.1 | dating apps |

The public, tweet-sized statement is in `reports/statement_v3.md`.

---

## 2. The project and the data

- **Source:** the YouTube channel of the show, 99 episodes in total, each roughly 70–270 min.
  Episode list, dates and durations are in `data/episodes.csv`.
- **Pipeline:** the "Darija Transcript Engine", a local project.
  1. Audio is split into speech regions with **Silero VAD**. Each region is about 15–25 s and is called a "segment" below.
  2. Each segment is transcribed with the open model **fihrIA-ASR-1.7B** (Moroccan Darija mixed with French and English, in Arabic and Latin script).
  3. Everything is stored in SQLite (`transcript_segments`: `segment_id, video_id, start_seconds, end_seconds, text, flags`).
- **Corpus totals:**

  | Measure | Value |
  |---|---|
  | Duration | 12,563.4 min (209.4 h) |
  | Speech (segments with text) | 11,585.8 min (193.1 h, 92.2% of duration) |
  | Segments with text | 48,388 |
  | Segments with empty model output | 6.0 min (excluded everywhere) |
  | Words | 1,746,861 |
  | Speech per episode, min / median / max | 70.3 / 111.1 / 274.1 min |
  | Words per episode, min / median / max | 10,103 / 16,505 / 42,139 |
  | Words per speech minute, min / median / max | 136.6 / 150.0 / 170.1 |

- **Unit of time:** every count is in whole segments. A counted segment counts with its full duration, so boundaries are accurate to about one segment.
  **Speech time** = the summed duration of segments with non-empty text.
- **Reviewer:** all verdicts were made by one AI reviewer, reading the transcripts. No paid LLM API was used,
  and there was no second human annotator.

---

## 3. What was done, step by step (in order)

### Step 1: Pass 1, keyword segments only
- A lexicon of sexual terms in Darija (Arabic script), French and English: `lexicons/sex_talk.txt` (repo root).
- Windows of roughly 2 minutes were built around each keyword hit. The reviewer read each window and judged it yes or no.
- Only the hit segments were counted.
- Result: 151.7 min = 1.31% of speech (33.8 min harassment). Files: `data/sex_talk_by_episode_pass1.csv`, `verdicts/sex_talk_verdicts_pass1.csv`.

### Step 2: v2, strict sex talk with full story bounds
- The same windows were re-read, and each yes was widened to the whole sexual story or joke.
- **Counting rules:**
  - Counting starts where the talk turns to the sexual story or joke, setup included, and stops where the talk moves on.
  - If the whole point of a story is sexual (sextortion, a one-night stand, porn addiction, harassment), the whole story counts.
    A sexual joke inside a non-sexual story counts only with its setup.
  - Hammam and spa nudity counts when the talk lingers on bodies or on people looking. Plain descriptions of clothing do not.
  - Episode 25 (puberty) was read in full, which added three wet-dream stories that had no keyword.
  - Harassment and abuse stories are tagged: the verdict note starts with `harassment`. This lets them be reported apart.
- **Result:** 394.5 min.
  - Old base: 3.41% of speech, 2.57% without harassment.
  - Real-talk base: 3.6%.
  - 51 episodes have some; 113 windows yes, 93 no.
- Report: `reports/benchmark_v2.md`. Verdicts: `verdicts/sex_talk_verdicts.csv`.
- Lessons learned while doing it:
  - "relaxing back" first looked like a running joke but is a viewer's username.
  - The real running joke is the host asking couples **"واش كتمارسو؟"** ("are you two having sex?"), and it counts as innuendo.
  - Substring matching over-matched, so terms were matched as whole words.

### Step 3: v3, the broad "girls talk" category
- **Rule (fixed before any sample was read):**
  - **In:** picking up, hitting on, chasing or juggling girls; rating girls' looks or bodies; hookups and affairs; prostitution;
    sexual innuendo and double meanings; degrading talk about girls.
  - **Out:** ordinary relationship, breakup, marriage and family talk with none of the above.
- **Lexicon:** `lexicons/girls_talk.txt` (repo root), in Darija, French and English: indirect sex, picking up girls, bodies, clothes, nightlife.
  These terms were removed after their hits were checked:
  - الدخلة alone (mostly means "coming in")
  - boîte ("company")
  - ضربتها ("hit her")
  - بتنا ("we spent the night")
  - نحرش ("to tease"; harassment is تحرش, already in the sex list)
- **Strong-word windows:** all 102 were read in full text, and 37 were judged yes (`verdicts/girls_talk_verdicts.csv`).
  Story-type yeses were widened to the story's setup.
- **Union with v2:** a segment counted in more than one list counts once.
- Hit counts per term are in `verdicts/girls_talk_terms.csv` and `verdicts/girls_ctx_terms.csv`.

### Step 4: Random sample for talk the keywords miss (the design-based estimate)
- Script `method/scripts/sample.py`, seed 2026. All speech is split into three **strata**:
  - **A:** already counted (445.9 min). Known exactly.
  - **B:** talk near plain girl and dating words (بنت، صاحبتي، copine, girl…) that was not yet counted.
    118 random windows were read; 6 had new on-topic talk (`method/samples/sample_yes.txt`).
  - **C:** all other speech. 60 random 4-segment blocks were read; none was on topic.
- **Estimate:** A + (B rate × B minutes) + (C rate × C minutes) = **559.5 min**.
  - Only segments inside a sampled unit count, with no widening, so the estimate is not inflated.
- **95% CI:** a bootstrap with 4000 iterations (seed 7). It resamples episodes inside each stratum and the filler points (step 5) together.
- **C had 0 hits,** so its uncertainty is not in the bootstrap. The rule of three bounds its true rate below 5% of blocks.
  In the worst case that adds about 391 min, or about +3.6 points. Most likely it adds little, because no block came close.
- Script: `method/scripts/estimate.py`. Sampled units: `method/samples/sample_units.json`.

### Step 5: v3.1, real-talk denominator (remove non-talk)
The user asked for shares of the time actually spent talking, not of all speech. Songs with vocals, for example, get transcribed and so count as "speech".

**Empty rule (fixed before the filler sample was read):**
- **EMPTY (removed):**
  - songs, jingles, lyrics
  - show framing: welcome, episode number, schedule, goodbye
  - audience housekeeping: chat and username shout-outs; subscribe, like and follow requests; tickets; donation and sub goals and thanks
  - tech and waiting moments: mic checks, "can you hear me", waiting for a caller
  - model garbage: pipeline-flagged rows, and an invented line the model repeats at episode ends ("اليوم غادي نهضرو على واحد الموضوع اللي هو مهم بزاف")
- **Kept as TALK:** the host's monologue and topic setup, banter, caller greetings inside a call, and dull talk.
- Doubtful cases stay as TALK. A topic segment is never counted as empty.

**How it was applied:**
1. **Intros and outros, marked by hand:**
   - The first and last minutes of all 99 episodes were read.
   - For each episode, the last intro segment and the first outro segment were marked, plus a few framing blocks (`method/samples/edge_marks.csv`).
   - The outro marks were re-checked about 2 minutes earlier, and 19 of them were moved earlier.
   - Intros: median 1.17 min, maximum 6.0 min. Outros: median 1.06 min, maximum 5.3 min.
2. **Expansion:** `method/scripts/empty.py` writes `data/empty_segments.csv`. It holds 1,495 segments, **246.4 min**, with a kind per segment:

   | Kind | Minutes |
   |---|---|
   | intro | 107.7 |
   | outro | 118.4 |
   | framing | 9.8 |
   | flagged | 10.2 |
   | invented_phrase | 0.2 |

3. **Leftover filler in the middle of episodes:**
   - `method/scripts/midsample.py`, seed 2027, drew 200 uniform time points over the speech that remained after steps 2–3.
   - Each point's segment was judged under the empty rule (`method/samples/mid_judged.txt`; `mid_units.json` holds the sampled segment ids).
   - Two points that later fell inside moved outros were dropped. Result: **9 of 198** are filler.
   - That gives an estimate of **495.2 min** (95% range 263–916).
4. **Real talk** = 11,585.8 − 246.4 − ≈495 ≈ **10,844 min**.

- **Why the shares rose:** the denominator got smaller. No new sexual talk was found in this step.
- **Errors fixed during this step:**
  - 17 overlaps between empty and topic segments. Topic wins, and the episode 25 intro mark was moved.
  - Filler points first judged on truncated text were re-judged in full; 2 flipped to TALK.

### Step 6: v3.2, deep pass (adaptive reading of the hottest episodes)
- Requested as "the more sex/boys talk you find, the deeper you go".
- **What was read:** in 15 episodes (25, 27, 74, 50, 84, 59, 53, 18, 15, 80, 10, 62, 47, 93, 40), every remaining
  girl/dating-word window that was neither counted nor in the random sample.
  - Each window was screened on the opening ~150–200 characters of each hit segment.
  - Promising windows were read in full with their neighbours (script `method/scripts/deep.py`, helper `segs.py`).
- **Rounds:** episodes were read three at a time, from hottest to cooler. Rows of finds per round: 9, 5, 7, 3, 2. The pass stopped as finds thinned out.
- **Result:** 26 rows, **+22.3 min**, of which 7.3 min is harassment or abuse. Verdicts: `verdicts/deep_verdicts.csv`.
- **Consistency rules:**
  - puberty and period stories: NO
  - sex education (STDs, wet dreams, masturbation, pregnancy mechanics), sexting, innuendo and abuse: YES
- **Examples:**
  - wet-dream and school sex-ed talk (ep 25)
  - ride-app and taxi harassment (ep 27)
  - how a 16-year-old got pregnant (ep 74)
  - a hookup app (ep 50)
  - a porn tab seen by a tutor, and a nude video posted to a WhatsApp story by mistake (ep 53)
  - grooming and pregnancy of a 17–18-year-old by a man of about 36 (ep 18)
  - advice about nudes and sextortion (ep 62)
  - a loyalty-test sexual proposition (ep 93)
- **Conflict rule:** one deep find overlapped a random-sample unit that the sample had judged "no" (abortion attempts, ep 18).
  The sample's call was kept and the deep row dropped.
- **Effect on the estimate:** the deep finds raise only the confirmed minimum. The 5.2% estimate is unchanged on purpose,
  because adaptive reading is not a random sample (its A stays at 445.9 min).
  - The finds fall in stratum B (68 segments) and stratum C (23 segments, where stories were widened past hit windows).
  - So C's true rate is not literally zero. The rule-of-three bound allows for that.
- **Not deep-read** (were planned): episodes 73, 72, 2 and 67.

---

## 4. File dictionary

### `data/`
| File | One row per | Columns / content |
|---|---|---|
| `summary.json` | n/a | all headline numbers (corpus, denominator, the three tiers, deep pass, sample) |
| `episodes.csv` | episode | episode, video_id, title, publication_date, duration_seconds, status, url |
| `episode_stats.csv` | episode | duration_minutes, speech_minutes, empty_segment_minutes (empty model output), non_speech_minutes, speech_ratio, segments, words, words_per_speech_minute |
| `sexual_talk_v3_by_episode.csv` | episode | **main per-episode result (v3 + deep).** speech_minutes, non_talk_minutes (hand-marked), talk_minutes, topic_minutes, share_of_talk, harassment_minutes, share_of_talk_without_harassment, share_of_speech_old |
| `sex_talk_by_episode.csv` | episode | the same columns for v2 strict only |
| `sex_talk_by_episode_pass1.csv` | episode | pass 1 (old base), for comparison |
| `empty_segments.csv` | removed segment | segment_id, video_id, kind (intro / outro / framing / flagged / invented_phrase) |
| `segments_labels.csv` | segment (all 99 episodes, incl. empty-text ones) | see below |

**`segments_labels.csv` columns:**
- segment_id, episode, video_id, start_seconds, end_seconds, duration_seconds, words
- has_text: 0 means empty model output. Excluded from speech.
- in_v2_sex_talk / in_v3_girls_talk / in_deep_pass: which list(s) counted it, as 0 or 1.
- is_topic: the union of the three lists, which is the v3 confirmed count.
- is_harassment: harassment-only segments. A segment that is also in a non-harassment story counts as non-harassment.
- empty_kind: blank if real talk.
- is_real_talk: has_text and not hand-marked empty. The estimated ≈495 min of leftover filler is **not** marked per segment, because it is a corpus-wide estimate.

Self-check: summing `duration_seconds` over has_text=1 gives 11,585.8 min. Over is_topic=1 **and** has_text=1 it gives 468.2 min.
Over rows with a non-blank empty_kind it gives 246.4 min. Always filter on has_text=1: a few verdict ranges include empty-output segments,
which add 0.4 min if not filtered.

### `verdicts/`
| File | Content |
|---|---|
| `sex_talk_verdicts.csv` | v2 verdicts: window_id, verdict (yes/no), segment_ids (space-separated), note. Notes starting with `harassment` are harassment |
| `girls_talk_verdicts.csv` | v3 broad-category verdicts, same format |
| `deep_verdicts.csv` | deep-pass verdicts, same format (window ids start with `deep:`) |
| `sex_talk_verdicts_pass1.csv` | pass-1 verdicts |
| `*_terms.csv` | per lexicon term: tier, hits, videos, example |
| `sex_talk_tally.csv` | per episode tally from the keyword pass (old base) |

A `window_id` is `<video_id>#<n>`. Join to episodes on `video_id`, and to segments through the ids in `segment_ids`.

### Lexicons (in the repo's top-level `lexicons/` folder)
- `sex_talk.txt` (111 lines) and `girls_talk.txt` (41 lines): the term lists, in three languages and two scripts.

### `reports/`
- `benchmark_v2.md`: the v2 report (old base).
- `benchmark_v3.md`: the full v3 / v3.1 / v3.2 report: denominator table, method, limits.
- `statement_v3.md`: the short public statement.

### `method/`
- `scripts/`:
  - `bench.py`: per-episode stats and shares.
  - `empty.py`: expands the edge marks into the empty list.
  - `midsample.py`: draws the filler sample.
  - `sample.py`: draws the topic sample.
  - `estimate.py`: stratified estimate and bootstrap.
  - `deep.py`: lists unread windows for the deep pass.
  - `segs.py`, `edges.py`, `edge1.py`: print segments for reading.
  - They need the SQLite database (`data/darija.sqlite`, not in the repo), and they find it from the repo root. `series.py` at the repo root builds the 99-episode list. They are here so every step can be checked.
- `samples/`: the edge marks, sampled units and the judgments made on them.

---

## 5. Ideas for visualizations
- **Waterfall of the denominator:** 209.4 h of video → 193.1 h of speech → −4.1 h marked → −8.3 h estimated → ≈181 h of real talk.
- **The three tiers** (3.6 / 4.3 / 5.2%) with their ranges, and the C-stratum worst case as a dashed extension.
- **Per-episode bar chart** of `share_of_talk`, in episode order or sorted. Split each bar into harassment and other.
- **Timeline per episode** from `segments_labels.csv`: segments coloured by topic, harassment, intro/outro or other.
  Also shows *where* in an episode the talk happens.
- **Trend over time:** share per episode against `publication_date`.
- **Distribution:** histogram of per-episode shares (38 zeros, long tail up to 41%).
- **Source breakdown:** how much each list (v2, v3 girls talk, deep) contributes, from the `in_*` columns.
- **Lexicon:** top terms by hits (`*_terms.csv`).

---

## 6. Limits and caveats (state them next to any chart)
- **Automatic transcripts:** the ASR can drop, mishear or invent words, and Darija spelling varies.
- **One AI reviewer** made every verdict, boundary, intro/outro mark and filler call, with no second annotator.
  Both "broad category" and "real talk" are judgment calls. Other rules give other numbers.
- **Time resolution:** whole segments of about 15–25 s.
- **The confirmed figure is a minimum.** Talk with no keyword was only reached through the random sample, episode 25's full read and the deep pass.
  The deep-pass screening read only the start of each hit segment.
- **Leftover filler** comes from 198 points (263–916 min). It moves the confirmed share by about ±0.15 points.
- **Stratum C:** 0 of 60 blocks were on topic, so the upper bound is wide (about +3.6 points in the worst case).
- **Per-episode shares** remove only the hand-marked non-talk. The filler estimate is corpus-wide and not split per episode.
- **Audience note:** this concerns a real public show. Present the figures as measured shares with their method and limits, not as exact facts.

### `visuals/`
- `tweet.png` (16:9, for X/Twitter) and `post.png` (4:5, detailed): the two published images.
- `make_tweet.py` and `make_post.py` (+ `post_template.html`) rebuild them from `data/`. Each writes an HTML file; render it with headless Chrome:
  `chrome --headless=new --force-device-scale-factor=2 --window-size=1600,900 --screenshot=tweet.png tweet.html`
  (use `--window-size=1080,1350` for the post).
