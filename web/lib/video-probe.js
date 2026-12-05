import { execFile } from "node:child_process";
import { promisify } from "node:util";

const runProgram = promisify(execFile);
const BROWSER_VIDEO_CODECS = ["h264", "vp8", "vp9", "av1"];
const FFPROBE_ARGUMENTS = [
  "-v",
  "error",
  "-show_entries",
  "format=duration:stream=codec_type,codec_name",
  "-of",
  "json",
];

export function parseProbeOutput(probeOutput) {
  const probe = JSON.parse(probeOutput);
  const streams = probe.streams ?? [];
  const videoStream = streams.find((stream) => stream.codec_type === "video");
  const audioStream = streams.find((stream) => stream.codec_type === "audio");
  return {
    durationSeconds: Number(probe.format?.duration),
    videoCodec: videoStream?.codec_name ?? null,
    audioCodec: audioStream?.codec_name ?? null,
  };
}

export function checkProbedVideo(videoDetails) {
  const { durationSeconds, videoCodec, audioCodec } = videoDetails;
  if (!Number.isFinite(durationSeconds) || durationSeconds <= 0) {
    throw new Error("ffprobe could not read a duration for this video.");
  }
  if (videoCodec === null) {
    throw new Error("This file has no video stream.");
  }
  if (audioCodec === null) {
    throw new Error("This file has no audio stream, so it could never be transcribed.");
  }
  return videoDetails;
}

export function browserPlaybackWarning(videoDetails) {
  if (BROWSER_VIDEO_CODECS.includes(videoDetails.videoCodec)) {
    return null;
  }
  return (
    `The video codec is ${videoDetails.videoCodec}. Some browsers may not play it; ` +
    "H.264 plays everywhere."
  );
}

function describeProbeFailure(error, filePath) {
  if (error.code === "ENOENT") {
    return "ffprobe was not found. Install ffmpeg (on macOS: brew install ffmpeg).";
  }
  const details = String(error.stderr || error.message).trim();
  return `ffprobe could not read ${filePath} as a video: ${details}`;
}

export async function probeVideo(filePath) {
  try {
    const { stdout } = await runProgram("ffprobe", [...FFPROBE_ARGUMENTS, filePath]);
    return parseProbeOutput(stdout);
  } catch (error) {
    throw new Error(describeProbeFailure(error, filePath));
  }
}
