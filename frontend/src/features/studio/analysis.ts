import { z } from "zod/mini";
import type { Fields, Requirement } from "./review";

export const cohortSchema = z.object({
  digest: z.string(),
  observations: z.array(z.object({
    id: z.string(), text: z.boolean(), mode: z.nullable(z.string()), skills: z.record(z.string(), z.string()),
  })),
});
export type Rows = z.infer<typeof cohortSchema>["observations"];

export function evidence(rows: Rows, terms: Requirement[]) {
  return terms.map(term => {
    const matches = (level: string) => rows.filter(row => row.text && row.skills[term.skill] === level);
    const required = matches("required"), preferred = matches("preferred"), mentioned = matches("mentioned");
    const negated = matches("negated"), conflict = matches("conflict");
    const positive = required.length + preferred.length;
    const group = positive ? "Explicit requests" : mentioned.length && !negated.length && !conflict.length
      ? "Incidental mentions" : "Too little evidence";
    return { ...term, group, positive, required: required.length, preferred: preferred.length,
      mentioned: mentioned.length, negated: negated.length, conflict: conflict.length,
      first: (required[0] ?? preferred[0] ?? mentioned[0] ?? negated[0] ?? conflict[0])?.id };
  });
}

export function count(rows: Rows, required: string[], mode: string | null) {
  let missing = 0, matches = 0;
  for (const row of rows) {
    const unknown = (mode && !row.mode) || required.some(skill =>
      !row.text || !["required", "preferred", "negated"].includes(row.skills[skill]));
    if (unknown) missing++;
    else if ((!mode || mode === row.mode) && required.every(skill => row.skills[skill] === "required")) matches++;
  }
  return { matches, missing, known: rows.length - missing, total: rows.length };
}

export function generate(fields: Fields, terms: Requirement[]) {
  const title = fields.title.trim() || "Role to confirm";
  const facts = Object.entries(fields).filter(([name, value]) => name !== "title" && value.trim())
    .map(([name, value]) => name[0].toUpperCase() + name.slice(1) + ": " + value);
  const lines = terms.map(t => t.level + " · " + t.skill + (t.duration ? " (verify experience wording in source)" : ""));
  const required = terms.filter(t => t.level === "Required").map(t => t.skill);
  const negative = terms.filter(t => t.level === "Negated").map(t => t.skill);
  return {
    role_brief: [title, ...facts, "", "Requirements reviewed", ...lines].join("\n"),
    intake: [
      "What outcomes define success for this role?",
      required.length ? "Which of these skills must be demonstrated on day one: " + required.join(", ") + "?" :
        "Which skills are essential on day one?",
      "Which requirements can be learned after joining?",
      "What location, attendance expectations and pay basis have been approved?",
      ...(terms.some(t => t.duration) ? ["How would you assess equivalent experience without a fixed duration?"] : []),
    ].join("\n\n"),
    memo: [
      "Hiring manager review · " + title,
      required.length ? "Proposed essentials: " + required.join(", ") + "." : "No essential skills confirmed.",
      ...(negative.length ? ["Explicitly negated in the draft: " + negative.join(", ") + "."] : []),
      "Please confirm business-critical requirements and resolve any scope conflicts before circulation.",
      "This reflects the role draft. Posting frequency alone cannot determine business necessity.",
    ].join("\n\n"),
  };
}
