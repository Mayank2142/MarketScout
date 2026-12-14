import { RotateCcw, MoveHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import bands from "../assets/land.json";

// Latitude scan lines from Natural Earth's public-domain 1:110m land polygons.
const rad = Math.PI / 180;
const points = bands.flatMap(([lat, ...spans]) => {
  const row = [];
  const cos = Math.cos(lat * rad);
  const step = 1.04 / cos;
  for (let i = 0; i < spans.length; i += 2) {
    for (let lon = Math.ceil(spans[i] / step) * step; lon <= spans[i+1]; lon += step) {
      row.push([Math.sin(lon * rad) * cos, Math.sin(lat * rad), Math.cos(lon * rad) * cos]);
    }
  }
  return row;
});

const radius = 233;

function draw(canvas: HTMLCanvasElement, longitude: number, latitude: number, india: boolean) {
  const c = Math.cos(latitude * rad), s = Math.sin(latitude * rad);
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  const turn = longitude * rad;
  const co = Math.cos(turn), si = Math.sin(turn);
  ctx.setTransform(2, 0, 0, 2, 620, 540);
  ctx.clearRect(-310,-270,620,540);
  const glow = ctx.createRadialGradient(0,0,221,0,0,270);
  glow.addColorStop(0,"#fc813a40"); glow.addColorStop(.34,"#e66b2525"); glow.addColorStop(1,"#fb7d3200");
  ctx.fillStyle = glow;
  ctx.fillRect(-275,-270,550,540);
  const sea = ctx.createRadialGradient(70,100,14,-34,-48,302);
  sea.addColorStop(0,"#100f0f"); sea.addColorStop(.52,"#171310");
  sea.addColorStop(.86,"#281a12"); sea.addColorStop(1,"#97512e");
  ctx.beginPath(); ctx.arc(0,0,radius,0,Math.PI*2);
  ctx.fillStyle=sea; ctx.fill(); ctx.strokeStyle="#ee955797"; ctx.stroke();
  function project(x: number, y: number, z: number) {
    const depth = z * co + x * si;
    return [(x * co - z * si)*radius, (depth * s-y * c)*radius, depth*c+y*s];
  }
  function geo(lon: number, lat: number) {
    const h = Math.cos(lat*rad);
    return project(Math.sin(lon*rad)*h, Math.sin(lat*rad), Math.cos(lon*rad)*h);
  }
  ctx.lineWidth=.6; ctx.strokeStyle="#ffc2912c";
  ctx.beginPath();
  for (let j=0;j<36;j++) {
    let pen = false;
    for (let t=0;t<=360;t+=3) {
      const [x,y,z]=j<24 ? geo(j*15,t/2-90) : geo(t,(j-30)*15);
      if (z>0) {
        if (pen) ctx.lineTo(x,y); else ctx.moveTo(x,y);
      }
      pen=z>0;
    }
  }
  ctx.stroke();
  for (const [u,v,w] of points) {
    const [x,y,z]=project(u,v,w);
    if(z<=0) continue;
    const light = Math.max(.19, .7 - (x+y)/600);
    ctx.fillStyle = z>.22 ? "#ffae70" : "#eb864e";
    ctx.globalAlpha = Math.min(.97,light) * Math.min(1,z*6);
    ctx.beginPath(); ctx.arc(x,y,.54+z*.84,0,Math.PI*2); ctx.fill();
  }
  ctx.globalAlpha=1;
  const cities=india ? [[77.59,12.97],[0,51.5],[55.3,25.2],[103.8,1.3],[116.4,39.9],[28,-26],[72.8,19.1],[139.7,35.6]] :
    [[-97.74,30.27],[-74,40.7],[-122.4,37.8],[-99.1,19.4],[-46.6,-23.5],[-79,43.7],[0,51.5]];
  const [X,Y,Z]=geo(cities[0][0],cities[0][1]);
  if (Z <= 0) return;
  for (const [lon,lat] of cities.slice(1)) {
    const [x,y,z]=geo(lon,lat);
    if (z<=0) continue;
    const dist = Math.hypot(X-x,Y-y);
    ctx.lineWidth=1; ctx.strokeStyle="#ff8b48ba"; ctx.beginPath(); ctx.moveTo(x,y);
    ctx.quadraticCurveTo((x+X)/2+dist*.15,(y+Y)/2-dist*.48,X,Y);ctx.stroke();
    ctx.fillStyle="#ffdfa4";ctx.shadowBlur=13;ctx.shadowColor="#ff7222";
    ctx.beginPath();ctx.arc(x,y,2.3,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;
  }
  for (const r of [21,12,5]) {
    ctx.beginPath();ctx.arc(X,Y,r,0,Math.PI*2);
    ctx.fillStyle=r===5?"#fff1ce":"#ff813c56";ctx.fill();ctx.strokeStyle="#ff9554";ctx.stroke();
  }
}

const clampLat = (value: number) => Math.max(-76, Math.min(76, value));

export function MarketGlobe({ india }: { india: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const angle = useRef({ lon: 50, lat: 24 });
  const [reset, recenter] = useState(0);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const start = { ...angle.current };
    const delta = ((india ? 50 : -73) - start.lon) % 360;
    const turn = delta > 180 ? delta - 360 : delta < -180 ? delta + 360 : delta;
    let frame = 0;
    let drag: { id: number; x: number; y: number } | undefined;
    let velocity = 0;
    let previous = performance.now();
    const began = previous;
    let auto = true;

    function tick(now: number) {
      if (!canvas) return;
      const dt = Math.min(40, now - previous);
      previous = now;
      const view = angle.current;
      if (auto) {
        const phase = motion.matches ? 1 : Math.min(1, (now - began) / 840);
        const t = 1 - (1 - phase) ** 3;
        view.lon = start.lon + turn * t;
        view.lat = start.lat + (24 - start.lat) * t;
        if (phase === 1 && !motion.matches) view.lon += Math.sin((now - began - 840) / 3400) * 9;
      } else if (!drag && !motion.matches) {
        view.lon += velocity * dt;
        velocity *= Math.exp(-dt / 245);
      }
      draw(canvas, view.lon, view.lat, india);
      frame = !motion.matches && (auto || Math.abs(velocity) > .001) && !drag
        ? requestAnimationFrame(tick) : 0;
    }
    function repaint() {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(tick);
    }
    function down(event: PointerEvent) {
      if (!event.isPrimary || event.button !== 0 || !canvas) return;
      canvas.setPointerCapture(event.pointerId);
      drag = { id: event.pointerId, x: event.clientX, y: event.clientY };
      auto = false;
      velocity = 0;
      previous = performance.now();
      cancelAnimationFrame(frame);
    }
    function move(event: PointerEvent) {
      if (event.pointerId !== drag?.id || !canvas) return;
      const scale = 155 / Math.max(canvas.clientWidth, 1);
      const dx = (drag.x - event.clientX) * scale;
      angle.current.lon += dx;
      angle.current.lat = clampLat(angle.current.lat + (event.clientY - drag.y) * scale);
      velocity = Math.max(-.25, Math.min(.25, dx / Math.max(10, performance.now() - previous)));
      drag.x = event.clientX;
      drag.y = event.clientY;
      repaint();
    }
    function up(event: PointerEvent) {
      if (event.pointerId !== drag?.id) return;
      if (event.type === "pointercancel" || performance.now() - previous > 90) velocity = 0;
      drag = undefined;
      repaint();
    }
    function key(event: KeyboardEvent) {
      if (event.key === "Home") { event.preventDefault(); recenter(n => n+1); return; }
      if (!["ArrowRight","ArrowLeft","ArrowUp","ArrowDown"].includes(event.key)) return;
      event.preventDefault();
      auto = false;
      velocity = 0;
      const view = angle.current;
      if (event.key === "ArrowRight") view.lon += 12;
      if (event.key === "ArrowLeft") view.lon -= 12;
      if (event.key === "ArrowUp") view.lat = clampLat(view.lat + 10);
      if (event.key === "ArrowDown") view.lat = clampLat(view.lat - 10);
      repaint();
    }
    const visible = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) repaint();
      else cancelAnimationFrame(frame);
    });
    visible.observe(canvas);
    motion.addEventListener("change", repaint);
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("lostpointercapture", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("keydown", key);
    tick(began);
    return () => {
      cancelAnimationFrame(frame);
      motion.removeEventListener("change", repaint);
      visible.disconnect();
      canvas.removeEventListener("pointerdown", down);
      canvas.removeEventListener("pointermove", move);
      canvas.removeEventListener("lostpointercapture", up);
      canvas.removeEventListener("pointercancel", up);
      canvas.removeEventListener("keydown", key);
    };
  }, [india, reset]);
  return <>
    <canvas className="ms-globe" role="group" aria-roledescription="interactive globe"
      aria-label="Rotate with arrow keys or drag. Press Home to reset." tabIndex={0}
      ref={ref} width={1240} height={1080} />
    <div className="ms-spin">
      <span><MoveHorizontal size={15} aria-hidden="true" />Drag to rotate</span>
      <button aria-label="Recenter globe" title="Recenter globe" onClick={() => recenter(n => n+1)}>
        <RotateCcw size={16} aria-hidden="true" />
      </button>
    </div>
  </>;
}
