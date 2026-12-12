import { ChartNoAxesCombined, ScanSearch, TableProperties } from "lucide-react";
import { useEffect, useRef } from "react";

const sections = [
  { Icon: ChartNoAxesCombined, title: "Advertised pay", body: "Compare disclosed pay and annual estimates with the sample behind each figure." },
  { Icon: TableProperties, title: "Skills and demand", body: "See which skills appear in relevant postings and how much evidence supports the hiring outlook." },
  { Icon: ScanSearch, title: "Traceable findings", body: "Open the postings behind a finding and download the saved brief in Markdown or JSON." },
];

export function Guide() {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!ref.current || window.matchMedia("(prefers-reduced-motion: reduce), (pointer: coarse)").matches) return;
    const element = ref.current;
    let cleanup: (() => void) | undefined;
    let mounted = true;
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      void Promise.all([import("gsap"), import("gsap/ScrollTrigger")]).then(([{ gsap }, { ScrollTrigger }]) => {
        if (!mounted) return;
        gsap.registerPlugin(ScrollTrigger);
        const context = gsap.matchMedia();
        context.add("(prefers-reduced-motion: no-preference) and (pointer: fine)", () => {
          gsap.from(element.querySelectorAll(".guide-row"), {
            y: 12, stagger: 0.085, duration: 0.48, ease: "power2.out",
            scrollTrigger: { trigger: element, start: "top 88%", once: true },
          });
        }, element);
        cleanup = () => context.revert();
      }).catch(() => {});
    });
    observer.observe(element);
    return () => { mounted = false; observer.disconnect(); cleanup?.(); };
  }, []);

  return <section className="guide" ref={ref} aria-labelledby="guide-title">
    <div className="guide-heading">
      <h2 id="guide-title">Inside the brief</h2>
      <p className="muted">Review each finding alongside its coverage, confidence, and source postings.</p>
    </div>
    <div className="guide-rows">
      {sections.map(({ Icon, title, body }) => <div className="guide-row" key={title}>
        <Icon size={23} strokeWidth={1.65} aria-hidden="true" />
        <div><h3>{title}</h3><p>{body}</p></div>
      </div>)}
    </div>
  </section>;
}
