"use client";

import { useEffect, useRef } from "react";
import {
  BAR_COUNT,
  FINAL_PROGRESS,
  TIMELINE_WIDTH,
  barState,
  playheadState,
} from "@/lib/timeline-bars.js";
import styles from "./Hero.module.css";

const FIELD_OF_VIEW = 28;
const CAMERA_DISTANCE = 13;
const BAR_WIDTH = 0.075;
const BAR_DEPTH = 0.42;
const PLAYHEAD_HEIGHT = 2.1;
const MAXIMUM_PIXEL_RATIO = 1.75;
const RESTING_TILT = { x: 0.16, y: -0.42 };
const POINTER_TILT = { x: 0.1, y: 0.22 };

function readThemeColor(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function readPalette(three) {
  return {
    metal: new three.Color(readThemeColor("--color-metal")),
    dimmed: new three.Color(readThemeColor("--color-metal-dim")),
    cited: new three.Color(readThemeColor("--color-accent")),
  };
}

async function loadThree() {
  const [three, { RoomEnvironment }, { RoundedBoxGeometry }] = await Promise.all([
    import("three"),
    import("three/examples/jsm/environments/RoomEnvironment.js"),
    import("three/examples/jsm/geometries/RoundedBoxGeometry.js"),
  ]);
  return { three, RoomEnvironment, RoundedBoxGeometry };
}

function createRenderer(three, container) {
  const renderer = new three.WebGLRenderer({ alpha: true, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, MAXIMUM_PIXEL_RATIO));
  renderer.toneMapping = three.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  container.appendChild(renderer.domElement);
  return renderer;
}

function createLighting(modules, renderer, scene) {
  const { three, RoomEnvironment } = modules;
  const environmentMaker = new three.PMREMGenerator(renderer);
  const environment = environmentMaker.fromScene(new RoomEnvironment(), 0.04).texture;
  environmentMaker.dispose();
  scene.environment = environment;
  const keyLight = new three.DirectionalLight(0xffffff, 1.4);
  keyLight.position.set(-3, 5, 6);
  scene.add(keyLight);
  return environment;
}

function createBars(modules) {
  const { three, RoundedBoxGeometry } = modules;
  const geometry = new RoundedBoxGeometry(1, 1, 1, 3, 0.18);
  const material = new three.MeshStandardMaterial({ metalness: 0.88, roughness: 0.26 });
  const bars = new three.InstancedMesh(geometry, material, BAR_COUNT);
  bars.instanceMatrix.setUsage(three.DynamicDrawUsage);
  for (let barIndex = 0; barIndex < BAR_COUNT; barIndex += 1) {
    bars.setColorAt(barIndex, new three.Color());
  }
  return bars;
}

function createTrack(three) {
  const geometry = new three.BoxGeometry(TIMELINE_WIDTH + 0.3, 0.018, 0.018);
  const material = new three.MeshStandardMaterial({ metalness: 0.9, roughness: 0.35 });
  return new three.Mesh(geometry, material);
}

function createPlayhead(three) {
  const material = new three.MeshStandardMaterial({
    metalness: 0.55,
    roughness: 0.3,
    transparent: true,
  });
  const stem = new three.Mesh(new three.BoxGeometry(0.035, PLAYHEAD_HEIGHT, 0.035), material);
  const knob = new three.Mesh(new three.SphereGeometry(0.09, 24, 16), material);
  knob.position.y = PLAYHEAD_HEIGHT / 2;
  const playhead = new three.Group();
  playhead.add(stem, knob);
  playhead.position.z = BAR_DEPTH / 2 + 0.06;
  return { playhead, material };
}

function createScene(modules, container) {
  const { three } = modules;
  const renderer = createRenderer(three, container);
  const scene = new three.Scene();
  const environment = createLighting(modules, renderer, scene);
  const camera = new three.PerspectiveCamera(FIELD_OF_VIEW, 1, 0.1, 100);
  camera.position.set(0, 0.6, CAMERA_DISTANCE);
  camera.lookAt(0, 0, 0);
  const bars = createBars(modules);
  const track = createTrack(three);
  const { playhead, material: playheadMaterial } = createPlayhead(three);
  const timeline = new three.Group();
  timeline.add(bars, track, playhead);
  timeline.rotation.set(RESTING_TILT.x, RESTING_TILT.y, 0);
  scene.add(timeline);
  return {
    three,
    renderer,
    scene,
    environment,
    camera,
    bars,
    track,
    playhead,
    playheadMaterial,
    timeline,
  };
}

function paintBars(parts, palette, progress, timeInSeconds) {
  const { three, bars } = parts;
  const matrix = new three.Matrix4();
  const color = new three.Color();
  for (let barIndex = 0; barIndex < BAR_COUNT; barIndex += 1) {
    const state = barState(barIndex, progress, timeInSeconds);
    matrix.makeScale(BAR_WIDTH, state.height, BAR_DEPTH);
    matrix.setPosition(state.x, 0, 0);
    bars.setMatrixAt(barIndex, matrix);
    color.copy(palette.metal).lerp(palette.dimmed, state.dimmed).lerp(palette.cited, state.cited);
    bars.setColorAt(barIndex, color);
  }
  bars.instanceMatrix.needsUpdate = true;
  bars.instanceColor.needsUpdate = true;
}

function placeLabel(parts, label, playheadX, opacity) {
  const { three, camera, timeline } = parts;
  const top = new three.Vector3(playheadX, PLAYHEAD_HEIGHT / 2 + 0.25, 0);
  timeline.localToWorld(top);
  top.project(camera);
  const canvas = parts.renderer.domElement;
  const left = ((top.x + 1) / 2) * canvas.clientWidth;
  const topEdge = ((1 - top.y) / 2) * canvas.clientHeight;
  label.style.transform = `translate(${left}px, ${topEdge}px) translate(-50%, -100%)`;
  label.style.opacity = String(opacity);
}

function fitTimeline(parts, width, height) {
  const { camera, timeline } = parts;
  const visibleHeight = 2 * CAMERA_DISTANCE * Math.tan((FIELD_OF_VIEW * Math.PI) / 360);
  const visibleWidth = visibleHeight * (width / height);
  const neededWidth = TIMELINE_WIDTH * Math.cos(RESTING_TILT.y) + 1.2;
  timeline.scale.setScalar(Math.min(1.25, visibleWidth / neededWidth));
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
}

function disposeScene(parts) {
  const { renderer, environment, bars, track, playhead } = parts;
  renderer.setAnimationLoop(null);
  environment.dispose();
  for (const mesh of [bars, track, ...playhead.children]) {
    mesh.geometry.dispose();
    mesh.material.dispose();
  }
  renderer.dispose();
  renderer.domElement.remove();
}

function followPointer(pointer) {
  function track(event) {
    pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
    pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
  }
  const finePointer = window.matchMedia("(pointer: fine)").matches;
  if (finePointer) {
    window.addEventListener("pointermove", track);
  }
  return () => window.removeEventListener("pointermove", track);
}

function startScene(modules, container, label, progressRef, reducedMotion) {
  const parts = createScene(modules, container);
  const { renderer, scene, camera, timeline, playhead, playheadMaterial } = parts;
  let palette = readPalette(modules.three);
  const pointer = { x: 0, y: 0 };

  function draw(timeInSeconds) {
    const progress = reducedMotion ? FINAL_PROGRESS : progressRef.current;
    paintBars(parts, palette, progress, timeInSeconds);
    parts.track.material.color.copy(palette.metal);
    const head = playheadState(progress);
    playhead.position.x = head.x;
    playheadMaterial.color.copy(palette.cited);
    playheadMaterial.opacity = head.opacity;
    timeline.rotation.y +=
      (RESTING_TILT.y + pointer.x * POINTER_TILT.y - timeline.rotation.y) * 0.05;
    timeline.rotation.x +=
      (RESTING_TILT.x + pointer.y * POINTER_TILT.x - timeline.rotation.x) * 0.05;
    renderer.render(scene, camera);
    placeLabel(parts, label, head.x, head.labelOpacity);
  }

  function resize() {
    const { clientWidth, clientHeight } = container;
    renderer.setSize(clientWidth, clientHeight, false);
    fitTimeline(parts, clientWidth, clientHeight);
    draw(0);
  }

  function animateWhileVisible([entry]) {
    const shouldAnimate = entry.isIntersecting && !reducedMotion;
    renderer.setAnimationLoop(shouldAnimate ? (milliseconds) => draw(milliseconds / 1000) : null);
  }

  function followColorScheme() {
    palette = readPalette(modules.three);
    draw(0);
  }

  const stopPointer = reducedMotion ? () => {} : followPointer(pointer);
  const resizeObserver = new ResizeObserver(resize);
  const visibilityObserver = new IntersectionObserver(animateWhileVisible);
  const darkMode = window.matchMedia("(prefers-color-scheme: dark)");
  resizeObserver.observe(container);
  visibilityObserver.observe(container);
  darkMode.addEventListener("change", followColorScheme);
  resize();

  return () => {
    stopPointer();
    resizeObserver.disconnect();
    visibilityObserver.disconnect();
    darkMode.removeEventListener("change", followColorScheme);
    disposeScene(parts);
  };
}

export default function HeroScene({ progressRef, reducedMotion }) {
  const containerRef = useRef(null);
  const labelRef = useRef(null);

  useEffect(() => {
    let stopScene = null;
    let isUnmounted = false;
    loadThree().then((modules) => {
      if (isUnmounted) {
        return;
      }
      try {
        stopScene = startScene(
          modules,
          containerRef.current,
          labelRef.current,
          progressRef,
          reducedMotion,
        );
      } catch {
        stopScene = null;
      }
    });
    return () => {
      isUnmounted = true;
      stopScene?.();
    };
  }, [progressRef, reducedMotion]);

  return (
    <div className={styles.scene} aria-hidden="true">
      <div ref={containerRef} className={styles.canvas} />
      <p ref={labelRef} className={styles.momentLabel}>
        <span className={styles.momentTime}>14:32</span> Lecture 12
      </p>
    </div>
  );
}
