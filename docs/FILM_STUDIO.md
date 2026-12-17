# Full video ads

Open Ads ops, select a business and open Film Studio. A chat request for a full video ad opens the same saved storyboard for review. Explicit requests for a single shot, a presenter, a script or a motion preview have separate flows.

## Workflow

1. Describe a commercial or supply 2–12 shots, one per line. Choose 6–60 seconds and a vertical, square or horizontal format. A supplied shot list needs 3–5 seconds per line. Animated scenes can be trimmed to two seconds in the editor.
2. Check the subject, setting, light and materials. That shared description goes into every generation request. Edit the hook, direction, caption position and closing action. Check both fonts, placement, entrance, size and accent colour. Save before uploading. Each saved title preview uses the export compositor.
3. Attach H.264 MP4 footage for exact products, people or demonstrations. Confirm rights to the uploads. Clips default to a centre crop and start at zero. Set the start in seconds and choose the crop focus for uploads. A long clip can supply multiple non-overlapping takes. Check warnings about enlarging low-resolution crops. Source audio is muted. Use an MP3, M4A or WAV mix at least as long as the film, optional English stock narration, or both. Files are limited to 40 MiB each.
4. Review costs. To check the look on one AI scene first, select the first missing shot only. Inspect each take for context, continuity, anatomy, physics and artifacts. A changed prompt, shared direction or caption placement can require new footage. Caption wording, scene order, title style and audio can change without replacing matching takes.
5. Review the final cut on the target placement before posting. It exports 1080×1920, 1080×1080 or 1920×1080 H.264 at 30 fps. Audio, when requested, is AAC. The editor never posts to an ad account.

## Animated stories

Select a client in AI chat. Try “Make a 34-second vertical 3D animated video with three fictional adult characters launching our fragrance. Start mid-argument, cut to a blind scent test, hold for a silent reaction and end with an invitation to try it.” Open **Review storyboard** in the reply. You can also choose **Animated story** in Film Studio.

A public TikTok link can supply framing, duration, an animation hint and caption start times. Describe the style and action in your brief. The planner does not watch the source, import its footage or reuse its dialogue. If the platform withholds metadata, the editor shows a notice. You can still set the format, shot lengths and speaking roles. Review starter outlines carefully when the writer is unavailable.

Edit each character’s look and choose a different English stock voice for each. Set a speaker and line per scene or choose **Silent** for a reaction. Select **Speak scene lines** and save to include dialogue. Voice generation is optional and priced at review. You can supply a rights-cleared recording instead. Each line starts with its shot. The editor flags lines too long for the shot and preserves pauses. Check mouth movement and character continuity visually. Neither is guaranteed across independent takes.

Use **Review render cost** to check the batch size and any voice estimate before confirming. When available, price the first missing shot alone to test a look. A short trim still orders a whole take. A partial order saves its scenes for review. Play a saved line in its scene before continuing. After the last batch, check the complete picture and mix before downloading the MP4.

## Art direction and quality review

A supported font in the confirmed brand kit takes priority. New concepts can reuse typography from the same client's recent project. The planner considers other headline choices in the same member's library to reduce repetition. It varies the suggested lighting, framing, reveal, title layout and entrance. There are 27 bundled typefaces with Latin coverage. The renderer tries a system font for missing glyphs. Always check names and non-Latin titles in the saved preview. Changes to type, colour and motion can reuse approved takes.

The scene check samples generated video for blank, frozen or near-duplicate takes within a film. Very still compositions can be flagged. Subtle defects can be missed. Check the actual footage, including product details, before approving more scenes. These checks cannot establish originality, conversion rates or performance at scale.

## Production dependencies and limits

- Each project is scoped by workspace, username and saved client. The tenant workspace owner can order films. Platform owners and coaches can use the platform studio. Confirmed public fields inform the writer. Where enabled, the writer uses relevant private course notes and matching cached market patterns. A starter outline indicates limited planning. No background model training takes place.
- The studio uses the existing media approval, creative job, quality review and ledger path. Member orders can draw both Studio Video units and workspace credits. The order confirms a bounded batch. Each delivered scene is separate even if the final edit stops. Review current allowance and any pending jobs before retrying. A paused single job may resume after a credit top-up. No motion fallback is requested.
- Keep the configured data directory persistent. Film Studio stores projects in film-studio/orders.db and uploads and final exports in film-studio under each project ID. Generated takes depend on the existing creative job history and creative files. The library lists the 100 latest projects for the selection. Removing a local clip or soundtrack retires that upload after the edit saves. Plan storage retention, backup and account removal for all these paths.
- FFmpeg, FFprobe, Pillow, TrueType fonts, H.264 and AAC support are required for full finishing. The renderer uses an in-process background thread and revision checks. A restart can interrupt a film. After 40 minutes without an update the editor makes it reviewable again. Check provider history for uncertain or pending jobs. Concurrent exports, multi-instance deployments and large sustained workloads require load and recovery testing before expansion.
- Run tests/test_film_studio.py and tests/test_film_story.py with the repository test environment. The provider integration test uses synthetic test footage and substitutes vendor I/O. Before release, verify live text and narration permissions, cost receipts, a single paid clip, a resumed multi-scene order, manual quality review and final export on a staging workspace. Also test a cold start with the production image.
