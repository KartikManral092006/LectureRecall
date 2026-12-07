"use client";

import { useEffect, useRef } from "react";
import {
  CITED_TICK_INDEX,
  SHAPE_WIDTH,
  buildPointShapes,
  pointCountForWidth,
  timelineTickPositions,
} from "@/lib/waveform-shapes.js";
import styles from "./Landing.module.css";
import { POINT_FRAGMENT_SHADER, POINT_VERTEX_SHADER } from "./waveformShaders.js";

const CAMERA_DISTANCE = 7;
const FIELD_OF_VIEW = 35;
const FINAL_PROGRESS = 3;
const MAXIMUM_PIXEL_RATIO = 1.75;

function readThemeColor(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function createPoints(three, shapes, pixelRatio) {
  const geometry = new three.BufferGeometry();
  geometry.setAttribute("position", new three.BufferAttribute(shapes.wave, 3));
  geometry.setAttribute("aWave", new three.BufferAttribute(shapes.wave, 3));
  geometry.setAttribute("aTranscript", new three.BufferAttribute(shapes.transcript, 3));
  geometry.setAttribute("aTimeline", new three.BufferAttribute(shapes.timeline, 3));
  geometry.setAttribute("aSeed", new three.BufferAttribute(shapes.seeds, 1));
  const material = new three.ShaderMaterial({
    vertexShader: POINT_VERTEX_SHADER,
    fragmentShader: POINT_FRAGMENT_SHADER,
    transparent: true,
    depthWrite: false,
    uniforms: {
      uProgress: { value: 0 },
      uTime: { value: 0 },
      uPointSize: { value: 3.2 },
      uPixelRatio: { value: pixelRatio },
      uColor: { value: new three.Color() },
      uOpacity: { value: 0.85 },
    },
  });
  const points = new three.Points(geometry, material);
  points.frustumCulled = false;
  return points;
}

function createPlayhead(three) {
  const geometry = new three.PlaneGeometry(0.035, 0.9);
  const material = new three.MeshBasicMaterial({ transparent: true, opacity: 0 });
  const playhead = new three.Mesh(geometry, material);
  playhead.position.y = 0.2;
  return playhead;
}

function applyThemeColors(points, playhead) {
  points.material.uniforms.uColor.value.set(readThemeColor("--color-accent"));
  playhead.material.color.set(readThemeColor("--color-margin"));
}

function placePlayhead(playhead, progress, citedTickX) {
  const reveal = Math.min(Math.max(progress - 2, 0), 1);
  const eased = 1 - (1 - reveal) ** 3;
  playhead.material.opacity = reveal;
  playhead.position.x = -SHAPE_WIDTH / 2 + (citedTickX + SHAPE_WIDTH / 2) * eased;
}

function fitGroup(group, width, height) {
  const visibleHeight = 2 * CAMERA_DISTANCE * Math.tan((FIELD_OF_VIEW * Math.PI) / 360);
  const visibleWidth = visibleHeight * (width / height);
  const isNarrow = width < 768;
  const share = isNarrow ? 0.9 : 0.46;
  group.scale.setScalar(Math.min(1, (visibleWidth * share) / SHAPE_WIDTH));
  group.position.x = isNarrow ? 0 : visibleWidth * 0.25;
  group.position.y = isNarrow ? -visibleHeight * 0.24 : 0;
}

function createScene(three, container) {
  const pixelRatio = Math.min(window.devicePixelRatio, MAXIMUM_PIXEL_RATIO);
  const renderer = new three.WebGLRenderer({ alpha: true, antialias: true });
  renderer.setPixelRatio(pixelRatio);
  container.appendChild(renderer.domElement);
  const camera = new three.PerspectiveCamera(FIELD_OF_VIEW, 1, 0.1, 50);
  camera.position.z = CAMERA_DISTANCE;
  const shapes = buildPointShapes(pointCountForWidth(window.innerWidth));
  const points = createPoints(three, shapes, pixelRatio);
  const playhead = createPlayhead(three);
  const group = new three.Group();
  group.add(points, playhead);
  const scene = new three.Scene();
  scene.add(group);
  applyThemeColors(points, playhead);
  return { renderer, camera, scene, group, points, playhead };
}

function disposeScene({ renderer, points, playhead }) {
  renderer.setAnimationLoop(null);
  points.geometry.dispose();
  points.material.dispose();
  playhead.geometry.dispose();
  playhead.material.dispose();
  renderer.dispose();
  renderer.domElement.remove();
}

function startScene(three, container, progressRef, reducedMotion) {
  const parts = createScene(three, container);
  const { renderer, camera, scene, group, points, playhead } = parts;
  const citedTickX = timelineTickPositions()[CITED_TICK_INDEX];

  function draw(timeInSeconds) {
    const progress = reducedMotion ? FINAL_PROGRESS : progressRef.current;
    points.material.uniforms.uProgress.value = progress;
    points.material.uniforms.uTime.value = timeInSeconds;
    placePlayhead(playhead, progress, citedTickX);
    renderer.render(scene, camera);
  }

  function resize() {
    const { clientWidth, clientHeight } = container;
    renderer.setSize(clientWidth, clientHeight, false);
    camera.aspect = clientWidth / clientHeight;
    camera.updateProjectionMatrix();
    fitGroup(group, clientWidth, clientHeight);
    draw(0);
  }

  function animateWhileVisible([entry]) {
    const shouldAnimate = entry.isIntersecting && !reducedMotion;
    renderer.setAnimationLoop(shouldAnimate ? (milliseconds) => draw(milliseconds / 1000) : null);
  }

  function followColorScheme() {
    applyThemeColors(points, playhead);
    draw(0);
  }

  const resizeObserver = new ResizeObserver(resize);
  const visibilityObserver = new IntersectionObserver(animateWhileVisible);
  const darkMode = window.matchMedia("(prefers-color-scheme: dark)");
  resizeObserver.observe(container);
  visibilityObserver.observe(container);
  darkMode.addEventListener("change", followColorScheme);
  resize();

  return () => {
    resizeObserver.disconnect();
    visibilityObserver.disconnect();
    darkMode.removeEventListener("change", followColorScheme);
    disposeScene(parts);
  };
}

export default function WaveformCanvas({ progressRef, reducedMotion }) {
  const containerRef = useRef(null);

  useEffect(() => {
    let stopScene = null;
    let isUnmounted = false;
    import("three").then((three) => {
      if (isUnmounted) {
        return;
      }
      try {
        stopScene = startScene(three, containerRef.current, progressRef, reducedMotion);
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
    <div className={styles.canvasTrack} aria-hidden="true">
      <div ref={containerRef} className={styles.canvas} />
    </div>
  );
}
