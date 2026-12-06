import assert from "node:assert/strict";
import { test } from "node:test";
import { browserPlaybackWarning, checkProbedVideo, parseProbeOutput } from "../lib/video-probe.js";

const ffprobeOutputWithAudio = JSON.stringify({
  programs: [],
  stream_groups: [],
  streams: [
    { codec_name: "h264", codec_type: "video" },
    { codec_name: "aac", codec_type: "audio" },
  ],
  format: { duration: "3725.400000" },
});

const ffprobeOutputWithoutAudio = JSON.stringify({
  streams: [{ codec_name: "h264", codec_type: "video" }],
  format: { duration: "5.000000" },
});

test("parseProbeOutput reads the duration and codecs when given ffprobe JSON", () => {
  assert.deepEqual(parseProbeOutput(ffprobeOutputWithAudio), {
    durationSeconds: 3725.4,
    videoCodec: "h264",
    audioCodec: "aac",
  });
});

test("parseProbeOutput reports the audio codec as null when there is no audio stream", () => {
  assert.equal(parseProbeOutput(ffprobeOutputWithoutAudio).audioCodec, null);
});

test("parseProbeOutput gives an unusable duration when ffprobe found nothing", () => {
  const videoDetails = parseProbeOutput("{}");

  assert.equal(Number.isNaN(videoDetails.durationSeconds), true);
  assert.equal(videoDetails.videoCodec, null);
});

test("checkProbedVideo accepts the video when it has a duration, a video and an audio stream", () => {
  const videoDetails = parseProbeOutput(ffprobeOutputWithAudio);

  assert.equal(checkProbedVideo(videoDetails), videoDetails);
});

test("checkProbedVideo refuses a file when its duration is missing or zero", () => {
  for (const durationSeconds of [Number.NaN, 0, -3]) {
    assert.throws(
      () => checkProbedVideo({ durationSeconds, videoCodec: "h264", audioCodec: "aac" }),
      /could not read a duration/,
    );
  }
});

test("checkProbedVideo refuses a file when it has no video stream", () => {
  assert.throws(
    () => checkProbedVideo({ durationSeconds: 60, videoCodec: null, audioCodec: "aac" }),
    /no video stream/,
  );
});

test("checkProbedVideo refuses a file when it has no audio stream", () => {
  assert.throws(
    () => checkProbedVideo({ durationSeconds: 60, videoCodec: "h264", audioCodec: null }),
    /no audio stream/,
  );
});

test("browserPlaybackWarning stays quiet when the codec plays in every browser", () => {
  assert.equal(browserPlaybackWarning({ videoCodec: "h264" }), null);
  assert.equal(browserPlaybackWarning({ videoCodec: "vp9" }), null);
});

test("browserPlaybackWarning names the codec when some browsers may not play it", () => {
  assert.match(browserPlaybackWarning({ videoCodec: "hevc" }), /codec is hevc/);
});
