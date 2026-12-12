import { useMemo } from "react";
import { ExtrudeGeometry, LatheGeometry, Path, Shape, Vector2 } from "three";
import { RoundedBox } from "@react-three/drei";
import type { InstrumentLayer } from "./layers";

const angle = (degrees: number) => degrees * Math.PI / 180;

function annularSector(inner: number, outer: number, start: number, end: number, height: number, bevel: number) {
  const a = angle(start);
  const b = angle(end);
  const shape = new Shape();
  shape.moveTo(Math.cos(a) * outer, Math.sin(a) * outer);
  shape.absarc(0, 0, outer, a, b, false);
  shape.lineTo(Math.cos(b) * inner, Math.sin(b) * inner);
  shape.absarc(0, 0, inner, b, a, true);
  shape.closePath();
  return new ExtrudeGeometry(shape, {
    depth: height, bevelEnabled: bevel > 0, bevelSize: bevel, bevelThickness: bevel,
    bevelSegments: 2, curveSegments: 40, steps: 1,
  });
}

function Sector({ inner, outer, start, end, depth, lift, finish = "ceramic" }: {
  inner: number; outer: number; start: number; end: number; depth: number; lift: number;
  finish?: "ceramic" | "copper" | "black";
}) {
  const geometry = useMemo(() => annularSector(inner, outer, start, end, depth, 0.022), [inner, outer, start, end, depth]);
  const color = finish === "copper" ? "#C65D21" : finish === "ceramic" ? "#F5F0E8" : "#333331";
  return <mesh geometry={geometry} rotation-x={-Math.PI / 2} position-y={lift} castShadow receiveShadow>
    <meshPhysicalMaterial color={color} roughness={finish === "ceramic" ? 0.43 : 0.35}
      metalness={finish === "ceramic" ? 0.04 : 0.68} clearcoat={finish === "ceramic" ? 0.24 : 0.06}
      clearcoatRoughness={0.6} />
  </mesh>;
}

const outerHeights = [0.16, 0.23, 0.33, 0.45, 0.64, 0.83, 1.05, 1.29, 1.16, 0.89, 0.72, 0.55, 0.39, 0.28];
const innerHeights = [0.16, 0.24, 0.34, 0.4, 0.6, 0.71, 0.87, 0.72];

export function SignalLayer({ layer }: { layer: InstrumentLayer }) {
  if (layer === "demand") {
    return <group>
      {outerHeights.map((height, index) => <Sector key={index} inner={1.26} outer={2.07}
        start={-157 + 15 * index} end={-144.5 + 15 * index} depth={height} lift={0.13}
        finish={index > 10 ? "copper" : "ceramic"} />)}
    </group>;
  }
  if (layer === "pay") return <group>
    <Sector inner={2.30} outer={2.43} start={-105} end={114} depth={0.13} lift={0.125} finish="copper" />
    <Sector inner={0.12} outer={0.39} start={-160} end={150} depth={0.13} lift={0.14} finish="copper" />
    <Sector inner={1.50} outer={2.11} start={66} end={157} depth={0.07} lift={0.13} finish="black" />
    <Sector inner={1.54} outer={2.08} start={78} end={126} depth={0.024} lift={0.20} finish="ceramic" />
  </group>;
  return <group>
    {innerHeights.map((height, index) => <Sector key={index} inner={0.66} outer={1.10}
      start={-130 + 18 * index} end={-115 + 18 * index} depth={height} lift={0.13}
      finish={index % 3 === 0 ? "black" : "ceramic"} />)}
    {[0, 1, 2, 3].map((index) => <RoundedBox key={index} position={[-0.88 + index * 0.235, 0.18, 1.02]}
      args={[0.16, 0.075, 0.63 - index * 0.09]} radius={0.018} smoothness={2} castShadow receiveShadow>
      <meshStandardMaterial color={index === 2 ? "#E07838" : "#8D8980"} metalness={0.5} roughness={0.34} />
    </RoundedBox>)}
  </group>;
}

function EtchedRing({ radius, width, color, y }: { radius: number; width: number; color: string; y: number }) {
  const ring = useMemo(() => {
    const shape = new Shape().absarc(0, 0, radius + width, 0, Math.PI * 2, false);
    shape.holes.push(new Path().absarc(0, 0, radius, 0, Math.PI * 2, true));
    return new ExtrudeGeometry(shape, { depth: 0.001, bevelEnabled: false, curveSegments: 72 });
  }, [radius, width]);
  return <mesh geometry={ring} rotation-x={-Math.PI / 2} position-y={y}>
    <meshStandardMaterial color={color} metalness={0.48} roughness={0.63} />
  </mesh>;
}

export function Chassis() {
  const body = useMemo(() => new LatheGeometry([
    [0, -0.42], [2.53, -0.42], [2.69, -0.38], [2.76, -0.30], [2.76, -0.06], [2.72, -0.025],
    [2.60, 0.011], [2.60, 0.080], [2.56, 0.120], [0, 0.120],
  ].map(([x, y]) => new Vector2(x, y)), 120), []);
  return <group>
    <mesh geometry={body} castShadow receiveShadow>
      <meshStandardMaterial color="#3A3834" roughness={0.41} metalness={0.69} />
    </mesh>
    <EtchedRing radius={2.526} width={0.019} color="#9B735A" y={0.125} />
    <EtchedRing radius={2.186} width={0.009} color="#665F56" y={0.125} />
    <EtchedRing radius={1.175} width={0.008} color="#777166" y={0.125} />
    <EtchedRing radius={0.482} width={0.014} color="#9E8A71" y={0.125} />
    <mesh rotation-x={Math.PI / 2} position-y={-0.095}>
      <torusGeometry args={[2.757, 0.011, 6, 112]} />
      <meshStandardMaterial color="#B07047" roughness={0.4} metalness={0.66} />
    </mesh>
    {Array.from({ length: 48 }, (_, index) => {
      const step = Math.PI * 2 * index / 48;
      const long = index % 6 === 0;
      return <mesh key={index} position={[Math.sin(step) * 2.49, 0.13, Math.cos(step) * 2.49]}
        rotation-y={step}>
        <boxGeometry args={[long ? 0.019 : 0.011, 0.003, long ? 0.093 : 0.045]} />
        <meshStandardMaterial color={long ? "#CABBA7" : "#79716A"} roughness={0.55} metalness={0.32} />
      </mesh>;
    })}
  </group>;
}

export function SurveyLines() {
  return <group position-y={-0.41}>
    <EtchedRing radius={2.92} width={0.008} color="#493C33" y={0} />
    <EtchedRing radius={3.14} width={0.012} color="#574638" y={0} />
    <EtchedRing radius={3.47} width={0.008} color="#463A30" y={0} />
    <Sector inner={3.13} outer={3.15} start={-20} end={64} depth={0.002} lift={-0.025} finish="copper" />
    <Sector inner={3.45} outer={3.48} start={122} end={165} depth={0.002} lift={-0.025} finish="black" />
  </group>;
}
