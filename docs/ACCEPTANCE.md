# Submission acceptance results

## A and C — portrait workflow and styling

Used seconds 90–135 of the credited Voice of America interview. The landscape source was padded to create a 540 × 960 test input. In Chromium, the live iAI gateway generated 15 Taiwan Traditional Chinese Cues with English translations. Two Cue text edits, the Short-form Preset, Bilingual mode, and the burned-in render were exercised in the app. The first download was available within 76 seconds and kept the input dimensions and aspect ratio.

The first comparison at 1.5 seconds revealed that libass clipped an unspaced Chinese line. Enabling Unicode wrapping for supported FFmpeg builds corrected the clipping. The Short-form rerender retained matching bottom placement and colors, with the browser using one extra line of Chinese at the sampled frame. For the custom rerender, the top position, 5.5% Chinese text size, mint color, black Box, and English-first order appeared in both frames. Box padding and glyph spacing differ slightly.

## B — 30-minute keynote

Used the first 1,800 seconds of the credited WikiConference USA keynote. The iAI job finished in 25.3 seconds from the Generate request to the first completed poll, with distinct extract, silence-detection, chunking, transcription, and save steps. Polls during transcription advanced from 0 to 84 of 87 Chunks before completion. The SRT export contained 829 Cues.

The five spots use matching phrase starts near five evenly distributed times in the recording. Pause labels require a waveform silence near the reference start. Split labels indicate phrases inside an ASR segment. The published [English captions](https://commons.wikimedia.org/wiki/TimedText:Sumana-Harihareswara-wikicon-2014-keynote.webm.en.srt) are the timing reference and have mixed precision. Negative offsets mean the generated Cue started earlier.

| Reference time (s) | Check type | Allowed error | 8 s cut window | 11 s cut window |
| ---: | --- | ---: | ---: | ---: |
| 180.500 | After pause | 0.5 s | +0.428 s | +0.246 s |
| 540.080 | Proportional split | 1.0 s | −0.191 s | −0.462 s |
| 916.140 | Proportional split | 1.0 s | **−1.009 s** | −0.210 s |
| 1274.019 | After pause | 0.5 s | −0.215 s | **−0.891 s** |
| 1614.980 | After pause | 0.5 s | −0.078 s | −0.045 s |

The 25-second maximum follows the gateway constraint in [ADR 0003](adr/0003-short-silence-cut-chunks.md). Replanning with 5, 8, and 11-second search windows put 45 of 80, 52 of 86, and 68 of 94 internal cuts in detected silences, respectively. The live 11-second trial completed in 23.2 seconds on the host with 94 transcribed Chunks. Both live trials passed four of the five sampled checks. The 8-second default placed all three sampled after-pause Cues within tolerance and used fewer gateway requests, so it was retained.

Replaying the baseline ASR segments with snap distances of 0.75, 1.0, and 1.5 seconds put 21, 24, and 25 of 34 matched after-pause starts within 0.5 seconds. The 1.5-second default was retained. These checks measure agreement with supplied captions and do not establish word-level accuracy across the full file.

## D and automated checks

Issue #10 recorded browser checks for no-audio editing, a silent Job, and Retry with a fake gateway. Manual HTTP checks on the submission build returned 422 for a corrupt upload and a no-audio Generate request. A silent upload finished with zero Cues and “No speech detected.” A bad key and an unreachable gateway each failed at transcription with distinct messages, and the health endpoint remained responsive. After restoring the gateway, Retry completed the failed network Job under the original Job ID and produced a Cue. The current Docker suite uses real FFmpeg media and a fake AI gateway to cover corrupt uploads, silent and no-audio inputs, clear gateway errors, checkpoint reuse, and render output. See [issue #10](../.scratch/substudio-mvp/issues/10-failure-handling-sweep.md).
