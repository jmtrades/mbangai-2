# Real two-way voice and video calls: the route, and what it still needs

Checked 2026-11-09 against the sources at the bottom. Re-check the SDK signatures and any pricing before building on this: I read the docs and the example, and ran nothing against a real server.

## What calls are today

Turn-taking over HTTP with barge-in, using the local speech engine. The video call shows the member's own camera locally and a labelled AI tile. That is **not** a video call, and `capabilities()` says so.

## Options compared

| Route | Two-way A/V | Agent on video | Cost to start | Lock-in | Verdict |
|---|---|---|---|---|---|
| **Self-hosted LiveKit** (server plus Python worker) | Yes, WebRTC | Worker publishes its own video track from frames we render | Open source (Apache 2.0); you pay for the host | Low: our provider interface sits in front | **Chosen** |
| Raw WebRTC (aiortc or our own SFU) | Yes | Possible | Free | None, but we'd own TURN, scaling and browser quirks | Too much to own |
| Hosted media services and avatar APIs | Yes | Yes, often an avatar | Paid per minute | Higher | Not activated. Paid activation isn't authorised, and an avatar isn't mandatory |
| Zoom, Meet, Teams | n/a | n/a | n/a | n/a | **Not claimed.** Stays unsupported |

## How the agent appears on video

The worker renders a plain labelled frame (the words "AI", the current caption) and pushes it through `rtc.VideoSource` and `LocalVideoTrack` to `publish_track`. It's a real remote track that the member's browser receives. It isn't a likeness of anyone. No teacher voice or face is cloned, and the default voice is plainly an AI voice.

## Where each rule lives

Whichever provider carries the media, the same code decides:

- `operator_ai/call_media.py::MediaSession`: barge-in, minute cap, camera frames need the video consent and are dropped, nothing stored.
- `operator_ai/member_call.py::act`: a request made on a call goes through `agent.post`, the same pipeline as chat, so the same approvals, consent, cost limits and no-replay rules apply. Saying "approve" on a call approves nothing.
- `operator_ai/call_media.py::LiveKitRoute.join_token`: one token, one call, one member, ten minutes.

## Minimum dependency packet (nothing here is done; each needs the owner)

1. A host you run with public UDP, plus TURN. Linux, sized from `scripts/load_mix.py`. **Paid hosting: your decision.**
2. `pip install livekit livekit-api` on the host and `npm i livekit-client` in `web/`. **Installs need approval.**
3. A server key and secret in the workspace vault. Never pasted into chat, logs or a prompt.
4. Linux STT and TTS: `LinuxLocalAdapter` exists, but it hasn't been run on a Linux host in this evidence.
5. Vision (the agent seeing the member's camera): sending frames to a model is a paid call. **Off until separately approved and funded.**
6. A real browser test with real devices, then real measured latency.

## What's proved, and what isn't

| Claim | Level |
|---|---|
| Duplex rules, barge-in, cap, camera refusal, token scoping | CONTROLLED: placeholder frames, nobody heard anything |
| On-call requests through the chat pipeline | CONTROLLED: run through the real pipeline with no real provider |
| A human hearing the agent, or seeing a remote track | **BLOCKED** on items 1 to 3 |
| Full duplex, agent on video, agent sees the member | `capabilities()` reports False. Their strict xfails stay until a real run |
| MemberCall screen with real microphone and camera in a browser | **BLOCKED**: needs real devices |

## Sources

- [LiveKit docs: publishing camera and microphone](https://docs.livekit.io/transport/media/publish/)
- [LiveKit docs: agents, images and video](https://docs.livekit.io/agents/multimodality/vision/video.md)
- [LiveKit agents example: video-publisher.py](https://cdn.jsdelivr.net/gh/livekit/agents@main/examples/primitives/video-publisher.py)
- [livekit/agents on GitHub](https://github.com/livekit/agents)
- [livekit-server v1.13.2 module page](https://pkg.go.dev/github.com/livekit/livekit-server@v1.13.2)
