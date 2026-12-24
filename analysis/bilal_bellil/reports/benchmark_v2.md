# بلال بالليل: sex-talk benchmark, v2 (99 episodes)

## Corpus (all 99 episodes)
| Measure | Value |
|---|---|
| Total duration | 12,563.4 min (209.4 h) |
| Speech time (Silero VAD segments with text) | 11,585.8 min (92.2% of duration) |
| Silence / non-speech between segments | 977.6 min |
| Segments with empty model output (excluded) | 6.0 min |
| Segments with text | 48,388 |
| Words | 1,746,861 |
| Speech per episode (min / median / max) | 70.3 / 111.1 / 274.1 min |
| Words per episode (min / median / max) | 10,103 / 16,505 / 42,139 |
| Words per speech minute (min / median / max) | 136.6 / 150.0 / 170.1 |

## Sexual talk
| | Pass 1 (keyword segment only) | v2 (counted from the start of the story or joke) |
|---|---|---|
| Sexual-talk minutes | 151.7 | **394.5** |
| Share of speech time | 1.31% | **3.41%** |
| Of which: harassment / abuse stories | 33.8 min | 96.9 min |
| Share without harassment / abuse | 1.02% | **2.57%** |
| Episodes with any sexual talk | 47 | 51 |
| Windows judged yes / no | 109 / 97 | 113 / 93 |

## v2 counting rules
- The count starts at the first segment where the talk turns to the sexual story or joke, setup included, and stops where the talk moves on.
- If the whole point of a story is sexual (sextortion, a one-night stand, a porn addiction, harassment), the whole story counts. If a sexual joke comes up inside a non-sexual story, only the joke and its setup count.
- Hammam and spa nudity counts when the talk lingers on bodies or on people looking at them, plus any sexual quip inside it. Plain descriptions of what people wear do not count.
- Episode 25 (puberty) was read in full. Three wet-dream stories with no keyword were added.
- Harassment and abuse stories are tagged so they can be reported apart (`harassment_minutes`).

## Top episodes by share (v2)
| Ep | Topic min | Share | Harassment min | Theme |
|---|---|---|---|---|
| 25 | 48.6 | 39.5% | 3.6 | puberty, masturbation, wet dreams |
| 27 | 38.8 | 31.3% | 23.2 | harassment in taxis and ride apps |
| 74 | 34.1 | 27.8% | 8.0 | confessions (BDSM page, teen pregnancy) |
| 50 | 17.0 | 20.2% | 2.5 | dating apps, kink app |
| 84 | 20.3 | 15.1% | 0.0 | love problems (desire, sex in a relationship) |
| 59 | 14.8 | 14.9% | 5.9 | false accusations (brothel raid, rape claims) |
| 18 | 17.1 | 12.0% | 17.1 | betrayal (a single long abuse story) |
| 10 | 12.3 | 10.0% | 0.0 | street food (sexual stories inside it) |
| 80 | 10.6 | 10.0% | 0.0 | women's hammam |
| 62 | 11.2 | 9.3% | 0.0 | caught in the act |

## Files
- `episode_stats.csv`: per episode: duration, speech, empty-segment time, non-speech, speech ratio, segments, words, words per minute.
- `sex_talk_by_episode.csv`: per episode, v2: speech minutes, topic minutes, share, harassment minutes, share without harassment.
  Note (v3.1): this file is now regenerated with the real-talk denominator. Its columns are speech, non-talk, talk, topic minutes,
  share of talk, harassment, share without harassment, and the old share of speech. See `benchmark_v3.md`. The figures in this document use the old speech base.
- `sex_talk_by_episode_pass1.csv`: the earlier pass, kept for comparison.
- `../windows/sex_talk_verdicts.csv`: every verdict with its segment ranges and a note. Notes starting with `v2` or `harassment` mark the v2 bounds.

## Limits
- A segment is a VAD speech region, about 15 to 25 s long. When a segment is counted, all of it counts, including short pauses inside it. Boundaries are therefore accurate to about one segment.
- Only talk near a keyword hit (or in episode 25, read in full) was reviewed. Sexual talk with no keyword in the other episodes is not counted, so 3.41% is a lower bound.
- The verdicts and boundaries are one AI reviewer's judgment, not a second annotator's.
