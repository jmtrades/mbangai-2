# Full video ads

Open Ads ops, select a business and open Film Studio. A chat request for a full video ad opens the same saved storyboard for review. Explicit requests for a single shot, a presenter, a script or a motion preview have separate flows.

## Workflow

1. Describe a commercial or supply 2–12 shots, one per line. Choose 6–60 seconds and a vertical, square or horizontal format. Each scene uses 3–5 seconds. The shot list has to fit the duration.
2. Check the subject, setting, light and materials. That shared description goes into every generation request. Edit the hook, direction, caption position and closing action. Save before uploading. Each saved title preview uses the export compositor.
3. Attach H.264 MP4 footage for exact products, people or demonstrations. Confirm rights to the uploads. Source clips are centre-cropped, start at zero and play without their original audio. Use an MP3, M4A or WAV mix at least as long as the film, optional English stock narration, or both. Files are limited to 40 MiB each.
4. Review costs. To check the look on one AI scene first, select the first missing shot only. Inspect each take for context, continuity, anatomy, physics and artifacts. A changed prompt, shared direction or caption placement can require new footage. Caption wording, scene order, title style and audio can change without replacing matching takes.
5. Review the final cut on the target placement before posting. It exports 1080×1920, 1080×1080 or 1920×1080 H.264 at 30 fps. Audio, when requested, is AAC. The editor never posts to an ad account.

## Production dependencies and limits

- Each project is scoped by workspace, username and saved client. The tenant workspace owner can order films. Platform owners and coaches can use the platform studio. Confirmed public fields inform the writer. Where enabled, the writer uses relevant private course notes and matching cached market patterns. A starter outline indicates limited planning. No background model training takes place.
- The studio uses the existing media approval, creative job, quality review and ledger path. Member orders can draw both Studio Video units and workspace credits. The order confirms a bounded batch. Each delivered scene is separate even if the final edit stops. Review current allowance and any pending jobs before retrying. A paused single job may resume after a credit top-up. No motion fallback is requested.
- Keep the configured data directory persistent. Film Studio stores projects in film-studio/orders.db and uploads and final exports in film-studio under each project ID. Generated takes depend on the existing creative job history and creative files. The library lists the 100 latest projects for the selection. Removing a local clip or soundtrack retires that upload after the edit saves. Plan storage retention, backup and account removal for all these paths.
- FFmpeg, FFprobe, Pillow, TrueType fonts, H.264 and AAC support are required for full finishing. The renderer uses an in-process background thread and revision checks. A restart can interrupt a film. After 40 minutes without an update the editor makes it reviewable again. Check provider history for uncertain or pending jobs. Concurrent exports, multi-instance deployments and large sustained workloads require load and recovery testing before expansion.
- Run tests/test_film_studio.py with the repository test environment. The provider integration test uses synthetic test footage and substitutes vendor I/O. Before release, verify live text and narration permissions, cost receipts, a single paid clip, a resumed multi-scene order, manual quality review and final export on a staging workspace. Also test a cold start with the production image.
