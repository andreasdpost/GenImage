# Ideas

Not implemented yet, just recorded.

## MiniMax H3: audio references for scenes (making an image sing)

The MiniMax H3 reference-to-video endpoint (`minimax-h3/reference-to-video`) accepts audio
files as references in addition to images and videos. This could make an image sing or
speak along with a recording, e.g. with a prompt like "The character sings along to the
reference audio". Whether the lip sync is good enough in practice is untested.

Rules according to the kie.ai docs:

- up to 3 audio files, each 2–15 s, at most 15 s in total
- audio cannot be used alone; at least one reference image or video is required
- audio is free; only the generated video duration is billed

Current state of the code:

- `MiniMaxH3Input.reference_audio_urls` exists and is validated and mapped.
- The scene parser does not know about audio references.
- `ReferenceUploader` and `FileUploadClient` are so far built for images only.

To do for scene support:

1. Allow audio files in `## References` (e.g. `mp3`, `wav`) with an alias.
2. Upload audio and pass the URLs in `reference_audio_urls`.
3. Have the planner check: MiniMax only, at least one image, duration and count limits.
4. Extend the dry-run output and the docs in `scene-format.md`.

The same applies to reference videos (`reference_video_urls`, up to 3 videos, max. 15 s in
total). The length of the reference videos counts toward the video duration, so the cost
estimate would need to be extended.
