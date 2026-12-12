import { Environment, Lightformer } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { MathUtils, type Group } from "three";
import { useEffect, useRef, type RefObject } from "react";
import { Chassis, SignalLayers, SurveyLines } from "./Geometry";

type Props = {
  stage: RefObject<HTMLDivElement | null>;
  active: boolean;
  exploded: boolean;
  onReady: () => void;
  onFailure: () => void;
};

function Hardware({ stage, active, exploded, onReady, onFailure }: Props) {
  const dial = useRef<Group>(null);
  const stack = useRef<Group>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const ready = useRef(false);
  const { invalidate, gl, camera, size } = useThree();

  useEffect(() => {
    camera.zoom = Math.min(size.width / 7.25, size.height / 5.35);
    camera.updateProjectionMatrix();
    invalidate();
  }, [camera, size.width, size.height, invalidate]);

  useEffect(() => {
    const element = stage.current;
    if (!element || !active) return;
    const move = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      const bounds = element.getBoundingClientRect();
      pointer.current = {
        x: (event.clientX - bounds.x) / bounds.width - 0.5,
        y: (event.clientY - bounds.y) / bounds.height - 0.5,
      };
      invalidate();
    };
    const recenter = () => {
      pointer.current = { x: 0, y: 0 };
      invalidate();
    };
    element.addEventListener("pointermove", move, { passive: true });
    element.addEventListener("pointerleave", recenter);
    return () => {
      element.removeEventListener("pointermove", move);
      element.removeEventListener("pointerleave", recenter);
      pointer.current = { x: 0, y: 0 };
    };
  }, [stage, active, invalidate]);

  useEffect(() => {
    gl.domElement.addEventListener("webglcontextlost", onFailure, { once: true });
    return () => gl.domElement.removeEventListener("webglcontextlost", onFailure);
  }, [gl, onFailure]);

  useEffect(() => { invalidate(); }, [active, exploded, invalidate]);

  useFrame((_, delta) => {
    if (!ready.current) {
      ready.current = true;
      onReady();
    }
    if (!active || !dial.current || !stack.current) return;
    const step = Math.min(delta, 0.05);
    const y = 0.16 + pointer.current.x * 0.24 + (exploded ? -0.32 : 0);
    const x = pointer.current.y * 0.09;
    const lift = exploded ? 0.72 : 0;
    dial.current.rotation.y = MathUtils.damp(dial.current.rotation.y, y, 6.0, step);
    dial.current.rotation.x = MathUtils.damp(dial.current.rotation.x, x, 6.0, step);
    stack.current.position.y = MathUtils.damp(stack.current.position.y, lift, 5.5, step);
    const settling = Math.abs(dial.current.rotation.y - y) + Math.abs(dial.current.rotation.x - x)
      + Math.abs(stack.current.position.y - lift);
    if (settling > 0.001) invalidate();
  });

  return <group>
    <SurveyLines />
    <group ref={dial} rotation-y={0.16}>
      <Chassis />
      <SignalLayers suspended={false} />
      <group ref={stack}><SignalLayers suspended /></group>
    </group>
    <mesh rotation-x={-Math.PI / 2} position-y={-0.428} receiveShadow>
      <planeGeometry args={[18, 18]} />
      <shadowMaterial transparent opacity={0.35} />
    </mesh>
  </group>;
}

export default function Scene(props: Props) {
  return <Canvas orthographic camera={{ position: [7.7, 5.65, 9.6], zoom: 78, near: 0.2, far: 60 }}
    dpr={[1, 1.5]} frameloop={props.active ? "demand" : "never"} shadows
    gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}>
    <ambientLight intensity={0.72} color="#F2E8DB" />
    <directionalLight color="#FFE0B8" intensity={2.3} position={[-3.0, 7.4, 5.0]} castShadow
      shadow-mapSize={[512, 512]} shadow-normalBias={0.022}
      shadow-camera-left={-5} shadow-camera-right={5} shadow-camera-top={5} shadow-camera-bottom={-5} />
    <directionalLight color="#D0723D" intensity={1.65} position={[4.3, 3.5, -5.3]} />
    <Environment frames={1} resolution={96} environmentIntensity={0.66}>
      <Lightformer intensity={3} position={[0, 5, 2]} rotation-x={Math.PI / 2} scale={[7, 3, 1]} color="#F5E8D6" />
      <Lightformer intensity={2.7} position={[-5, 2, -3]} rotation-y={-Math.PI / 2} scale={[3, 6, 1]} color="#E07838" />
      <Lightformer intensity={1.2} position={[4, 3, 1]} rotation-y={Math.PI / 2} scale={[2, 6, 1]} color="#F4EADB" />
    </Environment>
    <Hardware {...props} />
  </Canvas>;
}
