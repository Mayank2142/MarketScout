export const instrumentLayers = [
  { id: "demand", label: "Demand", description: "Relevant postings and recent hiring activity.", color: "#EF9259" },
  { id: "pay", label: "Pay", description: "Advertised pay ranges and the share of postings that disclose pay.", color: "#EACA85" },
  { id: "skills", label: "Skills", description: "Verified skill mentions from the available posting text.", color: "#9CCDC4" },
] as const;

export type InstrumentLayer = (typeof instrumentLayers)[number]["id"];
