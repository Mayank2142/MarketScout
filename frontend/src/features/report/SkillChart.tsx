import { motion, useReducedMotion } from "motion/react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Finding } from "./contracts";

export default function SkillChart({ skills }: { skills: Finding[] }) {
  const reduce = useReducedMotion();
  const rows = skills.slice(0, 5).map((finding) => ({
    skill: finding.statement.split(" was mentioned in ")[0],
    postings: finding.support_count,
    denominator: finding.denominator,
  }));

  return <motion.div initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }}
    transition={{ duration: 0.28 }} className="chart" role="group" aria-label="Skills in reviewed snippets">
    <details className="chart-values"><summary>View chart as table</summary>
      <table aria-label="Skill mentions in eligible snippets">
        <thead><tr><th scope="col">Skill</th><th scope="col">Postings</th></tr></thead>
        <tbody>{rows.map(({ skill, postings, denominator }) => <tr key={skill}>
          <th scope="row">{skill}</th><td>{postings} of {denominator}</td>
        </tr>)}</tbody>
      </table>
    </details>
    <div aria-hidden="true" style={{ height: Math.max(138, 37 * rows.length + 33) }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={rows} layout="vertical" margin={{ left: 0, right: 12, bottom: 0 }}
          accessibilityLayer={false}>
          <XAxis type="number" allowDecimals={false} tickLine={false} axisLine={false}
            tick={{ fill: "#655949", fontSize: 11 }} domain={[0, Math.max(...rows.map((row) => row.denominator))]} />
          <YAxis type="category" dataKey="skill" width={105} tickLine={false} axisLine={false}
            tick={{ fill: "#181818", fontSize: 12 }} />
          <Tooltip cursor={{ fill: "#E8DCC8" }} contentStyle={{ background: "#F5F0E8", borderColor: "#D8CFC1", borderRadius: 6 }} />
          <Bar dataKey="postings" name="Postings" fill="var(--burnt-orange)" radius={[0, 3, 3, 0]}
            barSize={15} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  </motion.div>;
}
