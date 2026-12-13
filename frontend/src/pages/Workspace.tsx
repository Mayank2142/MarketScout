import { ArrowDownRight } from "lucide-react";
import { Instrument } from "../components/three/Instrument";
import { Guide } from "../features/intake/Guide";
import { SearchForm } from "../features/intake/SearchForm";
import { Dashboard } from "../features/projects/Dashboard";
import { MarketQueue } from "../features/run/MarketQueue";

export default function Workspace() {
  return <div className="shell workspace">
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-copy">
        <div className="hero-kicker"><span aria-hidden="true" />Talent market intelligence</div>
        <h1 id="hero-title">Read the<br /><span>hiring market.</span></h1>
        <p>Turn a role and location into an evidence-backed brief on advertised pay, skills, and hiring demand.</p>
        <a className="hero-link" href="#search">Build a market brief <ArrowDownRight size={17} aria-hidden="true" /></a>
      </div>
      <Instrument />
    </section>
    <SearchForm />
    <MarketQueue />
    <Dashboard />
    <Guide />
  </div>;
}
