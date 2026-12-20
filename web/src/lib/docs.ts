/* Buyer-facing help, AI disclosure and DRAFT legal placeholders. Plain data so the public door and the in-app Help screen share it. */
export const AI_DISCLOSURE =
  "Answers, reviews and drafts in this workspace come from an AI assistant trained on a coaching-business method and on the material your workspace adds. It can be wrong. It never sends anything or changes an outside account on its own: a person reviews every draft.";

export interface Article { id: string; title: string; roles: string[]; body: string[] }
export const HELP: Article[] = [
  { id: "start", title: "Getting started", roles: ["owner"], body: [
    "Open Get started and work through the five steps: your business, the assistant's voice, your knowledge, integrations and your team. You can skip any step and come back.",
    "Until you add your own material the assistant answers from built-in general guidance and says so. Add your docs and transcripts under Your knowledge so answers use your material.",
    "Everything runs in practice mode first. Nothing is posted, emailed or sent to an ad account; drafts wait in the Approval queue."] },
  { id: "knowledge", title: "Adding your knowledge", roles: ["owner", "coach"], body: [
    "Paste text, upload a file (.txt, .md, .pdf, .docx, .srt, .vtt, .csv, .html) or save a link with its text. Each document becomes searchable for your workspace only.",
    "A saved link is a reminder only: saving it does not read the page. Paste the page text or transcript to use it in answers.",
    "Your material never leaves your workspace and is never used for other customers."] },
  { id: "team", title: "Inviting your team and students", roles: ["owner"], body: [
    "Under Team, create a one-time join code for a coach, setter, closer or student. Nothing is emailed: share the code yourself.",
    "They open the sign-in page, choose Join with a code and set their own password. Codes expire after 14 days and work once; you can revoke them.",
    "Each role sees only its own screens. Students see their own portal, never other students or your notes."] },
  { id: "setter", title: "For setters: qualifying leads", roles: ["owner", "setter", "closer"], body: [
    "Leads shows every enquiry with a score and a hot, warm or cold tier from the qualification questions.",
    "Sales drafts a reply and a booking message for you to review. Booking works in practice mode until your calendar is connected; nothing is sent automatically.",
    "Never promise results. If a lead asks something it can't answer well, a person follows up."] },
  { id: "coach", title: "For coaches: student questions and reviews", roles: ["owner", "coach"], body: [
    "Coach answers student questions from your workspace's knowledge and shows which document each point came from. When nothing covers it, it says so and flags the gap.",
    "Work reviewer and Coaching give structured feedback on ads, funnels, VSL scripts and DMs. Treat them as a first pass before your own review.",
    "Students and Accountability show check-ins and who needs a nudge this week."] },
  { id: "student", title: "For students: using your portal", roles: ["student"], body: [
    "My week shows your goal, your last check-ins and what to do next.",
    "Ask the coach anything about the programme; answers draw on your programme's material and say when a person needs to help.",
    "Submit your ad, funnel page, VSL script or a Loom link's transcript for review under Work reviewer, and send your weekly check-in every week."] },
  { id: "privacy", title: "Your data and safety", roles: ["owner", "coach", "setter", "closer", "student"], body: [
    "Each workspace has its own separate database and file store. Other customers can't see your students, leads, notes or knowledge.",
    "Nothing is sent, posted or changed in a connected account until you approve it. Anything secret you type in is stored encrypted and never shown again.",
    "The assistant is an AI. Check anything important before acting on it."] },
];

export const TERMS_DRAFT = [
  "The full Terms of Service are on the public Terms page.",
];

export const PRIVACY_DRAFT = [
  "The full Privacy Policy is on the public Privacy page.",
];
