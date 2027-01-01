import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { assistantProse } from "../src/lib/scrub.ts";
import ts from "typescript";

const src = file => readFileSync(new URL("../src/" + file, import.meta.url), "utf8");

test("no transcript tails or editing instructions in saved copy", () => {
  const text = assistantProse('Check the next step. Use verified details.\n- "…3. [2:15–4:05] Private notes');
  assert.match(text, /next step/);
  assert.doesNotMatch(text, /2:15|Private notes|verified details/);
  assert.doesNotMatch(assistantProse("Offer:** Apex Summit"), /\*\*/);
  assert.equal(assistantProse("- **Offer:** Apex Summit"), "- **Offer:** Apex Summit");
});

test("personalisation gaps leave no stranded prepositions", () => {
  const text = assistantProse("Hi [Clinic Owner's First Name], it's _(add your name)_ from _(add your company)_. We help practices in _(add your city)_ get bookings.");
  assert.match(text, /practices get bookings/);
  assert.doesNotMatch(text, /from\s*\.|owner's|_\(add/i);
});

test("Diagnostic formats money using the chosen unit", () => {
  const source = src("views/Diagnostic.tsx");
  const fn = source.match(/^const money = .+$/m)[0];
  const money = new Function(ts.transpile(fn, {target:ts.ScriptTarget.ES2021}) + ";return money")();
  assert.equal(money(30, "£"), "£30.00");
  assert.equal(money(30, "€"), "€30.00");
  assert.match(source, /money\(a.your_target, currency\)/);
});

test("workspace chosen from the link scopes drafts, objections and chat", () => {
  assert.match(src("components/ClientScope.tsx"), /get\("client"\)/);
  for (const file of ["views/Practice.tsx", "components/VslFunnelCard.tsx"]) {
    assert.match(src(file), /<ClientScope/);
    assert.match(src(file), /for_client: client/);
  }
});

test("search follows the next page and stale polling cannot leave the message running", () => {
  const view = src("views/Agent.tsx");
  assert.match(view, /p.set\("offset", String\(page.next_offset\)\)/);
  assert.match(view, /if \(\+\+reads >= 20\) stale\(\)/);
  assert.match(view, /status: ended \? "done" : "error"/);
});

test("unsupported outcomes leave grammatical sentences and CSV measurements remain", () => {
  for (const [raw, expected] of [
    ["This will return 3-5x your investment.", "This will help you measure the return on your spend."],
    ["Our system returns 3–5x on ad spend.", "Our system helps you measure the return on your spend."],
    ["You'll be pain free within 12 weeks.", "You'll work toward progress you can track."],
    ["You will be [a result you can prove].", "You will work toward progress you can track."],
    ["Get 37% more bookings.", "Get a simpler path from enquiry to booking."],
    ["Hit an extra £10k/month in revenue.", "Track changes in revenue."],
    ["Our CSV shows 6.25x ROAS.", "Our CSV shows 6.25x ROAS."],
  ]) assert.equal(assistantProse(raw), expected);
});

test("missing names and locations remove the whole introduction without damaging links", () => {
  const link = "[Open the preview](/s/abc)";
  for (const intro of ["Hi [Clinic Owner's First Name], it’s [Your Name] from [Your Company].",
    "This is [First Name],", "I'm [Your Name / Company]!"]) {
    assert.equal(assistantProse(intro + " We help practices in [your city] get bookings. " + link), "We help practices get bookings. " + link);
  }
  assert.equal(assistantProse("It's [Your Name]"), "");
});

test("standard drafts and example labels read naturally", () => {
  assert.equal(assistantProse("Use a template for your emails."), "Use an example for your emails.");
  assert.equal(assistantProse("A template for emails"), "An example for emails");
  assert.equal(assistantProse("Template: Discovery call script"), "Example: Discovery call script");
  assert.equal(assistantProse("Templates for outreach"), "Examples for outreach");
  assert.equal(assistantProse("This is the built-in template, not an AI draft"), "Standard draft (no credits used)");
  assert.match(assistantProse("Here is a first message for Jane, from the built-in template, not AI (AI is paused):"), /as a standard draft \(no credits used\)/);
});

test("Diagnostic starts from the workspace currency and honours explicit symbols", () => {
  const source = src("views/Diagnostic.tsx");
  const fn = source.match(/^const diagnosticCurrency = .+$/m)[0];
  const currency = new Function(ts.transpile(fn, {target:ts.ScriptTarget.ES2021}) + ";return diagnosticCurrency")();
  for (const [key, value] of [["GBP","£"], ["EUR","€"], ["£","£"], ["USD","$"], [undefined,"$"]]) {
    assert.equal(currency(key), value);
  }
  assert.match(source, /diagnosticCurrency\(me.currency\)/);
  assert.match(source, /diagnosticCurrency\(input.currency \|\| currency\)/);
});

test("v18 visible prose changes without rewriting destinations or real introductions", () => {
  for (const s of [
    "Not sure where it's from. See [the guide](/s/abc).", "I'm from Leeds, [Open](/s/a)",
    "Yes it's from your brief. [Open](/s/a)", "[Your Name](https://x.com)",
    "[Open](https://mbangai.com/s/email-templates/watch)", "Your page: [Open the preview](/s/email-templates)",
    "https://mbangai.com/s/template-clinic/download.zip", "/api/assistant/sites/template/zip"
  ]) assert.equal(assistantProse(s), s);
  assert.equal(assistantProse("Use a template"), "Use an example");
  assert.equal(assistantProse("Build 3 SOPs for onboarding."),"Build 3 processes for onboarding.");
  assert.doesNotMatch(assistantProse("Use the Jeremy Haynes method. As covered in Module 3 Lesson 4 [2:15-4:05], use the Cuban Link method."), /Haynes|Cuban|Module|Lesson|2:15/);
});

test("v18 no broken intro, merge tags, unsupported outcomes or blank instructions", () => {
  for (const s of [
    "Hi [Name], I'm [Your Name], from [Company Name]. We help gyms.",
    "Hi [Prospect's First Name] — it's [Your Name] at [Business Name]; we help dentists.",
    "Dear [First Name], it's [Your Name] from [Your Company].",
    "Write: I'm [Your Name] and I help clinics.", "Price: [Proof placeholder] and [a result you can prove]",
    "Subject: Quick idea for {{company_name}}\n\nHey {{first_name}}, saw your site.",
    "Send them to [Booking Link] or call [Phone Number] to book with [Your Name].",
    "Step 1: [Insert your main offer here]. Step 2: Add [Client Name] case study.",
    "Lose 20 pounds in 6 weeks without dieting.", "Make $10k/month in your first 90 days.",
    "We can deliver 5x ROI.", "We become [a result you can prove] partners.",
    "Clients typically see a 4x return on ad spend within 60 days.", "Our system will 3x your revenue in 90 days.",
    "Guaranteed to double your bookings in 30 days or your money back."
  ]) {
    const text = assistantProse(s).trim();
    if (!s.startsWith("Dear")) assert.ok(text);
    assert.doesNotMatch(text,/\[|\{\{|^\.|^—|: and|Dear ,|with \.|\dx|10k|pounds|money back|a a |spend ROI|track partners|^In (?:your|6)/);
  }
  assert.equal(assistantProse("Our CSV shows 6.25x ROAS."),"Our CSV shows 6.25x ROAS.");
});

const runFn = (file, name) => {
  const line = src(file).split("\n").find(l=>l.startsWith("const "+name+" = ") || l.startsWith("export const "+name+" = "));
  return new Function(ts.transpile(line.replace(/^export /,""),{target:ts.ScriptTarget.ES2021})+";return "+name)();
};
test("v18 currencies, reports and ad display", () => {
  const unit = runFn("views/Diagnostic.tsx","diagnosticCurrency");
  for(const [code,symbol] of Object.entries({GBP:"£",AUD:"A$",CAD:"C$",NZD:"NZ$"})){
    assert.equal(unit(code),symbol);
    assert.equal(unit(symbol),symbol);
  }
  const metric = runFn("components/OpsKit.tsx","metricWords");
  assert.equal(metric("month_to_date.ad_spend"),"Month-to-date ad spend");
  assert.equal(metric("rolling_90d.cash_per_client"),"90-day cash per client");
  assert.match(src("components/OpsKit.tsx"),/TIME_KEYS.*_ts/);
  assert.match(src("views/OpsClients.tsx"),/booked_calls/);
  const adText=runFn("components/BuildPanel.tsx","adText");
  assert.equal(adText("_Headline_\\nNext"),"Headline\nNext");
  assert.match(src("components/BuildPanel.tsx"),/setBusy\(true\).*setDoc\(null\)/);
  const brief = src("components/AdClient.tsx").match(/function briefFor[^]*?\n\}/)[0];
  const fn=new Function(ts.transpile(brief,{target:ts.ScriptTarget.ES2021})+";return briefFor")();
  assert.equal(fn({offer:{user:"Offer: Offer: Rehab in Leeds"}}),"Offer: Rehab in Leeds");
});

test("v18 workspace and screen controls", () => {
  const view=name=>src("views/"+name+".tsx");
  for(const screen of ["Studio","Memory","Deck"]) assert.match(view(screen), /ClientScope.*scope.client/);
  assert.match(view("Memory"),/ClientCard/);
  assert.doesNotMatch(view("Deck"),/Based on:|AI pass:|b.cite/);
  assert.match(view("Autopilot"),/cur \+ "20\/day/);
  assert.match(src("App.tsx"),/"brand-kit": \["brand"\]/);
  assert.match(view("Help"),/list.length\} guides/);
  assert.doesNotMatch(view("Help")+src("lib/docs.ts"),/I'm stuck button|Everything runs in practice mode first/);
  assert.match(view("Queue"),/MBang AI/);
  assert.match(view("Queue"),/body\[start-1\]/);
  assert.match(view("Flows"),/border border-border.*fl-new/);
  assert.match(view("Flows"),/Badge> · .*nobody enrolled/);
  for(const screen of ["MyChannels","Actions","Settings","OpsMoney"]) assert.match(view(screen),/connections/i);
  assert.match(src("components/SimpleMenu.tsx"), /key: "autopilot"/);
  assert.match(src("components/liveops.tsx"),/Log your first check-in/);
  assert.doesNotMatch(view("Practice"),/Your offer isn't on your profile/);
  assert.match(view("Deliverables"),/it.skill.replace/);
  assert.match(view("Agent"),/x.submissions \?/);
  assert.match(view("Office"),/weekday.*pulse/);
});

test("v19 claims, sources and integrations leave neighbouring copy and links intact", () => {
  for (const bad of ["ChatGPT", "chat gpt", "GPT-4", "Claude", "Grok", "Higgsfield", "GoHighLevel",
    "Lose 20lbs in 30 days", "Drop 8 kg in 4 weeks", "Earn $25,000 a month in 60 days",
    "Pull in CAD 5,000 per week", "Generate €50k in 90 days", "Cure your back pain permanently",
    "Reverse diabetes", "pain-free, stable knees in 8 weeks", "100% guaranteed results",
    "Get 8-12 extra high-quality referrals every month", "9 times out of 10", "without surgery, injections or endless physio visits",
    "at 0:13:46", "(12:30–14:00)", "lines 23-29", "AI writer is paused", "No sources cited.", "built-in template"]) {
    for (const url of ["https://mbangai.com/s/chatgpt/template-preview", "https://www.mbangai.com/api/assistant/sites/demo/download.zip"]) {
      const body = assistantProse(bad + ". Review this step. [Open](" + url + ")");
      assert.ok(body.endsWith("Review this step. [Open](" + url + ")"), body);
      assert.ok(!body.split("Review this step")[0].toLowerCase().includes(bad.toLowerCase()), body);
    }
  }
  assert.equal(assistantProse("Meet at 12:30 pm."), "Meet at 12:30 pm.");
  assert.match(src("views/Agent.tsx"), /d.skill === "sop" \? "Process guide"/);
});

test("v19 slot families and broken introductions", () => {
  for (const slot of ["[Clinic Name]", "[Prospect Name]", "[Agency Name]", "[Offer Name]", "[CTA LINK]",
    "[CALENDAR LINK]", "[CASE STUDY]", "[TESTIMONIAL]", "[First Name]", "<your name>", "<business name>",
    "<booking link>", "[your story here: details]", "[your client's real story: details]", "Hi [Name], this is from ."]) {
    const out = assistantProse(slot + "\nKeep this sentence.");
    assert.ok(out.includes("Keep this sentence."));
    assert.doesNotMatch(out, /\[|<|this is from\s*\./i);
  }
  assert.equal(assistantProse("Show [Proof placeholder] before the CTA."), "Show a verified client example before the CTA.");
  assert.equal(assistantProse("[Your Name](https://x.com)"), "[Your Name](https://x.com)");
});

test("v19 scheduling keeps local clock times", () => {
  for (const when of ["Every day at 08:00", "Friday at 16:00", "Meet at 12:30 PM"])
    assert.ok(assistantProse(when).includes(when));
});

test("v19 non-deadline goals remain distinct from promises", () => {
  const aim = "I help dads lose 20lbs without living in the gym.";
  assert.equal(assistantProse(aim), aim);
  assert.doesNotMatch(assistantProse("I help dads lose 20lbs in 30 days."), /20lbs/i);
});
