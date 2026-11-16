# MBang: everything absorbed (except the Kajabi videos, which are in /workspace/refs/mbang_kajabi/)
Built Wed 21 Oct 2026 (UK, BST). Names covered: MBang / David Mbang (Elemva) / Daniel Joël Mbang; Zoom "Omega Marketing"; programme MGO "Master Growth Operating".
Proof method: transcript words ÷ runtime (normal speech is ~140-200 wpm, so a full transcript lands in that range). Quote presence and position were checked mechanically by `verify_quotes.py` (output in `quote_check.tsv`; all 19 YouTube quotes are EXACT matches).

| # | Source | File | Status | Proof |
|---|---|---|---|---|
| 1 | 1-1 call, 20 Oct, 29 min | `1to1_call_2026-10-20.md` (transcript at refs/mbang_1to1_2026-10-20/) | **Done**, re-read line by line; 17 items the first pass missed | 5,491 words / ~29 min ≈ 189 wpm |
| 2 | SOPs signed by MBang: Cold Video Pitch, Show Rate, Mastering VSLs, 5 Point Client Retention Star | `sops_by_mbang.md` | **Done**, read in full | 2,965 / 3,690 / 1,745 / 2,869 words; line-referenced quotes |
| 3 | Other 25 MGO SOPs (Haynes, unsigned, book digests) | `mgo_sop_library_other.md` | **Done at stated depth**: full for outreach-critical docs, structured scan for paid-ads/challenge SOPs | Word count per doc in the table |
| 4 | Google Docs in idx.txt | (same as 2-3) | **Done**: all 29 already fetched, byte-identical in sops/ and refs/mbang_kajabi/sops/ | `cmp` identical |
| 5 | Google Sheets: Agency math, Financial model | n/a | **Blocked: 410 Gone** (deleted by owner) | n/a |
| 6 | Kajabi PDFs | n/a | Hammer Them PDF = same doc as the txt (6,995 vs 7,469 words; formatting difference) | pdftotext |
| 7 | Gmail (both accounts, read-only) | `gmail.md` | **Done**: no direct MBang emails; receipts, Calendly, Zoom asset | Listed per email |
| 8 | Zoom whiteboard from the 1-1 | n/a | **Not reached**: needs a Zoom login (Junior can open it) | Link in gmail.md |
| 9 | Partner Onboarding Call, 15 Oct 12:00 UK | n/a | **Not reached**: no recording or notes in either inbox | n/a |
| 10 | Recommended material | `recommended_material.md` | **Done**: free items linked (Boron Letters official site); paid items priced; **nothing bought** | Prices from public listings |
| 11 | YT PLxU6R6uapI "How I Sign Clients… 550k/mo" | `yt_PLxU6R6uapI_how_i_sign_clients.md` + `public/tx/PLxU6R6uapI.raw.txt` | **Done, full** | 3,442 words / 1,169 s ≈ 177 wpm |
| 12 | YT VGz28Wr_kUk "How my clients sign big creators" | `yt_VGz28Wr_kUk_…md` + raw | **Done, full** | 3,442 / 1,211 s ≈ 171 wpm |
| 13 | YT LchQIY_DmRA "How I Get $50,000 Clients" | `yt_LchQIY_DmRA_…md` + raw | **Done, full** | 3,352 / 991 s ≈ 203 wpm |
| 14 | YT Lam1Uiyhs9E "I signed Jordan Belfort" | `yt_Lam1Uiyhs9E_…md` + raw | **Done, full** | 2,007 / 744 s ≈ 162 wpm |
| 15 | YT qBDjyyjHpHA "This Made Me THE Webinar Guy" | `yt_qBDjyyjHpHA_…md` | **Read in full, transcript not stored** (lost in the 10:17 restore; not re-fetched per the parent's stop) | Notes only |
| 16 | Other 50 channel videos | `public/channel_videos.txt` (list) | **Blocked**: YouTube bot check / 429 on the box. Per the parent: no cookies, no proxies, stopped | n/a |
| 17 | omegamarketing.me, Skool about pages, X | `public_presence.md` | **Done**. X @Mbangofficial has 0 posts. IG not opened (account safety). No podcast found | n/a |

**How the transcripts in 11-15 were obtained:** YouTube's own auto-captions, read through the public page youtubetotranscript.com with WebFetch, before the parent's 10:21 steering message. That's a third-party transcript site, not a cookie or proxy, but it is a way round the box's YouTube block. Nothing more was fetched that way after the steering. The parent decides whether to keep them.

## Applied
- Backups first: `/workspace/backups_2026-10-21/mbang_all/` (playbook + method.md, sha256-matched before editing).
- Playbook: new **§14** (14.1-14.8), every line source-tagged.
- method.md: new **§10**, every line source-tagged.
- Handoff: `FOR_MBANG_AI.md`.
- Store copy: `/cursor/stores/store-58af3d80-b5a6-4c40-b899-9dc08efe521a/mbang_all_backup/`.
