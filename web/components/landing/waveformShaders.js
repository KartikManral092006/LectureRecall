export const POINT_VERTEX_SHADER = `
attribute vec3 aWave;
attribute vec3 aTranscript;
attribute vec3 aTimeline;
attribute float aSeed;
uniform float uProgress;
uniform float uTime;
uniform float uPointSize;
uniform float uPixelRatio;

void main() {
  float toTranscript = smoothstep(0.0, 1.0, clamp(uProgress, 0.0, 1.0));
  float toTimeline = smoothstep(0.0, 1.0, clamp(uProgress - 1.0, 0.0, 1.0));
  vec3 wave = aWave;
  wave.y *= 0.7 + 0.3 * sin(uTime * 1.8 + aWave.x * 1.6 + aSeed * 6.2831);
  vec3 settled = mix(mix(wave, aTranscript, toTranscript), aTimeline, toTimeline);
  settled.y += sin(uTime * 0.9 + aSeed * 12.0) * 0.02 * (1.0 - toTimeline);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(settled, 1.0);
  gl_PointSize = uPointSize * uPixelRatio * (0.6 + aSeed * 0.8);
}
`;

export const POINT_FRAGMENT_SHADER = `
uniform vec3 uColor;
uniform float uOpacity;

void main() {
  float distanceFromCenter = length(gl_PointCoord - 0.5);
  float alpha = smoothstep(0.5, 0.15, distanceFromCenter) * uOpacity;
  gl_FragColor = vec4(uColor, alpha);
  #include <colorspace_fragment>
}
`;
