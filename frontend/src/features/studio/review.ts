export type Vocabulary = { skills: Record<string, string[]>; cities: Record<string, string> };
export const levels = ["Required", "Preferred", "Optional", "Negated", "Uncertain"] as const;
export type Level = typeof levels[number];
export type Requirement = { skill: string; level: Level; duration: boolean };
export type Fields = { title: string; seniority: string; location: string; mode: string; pay: string };
export type Span = { start: number; end: number; label: string };
export type Suggestion = Span & { replacement: string; reason: string };
export type DocumentText = { text: string; role_brief: string; intake: string; memo: string };
export const blank: DocumentText = { text: "", role_brief: "", intake: "", memo: "" };
export const example = [
  "Data Analyst", "Location: Bengaluru", "Hybrid", "Required: SQL, Python and Tableau.",
  "Preferred: Power BI.", "Preferred: Power BI.", "Optional: Excel.",
  "Kubernetes experience is not required.", "Pay basis: annual base salary.",
].join("\n");

const negative = /\b(?:not (?:strictly )?(?:required|necessary|needed|mandatory|essential|expected|a requirement)|no need for|no .{0,60}(?:required|needed|experience)|without|do(?:es)?(?: not|n't) require|not a must|unnecessary|never required)\b/i;
const duration = /\b(?:\d+(?:\s*[-–]\s*\d+)?\+?|one|two|three|four|five|six|seven|eight|nine|ten)\s*[- ]?(?:years?|yrs?|months?)\b/i;
const cues: [Level, RegExp][] = [
  ["Optional", /\b(?:optional|not essential but welcome)\b/i],
  ["Preferred", /\b(?:preferred|preferably|desirable|a plus|nice[ -]to[ -]have|bonus)\b/i],
  ["Required", /\b(?:must|requires?|required|requirements?|mandatory|essential|need(?:ed)?|minimum qualifications)\b/i],
];
const arrangement = /\b(remote|hybrid|on[- ]?site|work from home|in[- ]office)\b/gi;
const ranks = /\b(junior|entry[- ]level|mid[- ]level|senior|lead|principal|staff|intern|sr\.?|jr\.?)\b/gi;
const pay = /\b(hourly|monthly|annually|annual|yearly|per (?:hour|month|year|annum)|lpa|base (?:salary|pay)|ctc|compensation|salary|pay basis)\b|[₹$€£]/i;
const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
function matcher(terms: string[]) {
  return new RegExp("(?<![\\p{L}\\p{N}+#])(?:" +
    terms.sort((a, b) => b.length - a.length).map(escaped).join("|") + ")(?![\\p{L}\\p{N}+#])", "giu");
}
export function sensitive(text: string) {
  return /[\w.+-]+@[\w.-]+\.[a-z]{2,}|\+?\d(?:[(). -]*\d){8,14}\b|(?:https?:\/\/|www\.)\S+/i.test(text);
}
function classify(text: string, heading: Level): Level {
  if (negative.test(text)) {
    const rest = text.replace(negative, "");
    return cues.some(([, re]) => re.test(rest)) ? "Uncertain" : "Negated";
  }
  if (/\b(?:no|not|never|either|or|unless)\b/i.test(text)) return "Uncertain";
  const matches = cues.filter(([, re]) => re.test(text));
  return matches.length > 1 ? "Uncertain" : matches[0]?.[0] ?? heading;
}
export function review(text: string, vocab: Vocabulary) {
  const aliases = new Map<string, string>();
  for (const [name, forms] of Object.entries(vocab.skills)) {
    for (const form of [name, ...forms]) aliases.set(form.toLowerCase(), name);
  }
  const skills = matcher([...aliases.keys()]);
  const cities = matcher(Object.keys(vocab.cities));
  const spans: Span[] = [];
  const suggestions: Suggestion[] = [];
  const terms = new Map<string, Requirement>();
  const fields: Fields = { title: "", seniority: "", location: "", mode: "", pay: "" };
  const warnings = new Set<string>();
  const lines = new Set<string>();
  let heading: Level = "Uncertain";
  function field(name: keyof Fields, value: string, start: number, raw: string) {
    spans.push({ start, end: start + raw.length, label: name });
    if (!fields[name]) fields[name] = value;
    else if (!fields[name].split(" / ").some(v => v.toLowerCase() === value.toLowerCase())) {
      warnings.add(`Multiple ${name} values. Confirm which applies before using this draft.`);
      if (fields[name].length < 180) fields[name] += " / " + value;
    }
  }
  for (const row of text.matchAll(/[^\n\r]+/g)) {
    const line = row[0].trim();
    if (!line) continue;
    const offset = row.index + row[0].indexOf(line);
    const key = line.toLowerCase().replace(/\s+/g, " ");
    const duplicate = lines.has(key);
    if (duplicate && line.length > 4 && !line.endsWith(":")) {
      suggestions.push({ start: offset, end: offset + line.length, label: "Repeated line",
        replacement: "", reason: "This exact wording already appears above. Keep it if the repetition is intentional." });
    }
    lines.add(key);
    const title = line.match(/^(?:job title|title|role)\s*:\s*(.+)/i);
    if (title || (!fields.title && lines.size === 1 && line.length < 110 && !pay.test(line) && !duration.test(line) &&
        !/[:!?]|\b(?:required|preferred|optional|must|not|skills?|requirements?|location)\b/i.test(line))) {
      const value = title?.[1] ?? line;
      field("title", value, offset + line.indexOf(value), value);
    }
    const place = line.match(/^(?:location|city|based in|office)\s*[:–-]\s*(.+)/i);
    if (place) field("location", place[1], offset + line.indexOf(place[1]), place[1]);
    else for (const match of line.matchAll(cities)) {
      field("location", vocab.cities[match[0].toLowerCase()], offset + match.index, match[0]);
    }
    for (const m of line.matchAll(ranks)) {
      const value = m[0].toLowerCase().replace(/^sr$/, "senior").replace(/^jr$/, "junior");
      field("seniority", value, offset + m.index, m[0]);
    }
    for (const m of line.matchAll(arrangement)) {
      if (/\b(no|not|non)[ -]$/i.test(line.slice(0, m.index))) {
        warnings.add("A work arrangement is negated. Verify the permitted arrangement.");
        continue;
      }
      field("mode", /remote|home/i.test(m[0]) ? "remote" : /hybrid/i.test(m[0]) ? "hybrid" : "onsite", offset + m.index, m[0]);
    }
    if (pay.test(line)) field("pay", line, offset, line);
    if (/^(?:required(?: skills)?|requirements?|must[ -]haves?|preferred(?: skills)?|nice[ -]to[ -]have|optional(?: skills)?|minimum qualifications)\s*:?$/i.test(line)) {
      heading = classify(line, "Uncertain");
      continue;
    }
    if (/^[^:]{1,60}:$/.test(line) || /^(?:about|benefits|responsibilities|what we offer|the role)\b/i.test(line)) heading = "Uncertain";
    let cursor = 0;
    const breaks = /[;!?]|\.(?=\s|$)|\b(?:but|however|whereas)\b|(?<=\b(?:required|preferred|optional|mandatory|needed))\s*(?:,|\band\b)|,\s*(?=(?:required|preferred|optional|not required)\s*:)|$/gi;
    for (const stop of line.matchAll(breaks)) {
      const base = cursor;
      const part = line.slice(base, stop.index);
      cursor = stop.index + stop[0].length;
      const level = classify(part, heading);
      for (const hit of part.matchAll(skills)) {
        if (/^(js|ts)$/i.test(hit[0]) && part[hit.index - 1] === ".") continue;
        const skill = aliases.get(hit[0].toLowerCase())!;
        const start = offset + base + hit.index;
        spans.push({ start, end: start + hit[0].length, label: skill + " · " + level });
        const prior = terms.get(skill);
        const conflict = prior && prior.level !== level;
        if (conflict) warnings.add(skill + " has inconsistent wording. Check each occurrence.");
        terms.set(skill, { skill, level: conflict ? "Uncertain" : level, duration: duration.test(part) || !!prior?.duration });
      }
    }
    for (const phrase of line.matchAll(/\b(?:must have experience (?:in|with)|is a must|rockstar|ninja|good to have)\b/gi)) {
      if (negative.test(line) || /\bnot\b/i.test(line)) continue;
      const start = offset + phrase.index;
      const replacement = /^must/i.test(phrase[0]) ? "Experience required in" : /^is/i.test(phrase[0]) ? "is required"
        : /^good/i.test(phrase[0]) ? "preferred" : "professional";
      suggestions.push({ start, end: start + phrase[0].length, replacement, label: "Clearer wording",
        reason: "Use a direct description and keep the stated level of obligation." });
    }
  }
  if (duration.test(text)) warnings.add("Experience duration cannot be assessed from these postings. Skill evidence is shown separately.");
  return { fields, requirements: [...terms.values()], spans, suggestions, warnings: [...warnings] };
}
