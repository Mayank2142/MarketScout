import { expect, it } from "vitest";
import { count, evidence, generate } from "./analysis";
import { example, review, sensitive } from "./review";

const vocab = { cities: { bengaluru: "Bengaluru", pune: "Pune", bangalore: "Bengaluru" }, skills: {
  "Power BI": ["powerbi"], SQL: ["sql"], Python: ["python"], Tableau: ["tableau"], Kubernetes: ["k8s"],
  "Microsoft Excel": ["excel"], "C++": ["c++"], "C#": ["c#"], ".NET": ["dotnet"], JavaScript: ["js"],
} };
const parse = (text: string) => review(text, vocab);
const labels = (text: string) => parse(text).requirements.map(t => [t.skill, t.level]);

it("keeps original spans, title, pay and all four forms of intent", () => {
  const result = parse(example);
  expect(result.fields).toMatchObject({ title: "Data Analyst", mode: "hybrid", location: "Bengaluru",
    pay: "Pay basis: annual base salary." });
  expect(labels(example)).toEqual([["SQL", "Required"], ["Python", "Required"], ["Tableau", "Required"],
    ["Power BI", "Preferred"], ["Microsoft Excel", "Optional"], ["Kubernetes", "Negated"]]);
  const diff = result.suggestions[0];
  expect(example.slice(diff.start, diff.end)).toBe("Preferred: Power BI.");
  const amended = example.slice(0, diff.start) + example.slice(diff.end);
  expect(labels(amended)).toEqual(labels(example));
  expect(generate(result.fields, result.requirements).role_brief).toContain("Negated · Kubernetes");
});

it("respects punctuation, opposite cues, headings and repeated aliases", () => {
  expect(labels("Required: C++, C# and .NET. React.js")).toEqual([["C++", "Required"], ["C#", "Required"], [".NET", "Required"]]);
  expect(labels("SQL required, Python preferred but Kubernetes is not required.")).toEqual([
    ["SQL", "Required"], ["Python", "Preferred"], ["Kubernetes", "Negated"]]);
  expect(labels("Required skills:\n• Python\n• SQL\nOptional:\nTableau")).toEqual([
    ["Python", "Required"], ["SQL", "Required"], ["Tableau", "Optional"]]);
  expect(labels("Requires Kubernetes. K8s not required.")).toEqual([["Kubernetes", "Uncertain"]]);
  expect(labels("Python or SQL required")).toEqual([["Python", "Uncertain"], ["SQL", "Uncertain"]]);
  expect(labels("Required: SQL, Python is not required.")).toEqual([["SQL", "Uncertain"], ["Python", "Uncertain"]]);
});

it("recognizes conflicts, duration and likely contact details without inventing pay", () => {
  const result = parse("Senior Data Analyst, Pune\nJunior position in Bengaluru\n4 years of Kubernetes required");
  expect(result.warnings.join(" ")).toMatch(/location/);
  expect(result.warnings.join(" ")).toMatch(/seniority/);
  expect(result.requirements[0].duration).toBe(true);
  expect(generate(result.fields, result.requirements).role_brief).not.toContain("Pay:");
  expect(sensitive("Contact people@example.org")).toBe(true);
  expect(sensitive("Call +91 99887 76655")).toBe(true);
  expect(sensitive("₹18 LPA")).toBe(false);
});

it("keeps unknown evidence separate when relaxing a skill or narrowing by mode", () => {
  const rows = [
    { id: "1", mode: "remote", text: true, skills: { SQL: "required", Python: "required", Tableau: "mentioned" } },
    { id: "2", mode: null, text: true, skills: { SQL: "required", Python: "preferred", Tableau: "mentioned" } },
    { id: "3", mode: "hybrid", text: true, skills: { SQL: "required", Python: "conflict", Tableau: "mentioned" } },
    { id: "4", mode: null, text: false, skills: { SQL: "", Python: "", Tableau: "" } },
  ];
  expect(count(rows, ["SQL", "Python"], null)).toEqual({ total: 4, matches: 1, known: 2, missing: 2 });
  expect(count(rows, ["SQL"], null)).toEqual({ total: 4, matches: 3, known: 3, missing: 1 });
  expect(count(rows, ["SQL"], "remote")).toEqual({ total: 4, matches: 1, known: 2, missing: 2 });
  expect(count(rows, ["Kubernetes"], null).known).toBe(0);
  const groups = evidence(rows, parse("SQL required. Tableau preferred. Kubernetes optional.").requirements);
  expect(groups.map(t => t.group)).toEqual(["Explicit requests", "Incidental mentions", "Too little evidence"]);
});
