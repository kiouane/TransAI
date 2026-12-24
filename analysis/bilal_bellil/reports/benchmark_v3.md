# بلال بالليل: sexual and "girls talk" benchmark, v3 (99 episodes)

v3 widens v2 (strict sex talk) to the broad category: sexualized talk about girls, even when nothing explicit is said.
v3.1 changes the denominator from all speech to **real talk**: intros, outros, songs and housekeeping are no longer counted.
v3.2 adds a deep pass over 15 of the hottest episodes, which raises the confirmed minimum (step 7).

## Denominator: real talk
| | Minutes | How it is known |
|---|---|---|
| Episode duration | 12,563.4 | YouTube metadata |
| Speech (voice detected, non-empty transcript) | 11,585.8 | VAD + ASR. Silence and wordless music were already out. |
| − intros, outros, framing, model garbage | 246.4 | **Marked one by one** (`empty_segments.csv`) |
| − leftover filler in the middle of episodes | ~495 (95%: 263–916) | **Estimated** from 198 random points (9 were filler) |
| **= real talk** | **~10,844** (≈ 181 h) | |

**What counts as not real talk** (rule fixed before the random sample was read):
- songs, jingles and lyrics
- show framing: welcome, episode number, schedule, goodbye
- audience housekeeping: chat and username shout-outs, subscribe/like/follow, tickets, donation or sub goals and thanks
- tech or waiting moments: mic checks, "can you hear me", waiting for a caller
- model garbage: pipeline-flagged rows, and an invented line the model repeats at the ends of episodes ("السلام عليكم، اليوم غادي نهضرو على واحد الموضوع اللي هو مهم بزاف…")

Kept as real talk: the host's opening monologue and topic setup, small talk and banter, caller greetings inside a call, and dull talk.
Doubtful cases stay in. A segment counted as sexual talk is real talk by definition and is never removed.

## Results (share of real talk)
| Tier | What it is | Minutes | Share of real talk | Without harassment / abuse | Old base (all speech) |
|---|---|---|---|---|---|
| v2 strict | explicit sex talk, counted from the start of the story or joke | 394.5 | **3.6%** (3.6–3.8%) | 2.7% | 3.41% |
| **v3 confirmed** | v2 + the broad category, every second read and judged, + the deep pass (step 7) | **468.2** | **4.3%** (4.2–4.5%) | **3.3%** | 4.04% |
| v3 estimated | v3 + an estimate of talk with no keyword, from a random sample | 559.5 | **5.2%** (95% CI 4.3–6.3%) | n/a | 4.8% |

