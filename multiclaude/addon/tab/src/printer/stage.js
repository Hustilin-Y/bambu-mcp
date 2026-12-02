/* The status card's stage without the DOM (plan 2026-12-03-print-tab-visual, "The 3D stage"). This PR draws the
 * last camera frame or an empty plate, the 3D modes (the running job's toolpaths, its model) come in PR 3 on top
 * of this. Pure: the tests check it. */

export const FRAME_FRESH_S = 10 * 60;  // idle: a frame older than this gives way to the empty plate
const BUSY = ["RUNNING", "PAUSE", "PREPARE"];

/* What the stage shows: "frame" (the last camera frame) or "empty" (the plate). While printing the frame shows
 * whatever its age, idle only a fresh one. flipped: the camera button turned the stage to the other one (PR 3: the
 * 3D view and the frame), only when there is a frame. */
export function stageKind(v, now = Date.now() / 1000, flipped = false) {
  const frame = v?.camera || null;
  if (!frame) return "empty";
  const busy = !v.down && BUSY.includes(v.status?.state);
  const auto = busy || now - frame.at < FRAME_FRESH_S ? "frame" : "empty";
  return flipped ? (auto === "frame" ? "empty" : "frame") : auto;
}
