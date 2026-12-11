# Video pipeline

Builds `build/video/blast-radius-demo.mp4` (1920×1080, H.264/AAC, about 1:52) from versioned inputs.

| Step | Command (repo root) | Output |
|---|---|---|
| Narration | `python docs/video/make_audio.py` | `build/video/audio/*.mp3` (Amazon Polly, generative voice "Matthew"; needs AWS credentials, costs a few cents) |
| Footage | `PW_CHROMIUM=/usr/bin/chromium-browser NODE_PATH=frontend/node_modules node docs/video/record.cjs [scene-id]` | `build/video/clips/*.webm` (Playwright, 1920×1080) |
| Assembly | `python docs/video/build_video.py` | final MP4, `captions.srt`, `captions.ass` |

- `scenes.json` holds the narration per scene. Each scene's clip is as long as its narration plus
  0.35 s before and 0.65 s after; `record.cjs` paces the clicks inside that window.
- Demo scenes run against `base_url` (the live read-only deployment). Each scene starts from a fresh
  browser context, so state never leaks between scenes; setup clicks before the scene start are
  trimmed away.
- On-screen additions are a cursor dot (Playwright videos do not show the pointer) and short callouts
  that describe the Cypher behind the view. They are drawn in the page, not edited in.
- Captions are the narration text, timed per sentence in proportion to its length within the clip.
- Audio is loudness-normalized to -16 LUFS.