- The ranges in the first two rows come only from uncertainty in the leftover filler. The topic minutes are counted, not sampled.
- Using only the exactly known removals (no estimate): strict 3.48%, confirmed 4.13%.
- The rise from 3.85% to about 4.3% has two parts: the smaller denominator (to 4.1%) and the deep pass, which found 22.3 more minutes (to 4.3%).
- v3 confirmed is a minimum. The estimate is a sample estimate, not a count, and the deep pass does not change it (see step 7).
- The confirmed minimum (4.3%) now sits at the bottom of the estimate's range (4.3–6.3%). That fits: the estimate also covers talk that nobody has read yet.
- Harassment / abuse stories (mostly callers' own experiences): 104.9 min, 22% of the confirmed total.
- Per episode (known removals only): 61 of 99 episodes have any confirmed topic time. Over 10%: 13. Over 5%: 26. None: 38. Median: 1.27%.

## What counts in the broad category (rule fixed before the sample was read)
- **In:** picking up, hitting on, chasing or juggling girls; rating girls' looks or bodies; hookups and affairs; prostitution;
  sexual innuendo and double meanings (the show's running question "واش كتمارسو؟" = "are you two having sex?"); degrading talk about girls.
- **Out:** ordinary relationship, breakup, marriage and family talk with none of the above.
- Bounds follow v2: from the setup of the story or joke to where the talk moves on; one-line quips count as one segment.

## How it was done
1. **Word list** `lexicons/girls_talk.txt`, in Darija (Arabic script), French and English: indirect sex, picking up girls, bodies and clothes, nightlife.
   Removed after checking hits: الدخلة alone (mostly "coming in"), boîte ("company"), ضربتها ("hit"), بتنا ("we spent the night"),
   نحرش ("to tease"; harassment is تحرش, already in the sex list), and "relaxing back", which is a viewer's username, not a joke.
2. **Strong-word windows:** 102 windows around strong-word hits were all read, with full text. 37 were judged yes (`../windows/girls_talk_verdicts.csv`).
   Story-type yeses were widened to the story's setup.
3. **Union with v2:** a segment counted by both lists counts once (`v3_sample/bench.py`, output `sexual_talk_v3_by_episode.csv`).
4. **Intros and outros:** the first and last minutes of every episode were read. The last intro segment and first outro segment were marked per episode,
   plus a few framing blocks inside intros (`v3_sample/edge_marks.csv`, expanded by `v3_sample/empty.py`).
   Intros: median 1.2 min, longest 6.0 min (later episodes open with long chat and ticket promos). Outros: median 1.1 min, longest 5.3 min.
   Outro marks were checked again about 2 minutes earlier, and 19 were moved earlier.
5. **Leftover filler** (`v3_sample/midsample.py`, seed 2027): 200 time points drawn uniformly over the speech left after steps 3–4.
   Each point's segment was judged under the rule above (`mid_print.txt`, `mid_judged.txt`). The filler and borderline points were re-read in full text, and two moved back to talk.
   Two points that later fell inside a moved outro were dropped, so they are not counted twice. Result: 9 of 198 were filler.
6. **Sample for what keywords miss** (`v3_sample/`), seed 2026, three strata:
   - A: already counted (445.9 min, known).
   - B: talk near plain girl and dating words (بنت، صاحبتي، copine, girl…), not yet counted. 118 random windows read, 6 had new on-topic talk.
   - C: all other speech. 60 random 4-segment blocks read, none on topic.
   - Known filler is removed from B, C and from inside the sampled units. Estimate = A + B rate × B minutes + C rate × C minutes.
   - The 95% interval is a bootstrap that resamples episodes inside each stratum and the filler points together.
   - Only segments inside a sampled unit count, with no widening, so the estimate is not inflated.
7. **Deep pass** (`v3_sample/deep.py`, verdicts in `../windows/deep_verdicts.csv`): in 15 of the hottest episodes, every remaining girl/dating-word window
   that was neither counted nor in the sample was screened on the opening ~150–200 characters of each hit segment. Promising ones were then read in full,
   with their neighbours. The pass started with the top episodes and went on while new finds kept coming.
   It stopped when they thinned out (rows of finds per round of three episodes: 9, 5, 7, 3, 2). Result: 26 rows, 22.3 min, of which 7.3 min is harassment/abuse
   (mostly one caller's account of being groomed and made pregnant by a man in his thirties, in episode 18).
   The same rules as above were applied: puberty and period stories are out; sex education, sexting, innuendo and abuse are in.
   One deep find overlapped a topic-sample unit that the sample had judged "no" (abortion attempts, episode 18). The sample's call was kept and that row dropped.
   The finds raise only the confirmed minimum. The estimate stays design-based (A = 445.9 min as sampled), because adaptive reading is not a random sample.
   The finds fall in strata B (68 segments) and C (23 segments, where stories were widened past the hit windows). So C's true rate is not literally zero,
   which the rule-of-three bound below already allows for.

## Top episodes by share (v3 confirmed, known removals)
| Ep | Topic min | Share of talk | Old share of speech | Removed min |
|---|---|---|---|---|
| 25 | 50.0 | 41.3% | 40.7% | 2.0 |
| 27 | 42.1 | 35.7% | 34.0% | 6.0 |
| 74 | 35.7 | 29.4% | 29.1% | 1.2 |
| 50 | 18.3 | 22.4% | 21.8% | 2.0 |
| 84 | 23.6 | 17.8% | 17.5% | 2.0 |
| 59 | 16.7 | 17.4% | 16.7% | 4.0 |
| 53 | 14.7 | 16.2% | 15.4% | 4.7 |
| 18 | 21.8 | 15.7% | 15.2% | 4.4 |
| 80 | 12.8 | 12.4% | 12.1% | 2.3 |
| 15 | 11.5 | 12.0% | 11.9% | 1.1 |

Per-episode shares use only the exactly known removals. The leftover filler is a corpus-wide estimate and is not split by episode.

## Limits
- **Leftover filler** is estimated from 198 points, so it is uncertain (263–916 min). It moves the confirmed share by only about ±0.15 points.
- **C stratum:** 0 hits in 60 blocks, so its uncertainty is not in the bootstrap. The rule of three bounds its true rate below 5% of blocks.
  In the worst case that would add up to about 390 min (about +3.6 points). Most likely it adds little, because no block came close.
- **One reviewer:** one AI reviewer made every verdict, including the intro/outro marks and filler calls, on automatic transcripts (fihrIA-ASR-1.7B).
  There was no second annotator. ASR errors can hide or invent words.
- **Time resolution:** time is counted in whole VAD segments (about 15–25 s), so boundaries are accurate to about one segment.
- **Deep pass:** screening used the start of each hit segment, so it can still miss talk. Misses would only make the confirmed minimum too low.
- **Judgment calls:** both the broad category and "real talk" are judgment calls by design. The rules above are the ones applied. Other rules give other numbers.

## Files
- `sexual_talk_v3_by_episode.csv`: per episode, speech, non-talk, talk minutes, topic minutes, share of talk, harassment, old share.
- `sex_talk_by_episode.csv`: the same for v2 strict. `episode_stats.csv`: corpus stats (unchanged).
- `empty_segments.csv`: every removed segment with its kind (intro / outro / framing / flagged / invented_phrase).
- `../windows/girls_talk_verdicts.csv`, `../windows/sex_talk_verdicts.csv`, `../windows/deep_verdicts.csv`: every verdict with segment ranges and a note.
- `v3_sample/`:
  - `edge_marks.csv` and `empty.py`: intro/outro marks.
  - `midsample.py`, `mid_units.json`, `mid_print.txt`, `mid_judged.txt`: the filler sample.
  - `sample.py`, `sample_units.json`, `sample_yes.txt`: the topic sample.
  - `deep.py`, `deep_verdicts.csv`: the deep pass.
  - `estimate.py`: estimate and CI. `bench.py`: tallies.
