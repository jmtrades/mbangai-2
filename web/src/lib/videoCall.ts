// Video call page (operator_ai/avatar_call.py, a page of its own at /video-call): programme members and the owner workspace only.
// The avatar is labelled as an AI on the page, always. This file holds the one place the person's name appears in menu copy, so it is
// exempt from the banned-name rule in scripts/check.mjs (the door bundle never imports it).
export const VIDEO_CALL = { href: "/video-call", label: "Video call with MBang", hint: "A short call with an AI avatar of MBang",
  menu: "Voice and video calls", menuHint: "Video or voice-only call with an AI avatar of MBang" };
